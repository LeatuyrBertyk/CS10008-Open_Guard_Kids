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
from typing import List, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from sqlalchemy.orm import Session

from server.auth import (
    RefreshError,
    get_client_ip,
    get_current_user,
    issue_device_tokens,
    refresh_device_tokens,
    revoke_device_tokens,
    verify_device_access_token,
)
from server.config import DEVICE_ACCESS_TOKEN_MINUTES
from server.db.models import Child, Device, DeviceCommand, EnrollCode, User
from server.db.models import Request as RequestModel
from server.db.session import get_db
from server.permissions import get_child_for_user, get_device_for_user, visible_child_ids
from server.rate_limiter import limiter
from server.services import (
    event_service,
    notice_service,
    policy_service,
    report_service,
    request_expiry,
    task_service,
)
from server.services.audit_service import log_action
from server.services.ws_manager import send_command, send_notify, send_policy_update, ws_manager
from server.validation import text_field
from shared.constants import (
    DEFAULT_PAGE_SIZE,
    EVENT_OVERRIDE_GRANTED,
    MAX_PAGE_SIZE,
    RATE_LIMIT_ENROLL,
    RATE_LIMIT_HEARTBEAT,
    REMOTE_LOCK_GRACE_MAX_SECONDS,
    REMOTE_LOCK_GRACE_SECONDS,
    REQUEST_APPROVED,
)
from shared.policy_integrity import device_key
from shared.schemas import PageInfo, PageResponse

router = APIRouter(prefix="/api/devices", tags=["devices"])

# spec §2.3: mã 8 ký tự, có hạn 10 phút
ENROLL_CODE_LENGTH = 8
ENROLL_CODE_TTL_MINUTES = 10
BAD_ENROLL_CODE = "Mã ghép đôi không hợp lệ, đã dùng, hoặc hết hạn (hạn 10 phút)"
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
    return policy_service.effective_policy_dict(db, policy)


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
        db,
        username=current_user.username,
        action="create_enroll_code",
        target=f"child:{child.id}",
        details={
            "expires_at": enroll_code.expires_at.isoformat(),
            "consent": "Phụ huynh đồng ý ghép thiết bị cho trẻ (NĐ 13/2023)",
        },
        ip_address=get_client_ip(request),
        user_id=current_user.id,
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
# Agent: ghép đôi + token
# ==========================================
def _drop_pending_commands(db: Session, *devices: Device) -> None:
    """Bỏ lệnh chưa giao (khóa, mở khóa, cộng giờ) khi máy bị gỡ hoặc ghép lại: nếu
    không, máy vừa ghép lại sẽ bị khóa vì một lệnh của lần ghép trước."""
    ids = [d.id for d in devices]
    if ids:
        db.query(DeviceCommand).filter(
            DeviceCommand.device_id.in_(ids), DeviceCommand.delivered_at.is_(None)
        ).delete(synchronize_session=False)
        db.commit()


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
    device_code = text_field(payload, "device_code").strip().upper()
    hostname = text_field(payload, "hostname").strip()[:128]
    os_version = text_field(payload, "os_version")[:128]
    fingerprint = text_field(payload, "fingerprint").strip().lower()[:64] or None

    if not device_code or not hostname:
        raise HTTPException(status_code=400, detail="Thiếu device_code hoặc hostname")

    now = datetime.utcnow()
    enroll_code = (
        db.query(EnrollCode)
        .filter(EnrollCode.code == device_code, EnrollCode.used_at.is_(None), EnrollCode.expires_at > now)
        .first()
    )
    if not enroll_code:
        raise HTTPException(status_code=404, detail=BAD_ENROLL_CODE)
    child = db.query(Child).filter(Child.id == enroll_code.child_id).first()
    if not child:
        raise HTTPException(status_code=404, detail="Hồ sơ trẻ tương ứng với mã không còn tồn tại")

    # Tiêu mã trước (chống dùng 1 mã cho 2 máy song song): hai máy gửi cùng lúc thì chỉ
    # một câu UPDATE đổi được dòng này
    parent_id = enroll_code.parent_id
    taken = (
        db.query(EnrollCode)
        .filter(EnrollCode.id == enroll_code.id, EnrollCode.used_at.is_(None))
        .update({EnrollCode.used_at: now}, synchronize_session=False)
    )
    db.commit()
    if not taken:
        raise HTTPException(status_code=404, detail=BAD_ENROLL_CODE)

    # Ghép lại CÙNG một máy (cùng dấu vân tay) cho CÙNG hồ sơ trẻ → dùng lại
    # bản ghi cũ: giữ luật, lịch sử, nhiệm vụ; không sinh "máy ma" trên dashboard.
    # Các bản ghi khác của máy này (trong phạm vi phụ huynh này) là cũ → thu hồi.
    device, stale = _same_machine_devices(db, fingerprint, child.id, parent_id)
    for d in stale:
        revoke_device_tokens(db, d)
    if stale:
        request_expiry.expire_stale_requests(db)
    reused = device is not None
    _drop_pending_commands(db, *stale, *([device] if reused else []))
    if reused:
        # Thu hồi token cũ (kể cả refresh "ân hạn") trước khi cấp cặp mới
        device.token_version = int(device.token_version or 1) + 1
        device.refresh_token_hash = None
        device.prev_refresh_token_hash = None
        device.revoked_at = None
        device.is_active = True
        device.hostname = hostname
        device.os_version = os_version
        db.commit()
    else:
        device = Device(
            child_id=child.id,
            hostname=hostname,
            os_version=os_version,
            fingerprint=fingerprint,
            is_active=True,
            token_version=1,
        )
        db.add(device)
        db.commit()
        db.refresh(device)

    access, refresh = issue_device_tokens(db, device)
    if reused and policy_service.get_policy_by_device(db, device.id):
        policy_dict = _effective_policy_dict(db, device)
    else:
        policy_dict = policy_service.policy_to_dict(policy_service.create_default_policy(db, device.id))

    log_action(
        db,
        username="system",
        action="device_reenroll" if reused else "device_enroll",
        target=f"device:{device.id}",
        details={
            "hostname": hostname,
            "child_id": child.id,
            "enroll_code_created_by": enroll_code.parent_id,
            "revoked_stale_devices": [d.id for d in stale],
        },
        ip_address=get_client_ip(request),
    )
    return {
        "device_id": device.id,
        "reenrolled": reused,
        "access_token": access,
        "refresh_token": refresh,
        "expires_in": DEVICE_ACCESS_TOKEN_MINUTES * 60,
        "policy_signing_key": device_key(device.id),
        "child_name": child.name,
        "policy": policy_dict,
        "server_time": datetime.utcnow().isoformat(),
        "tz_offset_minutes": _tz_offset_minutes(),
    }


def _same_machine_devices(db: Session, fingerprint: Optional[str], child_id: int, parent_id: int):
    """(bản ghi dùng lại, các bản ghi cũ cần thu hồi) của máy có dấu vân tay này.

    Chỉ xét thiết bị thuộc các hồ sơ trẻ của CÙNG phụ huynh tạo mã — không bao
    giờ đụng tới dữ liệu của gia đình khác. Không có dấu vân tay → máy mới.
    """
    if not fingerprint:
        return None, []
    rows = (
        db.query(Device)
        .join(Child, Child.id == Device.child_id)
        .filter(Device.fingerprint == fingerprint, Child.parent_id == parent_id)
        .order_by(Device.created_at.desc(), Device.id.desc())
        .all()
    )
    keep = next((d for d in rows if d.child_id == child_id), None)
    stale = [d for d in rows if d is not keep and (d.is_active or d.revoked_at is None)]
    return keep, stale


@router.post("/token/refresh")
@limiter.limit("20/minute")
def refresh_token(request: Request, response: Response, payload: dict, db: Session = Depends(get_db)):
    """Đổi refresh token lấy cặp token mới (refresh token xoay vòng)."""
    try:
        device_id = int(payload.get("device_id"))
    except (TypeError, ValueError):
        raise HTTPException(status_code=400, detail="Thiếu device_id")
    try:
        access, refresh = refresh_device_tokens(db, device_id, text_field(payload, "refresh_token"))
    except RefreshError as e:
        # `code` cho agent phân biệt: chỉ 'device_revoked' mới làm agent tự gỡ
        msg = (
            "Thiết bị đã bị phụ huynh gỡ"
            if e.code == "device_revoked"
            else "Refresh token không hợp lệ hoặc đã hết hiệu lực"
        )
        raise HTTPException(status_code=401, detail={"code": e.code, "message": msg})
    return {"access_token": access, "refresh_token": refresh, "expires_in": DEVICE_ACCESS_TOKEN_MINUTES * 60}


# ==========================================
# Agent: heartbeat 60s + lấy policy
# ==========================================
def _tz_offset_minutes() -> int:
    return int(policy_service.local_utc_offset().total_seconds() // 60)


COMMAND_REDELIVER_DAYS = 7


def _pending_commands(db: Session, device: Device, acked_ids=None) -> List[dict]:
    """Lệnh chờ — giao ÍT NHẤT MỘT LẦN, có xác nhận.

    Trước đây lệnh bị đánh dấu "đã giao" ngay khi nằm trong phản hồi heartbeat
    / gửi qua WS: phản hồi rớt giữa đường là lệnh khóa MẤT. Nay lệnh chỉ coi là
    đã giao khi agent gửi lại id trong `ack_command_ids`; trước đó mỗi heartbeat
    đều trả lại (agent khử trùng theo command_id nên không thực hiện 2 lần).
    """
    now = datetime.utcnow()
    ids = []
    for x in (acked_ids or [])[:200]:
        try:
            ids.append(int(x))
        except (TypeError, ValueError):
            continue
    if ids:
        (
            db.query(DeviceCommand)
            .filter(
                DeviceCommand.device_id == device.id,
                DeviceCommand.id.in_(ids),
                DeviceCommand.delivered_at.is_(None),
            )
            .update({DeviceCommand.delivered_at: now}, synchronize_session=False)
        )
    rows = (
        db.query(DeviceCommand)
        .filter(
            DeviceCommand.device_id == device.id,
            DeviceCommand.delivered_at.is_(None),
            DeviceCommand.created_at >= now - timedelta(days=COMMAND_REDELIVER_DAYS),
        )
        .order_by(DeviceCommand.id)
        .all()
    )
    # age_seconds: agent hiểu lệnh theo lúc bố mẹ bấm ("+15 phút cho hôm nay" bấm hôm qua
    # không được tính cho hôm nay), không cần so đồng hồ hai máy
    return [
        {
            "id": c.id,
            "action": c.action,
            **(c.payload or {}),
            "age_seconds": max(0, int((now - c.created_at).total_seconds())),
        }
        for c in rows
    ]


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
        usage_minutes = min(24 * 60, max(0, int(payload.get("usage_minutes_today", 0))))
    except (TypeError, ValueError, OverflowError):
        usage_minutes = 0
    usage_date = payload.get("usage_date") or datetime.utcnow().date().isoformat()
    agent_version = payload.get("policy_version")

    device.last_seen = datetime.utcnow()
    device.last_usage_minutes = usage_minutes
    # Trạng thái khóa THỰC TẾ do agent báo (lệnh khóa từ xa đi qua hàng
    # lệnh chờ + agent tự lưu bền, nên không có chuyện heartbeat ghi đè)
    device.is_locked = bool(payload.get("is_locked", False))
    event_service.upsert_daily_usage(db, device, usage_date, usage_minutes)
    # L18: số phút cuối của các ngày đã qua (máy offline qua nửa đêm)
    event_service.upsert_usage_history(db, device, usage_date, payload.get("usage_history"))
    acked = payload.get("ack_command_ids")
    commands = _pending_commands(db, device, acked if isinstance(acked, list) else None)
    request_expiry.expire_stale_requests(db, commit=False)  # NT3: bố mẹ bỏ quên thì con cũng được báo
    acked = payload.get("ack_notice_ids")
    notices = notice_service.pending(db, device, acked if isinstance(acked, list) else None)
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
        # Múi giờ của gia đình: agent tính ngày/lịch theo giờ này, KHÔNG theo
        # múi giờ Windows (tài khoản thường của trẻ đổi được múi giờ)
        "tz_offset_minutes": _tz_offset_minutes(),
        "policy_version": latest,
        "policy_updated": policy_updated,
        "new_policy": policy_dict,
        "commands": commands,
        "force_lock": any(c["action"] == CMD_LOCK for c in commands),
        # Câu trả lời của bố mẹ mà máy con chưa xác nhận đã nhận
        "notices": notices,
        # F1: nhiệm vụ thưởng giờ hiện trên biểu tượng khay của con
        "tasks": task_service.tasks_for_device(db, device),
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
    _drop_pending_commands(db, device)
    request_expiry.expire_stale_requests(db)  # yêu cầu đang chờ của máy này: không còn ai nhận trả lời
    log_action(
        db,
        username=current_user.username,
        action="remove_device",
        target=f"device:{device.id}",
        details={"hostname": device.hostname},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    await send_notify(
        device.id, "Thiết bị đã được gỡ khỏi OGK", "Phụ huynh đã gỡ máy này. Agent sẽ ngừng hoạt động."
    )
    await ws_manager.close_device(device.id)
    await task_service.push_tasks_to_devices(db, device.child_id)  # việc chờ duyệt vừa mở lại
    return {"ok": True, "device_id": device.id, "revoked": True}


# ==========================================
# Lệnh khẩn qua WebSocket (< 5 giây)
# ==========================================
async def _issue_command(db: Session, device: Device, user: User, action: str, payload: dict) -> dict:
    if action == CMD_UNLOCK:
        # Lệnh khóa máy con chưa nhận: bỏ luôn. Để lại thì máy bật lên vẫn làm lệnh khóa cũ
        db.query(DeviceCommand).filter(
            DeviceCommand.device_id == device.id,
            DeviceCommand.action == CMD_LOCK,
            DeviceCommand.delivered_at.is_(None),
        ).delete(synchronize_session=False)
    cmd = DeviceCommand(device_id=device.id, action=action, payload=payload, created_by_user_id=user.id)
    db.add(cmd)
    db.commit()
    db.refresh(cmd)
    # Không đánh dấu "đã giao" ở đây: chỉ khi agent xác nhận (ack_command_ids
    # trong heartbeat) — WS gửi được chưa chắc agent đã nhận/thực hiện
    sent = await send_command(device.id, action, command_id=cmd.id, **payload)
    return {"command_id": cmd.id, "realtime_sent": sent > 0}


@router.post("/{device_id}/lock")
async def remote_lock_device(
    device_id: int,
    request: Request,
    grace_seconds: int = Query(REMOTE_LOCK_GRACE_SECONDS, ge=0, le=REMOTE_LOCK_GRACE_MAX_SECONDS),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh khóa máy (WS realtime < 5 giây; offline => hàng lệnh chờ).

    grace_seconds (mặc định 60): trẻ được báo trước + đếm ngược để lưu bài
    và có thể "Xin bố mẹ chưa khóa". grace_seconds=0 = "Khóa tức thì"
    (khẩn cấp). Bấm "Mở khóa" trong lúc đếm ngược = hủy lệnh khóa.
    """
    device = get_device_for_user(db, current_user, device_id, write=True)
    res = await lock_device_command(db, device, current_user, grace_seconds, get_client_ip(request))
    if grace_seconds:
        msg = (
            f"Đã gửi lệnh khóa — con được báo trước, máy sẽ khóa sau {grace_seconds} giây"
            if res["realtime_sent"]
            else f"Máy đang offline — khi kết nối lại, con được báo trước {grace_seconds} giây rồi máy khóa"
        )
    else:
        msg = (
            "Đã khóa máy tức thì"
            if res["realtime_sent"]
            else "Máy đang offline — lệnh khóa sẽ áp dụng ngay khi máy kết nối lại"
        )
    return {
        "ok": True,
        "device_id": device.id,
        "is_locked": grace_seconds == 0,
        "grace_seconds": grace_seconds,
        **res,
        "message": msg,
    }


@router.post("/{device_id}/unlock")
async def remote_unlock_device(
    device_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh mở khóa máy (hoặc hủy lệnh khóa đang đếm ngược).

    Máy không khóa và không có lệnh khóa nào đang chờ → 409: không gửi lệnh
    vô nghĩa, không ghi nhật ký "mở khóa" giả.
    """
    device = get_device_for_user(db, current_user, device_id, write=True)
    if not needs_unlock(db, device):
        raise HTTPException(status_code=409, detail="Máy đang không bị khóa — không cần mở khóa")
    res = await unlock_device_command(db, device, current_user, get_client_ip(request))
    return {"ok": True, "device_id": device.id, "is_locked": False, **res}


# Dùng chung cho khóa 1 máy (ở trên) và "Khóa mọi máy của con" (routers/children.py)
async def lock_device_command(db: Session, device: Device, user: User, grace_seconds: int, ip) -> dict:
    """Ghi lệnh khóa + gửi WS + nhật ký kiểm toán cho 1 máy. Trả {command_id, realtime_sent}."""
    payload = {
        "reason": f"Phụ huynh {user.username} khóa máy từ xa",
        "by": user.username,
        "grace_seconds": grace_seconds,
    }
    res = await _issue_command(db, device, user, CMD_LOCK, payload)
    log_action(
        db,
        username=user.username,
        action="lock_device",
        target=f"device:{device.id}",
        details={**res, "grace_seconds": grace_seconds},
        ip_address=ip,
        user_id=user.id,
    )
    return res


def needs_unlock(db: Session, device: Device) -> bool:
    """Máy đang khóa hoặc có lệnh khóa đang chờ/đếm ngược."""
    return bool(device.is_locked) or report_service.lock_pending(db, device)


async def unlock_device_command(db: Session, device: Device, user: User, ip) -> dict:
    res = await _issue_command(db, device, user, CMD_UNLOCK, {"by": user.username})
    event_service.record_server_event(db, device, EVENT_OVERRIDE_GRANTED, subject="unlock")
    log_action(
        db,
        username=user.username,
        action="unlock_device",
        target=f"device:{device.id}",
        details=res,
        ip_address=ip,
        user_id=user.id,
    )
    return res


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
        device_id=device.id,
        request_type="extra_time",
        reason=f"Phụ huynh cộng thêm {ADD_TIME_MINUTES} phút",
        extra_minutes=ADD_TIME_MINUTES,
        status=REQUEST_APPROVED,
        responded_at=now,
        responded_by_user_id=current_user.id,
        parent_response=f"Cộng thêm {ADD_TIME_MINUTES} phút",
        grant_minutes=ADD_TIME_MINUTES,
        created_at=now,
        context={"by_parent": True},  # bố mẹ tự cộng, không phải con xin
    )
    db.add(grant)
    db.commit()
    policy_dict = _effective_policy_dict(db, device)
    res = await _issue_command(
        db, device, current_user, CMD_ADD_TIME, {"minutes": ADD_TIME_MINUTES, "by": current_user.username}
    )
    if policy_dict:
        await send_policy_update(device.id, policy_dict)
    event_service.record_server_event(
        db, device, EVENT_OVERRIDE_GRANTED, subject="add_time", duration_sec=ADD_TIME_MINUTES * 60
    )
    log_action(
        db,
        username=current_user.username,
        action="add_time",
        target=f"device:{device.id}",
        details={"minutes": ADD_TIME_MINUTES, **res},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    await send_notify(device.id, "Bố mẹ đã cộng thêm giờ", f"Con được thêm {ADD_TIME_MINUTES} phút hôm nay.")
    return {"ok": True, "device_id": device.id, "minutes": ADD_TIME_MINUTES, **res}
