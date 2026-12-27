"""Nhiệm vụ thưởng giờ (spec F1 — CÓ THÌ TỐT).

Phụ huynh giao nhiệm vụ kèm số phút thưởng; con bấm "Con làm xong rồi" trên
biểu tượng khay → Request 'task_done'; phụ huynh duyệt → cộng phút cho
HÔM NAY (one-time, như 'xin thêm giờ' — policy_service.today_granted_minutes).
"""

from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from server.db.models import Device, Task
from server.validation import clean_text

TASK_OPEN, TASK_SUBMITTED, TASK_DONE, TASK_CANCELLED = "open", "submitted", "done", "cancelled"
MAX_TITLE = 120
MAX_REWARD = 120
# Nhiệm vụ đã xong vẫn hiện cho con thêm 7 ngày rồi ẩn khỏi khay
SHOW_FINISHED_DAYS = 7
MAX_SENT = 50  # số nhiệm vụ gửi cho máy con mỗi lần, việc đang giao xếp trước


def clean_task_input(payload: dict) -> tuple:
    title = payload.get("title") or ""
    if not isinstance(title, str):
        raise ValueError("Nội dung nhiệm vụ phải là chữ")
    title = clean_text(title).strip()
    if not title:
        raise ValueError("Vui lòng nhập nội dung nhiệm vụ")
    if len(title) > MAX_TITLE:
        raise ValueError(f"Nội dung nhiệm vụ tối đa {MAX_TITLE} ký tự")
    try:
        reward = int(payload.get("reward_minutes", 15))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Số phút thưởng phải là số")
    if reward < 1 or reward > MAX_REWARD:
        raise ValueError(f"Số phút thưởng phải trong khoảng 1–{MAX_REWARD}")
    return title, reward


def task_to_dict(t: Task) -> dict:
    return {
        "id": t.id,
        "child_id": t.child_id,
        "title": t.title,
        "reward_minutes": t.reward_minutes,
        "status": t.status,
        "created_at": t.created_at.isoformat() if t.created_at else None,
        "submitted_at": t.submitted_at.isoformat() if t.submitted_at else None,
        "completed_at": t.completed_at.isoformat() if t.completed_at else None,
    }


def tasks_for_child(db: Session, child_id: int) -> List[Task]:
    return db.query(Task).filter(Task.child_id == child_id).order_by(Task.created_at.desc()).limit(100).all()


def tasks_for_device(db: Session, device: Device) -> List[dict]:
    """Danh sách gửi cho agent (heartbeat): việc đang giao + việc xong gần đây."""
    since = datetime.utcnow() - timedelta(days=SHOW_FINISHED_DAYS)
    active = Task.status.in_((TASK_OPEN, TASK_SUBMITTED))
    # Lọc trước, giới hạn sau: việc còn đang giao không bị nhiều việc mới hơn đẩy ra ngoài
    rows = (
        db.query(Task)
        .filter(
            Task.child_id == device.child_id,
            Task.status != TASK_CANCELLED,
            or_(active, func.coalesce(Task.completed_at, Task.created_at) >= since),
        )
        .order_by(active.desc(), Task.created_at.desc())
        .limit(MAX_SENT)
        .all()
    )
    return [
        {"id": t.id, "title": t.title, "reward_minutes": t.reward_minutes, "status": t.status} for t in rows
    ]


async def push_tasks_to_devices(db: Session, child_id: int) -> int:
    """Đẩy danh sách nhiệm vụ qua WS tới mọi máy đang online của trẻ. Trả số máy nhận."""
    from server.services.ws_manager import send_tasks

    sent = 0
    for d in db.query(Device).filter(Device.child_id == child_id, Device.is_active.is_(True)).all():
        try:
            sent += 1 if await send_tasks(d.id, tasks_for_device(db, d)) else 0
        except Exception:
            pass  # máy offline / lỗi WS: heartbeat sẽ mang danh sách tới
    return sent


def get_task_for_device(db: Session, device: Device, task_id) -> Optional[Task]:
    """Chỉ nhiệm vụ của ĐÚNG trẻ sở hữu máy này (chống IDOR từ agent)."""
    try:
        task_id = int(task_id)
    except (TypeError, ValueError):
        return None
    return db.query(Task).filter(Task.id == task_id, Task.child_id == device.child_id).first()
