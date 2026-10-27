"""Service ghi nhật ký kiểm toán (Audit Log)."""

from typing import Optional
from sqlalchemy import or_
from sqlalchemy.orm import Session

from server.db.models import AuditLog, Device, Policy, Child, User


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
    return (
        db.query(AuditLog)
        .order_by(AuditLog.timestamp.desc())
        .limit(limit)
        .all()
    )


def get_logs_for_child(
    db: Session,
    child_id: int,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[AuditLog], int]:
    """Lấy audit log liên quan tới 1 trẻ (NT5: con xem được nhật ký thay đổi luật).

    Liên quan = action ảnh hưởng tới device của trẻ hoặc policy của device đó.
    Trong DB:
    - target = 'device:N' khi action liên quan device N
    - target = 'policy:N' khi action liên quan policy N

    Returns:
        (list_logs, total_count)
    """
    # Lấy tất cả device_id của trẻ
    device_ids = [
        d.id for d in db.query(Device.id).filter(Device.child_id == child_id).all()
    ]
    if not device_ids:
        return [], 0

    # Lấy policy_id tương ứng
    policy_ids = [
        p.id for p in db.query(Policy.id).filter(Policy.device_id.in_(device_ids)).all()
    ]

    # Build filter: target = 'device:X' hoặc 'policy:Y'
    target_filters = [AuditLog.target == f"device:{did}" for did in device_ids]
    target_filters += [AuditLog.target == f"policy:{pid}" for pid in policy_ids]

    if not target_filters:
        return [], 0

    query = db.query(AuditLog).filter(or_(*target_filters))
    total = query.count()
    offset = (page - 1) * page_size
    logs = (
        query
        .order_by(AuditLog.timestamp.desc())
        .offset(offset)
        .limit(page_size)
        .all()
    )
    return logs, total


def get_logs_for_parent(
    db: Session,
    parent: User,
    page: int = 1,
    page_size: int = 50,
) -> tuple[list[AuditLog], int]:
    """Lấy audit log thuộc về PHỤ HUYNH này (audit #16, chống IDOR spec F5).

    Phụ huynh (role='parent') chỉ thấy log liên quan tới thiết bị / chính sách
    của RIÊNG mình (device:child_id của họ). Admin thấy tất cả (bypass).

    Cách làm: lấy device_ids của children phụ huynh → policy_ids → filter
    AuditLog.target theo 'device:X'/'policy:Y' (giống get_logs_for_child).
    """
    # Admin: thấy mọi log
    if parent.role == "admin":
        total = db.query(AuditLog).count()
        logs = (
            db.query(AuditLog)
            .order_by(AuditLog.timestamp.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
            .all()
        )
        return logs, total

    # Parent: chỉ log của devices/policies thuộc children của mình
    child_ids = [c.id for c in db.query(Child.id).filter(Child.parent_id == parent.id).all()]
    if not child_ids:
        return [], 0

    device_ids = [
        d.id
        for d in db.query(Device.id).filter(Device.child_id.in_(child_ids)).all()
    ]
    if not device_ids:
        # Chưa có device → không có log nào (target device/policy)
        return [], 0

    policy_ids = [
        p.id for p in db.query(Policy.id).filter(Policy.device_id.in_(device_ids)).all()
    ]

    target_filters = [AuditLog.target == f"device:{did}" for did in device_ids]
    target_filters += [AuditLog.target == f"policy:{pid}" for pid in policy_ids]
    if not target_filters:
        return [], 0

    query = db.query(AuditLog).filter(or_(*target_filters))
    total = query.count()
    logs = (
        query
        .order_by(AuditLog.timestamp.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return logs, total
