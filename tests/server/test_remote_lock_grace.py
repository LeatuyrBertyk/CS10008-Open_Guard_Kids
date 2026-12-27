"""Khóa máy từ xa có báo trước + yêu cầu 'Xin bố mẹ chưa khóa / mở khóa'."""

from tests.server.regression.test_bugfix_regressions import _setup_child_device


def _commands(temp_db, did):
    from server.db.models import DeviceCommand

    db = temp_db[0]()
    try:
        return [
            (c.action, dict(c.payload or {}))
            for c in db.query(DeviceCommand).filter(DeviceCommand.device_id == did).order_by(DeviceCommand.id)
        ]
    finally:
        db.close()


def test_lock_default_has_60s_warning(client, temp_db):
    h, _cid, did, _dev = _setup_child_device(client, temp_db)
    r = client.post(f"/api/devices/{did}/lock", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["grace_seconds"] == 60 and body["is_locked"] is False
    assert "60 giây" in body["message"]
    action, payload = _commands(temp_db, did)[-1]
    assert action == "lock_now" and payload["grace_seconds"] == 60 and payload["by"] == "pa"


def test_lock_immediate_and_bounds(client, temp_db):
    h, _cid, did, _dev = _setup_child_device(client, temp_db)
    r = client.post(f"/api/devices/{did}/lock?grace_seconds=0", headers=h)
    assert r.status_code == 200 and r.json()["is_locked"] is True
    assert _commands(temp_db, did)[-1][1]["grace_seconds"] == 0
    for bad in (-1, 301):
        assert client.post(f"/api/devices/{did}/lock?grace_seconds={bad}", headers=h).status_code == 422


def test_unlock_request_approved_sends_unlock(client, temp_db):
    from server.db.models import AuditLog

    h, _cid, did, dev = _setup_child_device(client, temp_db)
    client.post(f"/api/devices/{did}/lock", headers=h)

    r = client.post(
        "/api/requests",
        headers=dev,
        json={
            "request_type": "unlock",
            "reason": "Con đang nộp bài kiểm tra online",
            "extra_minutes": 30,
            "context": {"reason": "đang đếm ngược khóa máy"},
        },
    )
    assert r.status_code == 200, r.text
    items = client.get("/api/requests?status=pending", headers=h).json()["items"]
    assert len(items) == 1 and items[0]["request_type"] == "unlock" and items[0]["extra_minutes"] == 0

    r = client.post(
        f"/api/requests/{items[0]['id']}/respond",
        headers=h,
        json={"approved": True, "response_message": "Ừ, nộp xong rồi nghỉ nhé"},
    )
    assert r.status_code == 200, r.text
    action, payload = _commands(temp_db, did)[-1]
    assert action == "unlock" and payload["via_request"] == items[0]["id"]

    db = temp_db[0]()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "unlock_device").count() == 1
    finally:
        db.close()


def test_unlock_request_rejected_keeps_lock(client, temp_db):
    h, _cid, did, dev = _setup_child_device(client, temp_db)
    client.post(f"/api/devices/{did}/lock", headers=h)
    client.post("/api/requests", headers=dev, json={"request_type": "unlock", "reason": "cho con chơi thêm"})
    rid = client.get("/api/requests?status=pending", headers=h).json()["items"][0]["id"]
    r = client.post(
        f"/api/requests/{rid}/respond",
        headers=h,
        json={"approved": False, "response_message": "Đến giờ ăn cơm rồi con"},
    )
    assert r.status_code == 200
    assert [a for a, _ in _commands(temp_db, did)] == ["lock_now"]


def test_unknown_request_type_rejected(client, temp_db):
    _h, _cid, _did, dev = _setup_child_device(client, temp_db)
    r = client.post("/api/requests", headers=dev, json={"request_type": "hack", "reason": "x"})
    assert r.status_code == 400
