"""Đồng hồ tin cậy của agent (spec F1: chống chỉnh đồng hồ để kéo dài giờ).

Vấn đề nếu dùng thẳng datetime.now():
- Tài khoản THƯỜNG của trẻ đổi được MÚI GIỜ (Windows cấp quyền này cho
  Users) → giờ địa phương lệch tới ±14 giờ: sang "ngày mới" (hạn mức về 0)
  hoặc thoát giờ đi ngủ — mà time.time() (UTC) không đổi nên không phát hiện.
- Chỉnh giờ hệ thống (cần quyền admin) để nhảy ngày.

Cách làm:
- Giờ UTC tin cậy = time.time() + độ lệch đo được so với server_time ở mỗi
  heartbeat (server là mốc thời gian chuẩn).
- Giờ địa phương = UTC tin cậy + độ lệch múi giờ do SERVER cấp (múi giờ của
  gia đình, OGK_TZ_OFFSET_MINUTES). Chưa liên lạc được server thì dùng độ lệch
  múi giờ ghi lại ở lần chạy đầu — đổi múi giờ Windows không còn tác dụng.
- Lệch giờ đột ngột > CLOCK_JUMP_ALERT_SECONDS so với lần đo trước → báo
  phụ huynh (alert clock_tamper).
"""

import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Optional

STATE_KEY = "trusted_clock"
MIN_SKEW_UPDATE_SECONDS = 2.0  # lệch nhỏ hơn thì coi như trùng (độ trễ mạng)
CLOCK_JUMP_ALERT_SECONDS = 5 * 60  # đồng hồ máy bị chỉnh ≥ 5 phút

_lock = threading.Lock()
_skew = 0.0  # giây: UTC tin cậy - time.time()
_tz_offset: Optional[int] = None  # phút
_cache = None


def _os_offset_minutes() -> int:
    off = datetime.now().astimezone().utcoffset()
    return int(off.total_seconds() // 60) if off else 0


def configure(cache) -> None:
    """Nạp trạng thái đã lưu; lần đầu ghi lại múi giờ hiện tại của máy."""
    global _skew, _tz_offset, _cache
    st = cache.get_state(STATE_KEY, {}) or {}
    with _lock:
        _cache = cache
        _skew = float(st.get("skew", 0.0) or 0.0)
        _tz_offset = st.get("tz_offset_minutes")
        if _tz_offset is None:
            _tz_offset = _os_offset_minutes()
            cache.set_state(
                STATE_KEY, {"skew": _skew, "tz_offset_minutes": _tz_offset, "source": "os-first-run"}
            )


def reset() -> None:
    """(test) quay về mặc định."""
    global _skew, _tz_offset, _cache
    with _lock:
        _skew, _tz_offset, _cache = 0.0, None, None


def on_server_time(
    server_utc_iso: Optional[str],
    tz_offset_minutes: Optional[int] = None,
    rtt_seconds: float = 0.0,
    on_jump: Optional[Callable[[int], None]] = None,
) -> None:
    """Cập nhật mốc từ phản hồi server (heartbeat / ghép đôi)."""
    global _skew, _tz_offset
    new_skew = None
    if server_utc_iso:
        try:
            srv = datetime.fromisoformat(str(server_utc_iso).replace("Z", ""))
            srv_ts = (srv - datetime(1970, 1, 1)).total_seconds() + max(0.0, rtt_seconds) / 2
            new_skew = srv_ts - time.time()
        except (TypeError, ValueError):
            new_skew = None
    jump = None
    with _lock:
        if new_skew is not None and abs(new_skew - _skew) >= MIN_SKEW_UPDATE_SECONDS:
            if abs(new_skew - _skew) >= CLOCK_JUMP_ALERT_SECONDS:
                jump = int(new_skew - _skew)
            _skew = new_skew
        if tz_offset_minutes is not None:
            try:
                tz = int(tz_offset_minutes)
                if -14 * 60 <= tz <= 14 * 60:
                    _tz_offset = tz
            except (TypeError, ValueError):
                pass
        if _cache is not None:
            _cache.set_state(STATE_KEY, {"skew": _skew, "tz_offset_minutes": _tz_offset, "source": "server"})
    if jump is not None and on_jump:
        on_jump(jump)


def utc_timestamp() -> float:
    with _lock:
        return time.time() + _skew


def utc_now() -> datetime:
    """UTC tin cậy (naive)."""
    return datetime(1970, 1, 1) + timedelta(seconds=utc_timestamp())


def local_now() -> datetime:
    """Giờ địa phương tin cậy (naive) — dùng cho ngày/hạn mức/lịch."""
    with _lock:
        tz = _tz_offset
    if tz is None:
        return datetime.fromtimestamp(utc_timestamp())
    return utc_now() + timedelta(minutes=tz)


def today_str() -> str:
    return local_now().strftime("%Y-%m-%d")


def status() -> dict:
    with _lock:
        return {"skew_seconds": round(_skew, 1), "tz_offset_minutes": _tz_offset}
