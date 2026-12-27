"""Yêu cầu của con mà bố mẹ chưa trả lời kịp (N2, NT3 "có phản hồi").

Không để yêu cầu treo "đang chờ" mãi:
- xin thêm giờ / xin mở khóa: hết hạn khi sang ngày mới (giờ địa phương),
  vì phút cộng thêm chỉ có hiệu lực trong ngày;
- báo chặn nhầm / báo xong nhiệm vụ: hết hạn sau 7 ngày;
- máy gửi yêu cầu đã bị gỡ khỏi OGK: hết hạn ngay, vì không còn máy nào nhận câu trả lời.

Hết hạn = trạng thái "expired" + lời nhắn hiện trên máy con (giao theo đường của câu
trả lời, xem notice_service). Nhiệm vụ đang chờ duyệt được mở lại để con gửi lại. Chạy
"lười" mỗi khi máy con gửi heartbeat, danh sách yêu cầu được mở hoặc phụ huynh trả lời,
và trong vòng dọn dữ liệu định kỳ.
"""

from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from server.db.models import Device
from server.db.models import Request as RequestModel
from shared.constants import (
    REQUEST_DAY_BOUND_TYPES,
    REQUEST_EXPIRED,
    REQUEST_MAX_PENDING_DAYS,
    REQUEST_PENDING,
)

EXPIRED_MESSAGE = "Bố mẹ chưa trả lời kịp. Nếu con vẫn cần, con gửi lại yêu cầu nhé."
DEVICE_REMOVED_MESSAGE = "Máy đã gỡ khỏi OGK trước khi bố mẹ trả lời, nên yêu cầu này không còn hiệu lực."
_NOTICE_TITLES = {
    "extra_time": "Yêu cầu xin thêm giờ đã hết hạn",
    "unlock": "Yêu cầu mở khóa đã hết hạn",
    "report_false_block": "Báo chặn nhầm đã hết hạn",
    "task_done": "Báo xong nhiệm vụ đã hết hạn",
}


def expire_stale_requests(db: Session, now: Optional[datetime] = None, commit: bool = True) -> int:
    """Đánh dấu hết hạn các yêu cầu quá hạn. now: UTC (naive). Trả số yêu cầu đã đổi."""
    from server.services import policy_service, task_service

    now = now or datetime.utcnow()
    offset = policy_service.local_utc_offset(now)
    local_midnight = (now + offset).replace(hour=0, minute=0, second=0, microsecond=0)
    day_start_utc = local_midnight - offset
    long_cutoff = now - timedelta(days=REQUEST_MAX_PENDING_DAYS)
    removed = select(Device.id).where(or_(Device.is_active.is_(False), Device.revoked_at.isnot(None)))

    stale = (
        db.query(RequestModel)
        .filter(
            RequestModel.status == REQUEST_PENDING,
            or_(
                and_(
                    RequestModel.request_type.in_(REQUEST_DAY_BOUND_TYPES),
                    RequestModel.created_at < day_start_utc,
                ),
                RequestModel.created_at < long_cutoff,
                RequestModel.device_id.in_(removed),
            ),
        )
        .all()
    )
    for req in stale:
        gone = req.device is not None and (not req.device.is_active or req.device.revoked_at is not None)
        message = DEVICE_REMOVED_MESSAGE if gone else EXPIRED_MESSAGE
        req.status = REQUEST_EXPIRED
        req.responded_at = now
        req.parent_response = message
        req.grant_minutes = 0
        req.child_notice = {
            "title": _NOTICE_TITLES.get(req.request_type, "Yêu cầu đã hết hạn"),
            "message": message,
        }
        if req.request_type == "task_done" and isinstance(req.context, dict) and req.device is not None:
            task = task_service.get_task_for_device(db, req.device, req.context.get("task_id"))
            if task and task.status == task_service.TASK_SUBMITTED:
                task.status = task_service.TASK_OPEN
    if stale:
        if commit:
            db.commit()
        else:
            db.flush()
    return len(stale)
