"""Dịch vụ lưu trữ dữ liệu (spec F3: thời hạn lưu trữ 90 ngày).

- purge_expired_data(): xóa sự kiện / audit cũ hơn DATA_RETENTION_DAYS
  (chạy định kỳ + khi khởi động server).
- delete_child_data(): "Xóa toàn bộ dữ liệu của con tôi" - xóa đồng thời
  sự kiện, yêu cầu, audit, device (+ policy) của 1 trẻ trên SERVER.
  (Agent local được purge qua lệnh WebSocket 'delete_local_data'.)
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, Any

from sqlalchemy.orm import Session

from server.db.models import (
    Event, AuditLog, Request, Device, Policy, Child, DailyUsage, DeviceCommand,
    EnrollCode, User, UserSession,
)
from shared.constants import DATA_RETENTION_DAYS

logger = logging.getLogger("ogk.server.retention")


def purge_expired_data(
    db: Session,
    retention_days: int = DATA_RETENTION_DAYS,
    commit: bool = True,
) -> Dict[str, int]:
    """Xóa dữ liệu cũ hơn thời hạn lưu trữ (spec F3: 90 ngày).

    Args:
        db: SQLAlchemy session.
        retention_days: số ngày lưu giữ (mặc định 90).
        commit: True = tự commit (tác vụ định kỳ chạy trên session riêng).
            False = chỉ flush — caller tự commit trong transaction chung
            (vd endpoint /api/events/purge, để log_action cùng 1 transaction).

    Returns:
        Số dòng đã xóa theo từng bảng.
    """
    cutoff = datetime.utcnow() - timedelta(days=retention_days)

    events_deleted = (
        db.query(Event).filter(Event.ts < cutoff).delete(synchronize_session=False)
    )
    usage_deleted = (
        db.query(DailyUsage).filter(DailyUsage.date < cutoff.date().isoformat())
        .delete(synchronize_session=False)
    )
    db.query(DeviceCommand).filter(DeviceCommand.created_at < cutoff).delete(synchronize_session=False)
    db.query(EnrollCode).filter(EnrollCode.expires_at < cutoff).delete(synchronize_session=False)
    # Phiên đăng nhập đã hết hạn/thu hồi > 1 ngày: không còn mục đích lưu
    db.query(UserSession).filter(
        UserSession.expires_at < datetime.utcnow() - timedelta(days=1)
    ).delete(synchronize_session=False)
    audit_deleted = (
        db.query(AuditLog).filter(AuditLog.timestamp < cutoff).delete(synchronize_session=False)
    )
    requests_deleted = (
        db.query(Request).filter(Request.created_at < cutoff).delete(synchronize_session=False)
    )
    if commit:
        db.commit()
    else:
        db.flush()

    summary = {
        "cutoff": cutoff.isoformat(),
        "retention_days": retention_days,
        "events_deleted": int(events_deleted or 0),
        "audit_logs_deleted": int(audit_deleted or 0),
        "requests_deleted": int(requests_deleted or 0),
        "daily_usage_deleted": int(usage_deleted or 0),
    }
    logger.info(f"Purge retention: {summary}")
    return summary


def delete_child_data(db: Session, child: Child, commit: bool = True) -> Dict[str, Any]:
    """Xóa TOÀN BỘ dữ liệu của 1 trẻ trên server (spec F3).

    Xóa: Event, DailyUsage, DeviceCommand, EnrollCode, tài khoản child-view,
    Request, Policy, Device, AuditLog (theo user_id + target
    'device:N'/'policy:N' thuộc các device của trẻ), rồi xóa chính Child.

    Args:
        commit: True = tự commit (tác vụ chạy độc lập).
            False = chỉ flush — caller commit trong transaction chung
            (endpoint ghi thêm dòng audit 'delete_all_data' rồi commit 1 lần).

    Returns:
        Số dòng đã xóa theo từng bảng.
    """
    device_ids = [d.id for d in db.query(Device.id).filter(Device.child_id == child.id).all()]

    events_deleted = (
        db.query(Event).filter(Event.child_id == child.id).delete(synchronize_session=False)
    )
    db.query(DailyUsage).filter(DailyUsage.child_id == child.id).delete(synchronize_session=False)
    db.query(EnrollCode).filter(EnrollCode.child_id == child.id).delete(synchronize_session=False)
    viewers_deleted = (
        db.query(User).filter(User.child_id == child.id).delete(synchronize_session=False)
    )
    requests_deleted = 0
    audit_deleted = 0
    devices_deleted = 0

    if device_ids:
        events_deleted += (
            db.query(Event).filter(Event.device_id.in_(device_ids)).delete(synchronize_session=False)
        )
        db.query(DeviceCommand).filter(DeviceCommand.device_id.in_(device_ids)).delete(
            synchronize_session=False)
        requests_deleted = (
            db.query(Request).filter(Request.device_id.in_(device_ids)).delete(synchronize_session=False)
        )

        # Ghi nhận policy N trƯỚC khi xóa (để filter audit log chính xác)
        policy_rows = db.query(Policy.id).filter(Policy.device_id.in_(device_ids)).all()
        db.query(Policy).filter(Policy.device_id.in_(device_ids)).delete(synchronize_session=False)

        # Audit log: filter theo target 'device:N'/'policy:N' của devices trẻ này
        target_filters = [f"device:{did}" for did in device_ids]
        target_filters += [f"policy:{p[0]}" for p in policy_rows]
        audit_deleted = (
            db.query(AuditLog)
            .filter(AuditLog.target.in_(target_filters))
            .delete(synchronize_session=False)
        )

        devices_deleted = (
            db.query(Device).filter(Device.id.in_(device_ids)).delete(synchronize_session=False)
        )

    # Audit gắn trực tiếp với hồ sơ trẻ (tạo hồ sơ, mã ghép đôi...)
    audit_deleted += (
        db.query(AuditLog).filter(AuditLog.target == f"child:{child.id}")
        .delete(synchronize_session=False)
    )

    # Xóa chính hồ sơ trẻ (chưa commit — caller commit sau khi log audit)
    db.delete(child)
    db.flush()

    summary = {
        # KHÔNG đưa tên trẻ vào kết quả (dòng audit 'delete_all_data' còn lại
        # sau khi xóa không được chứa dữ liệu cá nhân của trẻ)
        "child_id": child.id,
        "events_deleted": int(events_deleted or 0),
        "requests_deleted": int(requests_deleted or 0),
        "audit_logs_deleted": int(audit_deleted or 0),
        "devices_deleted": int(devices_deleted or 0),
        "viewer_accounts_deleted": int(viewers_deleted or 0),
    }
    logger.warning(f"Xóa toàn bộ dữ liệu trẻ #{summary['child_id']}: {summary}")
    return summary
