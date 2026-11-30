"""Service xử lý logic về Policy (luật áp dụng cho thiết bị)."""

import re

import json
from typing import Optional, Tuple
from datetime import datetime, timedelta
from sqlalchemy import func
from sqlalchemy.orm import Session

from server.db.models import Policy, Device, Child, Request as RequestModel
from shared.constants import REQUEST_APPROVED
from shared.policy_integrity import sign_policy
from shared.schedule import normalize_schedule
from shared.classification import CATEGORIES, default_blocked_categories

# Các trường policy mà phụ huynh được sửa (dùng cho update + audit cũ/mới)
EDITABLE_FIELDS = (
    "max_minutes_per_day", "weekend_max_minutes_per_day", "blocked_apps",
    "blocked_app_hashes", "blocked_domains", "allowed_domains", "schedule",
    "bedtime_start", "bedtime_end", "blocked_categories", "safesearch_enabled",
)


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


def _child_age(db: Session, device_id: int) -> Optional[int]:
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        return None
    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or not child.birth_year:
        return None
    return datetime.utcnow().year - int(child.birth_year)


def create_default_policy(db: Session, device_id: int) -> Policy:
    """Tạo policy mặc định khi enroll máy mới.

    Mặc định cho trẻ 6–11 tuổi (spec F2): chặn nhóm mạng xã hội + không
    phù hợp lứa tuổi, SafeSearch bật; 120 phút ngày thường / 180 phút
    cuối tuần; lịch tuần cho phép cả ngày, giờ đi ngủ 21:30–06:00.
    """
    age = _child_age(db, device_id)
    policy = Policy(
        device_id=device_id,
        max_minutes_per_day=120,
        weekend_max_minutes_per_day=180,
        blocked_apps=[],
        blocked_app_hashes={},
        blocked_domains=[],
        allowed_domains=[],
        schedule={},
        bedtime_start="21:30" if (age is None or age <= 11) else "22:00",
        bedtime_end="06:00",
        blocked_categories=default_blocked_categories(age),
        safesearch_enabled=True,
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def snapshot(policy: Policy) -> dict:
    """Giá trị các trường có thể sửa (dùng cho audit 'giá trị cũ và mới')."""
    return {
        "max_minutes_per_day": policy.max_minutes_per_day,
        "weekend_max_minutes_per_day": policy.weekend_max_minutes_per_day,
        "blocked_apps": list(policy.blocked_apps or []),
        "blocked_app_hashes": dict(policy.blocked_app_hashes or {}),
        "blocked_domains": list(policy.blocked_domains or []),
        "allowed_domains": list(policy.allowed_domains or []),
        "schedule": normalize_schedule(policy.schedule or {}),
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "blocked_categories": list(policy.blocked_categories or []),
        "safesearch_enabled": True if policy.safesearch_enabled is None else bool(policy.safesearch_enabled),
    }


def diff_snapshots(before: dict, after: dict) -> dict:
    """{field: {"old": ..., "new": ...}} cho các trường đã đổi (spec F4)."""
    return {
        k: {"old": before.get(k), "new": after.get(k)}
        for k in after
        if before.get(k) != after.get(k)
    }


def _clean_minutes(v) -> Optional[int]:
    if v is None or v == "":
        return None
    v = int(v)
    if v < 0 or v > 1440:
        raise ValueError("Hạn mức phải trong khoảng 0–1440 phút")
    return v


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
    weekend_max_minutes_per_day=None,
    blocked_categories: Optional[list] = None,
    safesearch_enabled: Optional[bool] = None,
    clear_weekend: bool = False,
) -> Optional[Policy]:
    """Cập nhật policy. Chỉ update những trường được truyền vào (không None).

    Nội dung đổi => version +1 (spec F4: đánh số phiên bản). Agent so
    policy_version; lệch thì GET /policy.
    """
    policy, _changes = update_policy_with_diff(
        db, device_id, user_id=user_id, clear_weekend=clear_weekend,
        max_minutes_per_day=max_minutes_per_day,
        weekend_max_minutes_per_day=weekend_max_minutes_per_day,
        blocked_apps=blocked_apps, blocked_app_hashes=blocked_app_hashes,
        blocked_domains=blocked_domains, allowed_domains=allowed_domains,
        schedule=schedule, bedtime_start=bedtime_start, bedtime_end=bedtime_end,
        blocked_categories=blocked_categories, safesearch_enabled=safesearch_enabled,
    )
    return policy


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def _clean_hashes(raw) -> dict:
    """{tên hiển thị: SHA-256 hex} — bỏ mục sai định dạng (spec F2: chặn theo hash)."""
    if isinstance(raw, list):  # cho phép gửi danh sách hash trần
        raw = {h[:12]: h for h in raw if isinstance(h, str)}
    if not isinstance(raw, dict):
        raise ValueError("blocked_app_hashes phải là {tên: sha256}")
    out = {}
    for k, v in raw.items():
        h = str(v or "").strip().lower()
        if _HEX64.match(h):
            out[str(k).strip()[:64] or h[:12]] = h
    return out


def update_policy_with_diff(
    db: Session,
    device_id: int,
    user_id: Optional[int] = None,
    clear_weekend: bool = False,
    **fields,
) -> Tuple[Optional[Policy], dict]:
    """Như update_policy nhưng trả thêm diff {field: {old, new}} (spec F4)."""
    policy = get_policy_by_device(db, device_id)
    if not policy:
        return None, {}

    before = snapshot(policy)

    if fields.get("max_minutes_per_day") is not None:
        policy.max_minutes_per_day = _clean_minutes(fields["max_minutes_per_day"])
    if fields.get("weekend_max_minutes_per_day") is not None:
        policy.weekend_max_minutes_per_day = _clean_minutes(fields["weekend_max_minutes_per_day"])
    elif clear_weekend:
        policy.weekend_max_minutes_per_day = None
    if fields.get("blocked_apps") is not None:
        policy.blocked_apps = [str(a).strip() for a in fields["blocked_apps"] if str(a).strip()]
    if fields.get("blocked_app_hashes") is not None:
        policy.blocked_app_hashes = _clean_hashes(fields["blocked_app_hashes"])
    if fields.get("blocked_domains") is not None:
        policy.blocked_domains = [str(d).strip().lower() for d in fields["blocked_domains"] if str(d).strip()]
    if fields.get("allowed_domains") is not None:
        policy.allowed_domains = [str(d).strip().lower() for d in fields["allowed_domains"] if str(d).strip()]
    if fields.get("schedule") is not None:
        policy.schedule = normalize_schedule(fields["schedule"])
    if fields.get("bedtime_start") is not None:
        policy.bedtime_start = fields["bedtime_start"] or None
    if fields.get("bedtime_end") is not None:
        policy.bedtime_end = fields["bedtime_end"] or None
    if fields.get("blocked_categories") is not None:
        policy.blocked_categories = [c for c in fields["blocked_categories"] if c in CATEGORIES]
    if fields.get("safesearch_enabled") is not None:
        policy.safesearch_enabled = bool(fields["safesearch_enabled"])

    after = snapshot(policy)
    changes = diff_snapshots(before, after)

    # Bump version khi nội dung thực sự đổi (spec F4)
    if changes:
        policy.version = int(getattr(policy, "version", 1) or 1) + 1

    policy.updated_at = datetime.utcnow()
    if user_id is not None:
        policy.updated_by_user_id = user_id

    db.commit()
    db.refresh(policy)
    return policy, changes


def policy_to_dict(policy: Policy, extra_minutes: int = 0) -> dict:
    """Chuyển Policy ORM object thành dict (để gửi cho Agent).

    extra_minutes: phút 'xin thêm giờ' được duyệt CHO HÔM NAY (audit #13,
    one-time — tự revert qua ngày).

    - weekday_max_minutes / weekend_max_minutes: hạn mức gốc (spec F1)
    - max_minutes_per_day: hạn mức ngày thường + phút cộng thêm (tương thích
      ngược; agent dùng shared.schedule.quota_for_day để chọn đúng ngày)

    F4: dict được KÝ (policy_signature = HMAC-SHA256) kèm policy_version;
    agent từ chối nếu chữ ký sai.
    """
    snap = snapshot(policy)
    updated_by = None
    if policy.updated_by_user_id:
        from sqlalchemy.orm import object_session
        from server.db.models import User
        sess = object_session(policy)
        if sess is not None:
            u = sess.get(User, policy.updated_by_user_id)
            updated_by = u.username if u else None
    out = {
        "device_id": policy.device_id,
        "policy_id": policy.id,
        "max_minutes_per_day": policy.max_minutes_per_day + extra_minutes,
        "weekday_max_minutes": policy.max_minutes_per_day,
        "weekend_max_minutes": policy.weekend_max_minutes_per_day,
        "granted_minutes_today": extra_minutes,
        "blocked_apps": snap["blocked_apps"],
        "blocked_app_hashes": snap["blocked_app_hashes"],
        "blocked_domains": snap["blocked_domains"],
        "allowed_domains": snap["allowed_domains"],
        "schedule": snap["schedule"],
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "blocked_categories": snap["blocked_categories"],
        "safesearch_enabled": snap["safesearch_enabled"],
        "policy_version": int(getattr(policy, "version", 1) or 1),
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
        # NT4: trẻ được biết AI đặt luật (tên đăng nhập phụ huynh)
        "updated_by": updated_by,
    }
    return sign_policy(out)
