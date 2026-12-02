"""Service xử lý logic về Policy (luật áp dụng cho thiết bị)."""

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

from sqlalchemy import func
from sqlalchemy.orm import Session

from server.db.models import Child, Device, Policy
from server.db.models import Request as RequestModel
from shared.classification import CATEGORIES, default_blocked_categories
from shared.constants import REQUEST_APPROVED
from shared.policy_integrity import sign_policy
from shared.schedule import DAYS, SLOTS_PER_DAY, compact_schedule, normalize_schedule

# Các trường policy mà phụ huynh được sửa (dùng cho update + audit cũ/mới)
EDITABLE_FIELDS = (
    "max_minutes_per_day",
    "weekend_max_minutes_per_day",
    "blocked_apps",
    "blocked_app_hashes",
    "blocked_domains",
    "allowed_domains",
    "schedule",
    "bedtime_start",
    "bedtime_end",
    "blocked_categories",
    "safesearch_enabled",
    "app_allowlist_mode",
    "allowed_apps",
    "allowed_app_hashes",
    "category_budgets",
    "quota_exempt_categories",
)


def get_policy_by_device(db: Session, device_id: int) -> Optional[Policy]:
    """Lấy policy hiện tại của 1 device."""
    return db.query(Policy).filter(Policy.device_id == device_id).first()


def local_utc_offset(now_utc: Optional[datetime] = None) -> timedelta:
    """Độ lệch giờ địa phương so với UTC (Việt Nam: +7h).

    Biến môi trường OGK_TZ_OFFSET_MINUTES (vd 420) nếu đặt; mặc định lấy
    múi giờ của máy chạy server (server đặt trong LAN của gia đình, cùng
    múi giờ với máy trẻ)."""
    env = os.environ.get("OGK_TZ_OFFSET_MINUTES", "").strip()
    if env:
        try:
            return timedelta(minutes=int(env))
        except ValueError:
            pass
    now_utc = now_utc or datetime.utcnow()
    try:
        return now_utc.replace(tzinfo=timezone.utc).astimezone().utcoffset() or timedelta(0)
    except (OverflowError, OSError, ValueError):
        return timedelta(0)


def today_granted_minutes(db: Session, device_id: int, now: Optional[datetime] = None) -> int:
    """Tổng số phút được phụ huynh cộng thêm CHO HÔM NAY.

    Ngữ nghĩa grant (quyết định của nhóm, audit #13): 'xin thêm giờ' là
    one-time — chỉ hiệu lực trong ngày được duyệt, tự revert khi sang ngày
    mới (không tăng vĩnh viễn max_minutes_per_day).

    "Hôm nay" tính theo NGÀY ĐỊA PHƯƠNG (nửa đêm giờ Việt Nam), khớp với
    bộ đếm của agent — không theo ngày UTC (nếu không, ở UTC+7 phút cộng
    thêm hết hạn lúc 7h sáng thay vì nửa đêm).

    now: thời điểm UTC (naive), mặc định utcnow(). responded_at lưu UTC.
    """
    now = now or datetime.utcnow()
    offset = local_utc_offset(now)
    local_midnight = (now + offset).replace(hour=0, minute=0, second=0, microsecond=0)
    day_start = local_midnight - offset  # nửa đêm địa phương, quy về UTC
    total = (
        db.query(func.coalesce(func.sum(RequestModel.grant_minutes), 0))
        .filter(
            RequestModel.device_id == device_id,
            RequestModel.status == REQUEST_APPROVED,
            RequestModel.request_type.in_(("extra_time", "task_done")),
            RequestModel.grant_minutes > 0,
            RequestModel.responded_at >= day_start,
            RequestModel.responded_at < day_start + timedelta(days=1),
        )
        .scalar()
    )
    return int(total or 0)


def effective_max_minutes_per_day(
    db: Session, device_id: int, policy: Policy, now: Optional[datetime] = None
) -> int:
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
        app_allowlist_mode=False,
        allowed_apps=[],
        allowed_app_hashes={},
        category_budgets={},
        quota_exempt_categories=["education"],  # học tập không trừ vào hạn mức tổng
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
        "schedule": compact_schedule(policy.schedule or {}),
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "blocked_categories": list(policy.blocked_categories or []),
        "safesearch_enabled": True if policy.safesearch_enabled is None else bool(policy.safesearch_enabled),
        "app_allowlist_mode": bool(policy.app_allowlist_mode),
        "allowed_apps": list(policy.allowed_apps or []),
        "allowed_app_hashes": dict(policy.allowed_app_hashes or {}),
        "category_budgets": dict(policy.category_budgets or {}),
        "quota_exempt_categories": list(policy.quota_exempt_categories or []),
    }


def diff_snapshots(before: dict, after: dict) -> dict:
    """{field: {"old": ..., "new": ...}} cho các trường đã đổi (spec F4)."""
    return {k: {"old": before.get(k), "new": after.get(k)} for k in after if before.get(k) != after.get(k)}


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
        db,
        device_id,
        user_id=user_id,
        clear_weekend=clear_weekend,
        max_minutes_per_day=max_minutes_per_day,
        weekend_max_minutes_per_day=weekend_max_minutes_per_day,
        blocked_apps=blocked_apps,
        blocked_app_hashes=blocked_app_hashes,
        blocked_domains=blocked_domains,
        allowed_domains=allowed_domains,
        schedule=schedule,
        bedtime_start=bedtime_start,
        bedtime_end=bedtime_end,
        blocked_categories=blocked_categories,
        safesearch_enabled=safesearch_enabled,
    )
    return policy


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")


def _reject_domains_as_apps(raw) -> None:
    """Phụ huynh gõ nhầm tên miền vào ô ứng dụng → báo rõ, không lưu luật
    chặn "ứng dụng youtube.com" vô tác dụng (trang web vẫn mở được)."""
    from shared.domains import looks_like_domain

    wrong = [str(a).strip() for a in raw if looks_like_domain(str(a))]
    if wrong:
        raise ValueError(
            f"“{', '.join(wrong[:3])}” là tên miền (trang web), không phải ứng dụng — "
            "hãy nhập vào ô “Tên miền”. Ô ứng dụng nhận tên chương trình, vd steam.exe"
        )


def _clean_app_names(raw) -> list:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("danh sách ứng dụng phải là mảng tên tiến trình")
    _reject_domains_as_apps(raw)
    out = []
    for a in raw:
        n = str(a).strip().lower()
        if n.endswith(".exe"):
            n = n[:-4]
        if n and n not in out:
            out.append(n[:64])
    return out


def _clean_budgets(raw) -> dict:
    """{nhóm: phút/ngày 0–1440}. Nhóm phải thuộc 6 nhóm phân loại."""
    if not isinstance(raw, dict):
        raise ValueError("category_budgets phải là {nhóm: số phút}")
    out = {}
    for k, v in raw.items():
        if k not in CATEGORIES:
            raise ValueError(f"nhóm nội dung không tồn tại: {k} (hợp lệ: {', '.join(CATEGORIES)})")
        if v is None or v == "":
            continue  # bỏ ngân sách nhóm này
        try:
            m = int(v)
        except (TypeError, ValueError):
            raise ValueError(f"ngân sách nhóm {k} phải là số phút")
        if m < 0 or m > 1440:
            raise ValueError(f"ngân sách nhóm {k} phải trong khoảng 0–1440 phút")
        out[k] = m
    return out


def _clean_hashes(raw) -> dict:
    """{tên hiển thị: SHA-256 hex} (spec F2: chặn theo hash).

    Mã băm sai định dạng → ValueError (không bỏ qua ngầm: phụ huynh sẽ
    tưởng ứng dụng đã bị chặn trong khi luật không có tác dụng)."""
    if isinstance(raw, list):  # cho phép gửi danh sách hash trần
        raw = {str(h)[:12]: h for h in raw}
    if not isinstance(raw, dict):
        raise ValueError("blocked_app_hashes phải là {tên: sha256}")
    out, bad = {}, []
    for k, v in raw.items():
        h = str(v or "").strip().lower()
        if _HEX64.match(h):
            out[str(k).strip()[:64] or h[:12]] = h
        else:
            bad.append(str(k))
    if bad:
        raise ValueError(f"mã SHA-256 phải gồm đúng 64 ký tự hex (sai ở: {', '.join(bad[:5])})")
    return out


def _clean_bedtime(v, label: str) -> Optional[str]:
    """'HH:MM' (chấp nhận 'HH:MM:SS' từ trình duyệt) hoặc None = tắt."""
    if v is None or str(v).strip() == "":
        return None
    m = _HHMM.match(str(v).strip())
    if not m:
        raise ValueError(f"{label} phải có dạng HH:MM (00:00–23:59)")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _clean_categories(raw) -> list:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("blocked_categories phải là danh sách")
    unknown = [str(c) for c in raw if c not in CATEGORIES]
    if unknown:
        raise ValueError(
            f"nhóm nội dung không tồn tại: {', '.join(unknown[:5])} (hợp lệ: {', '.join(CATEGORIES)})"
        )
    return list(dict.fromkeys(raw))  # bỏ trùng, giữ thứ tự


def _clean_schedule(raw, current: dict) -> dict:
    """Lịch 7×48. Ngày nào được gửi phải hợp lệ; ngày KHÔNG gửi giữ nguyên
    giá trị cũ (gửi {} = bỏ toàn bộ lịch, mọi ô được dùng)."""
    if not isinstance(raw, dict):
        raise ValueError("schedule phải là {thứ: 48 ký tự 0/1}")
    if not raw:
        return {}
    unknown = [k for k in raw if k not in DAYS]
    if unknown:
        raise ValueError(
            f"thứ không hợp lệ trong lịch: {', '.join(map(str, unknown[:5]))} (hợp lệ: {', '.join(DAYS)})"
        )
    cleaned = normalize_schedule(raw)
    bad = [d for d in raw if raw[d] is not None and d not in cleaned]
    if bad:
        raise ValueError(f"lịch ngày {', '.join(bad)} phải gồm đúng {SLOTS_PER_DAY} ô 0/1")
    # gộp TRƯỚC rồi mới bỏ ngày toàn '1' (gửi một ngày toàn '1' = mở lại ngày đó)
    return compact_schedule({**normalize_schedule(current or {}), **cleaned})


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

    # Kiểm tra TOÀN BỘ dữ liệu trước khi ghi: sai một trường → ValueError
    # (router trả 400), luật cũ giữ nguyên. Không lặng lẽ bỏ qua giá trị sai
    # vì có thể vô tình gỡ bảo vệ (vd nhóm gõ sai → mất hết nhóm chặn).
    new = {}
    if fields.get("max_minutes_per_day") is not None:
        new["max_minutes_per_day"] = _clean_minutes(fields["max_minutes_per_day"])
    if fields.get("weekend_max_minutes_per_day") is not None:
        new["weekend_max_minutes_per_day"] = _clean_minutes(fields["weekend_max_minutes_per_day"])
    elif clear_weekend:
        new["weekend_max_minutes_per_day"] = None
    if fields.get("blocked_apps") is not None:
        _reject_domains_as_apps(fields["blocked_apps"])
        new["blocked_apps"] = [str(a).strip() for a in fields["blocked_apps"] if str(a).strip()]
    if fields.get("blocked_app_hashes") is not None:
        new["blocked_app_hashes"] = _clean_hashes(fields["blocked_app_hashes"])
    if fields.get("blocked_domains") is not None:
        new["blocked_domains"] = [str(d).strip().lower() for d in fields["blocked_domains"] if str(d).strip()]
    if fields.get("allowed_domains") is not None:
        new["allowed_domains"] = [str(d).strip().lower() for d in fields["allowed_domains"] if str(d).strip()]
    if fields.get("schedule") is not None:
        new["schedule"] = _clean_schedule(fields["schedule"], policy.schedule)
    if fields.get("bedtime_start") is not None:
        new["bedtime_start"] = _clean_bedtime(fields["bedtime_start"], "Giờ bắt đầu ngủ")
    if fields.get("bedtime_end") is not None:
        new["bedtime_end"] = _clean_bedtime(fields["bedtime_end"], "Giờ kết thúc ngủ")
    if fields.get("blocked_categories") is not None:
        new["blocked_categories"] = _clean_categories(fields["blocked_categories"])
    if fields.get("safesearch_enabled") is not None:
        new["safesearch_enabled"] = bool(fields["safesearch_enabled"])
    if fields.get("app_allowlist_mode") is not None:
        new["app_allowlist_mode"] = bool(fields["app_allowlist_mode"])
    if fields.get("allowed_apps") is not None:
        new["allowed_apps"] = _clean_app_names(fields["allowed_apps"])
    if fields.get("allowed_app_hashes") is not None:
        new["allowed_app_hashes"] = _clean_hashes(fields["allowed_app_hashes"])
    if fields.get("category_budgets") is not None:
        new["category_budgets"] = _clean_budgets(fields["category_budgets"])
    if fields.get("quota_exempt_categories") is not None:
        new["quota_exempt_categories"] = _clean_categories(fields["quota_exempt_categories"])

    bs = new.get("bedtime_start", policy.bedtime_start)
    be = new.get("bedtime_end", policy.bedtime_end)
    if bool(bs) != bool(be):
        raise ValueError("cần nhập cả giờ bắt đầu và giờ kết thúc giờ ngủ (hoặc để trống cả hai)")
    if bs and bs == be:
        raise ValueError("giờ bắt đầu và kết thúc giờ ngủ không được trùng nhau")

    for k, v in new.items():
        setattr(policy, k, v)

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
        "app_allowlist_mode": snap["app_allowlist_mode"],
        "allowed_apps": snap["allowed_apps"],
        "allowed_app_hashes": snap["allowed_app_hashes"],
        "category_budgets": snap["category_budgets"],
        "quota_exempt_categories": snap["quota_exempt_categories"],
        "policy_version": int(getattr(policy, "version", 1) or 1),
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
        # NT4: trẻ được biết AI đặt luật (tên đăng nhập phụ huynh)
        "updated_by": updated_by,
    }
    return sign_policy(out)
