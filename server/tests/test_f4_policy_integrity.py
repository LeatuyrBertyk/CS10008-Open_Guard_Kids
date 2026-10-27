"""Test F4 (BẮT BUỘC): toàn vẹn policy - HMAC + đánh số phiên bản.

- policy_to_dict trả policy KÝ (policy_signature) + policy_version
- Sửa nội dung => version +1; chữ ký cũ SAI (bắt tamper)
- Agent (shared.policy_integrity) verify_policy: chữ ký hợp => nhận,
  sai => từ chối.
"""

import bcrypt
from sqlalchemy.orm import sessionmaker

from shared import policy_integrity


def _setup(engine):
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
        return {"admin_id": admin.id, "device_id": device.id, "child_id": child.id}
    finally:
        db.close()


def _admin_token(client):
    login = client.post("/api/auth/login",
                        data={"username": "admin", "password": "admin12345"})
    return login.json()["access_token"]


def test_policy_dict_is_signed_and_versioned(client, temp_db):
    """GET /policy trả policy có policy_signature + policy_version, chữ ký hợp lệ."""
    info = _setup(temp_db[1])
    token = _admin_token(client)
    resp = client.get(
        f"/api/devices/{info['device_id']}/policy",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    p = resp.json()
    assert "policy_signature" in p, "policy phải được KÝ (spec F4)"
    assert "policy_version" in p, "policy phải có đánh số phiên bản (spec F4)"
    ok, reason = policy_integrity.verify_policy(p)
    assert ok, f"chữ ký không hợp lệ: {reason}"


def test_version_bumps_on_content_change(client, temp_db):
    """Đổi nội dung policy => version +1, chữ ký mới hợp lệ."""
    info = _setup(temp_db[1])
    token = _admin_token(client)

    v1 = client.get(
        f"/api/devices/{info['device_id']}/policy",
        headers={"Authorization": f"Bearer {token}"},
    ).json()["policy_version"]

    put = client.put(
        f"/api/policies/{info['device_id']}",
        json={"max_minutes_per_day": 90},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert put.status_code == 200
    v2 = client.get(
        f"/api/devices/{info['device_id']}/policy",
        headers={"Authorization": f"Bearer {token}"},
    ).json()
    assert v2["policy_version"] == v1 + 1, "đổi nội dung phải bump version"
    assert policy_integrity.verify_policy(v2)[0], "chữ ký mới phải hợp lệ"


def test_tampered_policy_rejected():
    """Sửa nội dung sau khi ký => verify_policy PHẢI từ chối (spec F4)."""
    policy = {
        "device_id": 1,
        "max_minutes_per_day": 60,
        "blocked_apps": ["steam"],
        "blocked_domains": [],
        "allowed_domains": [],
        "schedule": {},
        "policy_version": 1,
        "updated_at": None,
    }
    signed = policy_integrity.sign_policy(policy)
    # Không sửa gì -> hợp lệ
    assert policy_integrity.verify_policy(signed)[0]
    # Tamper: tăng hạn mức mà không ký lại -> SAI chữ ký
    tampered = dict(signed)
    tampered["max_minutes_per_day"] = 10000
    ok, reason = policy_integrity.verify_policy(tampered)
    assert ok is False
    assert "không khớp" in reason


def test_missing_signature_rejected():
    """Policy không có chữ ký (agent chưa từng ký) -> từ chối (fail-safe)."""
    ok, reason = policy_integrity.verify_policy(
        {"device_id": 1, "max_minutes_per_day": 60}
    )
    assert ok is False
    assert "thiếu policy_signature" in reason


def test_custom_signing_key_env():
    """Khóa ký khác (env) -> chữ ký chỉ hợp với đúng khóa (spec F5: khóa từ env)."""
    policy = {"device_id": 1, "max_minutes_per_day": 60}
    sig_a = policy_integrity.sign_policy(policy, key="key-A")
    sig_b = policy_integrity.sign_policy(policy, key="key-B")
    assert sig_a["policy_signature"] != sig_b["policy_signature"]
    assert policy_integrity.verify_policy(sig_a, key="key-A")[0]
    assert policy_integrity.verify_policy(sig_a, key="key-B")[0] is False
