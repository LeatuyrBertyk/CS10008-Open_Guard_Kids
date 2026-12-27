"""Dịch vụ lưu trữ dữ liệu (spec F3: thời hạn lưu trữ 90 ngày).

- purge_expired_data(): xóa sự kiện / audit cũ hơn DATA_RETENTION_DAYS, máy đã gỡ
  quá chừng ấy ngày và bản sao lưu cũ (chạy định kỳ + khi khởi động server).
- scrub_deleted_data(): sau khi xóa dữ liệu của trẻ, dọn dấu vết còn trong tệp .db.
- delete_child_data(): "Xóa toàn bộ dữ liệu của con tôi" - xóa đồng thời
  sự kiện, yêu cầu, audit, device (+ policy) của 1 trẻ trên SERVER.
  (Agent local được purge qua lệnh WebSocket 'delete_local_data'.)
"""

import logging
import re
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from sqlalchemy.orm import Session

from server.db.models import (
    AuditLog,
    Child,
    DailyUsage,
    Device,
    DeviceCommand,
    EnrollCode,
    Event,
    Policy,
    Request,
    Task,
    User,
    UserSession,
)
from shared.constants import DATA_RETENTION_DAYS

logger = logging.getLogger("ogk.server.retention")


# Bản sao nguyên tệp .db mà init_db tạo lúc nâng cấp: <tên>.<loại>-YYYYmmdd-HHMMSS.db
_BACKUP_SUFFIX = re.compile(r"\.(?:pre-autoinc|legacy)-(\d{8}-\d{6})\.db")


def _db_file(db: Session) -> Optional[Path]:
    """Tệp SQLite mà session này đang dùng (None nếu là DB trong RAM)."""
    name = db.get_bind().url.database
    return Path(name) if name and name != ":memory:" else None


def purge_db_backups(db: Session, older_than: Optional[datetime] = None) -> int:
    """Xóa bản sao lưu lúc nâng cấp: chúng chứa nguyên dữ liệu cũ của trẻ (F3).
    older_than: chỉ xóa bản tạo trước mốc này; None = xóa hết."""
    path = _db_file(db)
    if path is None or not path.parent.is_dir():
        return 0
    n = 0
    for f in path.parent.iterdir():
        m = _BACKUP_SUFFIX.fullmatch(f.name[len(path.stem) :]) if f.name.startswith(path.stem) else None
        if not m:
            continue
        try:
            if older_than and datetime.strptime(m.group(1), "%Y%m%d-%H%M%S") >= older_than:
                continue
            f.unlink()
            n += 1
        except (OSError, ValueError) as e:
            logger.warning(f"Không xóa được bản sao lưu {f.name}: {e}")
    return n


def scrub_deleted_data(db: Session) -> bool:
    """Xóa dòng trong SQLite chỉ đánh dấu "trống": nội dung còn trong tệp .db và tệp
    -wal. Dựng lại tệp (VACUUM), làm rỗng -wal và bỏ bản sao lưu, để "Xóa toàn bộ dữ
    liệu của con tôi" là xóa thật. Gọi SAU khi đã commit."""
    path = _db_file(db)
    if path is None:
        return True
    db.commit()  # nhả khóa đọc của chính session này
    purge_db_backups(db)
    try:
        conn = sqlite3.connect(str(path), timeout=10, isolation_level=None)
        try:
            conn.execute("VACUUM")
            busy = conn.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0]
        finally:
            conn.close()
    except sqlite3.Error as e:
        logger.warning(f"Chưa dọn được tệp cơ sở dữ liệu sau khi xóa: {e}")
        return False
    return not busy


def _purge_removed_devices(db: Session, cutoff: datetime) -> int:
    """Máy đã gỡ trước `cutoff`: mọi số liệu của nó đã hết hạn, bỏ nốt bản ghi máy và luật."""
    ids = [d.id for d in db.query(Device.id).filter(Device.is_active.is_(False), Device.revoked_at < cutoff)]
    if not ids:
        return 0
    for model in (Event, DailyUsage, DeviceCommand, Request, Policy):
        db.query(model).filter(model.device_id.in_(ids)).delete(synchronize_session=False)
    return db.query(Device).filter(Device.id.in_(ids)).delete(synchronize_session=False)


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

    events_deleted = db.query(Event).filter(Event.ts < cutoff).delete(synchronize_session=False)
    usage_deleted = (
        db.query(DailyUsage)
        .filter(DailyUsage.date < cutoff.date().isoformat())
        .delete(synchronize_session=False)
    )
    db.query(DeviceCommand).filter(DeviceCommand.created_at < cutoff).delete(synchronize_session=False)
    db.query(EnrollCode).filter(EnrollCode.expires_at < cutoff).delete(synchronize_session=False)
    # Phiên đăng nhập đã hết hạn/thu hồi > 1 ngày: không còn mục đích lưu
    db.query(UserSession).filter(UserSession.expires_at < datetime.utcnow() - timedelta(days=1)).delete(
        synchronize_session=False
    )
    audit_deleted = db.query(AuditLog).filter(AuditLog.timestamp < cutoff).delete(synchronize_session=False)
    # Nhiệm vụ đang chờ duyệt mà yêu cầu 'task_done' sắp bị xóa → trả về 'open'
    # để con báo lại được (không kẹt mãi ở trạng thái "đã gửi")
    old_req_ids = [r.id for r in db.query(Request.id).filter(Request.created_at < cutoff).all()]
    if old_req_ids:
        db.query(Task).filter(Task.status == "submitted", Task.request_id.in_(old_req_ids)).update(
            {"status": "open", "request_id": None, "submitted_at": None}, synchronize_session=False
        )
    requests_deleted = db.query(Request).filter(Request.created_at < cutoff).delete(synchronize_session=False)
    devices_deleted = _purge_removed_devices(db, cutoff)
    purge_db_backups(db, older_than=cutoff)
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
        "removed_devices_deleted": int(devices_deleted or 0),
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

    events_deleted = db.query(Event).filter(Event.child_id == child.id).delete(synchronize_session=False)
    db.query(DailyUsage).filter(DailyUsage.child_id == child.id).delete(synchronize_session=False)
    db.query(EnrollCode).filter(EnrollCode.child_id == child.id).delete(synchronize_session=False)
    db.query(Task).filter(Task.child_id == child.id).delete(synchronize_session=False)

    # Tài khoản child-view: xóa TRƯỚC những dòng còn trỏ khóa ngoại tới nó.
    # audit_log.user_id không có ON DELETE → nếu trẻ từng đăng nhập (dòng
    # 'login' mang user_id của trẻ) thì xóa user sẽ vi phạm khóa ngoại và cả
    # thao tác xóa bị hủy. Các dòng đó là hoạt động CỦA TRẺ (đăng nhập, IP)
    # nên thuộc phạm vi "toàn bộ dữ liệu của con" → xóa luôn.
    viewer_ids = [u.id for u in db.query(User.id).filter(User.child_id == child.id).all()]
    audit_deleted = 0
    if viewer_ids:
        audit_deleted += (
            db.query(AuditLog).filter(AuditLog.user_id.in_(viewer_ids)).delete(synchronize_session=False)
        )
        db.query(UserSession).filter(UserSession.user_id.in_(viewer_ids)).delete(synchronize_session=False)
    viewers_deleted = db.query(User).filter(User.child_id == child.id).delete(synchronize_session=False)
    requests_deleted = 0
    devices_deleted = 0

    if device_ids:
        events_deleted += (
            db.query(Event).filter(Event.device_id.in_(device_ids)).delete(synchronize_session=False)
        )
        db.query(DeviceCommand).filter(DeviceCommand.device_id.in_(device_ids)).delete(
            synchronize_session=False
        )
        requests_deleted = (
            db.query(Request).filter(Request.device_id.in_(device_ids)).delete(synchronize_session=False)
        )

        # Ghi nhận policy N trƯỚC khi xóa (để filter audit log chính xác)
        policy_rows = db.query(Policy.id).filter(Policy.device_id.in_(device_ids)).all()
        db.query(Policy).filter(Policy.device_id.in_(device_ids)).delete(synchronize_session=False)

        # Audit log: filter theo target 'device:N'/'policy:N' của devices trẻ này
        target_filters = [f"device:{did}" for did in device_ids]
        target_filters += [f"policy:{p[0]}" for p in policy_rows]
        audit_deleted += (
            db.query(AuditLog).filter(AuditLog.target.in_(target_filters)).delete(synchronize_session=False)
        )

        devices_deleted = db.query(Device).filter(Device.id.in_(device_ids)).delete(synchronize_session=False)

    # Audit gắn trực tiếp với hồ sơ trẻ (tạo hồ sơ, mã ghép đôi...)
    audit_deleted += (
        db.query(AuditLog).filter(AuditLog.target == f"child:{child.id}").delete(synchronize_session=False)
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
