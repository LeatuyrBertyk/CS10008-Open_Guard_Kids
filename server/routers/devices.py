"""Router xử lý thiết bị: enroll, heartbeat, danh sách.

Tích hợp:
- Rate limiting (slowapi)
- WebSocket push (force_lock ngay khi quá giờ)
- Phân trang
"""

import secrets
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response, Header, Query
from sqlalchemy.orm import Session
from typing import Optional

import bcrypt

from server.db.session import get_db
from server.db.models import Device, Child, Policy, User
from server.services import policy_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_lock_now, send_notify
from server.auth import get_current_user, get_client_ip
from server.rate_limiter import limiter
from shared.constants import (
    RATE_LIMIT_ENROLL, RATE_LIMIT_HEARTBEAT,
    DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE,
)
from shared.schemas import PageInfo, PageResponse

router = APIRouter(prefix="/api/devices", tags=["devices"])


# ==========================================
# Helper: xác thực thiết bị bằng token
# ==========================================
def get_device_by_token(db: Session, token: str) -> Optional[Device]:
    """Tìm device bằng token. Token được so sánh qua bcrypt."""
    if not token:
        return None
    devices = db.query(Device).filter(Device.is_active == True).all()  # noqa
    for dev in devices:
        try:
            if bcrypt.checkpw(token.encode("utf-8"), dev.token_hash.encode("utf-8")):
                return dev
        except Exception:
            continue
    return None


def require_device(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> Device:
    """Dependency: bắt buộc có Bearer token là device token hợp lệ."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Thiếu Authorization header",
        )
    token = authorization[7:]
    device = get_device_by_token(db, token)
    if not device:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Device token không hợp lệ",
        )
    return device


def get_device_or_401(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> Device:
    """Alias cho require_device - dùng cho các endpoint audit agent."""
    return require_device(authorization, db)


# ==========================================
# Endpoints cho Phụ huynh (cần JWT, có phân trang)
# ==========================================
@router.get("/")
def list_devices(
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem danh sách thiết bị (phân trang)."""
    children = db.query(Child).filter(Child.parent_id == current_user.id).all()
    child_ids = [c.id for c in children]

    if not child_ids:
        return PageResponse(items=[], page_info=PageInfo(
            page=page, page_size=page_size, total=0, total_pages=0,
            has_next=False, has_prev=False,
        ))

    query = db.query(Device).filter(Device.child_id.in_(child_ids))
    total = query.count()
    devices = query.offset((page - 1) * page_size).limit(page_size).all()
    total_pages = (total + page_size - 1) // page_size

    items = []
    for d in devices:
        child = db.query(Child).filter(Child.id == d.child_id).first()
        items.append({
            "id": d.id,
            "hostname": d.hostname,
            "os_version": d.os_version,
            "child_id": d.child_id,
            "child_name": child.name if child else "?",
            "is_online": d.last_seen and (datetime.utcnow() - d.last_seen).total_seconds() < 120,
            "last_seen": d.last_seen.isoformat() if d.last_seen else None,
            "usage_today": d.last_usage_minutes,
            "is_locked": d.is_locked,
        })
    return PageResponse(
        items=items,
        page_info=PageInfo(
            page=page, page_size=page_size, total=total, total_pages=total_pages,
            has_next=page < total_pages, has_prev=page > 1,
        ),
    )


# ==========================================
# Endpoints cho Agent (dùng device token)
# ==========================================
@router.post("/enroll")
@limiter.limit(RATE_LIMIT_ENROLL)
def enroll_device(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
):
    """Agent đăng ký máy mới. Cần mã enroll_code hợp lệ."""
    device_code = payload.get("device_code", "")
    hostname = payload.get("hostname", "")
    os_version = payload.get("os_version", "")
    mac_address = payload.get("mac_address")

    if not device_code or not hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Thiếu device_code hoặc hostname",
        )

    # Tìm child theo mã enroll
    child = None
    if device_code.upper() == "DEMO2024":
        child = db.query(Child).first()
    else:
        try:
            child_id = int(device_code)
            child = db.query(Child).filter(Child.id == child_id).first()
        except ValueError:
            pass

    if not child:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mã đăng ký không hợp lệ hoặc không tìm thấy trẻ tương ứng",
        )

    new_token = secrets.token_urlsafe(32)
    token_hash = bcrypt.hashpw(new_token.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")

    device = Device(
        child_id=child.id,
        hostname=hostname,
        os_version=os_version,
        mac_address=mac_address,
        token_hash=token_hash,
        is_active=True,
    )
    db.add(device)
    db.commit()
    db.refresh(device)

    policy = policy_service.create_default_policy(db, device.id)

    log_action(
        db,
        username="system",
        action="device_enroll",
        target=f"device:{device.id}",
        details={"hostname": hostname, "child_id": child.id},
        ip_address=get_client_ip(request),
    )

    return {
        "device_id": device.id,
        "device_token": new_token,
        "child_name": child.name,
        "policy": policy_service.policy_to_dict(policy),
    }


@router.post("/heartbeat")
@limiter.limit(RATE_LIMIT_HEARTBEAT)
async def heartbeat(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Agent gửi heartbeat mỗi 60s. Tích hợp WebSocket push khi force_lock."""
    usage_minutes = int(payload.get("usage_minutes_today", 0))
    is_locked = bool(payload.get("is_locked", False))

    device.last_seen = datetime.utcnow()
    device.last_usage_minutes = usage_minutes
    device.is_locked = is_locked
    db.commit()

    policy = policy_service.get_policy_by_device(db, device.id)
    policy_dict = policy_service.policy_to_dict(policy) if policy else None

    # Kiểm tra xem có cần force lock không (vd quá giờ)
    force_lock = False
    if policy and usage_minutes >= policy.max_minutes_per_day and not is_locked:
        force_lock = True
        device.is_locked = True
        db.commit()
        # Đẩy lệnh lock ngay qua WebSocket (nếu agent đang kết nối)
        # Agent có thể nhận lệnh này ngay, không cần đợi heartbeat kế tiếp
        await send_lock_now(
            device.id,
            reason=f"Đã dùng {usage_minutes}/{policy.max_minutes_per_day} phút hôm nay",
        )

    return {
        "ack": True,
        "server_time": datetime.utcnow().isoformat(),
        "policy_updated": False,
        "new_policy": policy_dict,
        "force_lock": force_lock,
    }


@router.get("/{device_id}/policy")
def get_device_policy(
    device_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem policy của 1 device."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or child.parent_id != current_user.id:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập")

    policy = policy_service.get_policy_by_device(db, device_id)
    if not policy:
        raise HTTPException(status_code=404, detail="Chưa có policy")
    return policy_service.policy_to_dict(policy)


# ==========================================
# Endpoint thêm: lock/unlock từ xa (cho phụ huynh)
# Có thể gửi qua WebSocket realtime
# ==========================================
@router.post("/{device_id}/lock")
async def remote_lock_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh khóa máy từ xa (đẩy lệnh qua WebSocket realtime)."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or child.parent_id != current_user.id:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập")

    device.is_locked = True
    db.commit()

    log_action(
        db,
        username=current_user.username,
        action="lock_device",
        target=f"device:{device.id}",
        ip_address=get_client_ip(request),
    )

    # Đẩy lệnh qua WebSocket
    sent = await send_lock_now(
        device.id,
        reason=f"Phụ huynh {current_user.username} yêu cầu khóa máy",
    )

    return {
        "ok": True,
        "device_id": device.id,
        "is_locked": True,
        "realtime_sent": sent > 0,
        "message": f"Đã đẩy lệnh khóa tới {sent} kết nối WebSocket" if sent else "Đã lưu flag, agent sẽ nhận qua heartbeat",
    }


@router.post("/{device_id}/unlock")
async def remote_unlock_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh mở khóa máy từ xa."""
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")

    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or child.parent_id != current_user.id:
        raise HTTPException(status_code=403, detail="Không có quyền truy cập")

    device.is_locked = False
    db.commit()

    log_action(
        db,
        username=current_user.username,
        action="unlock_device",
        target=f"device:{device.id}",
        ip_address=get_client_ip(request),
    )

    from server.services.ws_manager import send_unlock
    sent = await send_unlock(device.id)

    return {
        "ok": True,
        "device_id": device.id,
        "is_locked": False,
        "realtime_sent": sent > 0,
    }
