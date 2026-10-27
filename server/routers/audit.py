"""Router cho Audit Log (NT5: con xem được nhật ký thay đổi luật)."""

from fastapi import APIRouter, Depends, Request, Query
from sqlalchemy.orm import Session

from server.db.session import get_db
from server.services.audit_service import get_logs_for_child, get_logs_for_parent, log_action
from server.services.event_service import get_usage_stats_for_child
from server.services.ws_manager import ws_manager
from server.routers.devices import get_device_by_token, get_device_or_401
from shared.schemas import AuditLogEntry, PageInfo, PageResponse

router = APIRouter(prefix="/api", tags=["audit"])


# ==========================================
# Endpoint cho AGENT (dùng device token)
# Cho con xem nhật ký thay đổi policy của mình
# ==========================================
@router.get("/agent/audit-log", response_model=PageResponse[AuditLogEntry])
def get_my_audit_log(
    request: Request,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
    device=Depends(get_device_or_401),
):
    """Con (qua Agent) lấy nhật ký thay đổi luật của mình."""
    from server.db.models import Child
    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child:
        return PageResponse(items=[], page_info=PageInfo(
            page=page, page_size=page_size, total=0, total_pages=0,
            has_next=False, has_prev=False,
        ))

    logs, total = get_logs_for_child(db, child.id, page=page, page_size=page_size)
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0

    items = [AuditLogEntry.model_validate(log) for log in logs]

    return PageResponse(
        items=items,
        page_info=PageInfo(
            page=page, page_size=page_size, total=total, total_pages=total_pages,
            has_next=page < total_pages, has_prev=page > 1,
        ),
    )


@router.get("/agent/usage-stats")
def get_my_usage_stats(
    days: int = Query(7, ge=1, le=30),
    db: Session = Depends(get_db),
    device=Depends(get_device_or_401),
):
    """NT5: Con xem báo cáo sử dụng của mình (top app, top web, số lần bị chặn)."""
    return get_usage_stats_for_child(db, device.child_id, days=days)


# ==========================================
# Endpoint cho PHỤ HUYNH (cần JWT)
# ==========================================
from server.auth import get_current_user  # noqa: E402
from server.db.models import User, AuditLog  # noqa: E402

@router.get("/audit", response_model=PageResponse[AuditLogEntry])
def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(50, ge=1, le=100),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem nhật ký kiểm toán của CON MÌNH (audit #16, spec F5).

    Không còn trả mọi log của mọi user: parent chỉ thấy log của
    devices/policies thuộc children của họ; admin thấy tất cả.
    """
    logs, total = get_logs_for_parent(db, current_user, page=page, page_size=page_size)
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0

    items = [AuditLogEntry.model_validate(log) for log in logs]

    return PageResponse(
        items=items,
        page_info=PageInfo(
            page=page, page_size=page_size, total=total, total_pages=total_pages,
            has_next=page < total_pages, has_prev=page > 1,
        ),
    )
