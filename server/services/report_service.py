"""Service tổng hợp báo cáo cho dashboard (mô hình 1 phụ huynh : n trẻ : m thiết bị)."""

from datetime import datetime
from typing import List, Optional

from sqlalchemy.orm import Session

from server.db.models import Child, Device
from server.services import event_service, policy_service

ONLINE_THRESHOLD_SECONDS = 150  # > 2 nhịp heartbeat 60s


def is_online(device: Device) -> bool:
    return (
        bool(device.last_seen)
        and (datetime.utcnow() - device.last_seen).total_seconds() < ONLINE_THRESHOLD_SECONDS
    )


def device_to_dict(db: Session, device: Device, with_policy: bool = False) -> dict:
    out = {
        "id": device.id,
        "hostname": device.hostname,
        "os_version": device.os_version,
        "last_seen": device.last_seen.isoformat() if device.last_seen else None,
        "is_online": is_online(device),
        "is_locked": bool(device.is_locked),
        "usage_today": device.last_usage_minutes,
        "is_active": bool(device.is_active),
    }
    if with_policy and device.policy:
        granted = policy_service.today_granted_minutes(db, device.id)
        out["policy"] = policy_service.policy_to_dict(device.policy, extra_minutes=granted)
    return out


def get_child_summary(
    db: Session, child_id: int, days: int = 7, tz_offset_minutes: int = 0
) -> Optional[dict]:
    """Báo cáo đầy đủ cho 1 trẻ: mọi thiết bị + biểu đồ + top 10 + yêu cầu."""
    child = db.query(Child).filter(Child.id == child_id).first()
    if not child:
        return None

    devices = db.query(Device).filter(Device.child_id == child_id).order_by(Device.id).all()
    device_ids = [d.id for d in devices]
    report = event_service.build_report(
        db, child_id, days=days, tz_offset_minutes=tz_offset_minutes, device_ids=device_ids
    )
    dev_dicts = [device_to_dict(db, d, with_policy=True) for d in devices]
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
        "requests": event_service.recent_requests(db, device_ids),
    }


def get_all_children_summary(db: Session, parent_id: int) -> List[dict]:
    """Danh sách trẻ của 1 phụ huynh kèm các thiết bị (dashboard chính)."""
    children = db.query(Child).filter(Child.parent_id == parent_id).order_by(Child.id).all()
    results = []
    for child in children:
        devices = db.query(Device).filter(Device.child_id == child.id).order_by(Device.id).all()
        dev_dicts = [device_to_dict(db, d) for d in devices]
        first = dev_dicts[0] if dev_dicts else None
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
                "usage_today": sum(d["usage_today"] or 0 for d in dev_dicts),
            }
        )
    return results
