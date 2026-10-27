"""Router quản lý Policy (luật) - phụ huynh cập nhật luật cho từng thiết bị.

Tích hợp:
- Rate limiting
- WebSocket push (policy_update realtime)
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from server.db.session import get_db
from server.db.models import Device, Child, User
from server.services import policy_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_policy_update, send_notify
from server.auth import get_current_user, get_client_ip
from server.rate_limiter import limiter
from shared.constants import RATE_LIMIT_EVENTS  # dùng 30/min cho mọi update

router = APIRouter(prefix="/api/policies", tags=["policies"])


def _check_permission(db: Session, device_id: int, current_user: User) -> Device:
    """Kiểm tra user có quyền với device này không, trả về device."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")
    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or (child.parent_id != current_user.id and current_user.role != "admin"):
        raise HTTPException(status_code=403, detail="Không có quyền truy cập")
    return device


@router.put("/{device_id}")
@limiter.limit(RATE_LIMIT_EVENTS)
async def update_policy(
    request: Request,
    response: Response,
    device_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cập nhật policy cho 1 thiết bị + đẩy policy_update qua WebSocket realtime."""
    device = _check_permission(db, device_id, current_user)

    policy = policy_service.update_policy(
        db,
        device_id=device_id,
        max_minutes_per_day=payload.get("max_minutes_per_day"),
        blocked_apps=payload.get("blocked_apps"),
        blocked_app_hashes=payload.get("blocked_app_hashes"),
        blocked_domains=payload.get("blocked_domains"),
        allowed_domains=payload.get("allowed_domains"),
        schedule=payload.get("schedule"),
        bedtime_start=payload.get("bedtime_start"),
        bedtime_end=payload.get("bedtime_end"),
        user_id=current_user.id,
    )

    if not policy:
        raise HTTPException(status_code=404, detail="Chưa có policy")

    # Log (NT5: con xem được lịch sử thay đổi)
    log_action(
        db,
        username=current_user.username,
        action="update_policy",
        target=f"device:{device_id}",
        details=payload,
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )

    policy_dict = policy_service.policy_to_dict(policy)

    # Đẩy policy mới qua WebSocket realtime (không cần đợi heartbeat 60s)
    sent = await send_policy_update(device_id, policy_dict)

    # Thông báo cho con biết luật đã đổi
    if sent > 0:
        await send_notify(
            device_id,
            "Bố mẹ đã cập nhật luật mới",
            "Mở bảng thông tin để xem chi tiết.",
        )

    return {**policy_dict, "realtime_sent": sent > 0}
