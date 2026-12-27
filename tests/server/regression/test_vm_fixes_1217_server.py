"""Sửa lỗi người dùng thấy khi thử máy ảo (17/12), phía server.

- Ứng dụng hết GIỜ RIÊNG (notepad=1), con báo "chặn nhầm", bố mẹ đồng ý mà vẫn
  không mở được → thêm "xin thêm giờ cho RIÊNG ứng dụng X": duyệt thì cộng phút
  cho giới hạn riêng của X hôm nay (ký kèm luật), không cộng vào hạn mức cả ngày.
- Gỡ OGK trên máy con: web vẫn "trực tuyến" tới 150 giây, bố mẹ không được báo
  → bộ gỡ gửi cảnh báo agent_uninstalled.
"""

import pytest

from tests.server.regression.test_bugfix_regressions import _setup_child_device


@pytest.fixture
def notes(monkeypatch):
    sent = []

    async def fake_notify(device_id, title, message, **kw):
        sent.append((device_id, title, message))
        return False

    monkeypatch.setattr("server.routers.requests.send_notify", fake_notify)
    return sent


def _set_policy(temp_db, did, **fields):
    from server.services import policy_service

    db = temp_db[0]()
    try:
        policy_service.update_policy_with_diff(db, did, **fields)
    finally:
        db.close()


def _ask(client, dh, request_type, context=None, minutes=15):
    r = client.post(
        "/api/requests",
        json={
            "request_type": request_type,
            "reason": "Con cần làm bài",
            "extra_minutes": minutes,
            "context": context,
        },
        headers=dh,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _approve(client, h, rid, grant):
    r = client.post(
        f"/api/requests/{rid}/respond",
        json={"approved": True, "response_message": "Ừ", "grant_minutes": grant},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()


def _effective(temp_db, did):
    from server.services import policy_service

    db = temp_db[0]()
    try:
        return policy_service.effective_policy_dict(db, policy_service.get_policy_by_device(db, did))
    finally:
        db.close()


def test_app_extra_time_goes_to_that_app_only(client, temp_db, notes):
    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, app_budgets={"notepad": 1})
    base = _effective(temp_db, did)
    assert "app_extra_minutes" not in base  # chưa ai xin: luật giữ nguyên dạng cũ

    rid = _ask(client, dh, "extra_time", {"app": "notepad.exe"})
    _approve(client, h, rid, 15)
    p = _effective(temp_db, did)
    assert p["app_extra_minutes"] == {"notepad": 15}
    assert p["granted_minutes_today"] == 0  # KHÔNG cộng vào hạn mức cả ngày
    assert p["max_minutes_per_day"] == base["max_minutes_per_day"]
    assert p["policy_signature"] != base["policy_signature"]  # agent nhận ra luật hiệu lực đổi
    assert notes and notes[-1][2].endswith("(+15 phút cho notepad)")

    # Xin thêm giờ bình thường vẫn cộng vào cả ngày, không lẫn với ứng dụng
    rid = _ask(client, dh, "extra_time")
    _approve(client, h, rid, 20)
    p = _effective(temp_db, did)
    assert p["granted_minutes_today"] == 20 and p["app_extra_minutes"] == {"notepad": 15}
    assert notes[-1][2].endswith("(+20 phút)")


def test_app_extra_signed(client, temp_db, notes):
    """Chữ ký phủ cả phần cộng thêm: sửa số phút trên máy con → agent từ chối luật."""
    from shared.policy_integrity import verify_policy

    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, app_budgets={"notepad": 1})
    _approve(client, h, _ask(client, dh, "extra_time", {"app": "notepad"}), 10)
    p = _effective(temp_db, did)
    assert verify_policy(p)[0]
    tampered = {**p, "app_extra_minutes": {"notepad": 999}}
    assert not verify_policy(tampered)[0]


def test_false_block_for_app_budget_warns_parent(client, temp_db, notes):
    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, app_budgets={"notepad": 1})
    rid = _ask(client, dh, "report_false_block", {"app": "notepad"}, minutes=0)
    res = _approve(client, h, rid, 0)
    assert "giới hạn riêng 1 phút" in res.get("warning", "")
    assert "Xin thêm giờ cho notepad" in res["warning"]


def test_uninstall_alert_marks_device_and_notifies(client, temp_db, monkeypatch):
    from server.services import parent_notify

    seen = []
    monkeypatch.setattr(parent_notify, "notify", lambda kind, title, message="", **kw: seen.append(title))
    h, cid, did, dh = _setup_child_device(client, temp_db)
    assert client.post("/api/devices/heartbeat", json={}, headers=dh).status_code == 200
    dev = next(
        d for d in client.get(f"/api/children/{cid}?days=7", headers=h).json()["devices"] if d["id"] == did
    )
    assert dev["is_online"] and dev["agent_removed_at"] is None

    r = client.post(
        "/api/events/alerts", json={"type": "agent_uninstalled", "details": {"user": "Admin"}}, headers=dh
    )
    assert r.status_code == 200, r.text
    assert seen and "phần mềm OGK vừa bị gỡ" in seen[-1]
    dev = next(
        d for d in client.get(f"/api/children/{cid}?days=7", headers=h).json()["devices"] if d["id"] == did
    )
    assert dev["agent_removed_at"] and dev["is_online"] is False  # không còn "trực tuyến" giả
    logs = client.get(f"/api/audit?child_id={cid}", headers=h).json()["items"]
    assert any(e["action"] == "agent_uninstalled" for e in logs)

    # Cài lại (heartbeat mới hơn cảnh báo): trở lại bình thường
    import time

    time.sleep(0.01)
    assert client.post("/api/devices/heartbeat", json={}, headers=dh).status_code == 200
    dev = next(
        d for d in client.get(f"/api/children/{cid}?days=7", headers=h).json()["devices"] if d["id"] == did
    )
    assert dev["agent_removed_at"] is None and dev["is_online"]
