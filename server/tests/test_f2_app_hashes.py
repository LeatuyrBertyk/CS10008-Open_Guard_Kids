"""Test F2 (server): policy lưu & gửi 'blocked_app_hashes' (SHA-256) tới agent.

Đảm bảo vòng tròn: phụ huynh đặt hash qua PUT /api/policies/{id}
-> đọc lại qua /api/devices/{id}/policy -> agent nhận trong new_policy
khi heartbeat (chứa cả blocked_app_hashes).
"""

import bcrypt
from sqlalchemy.orm import sessionmaker


def _setup(engine):
    from datetime import datetime
    from server.config import BCRYPT_ROUNDS
    from server.db.models import User, Child, Device, Policy

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        admin = User(
            username="admin",
            password_hash=bcrypt.hashpw(
                b"admin12345", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        child = Child(parent_id=admin.id, name="K")
        db.add(child)
        db.commit()
        db.refresh(child)
        device = Device(
            child_id=child.id,
            hostname="KID",
            token_hash=bcrypt.hashpw(
                b"devtok", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        policy = Policy(
            device_id=device.id,
            max_minutes_per_day=60,
            blocked_apps=[],
            blocked_app_hashes={},
            blocked_domains=[],
            allowed_domains=[],
            schedule={},
        )
        db.add(policy)
        db.commit()
        return {"admin_id": admin.id, "child_id": child.id,
                "device_id": device.id}
    finally:
        db.close()


def _admin_token(client):
    login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "admin12345"},
    )
    assert login.status_code == 200
    return login.json()["access_token"]


def test_policy_roundtrip_with_app_hashes(client, temp_db):
    """PUT hash -> GET policy trả về đúng hash (agent nhận được để enforce)."""
    info = _setup(temp_db[1])
    token = _admin_token(client)
    hex32 = "a" * 64  # 1 hash SHA-256 hợp lệ (64 ký tự hex)

    resp = client.put(
        f"/api/policies/{info['device_id']}",
        json={
            "blocked_apps": ["notepad"],
            "blocked_app_hashes": {"notepad": hex32},
        },
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["blocked_app_hashes"] == {"notepad": hex32}

    # Agent đọc policy (đường heartbeat / GET /{id}/policy) nhận hash
    get = client.get(
        f"/api/devices/{info['device_id']}/policy",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert get.status_code == 200
    assert get.json()["blocked_app_hashes"] == {"notepad": hex32}


def test_heartbeat_delivers_hashes_to_agent(client, temp_db):
    """Heartbeat của agent (device token) trả new_policy kèm hashes."""
    info = _setup(temp_db[1])
    from server.services import policy_service
    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        policy_service.update_policy(
            db, info["device_id"],
            blocked_app_hashes={"notepad": "b" * 64},
            user_id=info["admin_id"],
        )
    finally:
        db.close()

    resp = client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": 10, "is_locked": False},
        headers={"Authorization": "Bearer devtok"},
    )
    assert resp.status_code == 200
    np = resp.json()["new_policy"]
    assert np["blocked_app_hashes"] == {"notepad": "b" * 64}
