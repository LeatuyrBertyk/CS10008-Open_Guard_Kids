"""Router thiết bị: ghép đôi, token, heartbeat, policy, lệnh khẩn (spec §2.3, F4, F5).

- Ghép đôi: mã 8 ký tự hạn 10 phút (điểm ghi nhận sự đồng ý, NĐ 13/2023)
- Token thiết bị: access 15 phút + refresh (xoay vòng), thu hồi khi gỡ máy
- Heartbeat 60s: agent gửi trạng thái + policy_version; server trả
  policy_version mới nhất + danh sách lệnh chờ
- Lệnh khẩn (khóa ngay / mở khóa / +15 phút): đẩy WebSocket < 5 giây,
  agent offline thì nằm trong hàng chờ tới heartbeat kế tiếp
"""

import secrets
from datetime import datetime, timedelta
from typing import Optional, List

from fastapi import APIRouter, Depends, HTTPException, status, Request, Response, Header, Query
from sqlalchemy.orm import Session

from server.db.session import get_db
from server.db.models import Device, Child, User, EnrollCode, DeviceCommand, Request as RequestModel
from server.services import policy_service, event_service, report_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_command, send_policy_update, send_notify, ws_manager
from server.auth import (
    get_current_user, get_client_ip, issue_device_tokens, verify_device_access_token,
    refresh_device_tokens, revoke_device_tokens,
)
from server.config import DEVICE_ACCESS_TOKEN_MINUTES
from server.permissions import get_child_for_user, get_device_for_user, visible_child_ids
from server.rate_limiter import limiter
from shared.constants import (
    RATE_LIMIT_ENROLL, RATE_LIMIT_HEARTBEAT, DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE,
    EVENT_OVERRIDE_GRANTED, REQUEST_APPROVED,
)
from shared.policy_integrity import device_key
from shared.schemas import PageInfo, PageResponse

router = APIRouter(prefix="/api/devices", tags=["devices"])

# spec §2.3: mã 8 ký tự, có hạn 10 phút
ENROLL_CODE_LENGTH = 8
ENROLL_CODE_TTL_MINUTES = 10
_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"  # không I/L/O/0/1 để dễ đọc

# Lệnh khẩn hợp lệ
CMD_LOCK, CMD_UNLOCK, CMD_ADD_TIME = "lock_now", "unlock", "add_time"
ADD_TIME_MINUTES = 15


def _generate_enroll_code() -> str:
    return "".join(secrets.choice(_ALPHABET) for _ in range(ENROLL_CODE_LENGTH))


# ==========================================
# Xác thực thiết bị (access token 15 phút)
# ==========================================
def get_device_by_token(db: Session, token: str) -> Optional[Device]:
    """Thiết bị ứng với access token hợp lệ (None nếu sai/hết hạn/thu hồi)."""
    return verify_device_access_token(db, token)


def require_device(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> Device:
    """Dependency: Bearer access token của thiết bị."""
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Thiếu Authorization header")
    device = verify_device_access_token(db, authorization[7:])
    if not device:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Device token không hợp lệ, hết hạn hoặc đã bị thu hồi",
        )
    return device


def get_device_or_401(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)) -> Device:
    return require_device(authorization, db)


def _effective_policy_dict(db: Session, device: Device) -> Optional[dict]:
    policy = policy_service.get_policy_by_device(db, device.id)
    if not policy:
        return None
    granted = policy_service.today_granted_minutes(db, device.id)
    return policy_service.policy_to_dict(policy, extra_minutes=granted)


# ==========================================
# Danh sách thiết bị (phụ huynh / child-view)
# ==========================================
@router.get("/")
def list_devices(
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    child_ids = visible_child_ids(db, current_user)
    query = db.query(Device).filter(Device.child_id.in_(child_ids or [-1]))
    total = query.count()
    devices = query.order_by(Device.id).offset((page - 1) * page_size).limit(page_size).all()
    total_pages = (total + page_size - 1) // page_size
    items = []
    for d in devices:
        info = report_service.device_to_dict(db, d)
        info["child_id"] = d.child_id
        info["child_name"] = d.child.name if d.child else "?"
        items.append(info)
    return PageResponse(items=items, page_info=PageInfo(
        page=page, page_size=page_size, total=total, total_pages=total_pages,
        has_next=page < total_pages, has_prev=page > 1,
    ))


# ==========================================
# Mã ghép đôi (spec §2.3)
# ==========================================
@router.post("/enroll-codes")
def create_enroll_code(
    request: Request,
    child_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh tạo mã ghép đôi (dùng 1 lần, hạn 10 phút).

    Đây là điểm ghi nhận SỰ ĐỒNG Ý của cha mẹ (Nghị định 13/2023).
    """
    child = get_child_for_user(db, current_user, child_id, write=True)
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
        db, username=current_user.username, action="create_enroll_code",
        target=f"child:{child.id}",
        details={"expires_at": enroll_code.expires_at.isoformat(),
                 "consent": "Phụ huynh đồng ý ghép thiết bị cho trẻ (NĐ 13/2023)"},
        ip_address=get_client_ip(request), user_id=current_user.id,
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
    child = get_child_for_user(db, current_user, child_id, write=True)
    now = datetime.utcnow()
    rows = (db.query(EnrollCode).filter(EnrollCode.child_id == child.id)
            .order_by(EnrollCode.created_at.desc()).limit(20).all())
    return {
        "items": [{
            "code": r.code,
            "created_at": r.created_at.isoformat(),
            "expires_at": r.expires_at.isoformat(),
            "used_at": r.used_at.isoformat() if r.used_at else None,
            "status": "used" if r.is_consumed else ("expired" if r.is_expired else "active"),
        } for r in rows],
        "now": now.isoformat(),
    }


# ==========================================
# Agent: ghép đôi + token
# ==========================================
@router.post("/enroll")
@limiter.limit(RATE_LIMIT_ENROLL)
def enroll_device(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
):
    """Agent gửi mã ghép đôi + device fingerprint; server trả device_id +
    cặp token (access 15 phút, refresh dài hạn) + khóa ký policy riêng."""
    device_code = (payload.get("device_code") or "").strip().upper()
    hostname = (payload.get("hostname") or "").strip()[:128]
    os_version = (payload.get("os_version") or "")[:128]
    fingerprint = (payload.get("fingerprint") or "").strip().lower()[:64] or None

    if not device_code or not hostname:
        raise HTTPException(status_code=400, detail="Thiếu device_code hoặc hostname")

    now = datetime.utcnow()
    enroll_code = (
        db.query(EnrollCode)
        .filter(EnrollCode.code == device_code, EnrollCode.used_at.is_(None),
                EnrollCode.expires_at > now)
        .first()
    )
    if not enroll_code:
        raise HTTPException(
            status_code=404,
            detail="Mã ghép đôi không hợp lệ, đã dùng, hoặc hết hạn (hạn 10 phút)",
        )
    child = db.query(Child).filter(Child.id == enroll_code.child_id).first()
    if not child:
        raise HTTPException(status_code=404, detail="Hồ sơ trẻ tương ứng với mã không còn tồn tại")

    # Tiêu mã trước (chống dùng 1 mã cho 2 máy song song)
    enroll_code.used_at = now
    device = Device(child_id=child.id, hostname=hostname, os_version=os_version,
                    fingerprint=fingerprint, is_active=True, token_version=1)
    db.add(device)
    db.commit()
    db.refresh(device)

    access, refresh = issue_device_tokens(db, device)
    policy = policy_service.create_default_policy(db, device.id)

    log_action(
        db, username="system", action="device_enroll", target=f"device:{device.id}",
        details={"hostname": hostname, "child_id": child.id,
                 "enroll_code_created_by": enroll_code.parent_id},
        ip_address=get_client_ip(request),
    )
    return {
        "device_id": device.id,
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": DEVICE_ACCESS_TOKEN_MINUTES * 60,
        "policy_signing_key": device_key(device.id),
        "child_name": child.name,
        "policy": policy_service.policy_to_dict(policy),
    }


@router.post("/token/refresh")
@limiter.limit("20/minute")
def refresh_token(request: Request, response: Response, payload: dict, db: Session = Depends(get_db)):
    """Đổi refresh token lấy cặp token mới (refresh token xoay vòng)."""
    try:
        device_id = int(payload.get("device_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Thiếu device_id")
    pair = refresh_device_tokens(db, device_id, payload.get("refresh_token") or "")
    if not pair:
        raise HTTPException(status_code=401, detail="Refresh token không hợp lệ hoặc thiết bị đã bị gỡ")
    access, refresh = pair
    return {"access_token": access, "refresh_token": refresh,
            "expires_in": DEVICE_ACCESS_TOKEN_MINUTES * 60}


# ==========================================
# Agent: heartbeat 60s + lấy policy
# ==========================================
def _pending_commands(db: Session, device: Device) -> List[dict]:
    rows = (db.query(DeviceCommand)
            .filter(DeviceCommand.device_id == device.id, DeviceCommand.delivered_at.is_(None))
            .order_by(DeviceCommand.id).all())
    now = datetime.utcnow()
    out = []
    for c in rows:
        out.append({"id": c.id, "action": c.action, **(c.payload or {})})
        c.delivered_at = now
    return out


@router.post("/heartbeat")
@limiter.limit(RATE_LIMIT_HEARTBEAT)
async def heartbeat(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Heartbeat 60s (spec §2.3).

    Agent gửi: usage_minutes_today, usage_date, is_locked, policy_version.
    Server trả: policy_version mới nhất + lệnh chờ; lệch phiên bản thì
    agent gọi GET /api/devices/me/policy (server cũng gửi kèm new_policy
    để tiết kiệm 1 vòng — agent vẫn kiểm tra chữ ký HMAC).
    """
    try:
        usage_minutes = max(0, int(payload.get("usage_minutes_today", 0)))
    except (TypeError, ValueError):
        usage_minutes = 0
    usage_date = payload.get("usage_date") or datetime.utcnow().date().isoformat()
    agent_version = payload.get("policy_version")

    device.last_seen = datetime.utcnow()
    device.last_usage_minutes = usage_minutes
    # Trạng thái khóa THỰC TẾ do agent báo (lệnh khóa từ xa đi qua hàng
    # lệnh chờ + agent tự lưu bền, nên không có chuyện heartbeat ghi đè)
    device.is_locked = bool(payload.get("is_locked", False))
    event_service.upsert_daily_usage(db, device, usage_date, usage_minutes)
    commands = _pending_commands(db, device)
    db.commit()

    policy_dict = _effective_policy_dict(db, device)
    latest = policy_dict["policy_version"] if policy_dict else None
    # Phiên bản hiệu lực đổi cả khi phụ huynh cộng giờ (granted_minutes) —
    # so cả chữ ký để agent nhận hạn mức mới trong <= 60 giây
    agent_sig = payload.get("policy_signature")
    policy_updated = bool(policy_dict) and (
        agent_version != latest or (agent_sig and agent_sig != policy_dict.get("policy_signature"))
    )
    return {
        "ack": True,
        "server_time": datetime.utcnow().isoformat(),
        "policy_version": latest,
        "policy_updated": policy_updated,
        "new_policy": policy_dict,
        "commands": commands,
        "force_lock": any(c["action"] == CMD_LOCK for c in commands),
    }


@router.get("/me/policy")
def get_my_policy(db: Session = Depends(get_db), device: Device = Depends(require_device)):
    """Agent lấy policy hiệu lực (đã ký HMAC) khi lệch policy_version."""
    p = _effective_policy_dict(db, device)
    if not p:
        raise HTTPException(status_code=404, detail="Chưa có policy")
    return p


# ==========================================
# Phụ huynh: xem policy / gỡ thiết bị
# ==========================================
@router.get("/{device_id}/policy")
def get_device_policy(
    device_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    device = get_device_for_user(db, current_user, device_id)
    p = _effective_policy_dict(db, device)
    if not p:
        raise HTTPException(status_code=404, detail="Chưa có policy")
    return p


@router.delete("/{device_id}")
async def remove_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Gỡ thiết bị: THU HỒI mọi token (spec F5: danh sách thu hồi)."""
    device = get_device_for_user(db, current_user, device_id, write=True)
    revoke_device_tokens(db, device)
    log_action(db, username=current_user.username, action="remove_device",
               target=f"device:{device.id}", details={"hostname": device.hostname},
               ip_address=get_client_ip(request), user_id=current_user.id)
    await send_notify(device.id, "Thiết bị đã được gỡ khỏi OGK",
                      "Phụ huynh đã gỡ máy này. Agent sẽ ngừng hoạt động.")
    await ws_manager.close_device(device.id)
    return {"ok": True, "device_id": device.id, "revoked": True}


# ==========================================
# Lệnh khẩn qua WebSocket (< 5 giây)
# ==========================================
async def _issue_command(db: Session, device: Device, user: User, action: str,
                         payload: dict) -> dict:
    cmd = DeviceCommand(device_id=device.id, action=action, payload=payload,
                        created_by_user_id=user.id)
    db.add(cmd)
    db.commit()
    db.refresh(cmd)
    sent = await send_command(device.id, action, command_id=cmd.id, **payload)
    if sent > 0:
        cmd.delivered_at = datetime.utcnow()
        db.commit()
    return {"command_id": cmd.id, "realtime_sent": sent > 0}


@router.post("/{device_id}/lock")
async def remote_lock_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh khóa máy ngay (WS realtime; offline => hàng lệnh chờ)."""
    device = get_device_for_user(db, current_user, device_id, write=True)
    payload = {"reason": f"Phụ huynh {current_user.username} khóa máy từ xa",
               "by": current_user.username}
    res = await _issue_command(db, device, current_user, CMD_LOCK, payload)
    log_action(db, username=current_user.username, action="lock_device",
               target=f"device:{device.id}", details=res,
               ip_address=get_client_ip(request), user_id=current_user.id)
    return {"ok": True, "device_id": device.id, "is_locked": True, **res,
            "message": "Đã đẩy lệnh khóa realtime" if res["realtime_sent"]
            else "Máy đang offline — lệnh sẽ áp dụng ở heartbeat kế tiếp"}


@router.post("/{device_id}/unlock")
async def remote_unlock_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh mở khóa máy."""
    device = get_device_for_user(db, current_user, device_id, write=True)
    res = await _issue_command(db, device, current_user, CMD_UNLOCK,
                               {"by": current_user.username})
    event_service.record_server_event(db, device, EVENT_OVERRIDE_GRANTED, subject="unlock")
    log_action(db, username=current_user.username, action="unlock_device",
               target=f"device:{device.id}", details=res,
               ip_address=get_client_ip(request), user_id=current_user.id)
    return {"ok": True, "device_id": device.id, "is_locked": False, **res}


@router.post("/{device_id}/add-time")
async def remote_add_time(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Lệnh khẩn 'cộng thêm 15 phút' (chỉ hiệu lực trong hôm nay)."""
    device = get_device_for_user(db, current_user, device_id, write=True)
    now = datetime.utcnow()
    grant = RequestModel(
        device_id=device.id, request_type="extra_time",
        reason=f"Phụ huynh cộng thêm {ADD_TIME_MINUTES} phút",
        extra_minutes=ADD_TIME_MINUTES, status=REQUEST_APPROVED,
        responded_at=now, responded_by_user_id=current_user.id,
        parent_response=f"Cộng thêm {ADD_TIME_MINUTES} phút", grant_minutes=ADD_TIME_MINUTES,
        created_at=now,
    )
    db.add(grant)
    db.commit()
    policy_dict = _effective_policy_dict(db, device)
    res = await _issue_command(db, device, current_user, CMD_ADD_TIME,
                               {"minutes": ADD_TIME_MINUTES, "by": current_user.username})
    if policy_dict:
        await send_policy_update(device.id, policy_dict)
    event_service.record_server_event(db, device, EVENT_OVERRIDE_GRANTED,
                                      subject="add_time", duration_sec=ADD_TIME_MINUTES * 60)
    log_action(db, username=current_user.username, action="add_time",
               target=f"device:{device.id}", details={"minutes": ADD_TIME_MINUTES, **res},
               ip_address=get_client_ip(request), user_id=current_user.id)
    await send_notify(device.id, "Bố mẹ đã cộng thêm giờ",
                      f"Con được thêm {ADD_TIME_MINUTES} phút hôm nay.")
    return {"ok": True, "device_id": device.id, "minutes": ADD_TIME_MINUTES, **res}
