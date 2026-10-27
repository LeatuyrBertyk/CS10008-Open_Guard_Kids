"""Router xử lý yêu cầu từ con: 'xin thêm giờ' / 'bị chặn nhầm'.

Tích hợp rate limiting và phân trang.
"""

from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Response, Query
from sqlalchemy.orm import Session

from server.db.session import get_db
from server.db.models import Device, Child, Request as RequestModel, User
from server.services import policy_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_notify, send_policy_update
from server.auth import get_current_user, get_client_ip
from server.rate_limiter import limiter
from shared.constants import (
    RATE_LIMIT_REQUESTS, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE,
)
from shared.schemas import PageInfo, PageResponse

# 2 router: agent tạo request, parent xem/respond
agent_router = APIRouter(prefix="/api/requests", tags=["requests-agent"])
parent_router = APIRouter(prefix="/api/requests", tags=["requests-parent"])


# ==========================================
# Agent tạo request (cần device token)
# ==========================================
@agent_router.post("")
@limiter.limit(RATE_LIMIT_REQUESTS)
async def create_request(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(__import__("server.routers.devices", fromlist=["require_device"]).require_device),
):
    """Con tạo yêu cầu: xin thêm giờ hoặc báo chặn nhầm."""
    request_type = payload.get("request_type", "")
    if request_type not in ("extra_time", "report_false_block"):
        raise HTTPException(status_code=400, detail="request_type không hợp lệ")

    reason = (payload.get("reason") or "").strip()
    if not reason:
        raise HTTPException(status_code=400, detail="Vui lòng nhập lý do")

    extra_minutes = int(payload.get("extra_minutes", 15))
    if extra_minutes < 1 or extra_minutes > 120:
        extra_minutes = 15

    req = RequestModel(
        device_id=device.id,
        request_type=request_type,
        reason=reason,
        extra_minutes=extra_minutes,
        context=payload.get("context"),
        status="pending",
    )
    db.add(req)
    db.commit()
    db.refresh(req)

    return {
        "id": req.id,
        "status": "pending",
        "message": "Yêu cầu đã được gửi đến phụ huynh. Vui lòng chờ phản hồi.",
    }


# ==========================================
# Phụ huynh xem và phản hồi (có phân trang)
# ==========================================
@parent_router.get("")
def list_requests(
    status: str = "pending",
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem danh sách yêu cầu (phân trang)."""
    children = db.query(Child).filter(Child.parent_id == current_user.id).all()
    child_ids = [c.id for c in children]
    devices = db.query(Device).filter(Device.child_id.in_(child_ids)).all() if child_ids else []
    device_ids = [d.id for d in devices]

    if not device_ids:
        return PageResponse(items=[], page_info=PageInfo(
            page=page, page_size=page_size, total=0, total_pages=0,
            has_next=False, has_prev=False,
        ))

    query = db.query(RequestModel).filter(RequestModel.device_id.in_(device_ids))
    if status != "all":
        query = query.filter(RequestModel.status == status)

    total = query.count()
    requests = (
        query
        .order_by(RequestModel.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    total_pages = (total + page_size - 1) // page_size

    items = []
    for r in requests:
        device = db.query(Device).filter(Device.id == r.device_id).first()
        child = db.query(Child).filter(Child.id == device.child_id).first() if device else None
        items.append({
            "id": r.id,
            "request_type": r.request_type,
            "reason": r.reason,
            "extra_minutes": r.extra_minutes,
            "status": r.status,
            "created_at": r.created_at.isoformat(),
            "responded_at": r.responded_at.isoformat() if r.responded_at else None,
            "parent_response": r.parent_response,
            "grant_minutes": r.grant_minutes,
            "device_hostname": device.hostname if device else "?",
            "child_name": child.name if child else "?",
            "context": r.context,
        })
    return PageResponse(
        items=items,
        page_info=PageInfo(
            page=page, page_size=page_size, total=total, total_pages=total_pages,
            has_next=page < total_pages, has_prev=page > 1,
        ),
    )


@parent_router.post("/{request_id}/respond")
async def respond_request(
    request_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh phản hồi yêu cầu + đẩy notification realtime qua WebSocket."""
    req = db.query(RequestModel).filter(RequestModel.id == request_id).first()
    if not req:
        raise HTTPException(status_code=404, detail="Không tìm thấy yêu cầu")

    device = db.query(Device).filter(Device.id == req.device_id).first()
    child = db.query(Child).filter(Child.id == device.child_id).first() if device else None
    if not child or (child.parent_id != current_user.id and current_user.role != "admin"):
        raise HTTPException(status_code=403, detail="Không có quyền")

    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Yêu cầu đã được phản hồi")

    approved = bool(payload.get("approved", False))
    response_msg = (payload.get("response_message") or "").strip()
    grant = int(payload.get("grant_minutes", 0))

    if not response_msg:
        raise HTTPException(status_code=400, detail="Vui lòng nhập phản hồi")

    req.status = "approved" if approved else "rejected"
    req.responded_at = datetime.utcnow()
    req.responded_by_user_id = current_user.id
    req.parent_response = response_msg
    req.grant_minutes = grant if approved else 0

    db.commit()

    # Grant 'xin thêm giờ' (quyết định của nhóm, audit #13): one-time,
    # HẾT HIỆU LỰC KHI SANG NGÀY MỚI. Không tăng vĩnh viễn
    # policy.max_minutes_per_day — hạn mức hiệu lực được tính động từ
    # Request.grant_minutes trong policy_service.today_granted_minutes().
    # Agent nhận hạn mức hiệu lực qua heartbeat / WS push (policy_to_dict
    # có extra_minutes) — nếu agent đang online, đẩy ngay policy mới.
    if approved and grant > 0 and req.request_type == "extra_time" and device:
        policy = policy_service.get_policy_by_device(db, device.id)
        if policy:
            granted = policy_service.today_granted_minutes(db, device.id)
            policy_dict = policy_service.policy_to_dict(policy, extra_minutes=granted)
            await send_policy_update(device.id, policy_dict)

    log_action(
        db,
        username=current_user.username,
        action="respond_request",
        target=f"request:{req.id}",
        details={"approved": approved, "grant_minutes": grant, "type": req.request_type},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )

    # NT1: Đẩy notification realtime tới con qua WebSocket
    if device:
        title = "Phụ huynh đã phản hồi" if approved else "Phụ huynh từ chối"
        msg = f"{response_msg}"
        if approved and grant > 0:
            msg += f" (+{grant} phút)"
        await send_notify(device.id, title, msg)

    return {
        "id": req.id,
        "status": req.status,
        "message": "Phản hồi đã được gửi đến con",
    }
