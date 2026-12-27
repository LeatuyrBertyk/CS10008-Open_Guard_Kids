"""Phân quyền tập trung (spec F5: ba vai trò parent, child-view, admin).

"Bắt buộc kiểm tra quyền sở hữu ở tầng truy vấn để chống IDOR (không
chỉ ẩn nút trên giao diện)": mọi endpoint lấy Child/Device theo id đều
đi qua các hàm dưới đây. Điều kiện chủ sở hữu nằm NGAY trong câu SELECT: bản ghi của
người khác không bao giờ được nạp lên, và trả 404 y như id không có thật — trả 403 sẽ
cho người ngoài dò được id nào tồn tại.

- admin      : toàn quyền
- parent     : chỉ trẻ có parent_id = mình (đọc + ghi)
- child_view : CHỈ ĐỌC dữ liệu của đúng 1 trẻ được liên kết (User.child_id)
"""

from fastapi import HTTPException, status
from sqlalchemy import false, true
from sqlalchemy.orm import Session

from server.db.models import Child, Device, Request, Task, User
from shared.constants import ROLE_ADMIN, ROLE_CHILD_VIEW, ROLE_PARENT


def _forbidden():
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập")


def require_writer(user: User) -> None:
    """Chỉ parent/admin được thao tác ghi."""
    if user.role not in (ROLE_PARENT, ROLE_ADMIN):
        raise _forbidden()


def _owned_by(user: User):
    """Điều kiện SQL "trẻ này thuộc quyền của user" (dùng trong mọi câu truy vấn theo id)."""
    if user.role == ROLE_ADMIN:
        return true()
    if user.role == ROLE_PARENT:
        return Child.parent_id == user.id
    if user.role == ROLE_CHILD_VIEW and getattr(user, "child_id", None):
        return Child.id == user.child_id
    return false()


def _one_or_404(query, user: User, write: bool, missing: str):
    if write:
        require_writer(user)  # child-view chỉ đọc: 403 theo VAI TRÒ, chưa hỏi tới id
    row = query.filter(_owned_by(user)).first()
    if row is None:
        raise HTTPException(status_code=404, detail=missing)
    return row


def get_child_for_user(db: Session, user: User, child_id: int, write: bool = False) -> Child:
    return _one_or_404(db.query(Child).filter(Child.id == child_id), user, write, "Không tìm thấy hồ sơ trẻ")


def get_device_for_user(db: Session, user: User, device_id: int, write: bool = False) -> Device:
    return _one_or_404(
        db.query(Device).join(Child, Device.child_id == Child.id).filter(Device.id == device_id),
        user,
        write,
        "Không tìm thấy thiết bị",
    )


def get_request_for_user(db: Session, user: User, request_id: int, write: bool = False) -> Request:
    return _one_or_404(
        db.query(Request)
        .join(Device, Request.device_id == Device.id)
        .join(Child, Device.child_id == Child.id)
        .filter(Request.id == request_id),
        user,
        write,
        "Không tìm thấy yêu cầu",
    )


def get_task_for_user(db: Session, user: User, task_id: int, write: bool = False) -> Task:
    return _one_or_404(
        db.query(Task).join(Child, Task.child_id == Child.id).filter(Task.id == task_id),
        user,
        write,
        "Không tìm thấy nhiệm vụ",
    )


def visible_child_ids(db: Session, user: User) -> list:
    """Các child_id mà user được xem (dùng để lọc danh sách)."""
    if user.role == ROLE_ADMIN:
        return [c.id for c in db.query(Child.id).all()]
    if user.role == ROLE_PARENT:
        return [c.id for c in db.query(Child.id).filter(Child.parent_id == user.id).all()]
    if user.role == ROLE_CHILD_VIEW and getattr(user, "child_id", None):
        return [user.child_id]
    return []
