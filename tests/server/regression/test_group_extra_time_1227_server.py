"""Xin thêm giờ cho cả một nhóm ứng dụng (27/12), phía server."""

import pytest

from tests.server.regression.test_bugfix_regressions import _setup_child_device
from tests.server.regression.test_vm_fixes_1217_server import (  # noqa: F401  (notes là fixture)
    _approve,
    _ask,
    _effective,
    _set_policy,
    notes,
)

GROUP = {"category": "education"}


@pytest.fixture
def paired(client, temp_db):
    h, cid, did, dh = _setup_child_device(client, temp_db)
    _set_policy(temp_db, did, category_budgets={"education": 10}, app_budgets={"notepad": 6})
    return h, cid, did, dh


def test_group_extra_time_goes_to_that_group_only(client, temp_db, notes, paired):  # noqa: F811
    from shared.policy_integrity import verify_policy

    h, _, did, dh = paired
    base = _effective(temp_db, did)
    assert "category_extra_minutes" not in base  # chưa ai xin: luật giữ nguyên dạng cũ

    _approve(client, h, _ask(client, dh, "extra_time", GROUP), 15)
    p = _effective(temp_db, did)
    assert p["category_extra_minutes"] == {"education": 15}
    assert p["category_budgets"] == {"education": 10}  # số bố mẹ đặt không đổi, mai lại là 10
    assert p["granted_date"] and "app_extra_minutes" not in p
    assert p["granted_minutes_today"] == 0  # KHÔNG cộng vào hạn mức cả ngày
    assert p["policy_signature"] != base["policy_signature"]
    assert notes[-1][2].endswith("(+15 phút cho nhóm Giáo dục)")
    assert verify_policy(p)[0]
    assert not verify_policy({**p, "category_extra_minutes": {"education": 999}})[0]

    # hai lần xin cộng dồn; xin cho ứng dụng và cho cả ngày không lẫn vào nhóm
    _approve(client, h, _ask(client, dh, "extra_time", GROUP), 5)
    _approve(client, h, _ask(client, dh, "extra_time", {"app": "notepad"}), 7)
    _approve(client, h, _ask(client, dh, "extra_time"), 20)
    p = _effective(temp_db, did)
    assert p["category_extra_minutes"] == {"education": 20}
    assert p["app_extra_minutes"] == {"notepad": 7} and p["granted_minutes_today"] == 20


def test_group_extra_expires_next_day(client, temp_db, notes, paired):  # noqa: F811
    from datetime import datetime, timedelta

    from server.services import policy_service

    h, _, did, dh = paired
    _approve(client, h, _ask(client, dh, "extra_time", GROUP), 15)
    db = temp_db[0]()
    try:
        assert policy_service._today_grants(db, did)[2] == {"education": 15}
        tomorrow = datetime.utcnow() + timedelta(days=1)
        assert policy_service._today_grants(db, did, tomorrow) == (0, {}, {})
    finally:
        db.close()


def test_group_extra_does_not_open_a_machine_locked_by_schedule(client, temp_db, notes, paired):  # noqa: F811
    """'Cộng giờ' gửi kèm lệnh add_time mở máy đang khóa vì giờ ngủ: chỉ dành cho giờ cả ngày."""
    h, _, did, dh = paired
    _approve(client, h, _ask(client, dh, "extra_time", GROUP), 15)
    beat = client.post("/api/devices/heartbeat", json={}, headers=dh).json()
    assert [c["action"] for c in beat.get("commands") or []] == []
    assert beat["new_policy"]["category_extra_minutes"] == {"education": 15}  # nhận ở nhịp kế tiếp


def test_unknown_group_rejected_and_group_ignored_elsewhere(client, temp_db, notes, paired):  # noqa: F811
    h, _, did, dh = paired
    body = {"request_type": "extra_time", "reason": "Con cần", "extra_minutes": 15}
    r = client.post("/api/requests", json={**body, "context": {"category": "abc"}}, headers=dh)
    assert r.status_code == 400 and "Nhóm" in r.json()["detail"]
    _ask(client, dh, "report_false_block", {"app": "notepad", "category": "education"}, minutes=0)
    items = client.get("/api/requests?status=pending", headers=h).json()["items"]
    assert len(items) == 1 and "category" not in items[0]["context"] and items[0]["grant_for"] == ""


def test_parent_and_child_see_which_group(client, temp_db, notes, paired, monkeypatch):  # noqa: F811
    from server.services import parent_notify

    seen = []
    monkeypatch.setattr(parent_notify, "notify", lambda kind, title, message="", **kw: seen.append(message))
    h, cid, did, dh = paired
    _ask(client, dh, "extra_time", GROUP)
    _ask(client, dh, "extra_time", {"app": "Notepad.exe"})
    _ask(client, dh, "extra_time")
    assert seen[0] == "nhóm Giáo dục: Con cần làm bài"
    want = {"nhóm Giáo dục", "notepad", ""}
    items = client.get("/api/requests?status=pending", headers=h).json()["items"]
    assert {i["grant_for"] for i in items} == want
    report = client.get(f"/api/children/{cid}?days=7", headers=h).json()
    assert {i["grant_for"] for i in report["requests"]} == want
