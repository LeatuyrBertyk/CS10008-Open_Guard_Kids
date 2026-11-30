"""Test ngữ nghĩa grant 'xin thêm giờ' (audit #13, quyết định của nhóm).

Quyết định: one-time — HẾT HIỆU LỰC KHI SANG NGÀY MỚI.
Phụ huynh duyệt request → Request.grant_minutes được ghi, nhưng
policy.max_minutes_per_day (trường gốc) KHÔNG bị tăng vĩnh viễn.
Hạn mức hiệu lực = gốc + tổng grant 'extra_time' được duyệt trong HÔM NAY,
tính động qua policy_service.today_granted_minutes().
"""

from datetime import datetime, timedelta

import pytest
from sqlalchemy.orm import sessionmaker


def _dev_token(device):
    from server.auth import create_device_access_token
    return create_device_access_token(device)


def _setup_with_device_and_policy(engine):
    """Tạo admin + child + device + policy + mã enroll."""
    import bcrypt
    from server.config import BCRYPT_ROUNDS
    from server.db.models import User, Child, Device, Policy

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        admin = User(
            username="admin",
            password_hash=bcrypt.hashpw(
                b"admin123", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)

        child = Child(parent_id=admin.id, name="Kid")
        db.add(child)
        db.commit()
        db.refresh(child)

        device = Device(
            child_id=child.id,
            hostname="KID-PC",
        )
        db.add(device)
        db.commit()
        db.refresh(device)

        policy = Policy(
            device_id=device.id,
            max_minutes_per_day=60,
            blocked_apps=[],
            blocked_domains=[],
            allowed_domains=[],
            schedule={},
        )
        db.add(policy)
        db.commit()
        return {"child_id": child.id, "device_id": device.id,
                "token": _dev_token(device), "admin_id": admin.id}
    finally:
        db.close()


def _approve_extra_time(engine, info, grant_minutes, days_ago=0):
    """Tạo request extra_time đã duyệt (responded_at = N ngày trước)."""
    from sqlalchemy.orm import sessionmaker
    from server.db.models import Request as RequestModel

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        responded = datetime.utcnow() - timedelta(days=days_ago)
        req = RequestModel(
            device_id=info["device_id"],
            request_type="extra_time",
            reason="xin thêm",
            extra_minutes=grant_minutes,
            status="approved",
            responded_at=responded,
            responded_by_user_id=info["admin_id"],
            parent_response="được",
            grant_minutes=grant_minutes,
        )
        db.add(req)
        db.commit()
    finally:
        db.close()


def test_grant_not_permanent_on_max_minutes_per_day(client, temp_db):
    """Duyệt grant không đổi policy.max_minutes_per_day (trường gốc)."""
    from server.db.models import Policy
    info = _setup_with_device_and_policy(temp_db[1])

    # Duyệt một request thêm 30 phút
    _approve_extra_time(temp_db[1], info, grant_minutes=30)

    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        policy = db.query(Policy).filter(
            Policy.device_id == info["device_id"]
        ).first()
        assert policy.max_minutes_per_day == 60, (
            "trường gốc không được tăng vĩnh viễn (vi phạm quyết định #13)"
        )
    finally:
        db.close()


def test_effective_max_includes_today_grant(client, temp_db):
    """Hạn mức hiệu lực = gốc + grant trong hôm nay (đưa qua heartbeat)."""
    from server.services import policy_service
    from server.db.models import Policy

    info = _setup_with_device_and_policy(temp_db[1])
    _approve_extra_time(temp_db[1], info, grant_minutes=30, days_ago=0)

    # Gợi ý endpoint /api/devices/{id}/policy phải phản ánh hạn mức hiệu lực.
    # (endpoint do parent gọi, cần token)
    import bcrypt
    from server.config import BCRYPT_ROUNDS
    # Lấy JWT của admin
    login = client.post(
        "/api/auth/login",
        data={"username": "admin", "password": "admin123"},
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    # endpoint chính: /api/devices/{device_id}/policy
    resp = client.get(
        f"/api/devices/{info['device_id']}/policy",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    # hạn mức hiệu lực phải bao gồm grant hôm nay
    assert data["max_minutes_per_day"] == 90, (
        f"đợi 60+30=90, nhận {data.get('max_minutes_per_day')}"
    )
    assert data.get("granted_minutes_today") == 30


def test_grant_reverts_next_day(client, temp_db):
    """Grant hôm qua (đã sang ngày) không còn tính — tự revert qua ngày mới."""
    from server.services import policy_service

    info = _setup_with_device_and_policy(temp_db[1])
    _approve_extra_time(temp_db[1], info, grant_minutes=30, days_ago=1)

    granted = policy_service.today_granted_minutes(
        _get_session(temp_db[1]), info["device_id"]
    )
    assert granted == 0, "grant hôm qua phải tự hết hiệu lực (one-time)"


def test_grant_zero_and_rejected_not_counted(client, temp_db):
    """Request bị reject / grant=0 không được tính."""
    from server.services import policy_service
    from sqlalchemy.orm import sessionmaker
    from server.db.models import Request as RequestModel
    from datetime import datetime

    info = _setup_with_device_and_policy(temp_db[1])

    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        rejected = RequestModel(
            device_id=info["device_id"],
            request_type="extra_time",
            reason="x",
            extra_minutes=30,
            status="rejected",
            responded_at=datetime.utcnow(),
            grant_minutes=0,
        )
        db.add(rejected)
        db.commit()
    finally:
        db.close()

    granted = policy_service.today_granted_minutes(
        _get_session(temp_db[1]), info["device_id"]
    )
    assert granted == 0


def _get_session(engine):
    """Tạo session con mới từ engine (độc lập với session trong test)."""
    from sqlalchemy.orm import sessionmaker
    return sessionmaker(bind=engine)()


def test_today_granted_minutes_sums_multiple(client, temp_db):
    """Nhiều request extra_time được duyệt trong hôm nay → tổng lại."""
    from server.services import policy_service

    info = _setup_with_device_and_policy(temp_db[1])
    _approve_extra_time(temp_db[1], info, grant_minutes=15, days_ago=0)
    _approve_extra_time(temp_db[1], info, grant_minutes=20, days_ago=0)

    granted = policy_service.today_granted_minutes(
        _get_session(temp_db[1]), info["device_id"]
    )
    assert granted == 35
