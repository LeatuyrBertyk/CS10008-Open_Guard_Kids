"""Service xử lý logic về Policy (luật áp dụng cho thiết bị)."""

import json
from typing import Optional
from datetime import datetime, timedelta
from sqlalchemy import func
from sqlalchemy.orm import Session

from server.db.models import Policy, Device, Request as RequestModel
from shared.constants import REQUEST_APPROVED
from shared.policy_integrity import sign_policy


def get_policy_by_device(db: Session, device_id: int) -> Optional[Policy]:
    """Lấy policy hiện tại của 1 device."""
    return db.query(Policy).filter(Policy.device_id == device_id).first()


def today_granted_minutes(db: Session, device_id: int, now: Optional[datetime] = None) -> int:
    """Tổng số phút được phụ huynh cộng thêm CHO HÔM NAY (UTC day boundary).

    Ngữ nghĩa grant (quyết định của nhóm, audit #13): 'xin thêm giờ' là
    one-time — chỉ hiệu lực trong ngày được duyệt, tự revert khi sang ngày
    mới (không tăng vĩnh viễn max_minutes_per_day).
    """
    now = now or datetime.utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    total = (
        db.query(func.coalesce(func.sum(RequestModel.grant_minutes), 0))
        .filter(
            RequestModel.device_id == device_id,
            RequestModel.status == REQUEST_APPROVED,
            RequestModel.request_type == "extra_time",
            RequestModel.grant_minutes > 0,
            RequestModel.responded_at >= day_start,
            RequestModel.responded_at < day_start + timedelta(days=1),
        )
        .scalar()
    )
    return int(total or 0)


def effective_max_minutes_per_day(db: Session, device_id: int, policy: Policy,
                                  now: Optional[datetime] = None) -> int:
    """Hạn mức hiệu lực = hạn mức gốc + phút được cộng trong hôm nay."""
    return policy.max_minutes_per_day + today_granted_minutes(db, device_id, now)


def create_default_policy(db: Session, device_id: int) -> Policy:
    """Tạo policy mặc định khi enroll máy mới.

    Áp dụng: 2 tiếng/ngày, không chặn gì, lịch trống.
    """
    policy = Policy(
        device_id=device_id,
        max_minutes_per_day=120,
        blocked_apps=[],
        blocked_app_hashes={},
        blocked_domains=[],
        allowed_domains=[],
        schedule={},
        bedtime_start="22:00",
        bedtime_end="06:00",
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def _content_fingerprint(policy: Policy) -> str:
    """Nhỏ nội dung policy (để phát hiện thay đổi => bump version)."""
    return json.dumps(
        {
            "max": policy.max_minutes_per_day,
            "apps": policy.blocked_apps or [],
            "app_hashes": policy.blocked_app_hashes or {},
            "domains": policy.blocked_domains or [],
            "allowed": policy.allowed_domains or [],
            "schedule": policy.schedule or {},
            "bedtime": [policy.bedtime_start, policy.bedtime_end],
        },
        sort_keys=True,
    )


def update_policy(
    db: Session,
    device_id: int,
    max_minutes_per_day: Optional[int] = None,
    blocked_apps: Optional[list] = None,
    blocked_app_hashes: Optional[dict] = None,
    blocked_domains: Optional[list] = None,
    allowed_domains: Optional[list] = None,
    schedule: Optional[dict] = None,
    bedtime_start: Optional[str] = None,
    bedtime_end: Optional[str] = None,
    user_id: Optional[int] = None,
) -> Optional[Policy]:
    """Cập nhật policy. Chỉ update những trường được truyền vào (không None).

    Nội dung đổi => version +1 (spec F4: đánh số phiên bản). Agent so
    policy_version; lệch thì GET /policy.
    """
    policy = get_policy_by_device(db, device_id)
    if not policy:
        return None

    before = _content_fingerprint(policy)

    if max_minutes_per_day is not None:
        policy.max_minutes_per_day = max_minutes_per_day
    if blocked_apps is not None:
        policy.blocked_apps = blocked_apps
    if blocked_app_hashes is not None:
        policy.blocked_app_hashes = blocked_app_hashes
    if blocked_domains is not None:
        policy.blocked_domains = blocked_domains
    if allowed_domains is not None:
        policy.allowed_domains = allowed_domains
    if schedule is not None:
        policy.schedule = schedule
    if bedtime_start is not None:
        policy.bedtime_start = bedtime_start
    if bedtime_end is not None:
        policy.bedtime_end = bedtime_end

    # Bump version khi nội dung thực sự đổi (spec F4)
    if _content_fingerprint(policy) != before:
        policy.version = int(getattr(policy, "version", 1) or 1) + 1

    policy.updated_at = datetime.utcnow()
    if user_id is not None:
        policy.updated_by_user_id = user_id

    db.commit()
    db.refresh(policy)
    return policy


def policy_to_dict(policy: Policy, extra_minutes: int = 0) -> dict:
    """Chuyển Policy ORM object thành dict (để gửi cho Agent).

    extra_minutes: phút 'xin thêm giờ' được duyệt CHO HÔM NAY (audit #13,
    one-time — tự revert qua ngày). Thêm vào max_minutes_per_day để agent
    nhận đúng hạn mức hiệu lực, đồng thời giữ trường gốc không đổi.

    F4: dict được KÝ (policy_signature = HMAC-SHA256) kèm policy_version;
    agent từ chối nếu chữ ký sai.
    """
    out = {
        "device_id": policy.device_id,
        "max_minutes_per_day": policy.max_minutes_per_day + extra_minutes,
        "granted_minutes_today": extra_minutes,
        "blocked_apps": policy.blocked_apps or [],
        "blocked_app_hashes": policy.blocked_app_hashes or {},
        "blocked_domains": policy.blocked_domains or [],
        "allowed_domains": policy.allowed_domains or [],
        "schedule": policy.schedule or {},
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "policy_version": int(getattr(policy, "version", 1) or 1),
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
    }
    return sign_policy(out)
