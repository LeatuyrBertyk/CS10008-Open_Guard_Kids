"""Router nhật ký kiểm toán (spec F4) + báo cáo cho trẻ qua agent (NT5)."""

from typing import Optional

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from server.auth import get_current_user
from server.db.models import User
from server.db.session import get_db
from server.permissions import get_child_for_user
from server.routers.devices import get_device_or_401
from server.services.audit_service import get_logs_for_child, get_logs_for_parent
from server.services.event_service import get_usage_stats_for_child, recent_requests
from shared.schemas import AuditLogEntry, PageInfo, PageResponse

router = APIRouter(prefix="/api", tags=["audit"])


def _page(logs, total, page, page_size, hide_ip: bool = False):
    """hide_ip: trẻ (agent / child-view) không thấy địa chỉ IP của phụ huynh."""
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    items = [AuditLogEntry.model_validate(log) for log in logs]
    if hide_ip:
        items = [i.model_copy(update={"ip_address": None}) for i in items]
    return PageResponse(
        items=items,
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
# AGENT (access token thiết bị): trẻ xem nhật ký + báo cáo của mình (NT5)
# ==========================================
@router.get("/agent/audit-log", response_model=PageResponse[AuditLogEntry])
def get_my_audit_log(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    device=Depends(get_device_or_401),
):
    logs, total = get_logs_for_child(db, device.child_id, page=page, page_size=page_size)
    return _page(logs, total, page, page_size, hide_ip=True)


@router.get("/agent/usage-stats")
def get_my_usage_stats(
    days: int = Query(7, ge=1, le=30),
    tz_offset_minutes: int = Query(0, ge=-720, le=840),
    db: Session = Depends(get_db),
    device=Depends(get_device_or_401),
):
    """NT5: trẻ xem CÙNG bộ báo cáo với phụ huynh (biểu đồ, top 10, bị chặn)."""
    report = get_usage_stats_for_child(db, device.child_id, days=days, tz_offset_minutes=tz_offset_minutes)
    from server.db.models import Device

    ids = [d.id for d in db.query(Device.id).filter(Device.child_id == device.child_id).all()]
    report["requests"] = recent_requests(db, ids, limit=10)
    return report


# ==========================================
# PHỤ HUYNH / CHILD-VIEW (phiên đăng nhập)
# ==========================================
@router.get("/audit", response_model=PageResponse[AuditLogEntry])
def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    child_id: Optional[int] = Query(None),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Nhật ký kiểm toán: ai, lúc nào, IP nào, giá trị cũ và mới (spec F4).

    Phụ huynh chỉ thấy dòng của mình/trẻ của mình; child-view chỉ thấy của
    đúng trẻ đó (kiểm tra ở tầng truy vấn - chống IDOR).
    """
    if child_id is not None:
        get_child_for_user(db, current_user, child_id)
        logs, total = get_logs_for_child(db, child_id, page=page, page_size=page_size)
    else:
        logs, total = get_logs_for_parent(db, current_user, page=page, page_size=page_size)
    from shared.constants import ROLE_CHILD_VIEW

    return _page(logs, total, page, page_size, hide_ip=current_user.role == ROLE_CHILD_VIEW)
