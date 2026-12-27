"""Câu trả lời của bố mẹ gửi tới máy con — giao ÍT NHẤT MỘT LẦN (NT3).

Trước đây câu trả lời chỉ đi qua WebSocket: lúc đó máy con rớt mạng là con không
bao giờ thấy. Nay lời nhắn được giữ ở `Request.child_notice` và gửi kèm mỗi nhịp
heartbeat tới khi agent xác nhận (`ack_notice_ids`). Agent khử trùng theo id nên
nhận qua cả hai kênh cũng chỉ hiện một lần.
"""

from datetime import datetime, timedelta
from typing import List

from sqlalchemy.orm import Session

from server.db.models import Device
from server.db.models import Request as RequestModel

# Quá 1 ngày thì không báo nữa ("+15 phút" của hôm qua chỉ gây hiểu nhầm);
# con vẫn xem được câu trả lời ở trang OGK của em.
NOTICE_MAX_AGE = timedelta(hours=24)


def store(db: Session, req: RequestModel, title: str, message: str) -> None:
    req.child_notice = {"title": title, "message": message}
    db.commit()


def pending(db: Session, device: Device, acked_ids=None) -> List[dict]:
    """[{id, title, message}] chưa được máy con xác nhận (người gọi tự commit)."""
    ids = [x for x in (acked_ids or [])[:200] if isinstance(x, int) and not isinstance(x, bool)]
    if ids:
        db.query(RequestModel).filter(RequestModel.device_id == device.id, RequestModel.id.in_(ids)).update(
            {RequestModel.child_notice: None}, synchronize_session=False
        )
    rows = (
        db.query(RequestModel)
        .filter(
            RequestModel.device_id == device.id,
            RequestModel.child_notice.isnot(None),
            RequestModel.responded_at >= datetime.utcnow() - NOTICE_MAX_AGE,
        )
        .order_by(RequestModel.responded_at)
        .limit(20)
        .all()
    )
    return [{"id": r.id, **r.child_notice} for r in rows if isinstance(r.child_notice, dict)]
