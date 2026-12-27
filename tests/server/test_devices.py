"""Test cho device endpoints: enroll, heartbeat."""

from sqlalchemy.orm import sessionmaker


def _dev_token(device):
    from server.auth import create_device_access_token

    return create_device_access_token(device)


def _create_full_setup(engine):
    """Tạo user admin + child, trả về dict thông tin."""
    from datetime import datetime, timedelta

    import bcrypt

    from server.config import BCRYPT_ROUNDS
    from server.db.models import Child, EnrollCode, User

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        admin = User(
            username="admin",
            password_hash=bcrypt.hashpw(b"admin123", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        child = Child(parent_id=admin.id, name="Test Child")
        db.add(child)
        db.commit()
        db.refresh(child)

        # (Không tạo Policy ở đây: server tự tạo luật mặc định khi ghép đôi.
        # Policy với device_id=0 cũ vi phạm khóa ngoại khi bật PRAGMA foreign_keys.)

        # Mã enroll hợp lệ (spec §2.3: mã 8 ký tự, hạn 10 phút, dùng 1 lần)
        now = datetime.utcnow()
        code = EnrollCode(
            code="TESTCODE",
            parent_id=admin.id,
            child_id=child.id,
            created_at=now,
            expires_at=now + timedelta(minutes=10),
        )
        db.add(code)
        db.commit()
        return {"child_id": child.id, "admin_id": admin.id, "enroll_code": code.code}
    finally:
        db.close()


def _create_device_with_token(engine, child_id, hostname="TEST-PC"):
    """Tạo device + access token thiết bị, trả về (device_id, token)."""
    from server.db.models import Device

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        device = Device(
            child_id=child_id,
            hostname=hostname,
            os_version="Windows 11",
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        return device.id, _dev_token(device)
    finally:
        db.close()


def test_enroll_with_valid_code(client, temp_db):
    """Enroll máy mới với mã ghép đôi hợp lệ (spec §2.3)."""
    info = _create_full_setup(temp_db[1])

    resp = client.post(
        "/api/devices/enroll",
        json={
            "device_code": info["enroll_code"],
            "hostname": "TEST-PC",
            "os_version": "Windows 11",
            "fingerprint": "ab" * 32,
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["access_token"] and data["refresh_token"]
    assert data["expires_in"] == 900
    assert len(data["policy_signing_key"]) >= 32
    assert "device_id" in data
    assert data["child_name"] == "Test Child"
    assert "policy" in data
    assert data["policy"]["max_minutes_per_day"] == 120


def test_enroll_code_single_use(client, temp_db):
    """Mã enroll chỉ dùng được 1 lần: enroll lần 2 cùng mã → 404."""
    info = _create_full_setup(temp_db[1])
    code = info["enroll_code"]

    r1 = client.post(
        "/api/devices/enroll",
        json={
            "device_code": code,
            "hostname": "TEST-PC-1",
        },
    )
    assert r1.status_code == 200

    r2 = client.post(
        "/api/devices/enroll",
        json={
            "device_code": code,
            "hostname": "TEST-PC-2",
        },
    )
    assert r2.status_code == 404


def test_enroll_code_expired(client, temp_db):
    """Mã enroll hết hạn (>10 phút) → 404."""
    from datetime import datetime, timedelta

    from sqlalchemy.orm import sessionmaker

    from server.db.models import EnrollCode

    info = _create_full_setup(temp_db[1])
    # Chuyển mã sang trạng thái hết hạn
    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        c = db.query(EnrollCode).filter(EnrollCode.code == info["enroll_code"]).first()
        c.expires_at = datetime.utcnow() - timedelta(minutes=1)
        db.commit()
    finally:
        db.close()

    resp = client.post(
        "/api/devices/enroll",
        json={
            "device_code": info["enroll_code"],
            "hostname": "TEST-PC",
        },
    )
    assert resp.status_code == 404


def test_enroll_invalid_code(client, temp_db):
    """Enroll với mã sai → 404."""
    _create_full_setup(temp_db[1])

    resp = client.post(
        "/api/devices/enroll",
        json={
            "device_code": "WRONG_CODE",
            "hostname": "TEST-PC",
            "os_version": "Windows 11",
        },
    )
    assert resp.status_code == 404


def test_create_enroll_code_endpoint(client, temp_db):
    """Phụ huynh tạo mã ghép đôi: 200, mã 8 ký tự, hạn ~10 phút. (audit #14)"""
    from sqlalchemy.orm import sessionmaker

    from server.db.models import EnrollCode

    info = _create_full_setup(temp_db[1])

    # Xóa mã fixture để endpoint tự sinh mã mới
    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    db.query(EnrollCode).delete()
    db.commit()
    db.close()

    # Login admin (sở hữu child trong fixture) để lấy JWT
    login = client.post("/api/auth/login", data={"username": "admin", "password": "admin123"})
    assert login.status_code == 200
    token = login.json()["access_token"]

    resp = client.post(
        f"/api/devices/enroll-codes?child_id={info['child_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["code"]) == 8
    assert data["child_name"] == "Test Child"
    assert data["ttl_minutes"] == 10

    # Mã vừa tạo dùng được ngay trong endpoint enroll
    enroll = client.post(
        "/api/devices/enroll",
        json={
            "device_code": data["code"],
            "hostname": "UI-TEST-PC",
        },
    )
    assert enroll.status_code == 200


def test_create_enroll_code_not_found_for_other_parent(client, temp_db):
    """Phụ huynh khác (không sở hữu child) không được tạo mã (IDOR, audit #14). 404 như hồ
    sơ không có thật: 403 sẽ cho biết hồ sơ đó tồn tại."""
    import bcrypt
    from sqlalchemy.orm import sessionmaker

    from server.config import BCRYPT_ROUNDS
    from server.db.models import User

    info = _create_full_setup(temp_db[1])

    # Tạo phụ huynh thứ 2 (role parent, không sở hữu child)
    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    other = User(
        username="parent2",
        password_hash=bcrypt.hashpw(b"password2", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8"),
        role="parent",
    )
    db.add(other)
    db.commit()
    db.close()

    login = client.post("/api/auth/login", data={"username": "parent2", "password": "password2"})
    token = login.json()["access_token"]

    resp = client.post(
        f"/api/devices/enroll-codes?child_id={info['child_id']}",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_heartbeat_success(client, temp_db):
    """Gửi heartbeat với token hợp lệ."""
    info = _create_full_setup(temp_db[1])
    _, token = _create_device_with_token(temp_db[1], info["child_id"])

    resp = client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": 30, "is_locked": False, "pending_events_count": 0},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ack"] is True
    assert "new_policy" in data


def test_heartbeat_without_token(client, temp_db):
    """Heartbeat không có token → 401."""
    resp = client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": 30},
    )
    assert resp.status_code == 401


def test_heartbeat_invalid_token(client, temp_db):
    """Heartbeat với token sai → 401."""
    info = _create_full_setup(temp_db[1])
    _create_device_with_token(temp_db[1], info["child_id"])

    resp = client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": 30},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert resp.status_code == 401
