"""Lịch tuần 7×48 và hạn mức ngày thường / cuối tuần (spec F1).

Ma trận lịch: dict {thứ: chuỗi 48 ký tự}. Ký tự thứ i ứng với khung
30 phút [i*30, (i+1)*30) trong ngày: '1' = ĐƯỢC dùng, '0' = KHÓA.
Thiếu một thứ => cả ngày được dùng.

Dùng chung cho server (chuẩn hóa khi lưu) và agent (cưỡng chế).
"""

from datetime import datetime, timedelta
from typing import Optional

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
WEEKEND_DAYS = ("sat", "sun")
SLOTS_PER_DAY = 48
SLOT_MINUTES = 30
ALL_ALLOWED = "1" * SLOTS_PER_DAY


def _hhmm_to_minutes(s: str) -> Optional[int]:
    try:
        h, m = s.strip().split(":")
        v = int(h) * 60 + int(m)
        return v if 0 <= v <= 24 * 60 else None
    except Exception:
        return None


def _apply_window(row: list, start_min: int, end_min: int, value: str) -> None:
    """Đặt các khung 30' giao với [start, end) = value (hỗ trợ qua nửa đêm
    ở mức 1 ngày: phần sau 24h bị cắt — caller tự xử lý ngày kế)."""
    for i in range(SLOTS_PER_DAY):
        s0, s1 = i * SLOT_MINUTES, (i + 1) * SLOT_MINUTES
        if s0 < end_min and s1 > start_min:
            row[i] = value


def normalize_schedule(raw) -> dict:
    """Chuẩn hóa lịch về dạng {thứ: 48 ký tự '0'/'1'}.

    Chấp nhận:
    - dạng mới: {"mon": "1101..."} (48 ký tự)
    - dạng mới dạng list bit: {"mon": [1,1,0,...]}
    - dạng CŨ (trước 7×48): {"mon": [{"start": "19:00", "end": "21:00"}]}
      = các khung giờ BỊ CHẶN (đúng nhãn "Lịch chặn theo giờ" cũ).
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for day in DAYS:
        v = raw.get(day)
        if v is None:
            continue
        if isinstance(v, str):
            bits = "".join(c for c in v if c in "01")
            if len(bits) == SLOTS_PER_DAY:
                out[day] = bits
            continue
        if isinstance(v, list) and v and all(isinstance(x, (int, bool)) for x in v):
            if len(v) == SLOTS_PER_DAY:
                out[day] = "".join("1" if x else "0" for x in v)
            continue
        if isinstance(v, list):
            row = list(ALL_ALLOWED)
            for rng in v:
                if not isinstance(rng, dict):
                    continue
                a = _hhmm_to_minutes(str(rng.get("start", "")))
                b = _hhmm_to_minutes(str(rng.get("end", "")))
                if a is None or b is None:
                    continue
                if b <= a:  # qua nửa đêm: chặn tới hết ngày
                    b = 24 * 60
                _apply_window(row, a, b, "0")
            out[day] = "".join(row)
    return out


def compact_schedule(raw) -> dict:
    """Dạng chuẩn để LƯU và SO SÁNH: bỏ các ngày toàn '1' (thiếu ngày = cả ngày
    được dùng), nên {} và "7 ngày toàn 1" là một — nhật ký không ghi thay đổi giả."""
    return {d: v for d, v in normalize_schedule(raw).items() if v != ALL_ALLOWED}


def slot_index(now: datetime) -> int:
    return (now.hour * 60 + now.minute) // SLOT_MINUTES


def day_key(now: datetime) -> str:
    return DAYS[now.weekday()]


def in_bedtime(now: datetime, start: Optional[str], end: Optional[str]) -> bool:
    """Giờ đi ngủ [start, end) — hỗ trợ qua nửa đêm (22:00 → 06:00)."""
    a = _hhmm_to_minutes(start or "")
    b = _hhmm_to_minutes(end or "")
    if a is None or b is None or a == b:
        return False
    cur = now.hour * 60 + now.minute
    if a < b:
        return a <= cur < b
    return cur >= a or cur < b


def is_time_allowed(policy: dict, now: Optional[datetime] = None) -> tuple[bool, str]:
    """Thời điểm `now` (giờ máy trẻ) có nằm trong khung được dùng không.

    Returns:
        (allowed, reason) — reason giải thích cho trẻ (NT4) khi bị khóa.
    """
    now = now or datetime.now()
    sched = normalize_schedule((policy or {}).get("schedule") or {})
    row = sched.get(day_key(now), ALL_ALLOWED)
    idx = slot_index(now)
    if row[idx] != "1":
        start = idx * SLOT_MINUTES
        # Lúc thật sự được dùng lại: hết khung chặn có thể rơi đúng vào giờ đi ngủ
        mins = minutes_until_allowed(policy, now)
        if mins is None:
            back = "Con chưa được dùng lại trong 24 giờ tới."
        else:
            at = now + timedelta(minutes=mins)
            day = "" if at.date() == now.date() else f" ngày {at:%d/%m}"
            back = f"Được dùng lại lúc {at:%H:%M}{day}."
        return False, f"Ngoài khung giờ được dùng máy (khung {start // 60:02d}:{start % 60:02d}). {back}"
    if in_bedtime(now, policy.get("bedtime_start"), policy.get("bedtime_end")):
        return False, (f"Đến giờ đi ngủ ({policy.get('bedtime_start')} - {policy.get('bedtime_end')}).")
    return True, ""


def is_weekend(now: Optional[datetime] = None) -> bool:
    now = now or datetime.now()
    return day_key(now) in WEEKEND_DAYS


def granted_for_day(policy: dict, now: Optional[datetime] = None) -> int:
    """Phút bố mẹ cộng thêm còn hiệu lực trong ngày `now`.

    Phút cộng chỉ dùng cho đúng ngày bố mẹ duyệt (`granted_date`, ký cùng luật):
    máy con offline qua nửa đêm vẫn giữ luật cũ, nhưng không được cộng lại số phút
    đó mỗi ngày. Luật từ server cũ không có ngày → giữ như trước."""
    policy = policy or {}
    day = policy.get("granted_date")
    if day and str(day) != (now or datetime.now()).strftime("%Y-%m-%d"):
        return 0
    return int(policy.get("granted_minutes_today", 0) or 0)


def quota_for_day(policy: dict, now: Optional[datetime] = None) -> int:
    """Hạn mức (phút) áp cho ngày `now`: ngày thường hay cuối tuần (spec F1)
    + phút được phụ huynh cộng thêm cho ngày đó."""
    policy = policy or {}
    weekday_q = int(policy.get("weekday_max_minutes", policy.get("max_minutes_per_day", 120)) or 0)
    weekend_q = policy.get("weekend_max_minutes")
    base = int(weekend_q) if (is_weekend(now) and weekend_q is not None) else weekday_q
    return base + granted_for_day(policy, now)


def minutes_until_blocked(
    policy: dict, now: Optional[datetime] = None, horizon_minutes: int = 24 * 60
) -> Optional[int]:
    """Số phút còn lại trước khi rơi vào khung bị khóa (lịch 7x48 hoặc giờ
    đi ngủ). 0 = đang bị khóa; None = không bị khóa trong `horizon_minutes`.

    Dùng cho cảnh báo 10/5/1 phút trước giờ khóa theo lịch (spec F1).
    """
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    policy = policy or {}
    sched = normalize_schedule(policy.get("schedule") or {})
    bs, be = policy.get("bedtime_start"), policy.get("bedtime_end")
    for m in range(horizon_minutes + 1):
        t = now + timedelta(minutes=m)
        row = sched.get(day_key(t), ALL_ALLOWED)
        if row[slot_index(t)] != "1" or in_bedtime(t, bs, be):
            return m
    return None


def minutes_until_allowed(
    policy: dict, now: Optional[datetime] = None, horizon_minutes: int = 24 * 60
) -> Optional[int]:
    """Ngược với `minutes_until_blocked`: số phút tới lúc hết khoảng bị khóa
    hiện tại (lịch 7x48 + giờ đi ngủ). 0 = đang được dùng; None = cả
    `horizon_minutes` tới đều bị khóa.

    Dùng để giới hạn lệnh "Mở khóa" của phụ huynh trong đúng khoảng bị khóa
    đang diễn ra (vd mở lúc 00:20 thì tới 06:00), không lan sang giờ ngủ tối nay.
    """
    now = (now or datetime.now()).replace(second=0, microsecond=0)
    policy = policy or {}
    sched = normalize_schedule(policy.get("schedule") or {})
    bs, be = policy.get("bedtime_start"), policy.get("bedtime_end")
    for m in range(horizon_minutes + 1):
        t = now + timedelta(minutes=m)
        row = sched.get(day_key(t), ALL_ALLOWED)
        if row[slot_index(t)] == "1" and not in_bedtime(t, bs, be):
            return m
    return None
