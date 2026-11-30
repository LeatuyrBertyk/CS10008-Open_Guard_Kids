"""Phân quyền tập trung (spec F5: ba vai trò parent, child-view, admin).

"Bắt buộc kiểm tra quyền sở hữu ở tầng truy vấn để chống IDOR (không
chỉ ẩn nút trên giao diện)": mọi endpoint lấy Child/Device theo id đều
đi qua các hàm dưới đây.

- admin      : toàn quyền
- parent     : chỉ trẻ có parent_id = mình (đọc + ghi)
- child_view : CHỈ ĐỌC dữ liệu của đúng 1 trẻ được liên kết (User.child_id)
"""

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from server.db.models import Child, Device, User
from shared.constants import ROLE_ADMIN, ROLE_PARENT, ROLE_CHILD_VIEW


def _forbidden():
    return HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Không có quyền truy cập")


def require_role(user: User, *roles: str) -> None:
    if user.role not in roles:
        raise _forbidden()


def require_writer(user: User) -> None:
    """Chỉ parent/admin được thao tác ghi."""
    if user.role not in (ROLE_PARENT, ROLE_ADMIN):
        raise _forbidden()


def can_access_child(user: User, child: Child, write: bool = False) -> bool:
    if user.role == ROLE_ADMIN:
        return True
    if user.role == ROLE_PARENT:
        return child.parent_id == user.id
    if user.role == ROLE_CHILD_VIEW:
        return (not write) and getattr(user, "child_id", None) == child.id
    return False


def get_child_for_user(db: Session, user: User, child_id: int, write: bool = False) -> Child:
    child = db.query(Child).filter(Child.id == child_id).first()
    if not child:
        raise HTTPException(status_code=404, detail="Không tìm thấy hồ sơ trẻ")
    if not can_access_child(user, child, write=write):
        raise _forbidden()
    return child


def get_device_for_user(db: Session, user: User, device_id: int, write: bool = False) -> Device:
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        raise HTTPException(status_code=404, detail="Không tìm thấy thiết bị")
    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or not can_access_child(user, child, write=write):
        raise _forbidden()
    return device


def visible_child_ids(db: Session, user: User) -> list:
    """Các child_id mà user được xem (dùng để lọc danh sách)."""
    if user.role == ROLE_ADMIN:
        return [c.id for c in db.query(Child.id).all()]
    if user.role == ROLE_PARENT:
        return [c.id for c in db.query(Child.id).filter(Child.parent_id == user.id).all()]
    if user.role == ROLE_CHILD_VIEW and getattr(user, "child_id", None):
        return [user.child_id]
    return []
