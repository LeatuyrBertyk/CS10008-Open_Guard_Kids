"""Router xử lý thiết bị: enroll, heartbeat, danh sách.

Tích hợp:
- Rate limiting (slowapi)
- WebSocket push (force_lock ngay khi quá giờ)
- Phân trang
"""

import secrets
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException, status, Request, Response, Header, Query
from sqlalchemy.orm import Session
from typing import Optional

import bcrypt

from server.db.session import get_db
from server.db.models import Device, Child, Policy, User, EnrollCode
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

# Hạn sử dụng mã enroll (spec §2.3: mã 8 ký tự, có hạn 10 phút)
ENROLL_CODE_LENGTH = 8
ENROLL_CODE_TTL_MINUTES = 10
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # không I/L/O/0/1 để dễ đọc


def _generate_enroll_code() -> str:
    """Sinh mã enroll 8 ký tự ngẫu nhiên."""
    return "".join(secrets.choice(_ALPHABET) for _ in range(ENROLL_CODE_LENGTH))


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
# Enroll codes (spec §2.3): phụ huynh tạo mã ghép 8 ký tự, hạn 10 phút
# ==========================================
@router.post("/enroll-codes")
def create_enroll_code(
    child_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh tạo mã ghép đôi mới cho 1 con (dùng 1 lần, hạn 10 phút).

    Mã là điểm ghi nhận sự đồng ý của cha mẹ (Nghị định 13/2023) —
    chỉ phụ huynh sở hữu child này (hoặc admin) được tạo mã.
    """
    child = db.query(Child).filter(Child.id == child_id).first()
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy hồ sơ trẻ")
    if current_user.role != "admin" and child.parent_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền")

    now = datetime.utcnow()
    enroll_code = EnrollCode(
        code=_generate_enroll_code(),
        parent_id=current_user.id,
        child_id=child.id,
        created_at=now,
        expires_at=now + timedelta(minutes=ENROLL_CODE_TTL_MINUTES),
    )
    db.add(enroll_code)
    db.commit()
    db.refresh(enroll_code)

    log_action(
        db,
        username=current_user.username,
        action="create_enroll_code",
        target=f"child:{child.id}",
        details={"expires_at": enroll_code.expires_at.isoformat()},
    )

    return {
        "code": enroll_code.code,
        "child_id": child.id,
        "child_name": child.name,
        "expires_at": enroll_code.expires_at.isoformat(),
        "ttl_minutes": ENROLL_CODE_TTL_MINUTES,
    }


@router.get("/enroll-codes")
def list_enroll_codes(
    child_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem danh sách mã ghép đôi (còn hạn / đã dùng / hết hạn)."""
    child = db.query(Child).filter(Child.id == child_id).first()
    if not child:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Không tìm thấy hồ sơ trẻ")
    if current_user.role != "admin" and child.parent_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền")

    now = datetime.utcnow()
    rows = (
        db.query(EnrollCode)
        .filter(EnrollCode.child_id == child.id)
        .order_by(EnrollCode.created_at.desc())
        .limit(20)
        .all()
    )
    return {
        "items": [
            {
                "code": r.code,
                "created_at": r.created_at.isoformat(),
                "expires_at": r.expires_at.isoformat(),
                "used_at": r.used_at.isoformat() if r.used_at else None,
                "status": "used" if r.is_consumed else ("expired" if r.is_expired else "active"),
            }
            for r in rows
        ],
        "now": now.isoformat(),
    }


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
    """Agent đăng ký máy mới bằng mã ghép đôi do phụ huynh tạo (spec §2.3).

    Mã phải tồn tại trong bảng EnrollCode, chưa dùng và chưa hết hạn.
    """
    device_code = (payload.get("device_code") or "").strip()
    hostname = payload.get("hostname", "")
    os_version = payload.get("os_version", "")
    mac_address = payload.get("mac_address")

    if not device_code or not hostname:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Thiếu device_code hoặc hostname",
        )

    # Tra mã ghép đôi trong bảng EnrollCode (thay cho backdoor cũ)
    now = datetime.utcnow()
    enroll_code = (
        db.query(EnrollCode)
        .filter(
            EnrollCode.code == device_code.upper(),
            EnrollCode.used_at.is_(None),
            EnrollCode.expires_at > now,
        )
        .first()
    )
    if not enroll_code:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Mã ghép đôi không hợp lệ, đã dùng, hoặc hết hạn (hạn 10 phút)",
        )

    child = db.query(Child).filter(Child.id == enroll_code.child_id).first()
    if not child:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Hồ sơ trẻ tương ứng với mã không còn tồn tại",
        )

    # Tiêu code trước khi tạo device (chống enroll song song 2 máy với 1 mã)
    enroll_code.used_at = now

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
    # Hạn mức hiệu lực = gốc + phút 'xin thêm giờ' được duyệt hôm nay (audit #13, one-time)
    granted = policy_service.today_granted_minutes(db, device.id) if policy else 0
    policy_dict = policy_service.policy_to_dict(policy, extra_minutes=granted) if policy else None

    # Kiểm tra xem có cần force lock không (vd quá giờ) — so với hạn mức hiệu lực
    force_lock = False
    if policy and policy_dict and usage_minutes >= policy_dict["max_minutes_per_day"] and not is_locked:
        force_lock = True
        device.is_locked = True
        db.commit()
        # Đẩy lệnh lock ngay qua WebSocket (nếu agent đang kết nối)
        # Agent có thể nhận lệnh này ngay, không cần đợi heartbeat kế tiếp
        await send_lock_now(
            device.id,
            reason=f"Đã dùng {usage_minutes}/{policy_dict['max_minutes_per_day']} phút hôm nay",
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
    # Hạn mức hiệu lực = gốc + phút 'xin thêm giờ' được duyệt hôm nay (audit #13)
    granted = policy_service.today_granted_minutes(db, device_id)
    return policy_service.policy_to_dict(policy, extra_minutes=granted)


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
