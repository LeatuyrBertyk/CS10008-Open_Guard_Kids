"""Service tổng hợp báo cáo cho dashboard (mô hình 1 phụ huynh : n trẻ : m thiết bị)."""

from datetime import datetime, timedelta
from typing import List, Optional

from sqlalchemy.orm import Session

from server.db.models import Child, Device, DeviceCommand
from server.services import event_service, policy_service

ONLINE_THRESHOLD_SECONDS = 150  # > 2 nhịp heartbeat 60s
# Sau khi máy NHẬN lệnh khóa: còn coi là "sắp khóa" thêm 120 giây ngoài thời
# gian đếm ngược, đủ để heartbeat kế tiếp báo is_locked về server
LOCK_PENDING_SLACK_SECONDS = 120


def is_device_active(device: Device) -> bool:
    """Máy còn ghép với OGK. Máy phụ huynh đã gỡ (thu hồi token) không còn hiện
    trong danh sách máy, nhưng lịch sử dùng máy của nó vẫn được giữ trong báo cáo."""
    return bool(device.is_active) and device.revoked_at is None


def is_online(device: Device) -> bool:
    return (
        bool(device.last_seen)
        and (datetime.utcnow() - device.last_seen).total_seconds() < ONLINE_THRESHOLD_SECONDS
    )


def agent_removed_at(db: Session, device: Device) -> Optional[datetime]:
    """Lúc bộ gỡ cài trên máy báo "OGK bị gỡ" (cảnh báo agent_uninstalled), nếu
    sau đó máy CHƯA kết nối lại (cài lại thì heartbeat mới hơn → không còn)."""
    from server.db.models import AuditLog
    from shared.constants import ALERT_AGENT_UNINSTALLED

    row = (
        db.query(AuditLog.timestamp)
        .filter(AuditLog.target == f"device:{device.id}", AuditLog.action == ALERT_AGENT_UNINSTALLED)
        .order_by(AuditLog.timestamp.desc())
        .first()
    )
    if row is None:
        return None
    ts = row[0]
    return ts if device.last_seen is None or ts >= device.last_seen else None


def lock_pending(db: Session, device: Device) -> bool:
    """Phụ huynh vừa bấm khóa nhưng máy chưa báo là đã khóa (đang đếm ngược,
    máy offline chưa nhận lệnh, hoặc chưa tới nhịp heartbeat kế tiếp).

    Dùng để bật nút "Hủy lệnh khóa" / cho phép mở khóa; máy không khóa và
    không có lệnh khóa chờ thì nút "Mở khóa" bị tắt (không gửi lệnh vô nghĩa).
    """
    if device.is_locked:
        return False
    last = (
        db.query(DeviceCommand)
        .filter(DeviceCommand.device_id == device.id, DeviceCommand.action.in_(("lock_now", "unlock")))
        .order_by(DeviceCommand.created_at.desc(), DeviceCommand.id.desc())
        .first()
    )
    if not last or last.action != "lock_now":
        return False
    if last.delivered_at is None:
        # Chưa được agent xác nhận (heartbeat kế tiếp) hoặc máy offline: lệnh còn
        # trong hàng đợi — hàng đợi giữ lệnh 7 ngày (devices.COMMAND_REDELIVER_DAYS)
        return datetime.utcnow() - last.created_at < timedelta(days=7)
    grace = int((last.payload or {}).get("grace_seconds") or 0)
    deadline = last.delivered_at + timedelta(seconds=grace + LOCK_PENDING_SLACK_SECONDS)
    return datetime.utcnow() < deadline


def _now_local() -> datetime:
    """Giờ của gia đình (cùng múi giờ server gửi cho agent qua heartbeat)."""
    return datetime.utcnow() + policy_service.local_utc_offset()


def _usage_today(db: Session, device: Device, now_local: datetime) -> int:
    """Số phút máy này đã dùng HÔM NAY (theo DailyUsage). Máy offline từ hôm qua
    → 0, không lấy nhầm số phút cuối của ngày cũ."""
    from server.db.models import DailyUsage

    today = now_local.date().isoformat()
    row = (
        db.query(DailyUsage.minutes)
        .filter(DailyUsage.device_id == device.id, DailyUsage.date == today)
        .first()
    )
    if row is not None:
        return int(row[0] or 0)
    if device.last_seen and (device.last_seen + policy_service.local_utc_offset()).date() == now_local.date():
        return int(device.last_usage_minutes or 0)
    return 0


def device_to_dict(db: Session, device: Device, with_policy: bool = False) -> dict:
    """Thông tin 1 máy. Hạn mức tính RIÊNG cho từng máy (U6, phương án a):
    quota_today / remaining_today là của chính máy này."""
    from shared.schedule import quota_for_day

    now_local = _now_local()
    policy = None
    if device.policy:
        policy = policy_service.effective_policy_dict(db, device.policy)
    usage = _usage_today(db, device, now_local)
    quota = quota_for_day(policy, now_local) if policy else None
    removed = agent_removed_at(db, device)
    out = {
        "id": device.id,
        "hostname": device.hostname,
        "os_version": device.os_version,
        "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        "is_online": is_online(device) and removed is None,
        # Phần mềm OGK đã bị gỡ khỏi máy (máy vẫn còn trong danh sách tới khi bố mẹ bấm "Gỡ")
        "agent_removed_at": removed.isoformat() if removed else None,
        "is_locked": bool(device.is_locked),
        "lock_pending": lock_pending(db, device),
        "usage_today": usage,
        "quota_today": quota,
        "remaining_today": max(0, quota - usage) if quota is not None else None,
        "is_active": bool(device.is_active),
    }
    if with_policy and policy:
        out["policy"] = policy
    return out


def today_focus(dev_dicts: List[dict]) -> Optional[dict]:
    """Máy cần chú ý hôm nay = máy GẦN HẾT hạn mức nhất (mỗi máy một hạn mức riêng).

    Thanh "Hôm nay" của thẻ con lấy theo máy này thay cho "tổng các máy / hạn
    mức máy đầu tiên" (hiện "vượt" sai khi con có 2 máy).
    """
    active = [d for d in dev_dicts if d.get("is_active", True)] or dev_dicts
    if not active:
        return None
    with_quota = [d for d in active if d.get("quota_today") is not None]
    if with_quota:
        d = min(with_quota, key=lambda x: (x["remaining_today"], -(x["usage_today"] or 0), x["id"]))
    else:
        d = max(active, key=lambda x: (x["usage_today"] or 0, -x["id"]))
    return {
        "device_id": d["id"],
        "hostname": d["hostname"],
        "usage": d["usage_today"] or 0,
        "quota": d.get("quota_today"),
        "multi": len(active) > 1,
    }


def get_child_summary(
    db: Session, child_id: int, days: int = 7, tz_offset_minutes: Optional[int] = None
) -> Optional[dict]:
    """Báo cáo đầy đủ cho 1 trẻ: mọi thiết bị + biểu đồ + top 10 + yêu cầu."""
    child = db.query(Child).filter(Child.id == child_id).first()
    if not child:
        return None

    devices = db.query(Device).filter(Device.child_id == child_id).order_by(Device.id).all()
    # Báo cáo + yêu cầu: mọi máy (kể cả máy đã gỡ) để không mất lịch sử;
    # danh sách máy / luật: chỉ máy còn ghép
    device_ids = [d.id for d in devices]
    report = event_service.build_report(
        db, child_id, days=days, tz_offset_minutes=tz_offset_minutes, device_ids=device_ids
    )
    dev_dicts = [device_to_dict(db, d, with_policy=True) for d in devices if is_device_active(d)]
    first = dev_dicts[0] if dev_dicts else None
    return {
        **report,
        "child_id": child.id,
        "child_name": child.name,
        "birth_year": child.birth_year,
        "devices": dev_dicts,
        # Tương thích ngược: thiết bị đầu tiên + policy của nó
        "device": first,
        "current_policy": first.get("policy") if first else None,
        "today_focus": today_focus(dev_dicts),
        "requests": event_service.recent_requests(db, device_ids),
    }


def get_all_children_summary(db: Session, parent_id: int) -> List[dict]:
    """Danh sách trẻ của 1 phụ huynh kèm các thiết bị (dashboard chính)."""
    children = db.query(Child).filter(Child.parent_id == parent_id).order_by(Child.id).all()
    results = []
    for child in children:
        devices = db.query(Device).filter(Device.child_id == child.id).order_by(Device.id).all()
        dev_dicts = [device_to_dict(db, d) for d in devices if is_device_active(d)]
        first = dev_dicts[0] if dev_dicts else None
        week = _week_usage(db, devices)  # biểu đồ 7 ngày: cả máy đã gỡ
        focus = today_focus(dev_dicts)
        results.append(
            {
                "child_id": child.id,
                "child_name": child.name,
                "birth_year": child.birth_year,
                "devices": dev_dicts,
                "device_count": len(dev_dicts),
                # Tương thích ngược (thiết bị đầu tiên)
                "device_id": first["id"] if first else None,
                "device_hostname": first["hostname"] if first else "Chưa đăng ký",
                "is_online": any(d["is_online"] for d in dev_dicts),
                "last_seen": first["last_seen"] if first else None,
                # Trang chủ: thanh "đã dùng / hạn mức hôm nay" theo máy gần hết giờ nhất
                # (U6: hạn mức tính riêng từng máy) + biểu đồ 7 ngày (tổng các máy)
                "usage_today": focus["usage"] if focus else 0,
                "quota_today": focus["quota"] if focus else None,
                "today_device": focus["hostname"] if focus and focus["multi"] else None,
                "usage_today_total": sum(d["usage_today"] or 0 for d in dev_dicts),
                "week": week,
                # Đường hạn mức trên biểu đồ tuần chỉ đúng khi con có 1 máy
                "week_quota": focus["quota"] if focus and not focus["multi"] else None,
            }
        )
    return results


def _week_usage(db: Session, devices: List[Device]) -> List[dict]:
    """7 ngày gần nhất [{date, minutes}], cộng mọi máy của con."""
    from sqlalchemy import func

    from server.db.models import DailyUsage

    today = _now_local().date()
    first = today - timedelta(days=6)
    per_day = {}
    ids = [d.id for d in devices]
    if ids:
        rows = (
            db.query(DailyUsage.date, func.sum(DailyUsage.minutes))
            .filter(DailyUsage.device_id.in_(ids), DailyUsage.date >= first.isoformat())
            .group_by(DailyUsage.date)
            .all()
        )
        per_day = {r[0]: int(r[1] or 0) for r in rows}
    week = [
        {
            "date": (first + timedelta(days=i)).isoformat(),
            "minutes": per_day.get((first + timedelta(days=i)).isoformat(), 0),
        }
        for i in range(7)
    ]
    return week
