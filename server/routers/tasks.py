"""Nhiệm vụ thưởng giờ (spec F1 — CÓ THÌ TỐT). Mọi thay đổi có audit (F4, NT5)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from server.auth import get_client_ip, get_current_user
from server.db.models import Device, Task, User
from server.db.models import Request as RequestModel
from server.db.session import get_db
from server.permissions import get_child_for_user, get_task_for_user
from server.services import notice_service, task_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_notify

router = APIRouter(tags=["tasks"])


@router.get("/api/children/{child_id}/tasks")
def list_tasks(child_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    child = get_child_for_user(db, current_user, child_id)  # child-view xem được (NT5)
    return {"items": [task_service.task_to_dict(t) for t in task_service.tasks_for_child(db, child.id)]}


@router.post("/api/children/{child_id}/tasks")
async def create_task(
    child_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    child = get_child_for_user(db, current_user, child_id, write=True)
    try:
        title, reward = task_service.clean_task_input(payload)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    t = Task(
        child_id=child.id,
        title=title,
        reward_minutes=reward,
        status=task_service.TASK_OPEN,
        created_by_user_id=current_user.id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    log_action(
        db,
        username=current_user.username,
        action="create_task",
        target=f"child:{child.id}",
        details={"task_id": t.id, "title": title, "reward_minutes": reward},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    # Danh sách trước, thông báo sau: trẻ bấm thông báo mở tab Nhiệm vụ là thấy ngay
    await task_service.push_tasks_to_devices(db, child.id)
    for d in db.query(Device).filter(Device.child_id == child.id, Device.is_active.is_(True)).all():
        await send_notify(
            d.id,
            "Bố mẹ giao nhiệm vụ mới",
            f"{title} — làm xong được thưởng {reward} phút. Mở bảng thông tin để xem.",
        )
    return task_service.task_to_dict(t)


@router.delete("/api/tasks/{task_id}")
async def cancel_task(
    task_id: int,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    t = get_task_for_user(db, current_user, task_id, write=True)  # chống IDOR
    if t.status == task_service.TASK_DONE:
        raise HTTPException(status_code=400, detail="Nhiệm vụ đã hoàn thành, không hủy được")
    old = t.status
    t.status = task_service.TASK_CANCELLED
    t.completed_at = datetime.utcnow()
    # Con đã báo xong mà bố mẹ hủy: đóng luôn yêu cầu đang chờ và trả lời con (NT3),
    # nếu không bố mẹ vẫn duyệt được và cộng phút cho nhiệm vụ đã hủy
    pending = (
        db.query(RequestModel)
        .filter(RequestModel.id == t.request_id, RequestModel.status == "pending")
        .first()
        if t.request_id
        else None
    )
    if pending is not None:
        pending.status = "rejected"
        pending.parent_response = "Bố mẹ đã hủy nhiệm vụ này."
        pending.responded_at = datetime.utcnow()
        pending.responded_by_user_id = current_user.id
        pending.grant_minutes = 0
    db.commit()
    log_action(
        db,
        username=current_user.username,
        action="cancel_task",
        target=f"child:{t.child_id}",
        details={"task_id": t.id, "old_status": old},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    await task_service.push_tasks_to_devices(db, t.child_id)
    if pending is not None:
        title, message = "Bố mẹ đã hủy nhiệm vụ", f"{t.title}: nhiệm vụ này không cần làm nữa."
        notice_service.store(db, pending, title, message)
        await send_notify(pending.device_id, title, message, notice_id=pending.id)
    return task_service.task_to_dict(t)
