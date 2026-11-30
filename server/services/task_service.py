"""Nhiệm vụ thưởng giờ (spec F1 — CÓ THÌ TỐT).

Phụ huynh giao nhiệm vụ kèm số phút thưởng; con bấm "Con làm xong rồi" trên
biểu tượng khay → Request 'task_done'; phụ huynh duyệt → cộng phút cho
HÔM NAY (one-time, như 'xin thêm giờ' — policy_service.today_granted_minutes).
"""

from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from server.db.models import Device, Task

TASK_OPEN, TASK_SUBMITTED, TASK_DONE, TASK_CANCELLED = "open", "submitted", "done", "cancelled"
TASK_STATUSES = (TASK_OPEN, TASK_SUBMITTED, TASK_DONE, TASK_CANCELLED)
MAX_TITLE = 120
MAX_REWARD = 120
# Nhiệm vụ đã xong vẫn hiện cho con thêm 7 ngày rồi ẩn khỏi khay
SHOW_FINISHED_DAYS = 7


def clean_task_input(payload: dict) -> tuple:
    title = (payload.get("title") or "").strip()
    if not title:
        raise ValueError("Vui lòng nhập nội dung nhiệm vụ")
    if len(title) > MAX_TITLE:
        raise ValueError(f"Nội dung nhiệm vụ tối đa {MAX_TITLE} ký tự")
    try:
        reward = int(payload.get("reward_minutes", 15))
    except (TypeError, ValueError):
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
    rows = (
        db.query(Task)
        .filter(Task.child_id == device.child_id)
        .order_by(Task.created_at.desc())
        .limit(50)
        .all()
    )
    out = []
    for t in rows:
        if t.status == TASK_CANCELLED:
            continue
        if t.status in (TASK_OPEN, TASK_SUBMITTED) or (t.completed_at or t.created_at) >= since:
            out.append({"id": t.id, "title": t.title, "reward_minutes": t.reward_minutes, "status": t.status})
    return out[:20]


def get_task_for_device(db: Session, device: Device, task_id) -> Optional[Task]:
    """Chỉ nhiệm vụ của ĐÚNG trẻ sở hữu máy này (chống IDOR từ agent)."""
    try:
        task_id = int(task_id)
    except (TypeError, ValueError):
        return None
    return db.query(Task).filter(Task.id == task_id, Task.child_id == device.child_id).first()
