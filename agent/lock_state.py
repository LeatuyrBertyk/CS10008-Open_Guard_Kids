"""Trạng thái khóa máy theo LÝ DO (bền qua khởi động lại).

Máy bị khóa khi tập lý do khác rỗng. Mỗi thành phần chỉ thêm/bỏ lý do
của mình, nên các nguồn khóa không ghi đè lẫn nhau:

- quota       : hết hạn mức ngày (sau 60 s ân hạn) — tự mở khi được cộng
                giờ hoặc sang ngày mới
- schedule    : ngoài khung giờ / giờ đi ngủ — tự mở khi vào khung được dùng
- remote      : phụ huynh bấm "Khóa ngay" — chỉ mở bằng lệnh "Mở khóa"
- fail_closed : offline quá N ngày / policy cục bộ bị sửa — mở khi liên
                lạc lại server và nhận policy hợp lệ

Lệnh "Mở khóa" gỡ remote/quota/schedule. Nếu lúc đó máy đang khóa vì quota
hoặc schedule, nó còn đặt `override_date`: hết ngày hôm đó quota/schedule
không tự khóa lại (quyết định của phụ huynh, có audit). Mở một khóa "remote"
đơn thuần KHÔNG bỏ hạn mức/lịch của ngày.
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
    if detail:
        d = details(cache)
        d[reason] = detail
        cache.set_state("lock_details", d)
    rs = reasons(cache)
    if reason in rs:
        return False
    rs.append(reason)
    _save(cache, rs)
    return True


def remove(cache, *to_remove: str) -> bool:
    rs = reasons(cache)
    new = [r for r in rs if r not in to_remove]
    if new == rs:
        return False
    _save(cache, new)
    return True


def details(cache) -> dict:
    return dict(cache.get_state("lock_details", {}) or {})


def set_override_today(cache, now: Optional[datetime] = None) -> None:
    cache.set_state("override_date", (now or _local_now()).strftime("%Y-%m-%d"))


def override_active(cache, now: Optional[datetime] = None) -> bool:
    return cache.get_state("override_date") == (now or _local_now()).strftime("%Y-%m-%d")


def describe(cache) -> str:
    d = details(cache)
    return " • ".join(d.get(r) or REASON_TEXT_VI.get(r, r) for r in reasons(cache))
