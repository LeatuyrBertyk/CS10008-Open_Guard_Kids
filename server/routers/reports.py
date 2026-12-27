"""Router báo cáo tổng hợp cho dashboard (spec F3)."""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from server.auth import get_current_user
from server.db.models import User
from server.db.session import get_db
from server.permissions import get_child_for_user, visible_child_ids
from server.services import report_service
from shared.constants import ROLE_ADMIN, ROLE_PARENT

router = APIRouter(prefix="/api/reports", tags=["reports"])


@router.get("/summary")
def get_summary(
    child_id: int = Query(..., description="ID của trẻ"),
    days: int = Query(7, ge=1, le=90),
    tz_offset_minutes: Optional[int] = Query(
        None,
        ge=-720,
        le=840,
        description="Lệch múi giờ của trình duyệt (phút, VN = 420); bỏ trống = múi giờ gia đình",
    ),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Báo cáo 1 trẻ: biểu đồ ngày/tuần, top 10 app & tên miền, số lần bị chặn, yêu cầu."""
    get_child_for_user(db, current_user, child_id)
    summary = report_service.get_child_summary(db, child_id, days=days, tz_offset_minutes=tz_offset_minutes)
    if not summary:
        raise HTTPException(status_code=404, detail="Không có dữ liệu")
    return summary


@router.get("/dashboard")
def get_dashboard(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tổng quan cho dashboard: các trẻ của phụ huynh (child-view: chỉ chính mình)."""
    if current_user.role in (ROLE_PARENT, ROLE_ADMIN):
        return report_service.get_all_children_summary(db, current_user.id)
    from server.db.models import Child

    ids = visible_child_ids(db, current_user)
    out = []
    for c in db.query(Child).filter(Child.id.in_(ids or [-1])).all():
        out.extend(
            [x for x in report_service.get_all_children_summary(db, c.parent_id) if x["child_id"] == c.id]
        )
    return out
