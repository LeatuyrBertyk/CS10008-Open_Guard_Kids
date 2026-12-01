"""Service ghi nhật ký kiểm toán (Audit Log)."""

from typing import Optional

from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from server.db.models import AuditLog, Child, Device, Policy, User


def log_action(
    db: Session,
    username: str,
    action: str,
    target: Optional[str] = None,
    details: Optional[dict] = None,
    ip_address: Optional[str] = None,
    user_id: Optional[int] = None,
) -> AuditLog:
    """Ghi 1 dòng audit log."""
    entry = AuditLog(
        user_id=user_id,
        username=username,
        action=action,
        target=target,
        details=details,
        ip_address=ip_address,
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry


def get_recent_logs(db: Session, limit: int = 100) -> list[AuditLog]:
    """Lấy các log gần đây nhất (cho admin/parent)."""
    return db.query(AuditLog).order_by(AuditLog.timestamp.desc()).limit(limit).all()


def _scope_for_children(db: Session, child_ids: list):
    """Điều kiện lọc audit của các trẻ: target child:N / device:N / policy:N.

    Mỗi target chỉ tính từ lúc đối tượng được TẠO: DB cũ (trước AUTOINCREMENT)
    có thể đã cấp lại id của hồ sơ/máy bị xóa, khi đó các dòng cũ cùng target
    (vd "xóa toàn bộ dữ liệu" child:2 của hồ sơ trước) không được lộ sang hồ sơ
    mới — kể cả khi hồ sơ cũ thuộc phụ huynh khác. None = không có gì để xem.
    """
    if not child_ids:
        return None
    conds = []
    for c in db.query(Child.id, Child.created_at).filter(Child.id.in_(child_ids)).all():
        conds.append(and_(AuditLog.target == f"child:{c.id}", AuditLog.timestamp >= c.created_at))
    devices = db.query(Device.id, Device.created_at).filter(Device.child_id.in_(child_ids)).all()
    for d in devices:
        targets = [f"device:{d.id}"] + [
            f"policy:{p.id}" for p in db.query(Policy.id).filter(Policy.device_id == d.id).all()
        ]
        conds.append(and_(AuditLog.target.in_(targets), AuditLog.timestamp >= d.created_at))
    return or_(*conds) if conds else None


def _paginate(query, page: int, page_size: int):
    total = query.count()
    logs = (
        query.order_by(AuditLog.timestamp.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return logs, total


def get_logs_for_child(
    db: Session,
    child_id: int,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[AuditLog], int]:
    """Nhật ký liên quan tới 1 trẻ (NT5: trẻ xem được nhật ký thay đổi luật).

    Gồm mọi dòng có target child:N / device:N / policy:N của trẻ: đổi
    luật (kèm giá trị cũ-mới), khóa/mở khóa, cộng giờ, cảnh báo agent...
    """
    scope = _scope_for_children(db, [child_id])
    if scope is None:
        return [], 0
    return _paginate(db.query(AuditLog).filter(scope), page, page_size)


def get_logs_for_parent(
    db: Session,
    parent: User,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[AuditLog], int]:
    """Nhật ký của PHỤ HUYNH (audit #16, chống IDOR spec F5).

    - admin: mọi dòng
    - parent: dòng liên quan tới trẻ/thiết bị/luật của mình + hành động
      của chính mình (đăng nhập, đăng xuất...)
    - child_view: như get_logs_for_child
    """
    if parent.role == "admin":
        return _paginate(db.query(AuditLog), page, page_size)
    if parent.role == "child_view":
        if not parent.child_id:
            return [], 0
        return get_logs_for_child(db, parent.child_id, page, page_size)

    child_ids = [c.id for c in db.query(Child.id).filter(Child.parent_id == parent.id).all()]
    scope = _scope_for_children(db, child_ids)
    cond = AuditLog.user_id == parent.id
    if scope is not None:
        cond = or_(cond, scope)
    return _paginate(db.query(AuditLog).filter(cond), page, page_size)
