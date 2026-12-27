"""Service xử lý sự kiện (spec F3) + tổng hợp báo cáo.

Lược đồ sự kiện (đóng): ts, device_id, child_id, type, subject,
duration_sec, policy_id (+ client_event_id: khóa chống trùng §2.3).
"""

from datetime import date, datetime, timedelta
from typing import List, Optional, Tuple

from sqlalchemy import func
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from server.db.models import DailyUsage, Device, Event, Policy
from server.db.models import Request as RequestModel
from server.validation import clean_text
from shared.constants import (
    DATA_RETENTION_DAYS,
    EVENT_APP_STOP,
    EVENT_BLOCKED_APP,
    EVENT_BLOCKED_DOMAIN,
    EVENT_BLOCKED_TYPES,
    EVENT_DOMAIN_QUERY,
    EVENT_LOCKED,
    EVENT_TYPES,
)
from shared.domains import registrable_domain

MAX_EVENT_DURATION_SEC = 24 * 60 * 60
MAX_FUTURE_SKEW = timedelta(minutes=10)

# Tên loại sự kiện cũ (trước khi chuẩn hóa theo spec) -> tên chuẩn.
# Giữ để agent cũ / sự kiện còn đệm offline vẫn đồng bộ được.
_LEGACY_TYPES = {
    "app_end": EVENT_APP_STOP,
    "web_visit": EVENT_DOMAIN_QUERY,
    "app_blocked": EVENT_BLOCKED_APP,
    "web_blocked": EVENT_BLOCKED_DOMAIN,
    "lock_screen": EVENT_LOCKED,
    "force_locked": EVENT_LOCKED,
}
_DOMAIN_TYPES = (EVENT_DOMAIN_QUERY, EVENT_BLOCKED_DOMAIN)


def _parse_ts(v) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None) if v.tzinfo is None else (v - v.utcoffset()).replace(tzinfo=None)
    if isinstance(v, str) and v:
        try:
            dt = datetime.fromisoformat(v.replace("Z", "+00:00"))
        except ValueError:
            return None
        if dt.tzinfo is not None:
            try:
                dt = (dt - dt.utcoffset()).replace(tzinfo=None)  # về UTC naive
            except OverflowError:  # năm 1 / năm 9999
                return None
        return dt
    return None


def normalize_event(ev: dict) -> Optional[dict]:
    """Chuẩn hóa 1 sự kiện từ agent về lược đồ spec. None = loại bỏ."""
    if not isinstance(ev, dict):
        return None
    etype = str(ev.get("type") or ev.get("event_type") or "")
    etype = _LEGACY_TYPES.get(etype, etype)
    if etype not in EVENT_TYPES:
        return None
    ts = _parse_ts(ev.get("ts") or ev.get("timestamp"))
    if ts is None:
        return None
    subject = ev.get("subject")
    if subject is None:
        subject = ev.get("domain") if etype in _DOMAIN_TYPES else (ev.get("app_name") or ev.get("domain"))
    subject = (clean_text(str(subject)).strip() if subject else None) or None
    if subject and etype in _DOMAIN_TYPES:
        # NT2 / F3: chỉ tên miền cấp hai, không URL / không tên miền con
        subject = registrable_domain(subject) or None
    if subject:
        subject = subject[:255]
    try:
        duration = max(0, int(ev.get("duration_sec", ev.get("duration_seconds", 0)) or 0))
    except (TypeError, ValueError, OverflowError):
        duration = 0
    # Một sự kiện không thể dài hơn 1 ngày (agent chốt app_stop khi sang
    # ngày mới) → giá trị lớn hơn là dữ liệu hỏng, không đưa vào báo cáo.
    if duration > MAX_EVENT_DURATION_SEC:
        return None
    now = datetime.utcnow()
    if ts < now - timedelta(days=DATA_RETENTION_DAYS):
        return None  # quá hạn lưu trữ: đằng nào cũng bị xóa
    if ts > now + MAX_FUTURE_SKEW:
        ts = now  # đồng hồ máy trẻ chạy nhanh/bị chỉnh tới: ghi theo giờ server
    cid = ev.get("client_event_id")
    return {
        "type": etype,
        "ts": ts,
        "subject": subject,
        "duration_sec": duration,
        "client_event_id": clean_text(str(cid))[:64] if cid else None,
    }


def insert_events(db: Session, device: Device, events: List[dict]) -> Tuple[int, int, int]:
    """Chèn lô sự kiện, chống trùng qua client_event_id (spec §2.3).

    Returns:
        (saved, duplicates, rejected) — rejected là sự kiện sai lược đồ;
        duplicates là sự kiện đã nhận trước đó (idempotent): agent coi
        cả 3 nhóm là "đã xử lý" và xóa khỏi hàng đợi.
    """
    policy = db.query(Policy.id).filter(Policy.device_id == device.id).first()
    policy_id = policy[0] if policy else None

    saved = 0
    duplicates = 0
    rejected = 0
    seen_in_batch = set()
    for raw in events:
        ev = normalize_event(raw)
        if ev is None:
            rejected += 1
            continue
        cid = ev["client_event_id"]
        if cid:
            if cid in seen_in_batch:
                duplicates += 1
                continue
            seen_in_batch.add(cid)
            exists = (
                db.query(Event.id)
                .filter(
                    Event.device_id == device.id,
                    Event.client_event_id == cid,
                )
                .first()
            )
            if exists:
                duplicates += 1
                continue
        db.add(
            Event(
                ts=ev["ts"],
                device_id=device.id,
                child_id=device.child_id,
                type=ev["type"],
                subject=ev["subject"],
                duration_sec=ev["duration_sec"],
                policy_id=policy_id,
                client_event_id=cid,
            )
        )
        saved += 1

    db.commit()
    return saved, duplicates, rejected


def record_server_event(
    db: Session,
    device: Device,
    etype: str,
    subject: Optional[str] = None,
    duration_sec: int = 0,
    commit: bool = True,
) -> Event:
    """Server tự ghi sự kiện (vd unlock_request khi trẻ gửi yêu cầu,
    override_granted khi phụ huynh duyệt / cộng giờ)."""
    assert etype in EVENT_TYPES
    policy = db.query(Policy.id).filter(Policy.device_id == device.id).first()
    ev = Event(
        ts=datetime.utcnow(),
        device_id=device.id,
        child_id=device.child_id,
        type=etype,
        subject=(subject or None) and str(subject)[:255],
        duration_sec=int(duration_sec or 0),
        policy_id=policy[0] if policy else None,
    )
    db.add(ev)
    if commit:
        db.commit()
    return ev


def upsert_daily_usage(db: Session, device: Device, day: str, minutes: int) -> None:
    """Lưu số phút dùng thực theo ngày (agent báo qua heartbeat)."""
    try:
        d = date.fromisoformat(day)
    except (TypeError, ValueError):
        return
    # Đồng hồ máy con sai (chưa kịp chỉnh theo server): không ghi số phút vào ngày tương lai.
    # Cho phép "ngày mai" vì múi giờ hai bên có thể chưa khớp ở nhịp đầu.
    if d > _local_today(family_tz_minutes()) + timedelta(days=1):
        return
    minutes = max(0, int(minutes or 0))
    # Một câu lệnh "thêm hoặc cập nhật": hai nhịp heartbeat cùng lúc ở đầu ngày không còn
    # cùng thêm một dòng rồi báo lỗi trùng (500)
    now = datetime.utcnow()
    values = {"device_id": device.id, "child_id": device.child_id, "date": day, "minutes": minutes}
    db.execute(
        sqlite_insert(DailyUsage)
        .values(**values, updated_at=now)
        .on_conflict_do_update(
            index_elements=["device_id", "date"], set_={"minutes": minutes, "updated_at": now}
        )
    )


USAGE_HISTORY_MAX_DAYS = 14


def upsert_usage_history(db: Session, device: Device, current_day: str, history) -> int:
    """Lưu số phút CUỐI của các ngày đã qua mà agent chưa gửi kịp (L18).

    Chỉ nhận ngày hợp lệ, TRƯỚC `current_day` và trong vòng 14 ngày; mỗi ngày
    tối đa 1440 phút. Trả số ngày đã lưu.
    """
    if not isinstance(history, list):
        return 0
    try:
        cur = date.fromisoformat(str(current_day))
    except (TypeError, ValueError):
        return 0
    saved = 0
    for item in history[:USAGE_HISTORY_MAX_DAYS]:
        if not isinstance(item, dict):
            continue
        try:
            d = date.fromisoformat(str(item.get("date")))
            minutes = min(24 * 60, max(0, int(item.get("minutes", 0))))
        except (TypeError, ValueError, OverflowError):
            continue
        if not (cur - timedelta(days=USAGE_HISTORY_MAX_DAYS) <= d < cur):
            continue
        upsert_daily_usage(db, device, d.isoformat(), minutes)
        saved += 1
    return saved


def get_events_paginated(
    db: Session,
    device_id: int,
    offset: int = 0,
    limit: int = 20,
    days: int = 7,
) -> tuple[List[Event], int]:
    """Lấy events có phân trang."""
    since = datetime.utcnow() - timedelta(days=days)
    query = db.query(Event).filter(Event.device_id == device_id, Event.ts >= since)
    total = query.count()
    items = query.order_by(Event.ts.desc()).offset(offset).limit(limit).all()
    return items, total


def event_to_dict(e: Event) -> dict:
    return {
        "id": e.id,
        "ts": e.ts.isoformat(),
        "device_id": e.device_id,
        "child_id": e.child_id,
        "type": e.type,
        "subject": e.subject,
        "duration_sec": e.duration_sec,
        "policy_id": e.policy_id,
    }


# ==========================================
# Báo cáo (spec F3) — DÙNG CHUNG cho phụ huynh và trẻ (NT5)
# ==========================================
def family_tz_minutes() -> int:
    """Múi giờ của gia đình (phút lệch so với UTC; Việt Nam 420)."""
    from server.services import policy_service

    return int(policy_service.local_utc_offset().total_seconds() // 60)


def _local_today(tz_offset_minutes: int) -> date:
    return (datetime.utcnow() + timedelta(minutes=tz_offset_minutes)).date()


def build_report(
    db: Session,
    child_id: int,
    days: int = 7,
    tz_offset_minutes: Optional[int] = None,
    device_ids: Optional[List[int]] = None,
) -> dict:
    """Báo cáo sử dụng của 1 trẻ (tất cả thiết bị của trẻ, mô hình 1:n:m).

    Gồm: biểu đồ thời lượng theo ngày (`days` ngày) và theo tuần (8 tuần),
    top 10 ứng dụng, top 10 tên miền, số lần bị chặn, hôm nay.
    tz_offset_minutes: của trình duyệt; None = múi giờ của gia đình.
    """
    if tz_offset_minutes is None:
        tz_offset_minutes = family_tz_minutes()
    if device_ids is None:
        device_ids = [d.id for d in db.query(Device.id).filter(Device.child_id == child_id).all()]

    today = _local_today(tz_offset_minutes)
    first_day = today - timedelta(days=days - 1)
    # Cùng khoảng với biểu đồ: từ 0 giờ của ngày đầu ("1 ngày" = hôm nay, không lấy hôm qua)
    since = datetime.combine(first_day, datetime.min.time()) - timedelta(minutes=tz_offset_minutes)

    # ---- Thời lượng theo ngày / tuần (DailyUsage, ngày theo giờ máy trẻ)
    week_start_today = today - timedelta(days=today.weekday())
    first_week = week_start_today - timedelta(weeks=7)
    lo = min(first_day, first_week).isoformat()
    per_day = {}
    if device_ids:
        rows = (
            db.query(DailyUsage.date, func.sum(DailyUsage.minutes))
            .filter(DailyUsage.device_id.in_(device_ids), DailyUsage.date >= lo)
            .group_by(DailyUsage.date)
            .all()
        )
        per_day = {r[0]: int(r[1] or 0) for r in rows}

    daily = []
    for i in range(days):
        d = first_day + timedelta(days=i)
        daily.append({"date": d.isoformat(), "minutes": per_day.get(d.isoformat(), 0)})

    weekly = []
    for w in range(8):
        ws = first_week + timedelta(weeks=w)
        total = sum(per_day.get((ws + timedelta(days=k)).isoformat(), 0) for k in range(7))
        weekly.append({"week_start": ws.isoformat(), "minutes": total})

    def _q():
        return db.query(Event).filter(Event.device_id.in_(device_ids or [-1]), Event.ts >= since)

    # ---- Top 10 ứng dụng (tổng thời lượng app_stop; agent chốt mỗi phút khi
    # ứng dụng còn mở nên ứng dụng đang dùng cũng có mặt; cnt = số lần chốt)
    app_rows = (
        db.query(Event.subject, func.sum(Event.duration_sec).label("secs"), func.count(Event.id).label("cnt"))
        .filter(
            Event.device_id.in_(device_ids or [-1]),
            Event.ts >= since,
            Event.type == EVENT_APP_STOP,
            Event.subject.isnot(None),
        )
        .group_by(Event.subject)
        .order_by(func.sum(Event.duration_sec).desc())
        .limit(10)
        .all()
    )
    top_apps = [
        {"name": r.subject, "minutes": round((r.secs or 0) / 60, 1), "count": int(r.cnt)} for r in app_rows
    ]

    # ---- Top 10 tên miền (số lượt truy vấn)
    dom_rows = (
        db.query(Event.subject, func.count(Event.id).label("cnt"))
        .filter(
            Event.device_id.in_(device_ids or [-1]),
            Event.ts >= since,
            Event.type == EVENT_DOMAIN_QUERY,
            Event.subject.isnot(None),
        )
        .group_by(Event.subject)
        .order_by(func.count(Event.id).desc())
        .limit(10)
        .all()
    )
    top_domains = [{"name": r.subject, "visits": int(r.cnt)} for r in dom_rows]

    # ---- Bị chặn
    blocked_count = _q().filter(Event.type.in_(EVENT_BLOCKED_TYPES)).count()
    blocked_rows = (
        db.query(Event.type, Event.subject, func.count(Event.id).label("cnt"))
        .filter(
            Event.device_id.in_(device_ids or [-1]), Event.ts >= since, Event.type.in_(EVENT_BLOCKED_TYPES)
        )
        .group_by(Event.type, Event.subject)
        .order_by(func.count(Event.id).desc())
        .limit(10)
        .all()
    )
    top_blocked = [{"type": r.type, "name": r.subject, "count": int(r.cnt)} for r in blocked_rows]

    # ---- Hôm nay (cho màn hình 'Hôm nay em đã dùng gì')
    local_midnight_utc = datetime.combine(today, datetime.min.time()) - timedelta(minutes=tz_offset_minutes)
    today_apps_rows = (
        db.query(Event.subject, func.sum(Event.duration_sec).label("secs"))
        .filter(
            Event.device_id.in_(device_ids or [-1]),
            Event.ts >= local_midnight_utc,
            Event.type == EVENT_APP_STOP,
            Event.subject.isnot(None),
        )
        .group_by(Event.subject)
        .order_by(func.sum(Event.duration_sec).desc())
        .limit(5)
        .all()
    )
    today_blocked = (
        db.query(Event)
        .filter(
            Event.device_id.in_(device_ids or [-1]),
            Event.ts >= local_midnight_utc,
            Event.type.in_(EVENT_BLOCKED_TYPES),
        )
        .count()
    )

    total_minutes = sum(x["minutes"] for x in daily)
    return {
        "child_id": child_id,
        "period_days": days,
        "total_minutes": total_minutes,
        "daily": daily,
        "weekly": weekly,
        "top_apps": top_apps,
        "top_domains": top_domains,
        "blocked_count": blocked_count,
        "top_blocked": top_blocked,
        "today": {
            "date": today.isoformat(),
            "minutes": per_day.get(today.isoformat(), 0),
            "top_apps": [
                {"name": r.subject, "minutes": round((r.secs or 0) / 60, 1)} for r in today_apps_rows
            ],
            "blocked_count": today_blocked,
        },
    }


def is_parent_grant(r) -> bool:
    """Dòng "yêu cầu" do bố mẹ tự bấm "+15 phút" (không phải con xin)."""
    ctx = r.context if isinstance(r.context, dict) else {}
    return bool(ctx.get("by_parent")) or (r.reason or "").startswith("Phụ huynh cộng thêm")


def recent_requests(db: Session, device_ids: List[int], limit: int = 10) -> List[dict]:
    if not device_ids:
        return []
    from server.services import policy_service

    rows = (
        db.query(RequestModel)
        .filter(RequestModel.device_id.in_(device_ids))
        .order_by(RequestModel.created_at.desc())
        .limit(limit)
        .all()
    )
    return [
        {
            "id": r.id,
            "request_type": r.request_type,
            "reason": r.reason,
            "status": r.status,
            "extra_minutes": r.extra_minutes,
            "grant_for": policy_service.grant_target(r.context) if r.request_type == "extra_time" else "",
            "grant_minutes": r.grant_minutes,
            "parent_response": r.parent_response,
            "created_at": r.created_at.isoformat(),
            "responded_at": r.responded_at.isoformat() if r.responded_at else None,
            "by_parent": is_parent_grant(r),
        }
        for r in rows
    ]


# Giữ tên cũ cho mã/test gọi trước đây
def get_usage_stats_for_child(
    db: Session, child_id: int, days: int = 7, tz_offset_minutes: Optional[int] = None
) -> dict:
    """NT5: trẻ xem CÙNG bộ báo cáo với phụ huynh."""
    return build_report(db, child_id, days=days, tz_offset_minutes=tz_offset_minutes)
