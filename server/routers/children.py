"""Router hồ sơ trẻ (spec F4: mô hình 1 phụ huynh : n trẻ : m thiết bị).

- CRUD hồ sơ trẻ của phụ huynh
- Tài khoản child-view (spec F5 - vai trò thứ 3): trẻ đăng nhập web để
  xem CÙNG bộ báo cáo + nhật ký thay đổi luật (NT5), chỉ đọc
- "Xóa toàn bộ dữ liệu của con tôi" (spec F3)
"""

from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from server.auth import get_client_ip, get_current_user, hash_password, validate_password_strength
from server.db.models import Child, Device, User
from server.db.session import get_db
from server.permissions import get_child_for_user, require_writer, visible_child_ids
from server.services import report_service, retention_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_delete_local_data
from server.validation import text_field
from shared.constants import REMOTE_LOCK_GRACE_MAX_SECONDS, REMOTE_LOCK_GRACE_SECONDS, ROLE_CHILD_VIEW

router = APIRouter(prefix="/api/children", tags=["children"])


def _child_dict(c: Child) -> dict:
    return {
        "id": c.id,
        "name": c.name,
        "birth_year": c.birth_year,
        "created_at": c.created_at.isoformat() if c.created_at else None,
    }


def _clean_birth_year(v):
    if v in (None, ""):
        return None
    try:
        y = int(v)
    except (TypeError, ValueError, OverflowError):
        raise HTTPException(status_code=400, detail="Năm sinh phải là số")
    if y < 1990 or y > datetime.utcnow().year:
        raise HTTPException(status_code=400, detail="Năm sinh không hợp lệ")
    return y


@router.get("")
def list_children(db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    ids = visible_child_ids(db, current_user)
    rows = db.query(Child).filter(Child.id.in_(ids or [-1])).order_by(Child.id).all()
    return {"items": [_child_dict(c) for c in rows]}


@router.post("")
def create_child(
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    require_writer(current_user)
    name = text_field(payload, "name").strip()
    if not (1 <= len(name) <= 64):
        raise HTTPException(status_code=400, detail="Tên trẻ 1–64 ký tự")
    child = Child(
        parent_id=current_user.id, name=name, birth_year=_clean_birth_year(payload.get("birth_year"))
    )
    db.add(child)
    db.commit()
    db.refresh(child)
    log_action(
        db,
        username=current_user.username,
        action="create_child",
        target=f"child:{child.id}",
        details={"birth_year": child.birth_year},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return _child_dict(child)


@router.get("/{child_id}")
def get_child(
    child_id: int,
    days: int = Query(7, ge=1, le=90),
    tz_offset_minutes: Optional[int] = Query(None, ge=-720, le=840),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Báo cáo đầy đủ của 1 trẻ (phụ huynh hoặc child-view của chính trẻ đó)."""
    get_child_for_user(db, current_user, child_id)
    return report_service.get_child_summary(db, child_id, days=days, tz_offset_minutes=tz_offset_minutes)


@router.patch("/{child_id}")
def update_child(
    child_id: int,
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    child = get_child_for_user(db, current_user, child_id, write=True)
    old = _child_dict(child)
    if "name" in payload:
        name = text_field(payload, "name").strip()
        if not (1 <= len(name) <= 64):
            raise HTTPException(status_code=400, detail="Tên trẻ 1–64 ký tự")
        child.name = name
    if "birth_year" in payload:
        child.birth_year = _clean_birth_year(payload.get("birth_year"))
    db.commit()
    new = _child_dict(child)
    log_action(
        db,
        username=current_user.username,
        action="update_child",
        target=f"child:{child.id}",
        details={
            "changes": {k: {"old": old[k], "new": new[k]} for k in ("name", "birth_year") if old[k] != new[k]}
        },
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return new


def _active_devices(db: Session, child: Child) -> list:
    return (
        db.query(Device)
        .filter(Device.child_id == child.id, Device.is_active.is_(True), Device.revoked_at.is_(None))
        .order_by(Device.id)
        .all()
    )


@router.post("/{child_id}/lock")
async def lock_all_devices(
    child_id: int,
    request: Request,
    grace_seconds: int = Query(REMOTE_LOCK_GRACE_SECONDS, ge=0, le=REMOTE_LOCK_GRACE_MAX_SECONDS),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Khóa MỌI máy của con bằng 1 lệnh (như "Family pause" của các app thương mại).

    Mỗi máy vẫn nhận lệnh riêng (WS < 5 giây, offline → hàng lệnh chờ) và có 1 dòng
    nhật ký riêng; phản hồi gộp số máy nhận ngay / đang offline.
    """
    from server.routers.devices import lock_device_command

    child = get_child_for_user(db, current_user, child_id, write=True)
    devices = _active_devices(db, child)
    if not devices:
        raise HTTPException(status_code=409, detail="Con chưa có máy nào được ghép")
    ip = get_client_ip(request)
    items = []
    for d in devices:
        res = await lock_device_command(db, d, current_user, grace_seconds, ip)
        items.append({"device_id": d.id, "hostname": d.hostname, **res})
    live = sum(1 for x in items if x["realtime_sent"])
    parts = []
    if live:
        parts.append(
            f"{live} máy nhận lệnh ngay"
            + (
                f", con được báo trước {grace_seconds} giây rồi máy khóa"
                if grace_seconds
                else ", đã khóa tức thì"
            )
        )
    if len(items) - live:
        parts.append(f"{len(items) - live} máy đang offline, sẽ khóa ngay khi kết nối lại")
    return {
        "ok": True,
        "child_id": child.id,
        "grace_seconds": grace_seconds,
        "devices": items,
        "sent": live,
        "queued": len(items) - live,
        "message": f"Đã gửi lệnh khóa {len(items)} máy của {child.name}: " + "; ".join(parts),
    }


@router.post("/{child_id}/unlock")
async def unlock_all_devices(
    child_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mở khóa mọi máy ĐANG khóa (hoặc đang đếm ngược) của con. Máy không khóa được bỏ qua."""
    from server.routers.devices import needs_unlock, unlock_device_command

    child = get_child_for_user(db, current_user, child_id, write=True)
    devices = _active_devices(db, child)
    targets = [d for d in devices if needs_unlock(db, d)]
    if not targets:
        raise HTTPException(status_code=409, detail="Không có máy nào của con đang bị khóa")
    ip = get_client_ip(request)
    items = []
    for d in targets:
        res = await unlock_device_command(db, d, current_user, ip)
        items.append({"device_id": d.id, "hostname": d.hostname, **res})
    live = sum(1 for x in items if x["realtime_sent"])
    msg = f"Đã mở khóa {len(items)} máy của {child.name}"
    if len(items) - live:
        msg += f" ({len(items) - live} máy offline sẽ mở khi kết nối lại)"
    return {
        "ok": True,
        "child_id": child.id,
        "devices": items,
        "skipped": [d.id for d in devices if d not in targets],
        "sent": live,
        "queued": len(items) - live,
        "message": msg,
    }


@router.post("/{child_id}/viewer")
def create_child_viewer(
    child_id: int,
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tạo tài khoản child-view (chỉ đọc) cho trẻ — NT5 minh bạch hai chiều."""
    child = get_child_for_user(db, current_user, child_id, write=True)
    username = text_field(payload, "username").strip()
    password = text_field(payload, "password")
    if not (3 <= len(username) <= 64):
        raise HTTPException(status_code=400, detail="Tên đăng nhập 3–64 ký tự")
    validate_password_strength(password)
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    viewer = User(
        username=username,
        password_hash=hash_password(password),
        full_name=child.name,
        role=ROLE_CHILD_VIEW,
        child_id=child.id,
        is_active=True,
    )
    db.add(viewer)
    db.commit()
    db.refresh(viewer)
    log_action(
        db,
        username=current_user.username,
        action="create_child_viewer",
        target=f"child:{child.id}",
        details={"viewer": username},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"id": viewer.id, "username": viewer.username, "role": viewer.role, "child_id": child.id}


@router.post("/{child_id}/delete-data")
async def delete_child_data(
    request: Request,
    response: Response,
    child_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """'Xóa toàn bộ dữ liệu của con tôi' (spec F3, BẮT BUỘC).

    Xóa ĐỒNG THỜI trên server (sự kiện, yêu cầu, thời lượng, luật, thiết
    bị, audit liên quan, hồ sơ trẻ) VÀ trong bộ đệm agent (lệnh WebSocket
    'delete_local_data'). Kiểm tra quyền sở hữu ở tầng truy vấn (chống IDOR).
    """
    child = get_child_for_user(db, current_user, child_id, write=True)
    device_ids = [d.id for d in db.query(Device.id).filter(Device.child_id == child.id).all()]

    # commit=False: flush; dòng audit 'delete_all_data' được ghi cùng transaction
    summary = retention_service.delete_child_data(db, child, commit=False)

    pushed = 0
    for did in device_ids:
        pushed += await send_delete_local_data(did, reason="Xóa toàn bộ dữ liệu của con tôi")

    log_action(
        db,
        username=current_user.username,
        action="delete_all_data",
        target=f"child:{child_id}",
        details={**summary, "ws_pushed": pushed, "device_ids": device_ids},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    await run_in_threadpool(retention_service.scrub_deleted_data, db)
    return {"ok": True, **summary, "ws_pushed": pushed}
