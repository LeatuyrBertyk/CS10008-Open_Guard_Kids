"""Ghép lại cùng một máy (cùng dấu vân tay) không được sinh thêm "máy ma".

Lỗi tìm thấy khi chạy thử thật: ghép đôi lần 2 trên cùng laptop tạo thiết bị
#2, thiết bị #1 vẫn hiện trên dashboard; luật, lịch sử bị chia đôi.
"""

from datetime import datetime, timedelta

FP = "ab" * 32


def _parent_child(TestingSession, username="pa", child_name="Bé"):
    from server.auth import hash_password
    from server.db.models import Child, User

    db = TestingSession()
    try:
        parent = db.query(User).filter(User.username == username).first()
        if not parent:
            parent = User(username=username, password_hash=hash_password("matkhau-dai-123"), role="parent")
            db.add(parent)
            db.commit()
        child = Child(parent_id=parent.id, name=child_name, birth_year=datetime.utcnow().year - 9)
        db.add(child)
        db.commit()
        return parent.id, child.id
    finally:
        db.close()


def _code(TestingSession, parent_id, child_id, code):
    from server.db.models import EnrollCode

    db = TestingSession()
    try:
        now = datetime.utcnow()
        db.add(
            EnrollCode(
                code=code,
                parent_id=parent_id,
                child_id=child_id,
                created_at=now,
                expires_at=now + timedelta(minutes=10),
            )
        )
        db.commit()
    finally:
        db.close()
    return code


def _enroll(client, code, fingerprint=FP):
    r = client.post(
        "/api/devices/enroll",
        json={
            "device_code": code,
            "hostname": "LAPTOP-BE",
            "os_version": "Windows 11",
            "fingerprint": fingerprint,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


def _device(TestingSession, device_id):
    from server.db.models import Device

    db = TestingSession()
    try:
        d = db.query(Device).filter(Device.id == device_id).first()
        db.expunge(d)
        return d
    finally:
        db.close()


def _heartbeat(client, access):
    return client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": 0},
        headers={"Authorization": f"Bearer {access}"},
    )


def test_same_machine_same_child_reuses_device(client, temp_db):
    TestingSession, _ = temp_db
    pid, cid = _parent_child(TestingSession)
    first = _enroll(client, _code(TestingSession, pid, cid, "AAAA2222"))
    assert first["reenrolled"] is False

    # Phụ huynh đổi luật của máy này trước khi ghép lại
    from server.db.models import Policy

    db = TestingSession()
    db.query(Policy).filter(Policy.device_id == first["device_id"]).update({"max_minutes_per_day": 77})
    db.commit()
    db.close()

    second = _enroll(client, _code(TestingSession, pid, cid, "BBBB3333"))
    assert second["device_id"] == first["device_id"]
    assert second["reenrolled"] is True
    assert second["policy"]["weekday_max_minutes"] == 77  # giữ luật cũ
    assert second["policy"]["policy_signature"]

    # Token cũ bị thu hồi, token mới dùng được
    assert _heartbeat(client, first["access_token"]).status_code == 401
    old_refresh = client.post(
        "/api/devices/token/refresh",
        json={"device_id": first["device_id"], "refresh_token": first["refresh_token"]},
    )
    assert old_refresh.status_code == 401
    assert _heartbeat(client, second["access_token"]).status_code == 200

    from server.db.models import AuditLog, Device

    db = TestingSession()
    try:
        assert db.query(Device).count() == 1
        assert db.query(AuditLog).filter(AuditLog.action == "device_reenroll").count() == 1
    finally:
        db.close()


def test_removed_device_is_revived_with_history(client, temp_db):
    """Phụ huynh 'Gỡ' máy rồi ghép lại cho cùng trẻ → dùng lại bản ghi (giữ lịch sử)."""
    TestingSession, _ = temp_db
    pid, cid = _parent_child(TestingSession)
    first = _enroll(client, _code(TestingSession, pid, cid, "AAAA2222"))

    from server.auth import revoke_device_tokens
    from server.db.models import Device

    db = TestingSession()
    revoke_device_tokens(db, db.query(Device).get(first["device_id"]))
    db.close()

    second = _enroll(client, _code(TestingSession, pid, cid, "BBBB3333"))
    assert second["device_id"] == first["device_id"] and second["reenrolled"]
    d = _device(TestingSession, second["device_id"])
    assert d.is_active and d.revoked_at is None


def test_same_machine_other_child_revokes_old_record(client, temp_db):
    TestingSession, _ = temp_db
    pid, cid1 = _parent_child(TestingSession, child_name="Anh")
    _, cid2 = _parent_child(TestingSession, child_name="Em")
    first = _enroll(client, _code(TestingSession, pid, cid1, "AAAA2222"))
    second = _enroll(client, _code(TestingSession, pid, cid2, "BBBB3333"))

    assert second["device_id"] != first["device_id"] and second["reenrolled"] is False
    old = _device(TestingSession, first["device_id"])
    assert not old.is_active and old.revoked_at is not None  # không còn "máy ma" ở hồ sơ Anh
    assert _heartbeat(client, first["access_token"]).status_code == 401


def test_other_family_is_never_touched(client, temp_db):
    TestingSession, _ = temp_db
    pid1, cid1 = _parent_child(TestingSession, username="pa1")
    pid2, cid2 = _parent_child(TestingSession, username="pa2")
    first = _enroll(client, _code(TestingSession, pid1, cid1, "AAAA2222"))
    second = _enroll(client, _code(TestingSession, pid2, cid2, "BBBB3333"))

    assert second["device_id"] != first["device_id"] and second["reenrolled"] is False
    assert _device(TestingSession, first["device_id"]).is_active
    assert _heartbeat(client, first["access_token"]).status_code == 200


def test_without_fingerprint_always_new_device(client, temp_db):
    TestingSession, _ = temp_db
    pid, cid = _parent_child(TestingSession)
    a = _enroll(client, _code(TestingSession, pid, cid, "AAAA2222"), fingerprint="")
    b = _enroll(client, _code(TestingSession, pid, cid, "BBBB3333"), fingerprint="")
    assert a["device_id"] != b["device_id"]
