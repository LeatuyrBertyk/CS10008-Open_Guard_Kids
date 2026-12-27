"""Hồi quy W2b (thử máy ảo 04/12): duyệt "báo chặn nhầm".

Lỗi cũ:
1. Trang Yêu cầu gửi kèm 15 phút của ô ẩn → server lưu grant_minutes = 15,
   nhật ký ghi "cộng 15 phút", máy con nhận "... (+15 phút)" như được thêm giờ.
2. Popup chặn mang tên đầy đủ (accounts.youtube.com) → duyệt chỉ cho phép đúng
   tên đó, youtube.com vẫn bị chặn.
3. Báo chặn nhầm một ỨNG DỤNG được duyệt mà luật không đổi gì.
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


def _policy(client, h, did):
    r = client.get(f"/api/devices/{did}/policy", headers=h)
    assert r.status_code == 200, r.text
    return r.json()


def _report(client, dh, context):
    r = client.post(
        "/api/requests",
        json={"request_type": "report_false_block", "reason": "Cô giao bài", "context": context},
        headers=dh,
    )
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _approve(client, h, rid, grant=15):
    # grant=15: đúng như trang Yêu cầu cũ gửi từ ô ẩn
    r = client.post(
        f"/api/requests/{rid}/respond",
        json={"approved": True, "response_message": "Bố mẹ đồng ý", "grant_minutes": grant},
        headers=h,
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_false_block_domain_opens_registrable_domain_without_minutes(client, temp_db, notes):
    from server.db.models import AuditLog

    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, blocked_domains=["youtube.com", "m.youtube.com", "tiktok.com"])
    rid = _report(client, dh, {"domain": "accounts.youtube.com"})

    item = next(r for r in client.get("/api/requests", headers=h).json()["items"] if r["id"] == rid)
    assert item["allow_target"] == "youtube.com"  # bố mẹ thấy trước trang sẽ được mở

    res = _approve(client, h, rid)
    assert "youtube.com" in res["message"] and "warning" not in res

    p = _policy(client, h, did)
    assert "youtube.com" in p["allowed_domains"]
    assert p["blocked_domains"] == ["tiktok.com"]  # bỏ youtube.com và tên miền con khỏi "Chặn thêm"
    assert p["granted_minutes_today"] == 0

    item = next(
        r for r in client.get("/api/requests?status=all", headers=h).json()["items"] if r["id"] == rid
    )
    assert item["grant_minutes"] == 0

    (_, _, msg), *_ = [n for n in notes if n[0] == did]
    assert "+15" not in msg and "phút" not in msg
    assert "đã mở lại trang youtube.com" in msg

    db = temp_db[0]()
    try:
        log = db.query(AuditLog).filter(AuditLog.action == "respond_request").one()
        assert log.details["grant_minutes"] == 0
    finally:
        db.close()


def test_false_block_app_unblocks_app(client, temp_db, notes):
    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(
        temp_db,
        did,
        blocked_apps=["Notepad.exe", "chrome"],
        blocked_app_hashes={"notepad.exe": "a" * 64, "chrome": "b" * 64},
    )
    v0 = _policy(client, h, did)["policy_version"]
    rid = _report(client, dh, {"app": "C:/Windows/notepad.exe"})

    res = _approve(client, h, rid)
    assert "notepad" in res["message"] and "warning" not in res

    p = _policy(client, h, did)
    assert p["policy_version"] > v0
    assert p["blocked_apps"] == ["chrome"]
    assert list(p["blocked_app_hashes"]) == ["chrome"]
    assert "notepad" in p["allowed_apps"]
    assert any("đã cho phép ứng dụng notepad" in m for _, _, m in notes)


def test_false_block_app_still_blocked_by_category_warns_parent(client, temp_db, notes):
    h, _, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, blocked_categories=["games"])
    rid = _report(client, dh, {"app": "steam.exe"})

    res = _approve(client, h, rid)
    assert "Trò chơi" in res["warning"]
    assert "steam" in _policy(client, h, did)["allowed_apps"]


def test_extra_time_still_grants_minutes(client, temp_db, notes):
    h, _, did, dh = _setup_child_device(client, temp_db)
    r = client.post(
        "/api/requests",
        json={"request_type": "extra_time", "reason": "Làm nốt bài", "extra_minutes": 20},
        headers=dh,
    )
    _approve(client, h, r.json()["id"], grant=20)
    assert _policy(client, h, did)["granted_minutes_today"] == 20
    assert any("(+20 phút)" in m for _, _, m in notes)


def test_false_block_changes_noop_when_already_allowed():
    from types import SimpleNamespace

    from server.routers.requests import false_block_changes

    pol = SimpleNamespace(
        allowed_domains=["youtube.com"],
        blocked_domains=[],
        blocked_apps=[],
        blocked_app_hashes={},
        allowed_apps=[],
        blocked_categories=[],
    )
    fields, done, warn = false_block_changes(pol, {"domain": "www.m.youtube.com"})
    assert fields == {} and done == "đã mở lại trang youtube.com" and warn == ""
    assert false_block_changes(pol, {}) == ({}, "", "")
    assert false_block_changes(pol, None) == ({}, "", "")
