"""Spec F2 (danh sách cho phép) + F1 (ngân sách theo nhóm): server lưu, kiểm
tra, ký và gửi các trường mới tới agent."""

from shared.policy_integrity import device_key, verify_policy
from tests.server.test_f2_app_hashes import _admin_token, _setup


def _put(client, token, device_id, body):
    return client.put(f"/api/policies/{device_id}", json=body, headers={"Authorization": f"Bearer {token}"})


def test_allowlist_and_budgets_roundtrip_signed(client, temp_db):
    info = _setup(temp_db[1])
    token = _admin_token(client)
    r = _put(
        client,
        token,
        info["device_id"],
        {
            "app_allowlist_mode": True,
            "allowed_apps": ["WinWord.exe", "geogebra", "geogebra"],
            "allowed_app_hashes": {"winword": "c" * 64},
            "category_budgets": {"games": 45, "entertainment": ""},
            "quota_exempt_categories": ["education"],
        },
    )
    assert r.status_code == 200, r.text
    p = r.json()
    p.pop("realtime_sent", None)  # trường phản hồi UI, không thuộc policy ký
    assert p["app_allowlist_mode"] is True
    assert p["allowed_apps"] == ["winword", "geogebra"]
    assert p["allowed_app_hashes"] == {"winword": "c" * 64}
    assert p["category_budgets"] == {"games": 45}
    assert p["quota_exempt_categories"] == ["education"]
    ok, why = verify_policy(p, device_key(info["device_id"]))
    assert ok, why
    # Sửa trái phép trường mới → chữ ký sai
    assert not verify_policy({**p, "app_allowlist_mode": False}, device_key(info["device_id"]))[0]


def test_invalid_values_rejected(client, temp_db):
    info = _setup(temp_db[1])
    token = _admin_token(client)
    for body in (
        {"category_budgets": {"games": 5000}},
        {"category_budgets": {"khong-ton-tai": 10}},
        {"quota_exempt_categories": ["abc"]},
        {"allowed_app_hashes": {"x": "123"}},
        {"allowed_apps": "winword"},
    ):
        assert _put(client, token, info["device_id"], body).status_code == 400, body


def test_new_policy_defaults_education_exempt(temp_db):
    from sqlalchemy.orm import sessionmaker

    from server.db.models import Child, Device, User
    from server.services import policy_service

    db = sessionmaker(bind=temp_db[1])()
    try:
        u = User(username="p", password_hash="x")
        db.add(u)
        db.commit()
        c = Child(parent_id=u.id, name="K")
        db.add(c)
        db.commit()
        d = Device(child_id=c.id, hostname="H")
        db.add(d)
        db.commit()
        p = policy_service.policy_to_dict(policy_service.create_default_policy(db, d.id))
        assert p["quota_exempt_categories"] == ["education"]
        assert p["app_allowlist_mode"] is False and p["category_budgets"] == {}
    finally:
        db.close()
