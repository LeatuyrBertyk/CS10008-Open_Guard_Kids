"""Trạng thái khóa máy theo LÝ DO (bền qua khởi động lại).

Máy bị khóa khi tập lý do khác rỗng. Mỗi thành phần chỉ thêm/bỏ lý do
của mình, nên các nguồn khóa không ghi đè lẫn nhau:

- quota       : hết hạn mức ngày (sau 60 s ân hạn) — tự mở khi được cộng
                giờ hoặc sang ngày mới
- schedule    : ngoài khung giờ / giờ đi ngủ — tự mở khi vào khung được dùng
- remote      : phụ huynh bấm "Khóa ngay" — chỉ mở bằng lệnh "Mở khóa"
- fail_closed : offline quá N ngày / policy cục bộ bị sửa — mở khi liên
                lạc lại server và nhận policy hợp lệ

Lệnh "Mở khóa" gỡ remote/quota/schedule và miễn RIÊNG từng lý do đang khóa
(quyết định của phụ huynh, có audit):

- đang khóa vì quota    → `override_date`: hết hôm nay không khóa vì hạn mức
  nữa (giờ đi ngủ tối nay VẪN khóa);
- đang khóa vì schedule → `schedule_override_until`: chỉ bỏ qua khoảng bị khóa
  đang diễn ra (vd mở lúc 00:20 thì tới 06:00); hạn mức trong ngày và giờ
  ngủ tối nay VẪN áp dụng.

Mở một khóa "remote" đơn thuần KHÔNG bỏ hạn mức/lịch của ngày.
"""

from datetime import datetime
from typing import List, Optional


def _local_now() -> datetime:
    from agent import clock

    return clock.local_now()


QUOTA = "quota"
SCHEDULE = "schedule"
REMOTE = "remote"
FAIL_CLOSED = "fail_closed"

REASON_TEXT_VI = {
    QUOTA: "Đã dùng hết thời gian hôm nay",
    SCHEDULE: "Ngoài khung giờ được dùng máy",
    REMOTE: "Bố mẹ đã khóa máy từ xa",
    FAIL_CLOSED: "Máy chưa liên lạc được với bố mẹ quá lâu",
}


def reasons(cache) -> List[str]:
    return list(cache.get_state("lock_reasons", []) or [])


def is_locked(cache) -> bool:
    return bool(reasons(cache))


def _save(cache, rs: List[str]) -> None:
    cache.set_state("lock_reasons", rs)
    cache.set_state("is_locked", bool(rs))


def add(cache, reason: str, detail: str = "") -> bool:
    """Thêm lý do khóa. Trả True nếu trạng thái thay đổi."""
    with cache.atomic():  # nhịp đếm giờ, WebSocket, heartbeat cùng sửa: chen nhau là mất lý do khóa
        if detail:
            d = details(cache)
            d[reason] = detail
            cache.set_state("lock_details", d)
        rs = reasons(cache)
        if reason in rs:
            return False
        _save(cache, rs + [reason])
        return True


def remove(cache, *to_remove: str) -> bool:
    with cache.atomic():
        rs = reasons(cache)
        new = [r for r in rs if r not in to_remove]
        if new == rs:
            return False
        _save(cache, new)
        return True


def details(cache) -> dict:
    return dict(cache.get_state("lock_details", {}) or {})


def set_override_today(cache, now: Optional[datetime] = None) -> None:
    """Miễn khóa vì HẠN MỨC tới hết hôm nay (không đụng tới lịch/giờ ngủ)."""
    cache.set_state("override_date", (now or _local_now()).strftime("%Y-%m-%d"))


def override_active(cache, now: Optional[datetime] = None) -> bool:
    """Đang miễn khóa vì hạn mức (chỉ trong ngày đã đặt)."""
    return cache.get_state("override_date") == (now or _local_now()).strftime("%Y-%m-%d")


def set_schedule_override(cache, until: datetime) -> None:
    """Miễn khóa theo LỊCH tới `until` (= hết khoảng bị khóa đang diễn ra)."""
    cache.set_state("schedule_override_until", until.replace(microsecond=0).isoformat())


def schedule_override_until(cache) -> Optional[datetime]:
    try:
        v = cache.get_state("schedule_override_until")
        return datetime.fromisoformat(v) if v else None
    except (TypeError, ValueError):
        return None


def schedule_override_active(cache, now: Optional[datetime] = None) -> bool:
    until = schedule_override_until(cache)
    return until is not None and (now or _local_now()) < until


def describe(cache) -> str:
    d = details(cache)
    return " • ".join(d.get(r) or REASON_TEXT_VI.get(r, r) for r in reasons(cache))
