"""Router sự kiện (spec F3): agent đẩy lô sự kiện, phụ huynh/trẻ xem.

Lược đồ sự kiện đóng: ts, device_id, child_id, type, subject,
duration_sec, policy_id. Đồng bộ theo lô có khóa chống trùng
client_event_id (spec §2.3).
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from server.auth import get_client_ip, get_current_user
from server.db.models import Device, User
from server.db.session import get_db
from server.permissions import get_device_for_user
from server.rate_limiter import limiter
from server.routers.devices import require_device
from server.services import event_service, retention_service
from server.services.audit_service import log_action
from server.validation import text_field
from shared.constants import (
    ALERT_TYPES,
    DATA_RETENTION_DAYS,
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    RATE_LIMIT_EVENTS,
    ROLE_ADMIN,
)
from shared.schemas import PageInfo, PageResponse

agent_router = APIRouter(prefix="/api/events", tags=["events-agent"])
parent_router = APIRouter(prefix="/api/events", tags=["events-parent"])

MAX_BATCH = 500


# ==========================================
# Agent đẩy sự kiện (access token thiết bị)
# ==========================================
@agent_router.post("")
@limiter.limit(RATE_LIMIT_EVENTS)
def push_events(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Payload: {"events": [{"type","subject","duration_sec","ts","client_event_id"}, ...]}

    Sự kiện trùng client_event_id được coi là đã nhận (idempotent).
    """
    events = payload.get("events", [])
    if not isinstance(events, list):
        raise HTTPException(status_code=400, detail="'events' phải là list")
    if len(events) > MAX_BATCH:
        raise HTTPException(status_code=400, detail=f"Tối đa {MAX_BATCH} sự kiện / lần gửi")
    saved, duplicates, rejected = event_service.insert_events(db, device, events)
    return {"accepted": saved, "duplicates": duplicates, "rejected": rejected}


@agent_router.post("/alerts")
@limiter.limit(RATE_LIMIT_EVENTS)
def push_alert(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Cảnh báo hệ thống của agent (lùi đồng hồ, policy bị sửa, fail-closed...).

    KHÔNG thuộc lược đồ sự kiện F3 → ghi vào nhật ký kiểm toán (target
    device:N) để phụ huynh VÀ trẻ cùng thấy (NT5).
    """
    kind = text_field(payload, "type")
    if kind not in ALERT_TYPES:
        raise HTTPException(status_code=400, detail="Loại cảnh báo không hợp lệ")
    details = payload.get("details") if isinstance(payload.get("details"), dict) else {}
    details = {k: details[k] for k in list(details)[:10]}
    if payload.get("ts"):
        details["agent_ts"] = str(payload["ts"])[:40]
    log_action(
        db,
        username=f"agent:{device.id}",
        action=kind,
        target=f"device:{device.id}",
        details=details,
        ip_address=get_client_ip(request),
    )
    from server.services import parent_notify

    parent_notify.alert_received(device, kind)
    return {"ok": True}


# ==========================================
# Phụ huynh / child-view xem sự kiện (phân trang)
# ==========================================
@parent_router.get("")
def list_events(
    device_id: int = Query(..., description="ID thiết bị"),
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    days: int = Query(7, ge=1, le=90),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    device = get_device_for_user(db, current_user, device_id)
    offset = (page - 1) * page_size
    items, total = event_service.get_events_paginated(
        db, device.id, offset=offset, limit=page_size, days=days
    )
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    return PageResponse(
        items=[event_service.event_to_dict(e) for e in items],
        page_info=PageInfo(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_prev=page > 1,
        ),
    )


# ==========================================
# F3: purge thủ công (admin). Tác vụ tự động chạy trong server/main.py
# ==========================================
@parent_router.post("/purge")
def purge_expired(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if current_user.role != ROLE_ADMIN:
        raise HTTPException(status_code=403, detail="Chỉ admin được chạy purge")
    summary = retention_service.purge_expired_data(db, retention_days=DATA_RETENTION_DAYS, commit=False)
    log_action(
        db,
        username=current_user.username,
        action="retention_purge",
        target=f"retention:{summary['retention_days']}d",
        details=summary,
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"ok": True, **summary}
