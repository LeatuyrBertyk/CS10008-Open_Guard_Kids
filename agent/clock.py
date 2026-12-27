"""Đồng hồ tin cậy của agent (spec F1: chống chỉnh đồng hồ để kéo dài giờ).

Vấn đề nếu dùng thẳng datetime.now():
- Tài khoản THƯỜNG của trẻ đổi được MÚI GIỜ (Windows cấp quyền này cho
  Users) → giờ địa phương lệch tới ±14 giờ: sang "ngày mới" (hạn mức về 0)
  hoặc thoát giờ đi ngủ — mà time.time() (UTC) không đổi nên không phát hiện.
- Chỉnh giờ hệ thống (cần quyền admin) để nhảy ngày.

Cách làm:
- Đã có giờ server trong lần chạy này: giờ UTC tin cậy = giờ server + thời gian
  trôi qua trên đồng hồ đơn điệu (time.monotonic). Windows chỉnh giờ, dù là con
  chỉnh hay Windows tự đồng bộ qua Internet, đều không làm giờ này nhảy.
- Chưa có giờ server từ lúc agent khởi động: time.time() + độ lệch đo được ở lần
  liên lạc trước.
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
STALE_SKEW_SECONDS = 12 * 3600  # độ lệch đã lưu lớn cỡ này thì phải xét xem còn đúng không

# KHÔNG gọi ra ngoài (nhất là cache.set_state) khi đang giữ _lock: LocalCache giữ khóa của
# nó rồi hỏi giờ ở đây; ngược chiều là hai luồng chờ nhau mãi, cả service đứng (máy ảo 25/12)
_lock = threading.Lock()
_skew = 0.0  # giây: UTC tin cậy - time.time()
_anchor: Optional[tuple] = None  # (giờ UTC của server, time.monotonic() lúc nhận)
_tz_offset: Optional[int] = None  # phút
_cache = None


def _os_offset_minutes() -> int:
    off = datetime.now().astimezone().utcoffset()
    return int(off.total_seconds() // 60) if off else 0


def _saved_skew(st: dict) -> float:
    """Độ lệch đo ở lần chạy trước. Đồng hồ Windows có thể đã được chỉnh đúng trong lúc
    tắt máy; cộng tiếp độ lệch cũ thì agent tưởng đang ở ngày khác.

    `server_at` = giờ server gần nhất đã biết. Máy từng chậm mà nay tự nó đã qua mốc
    này, hoặc máy từng nhanh mà cộng độ lệch lại lùi về trước mốc này: độ lệch hết đúng."""
    skew = float(st.get("skew", 0.0) or 0.0)
    known = st.get("server_at")
    if known is None or abs(skew) < STALE_SKEW_SECONDS:
        return skew
    wall = time.time()
    corrected = wall >= known if skew > 0 else wall + skew < known
    return 0.0 if corrected else skew


def configure(cache) -> None:
    """Nạp trạng thái đã lưu; lần đầu ghi lại múi giờ hiện tại của máy."""
    global _skew, _tz_offset, _cache, _anchor
    st = cache.get_state(STATE_KEY, {}) or {}
    first_run = None
    with _lock:
        _cache = cache
        _anchor = None
        _skew = _saved_skew(st)
        _tz_offset = st.get("tz_offset_minutes")
        if _tz_offset is None:
            _tz_offset = _os_offset_minutes()
            first_run = {"skew": _skew, "tz_offset_minutes": _tz_offset, "source": "os-first-run"}
    if first_run is not None:
        cache.set_state(STATE_KEY, first_run)


def reset() -> None:
    """(test) quay về mặc định."""
    global _skew, _tz_offset, _cache, _anchor
    with _lock:
        _skew, _tz_offset, _cache, _anchor = 0.0, None, None, None


def on_server_time(
    server_utc_iso: Optional[str],
    tz_offset_minutes: Optional[int] = None,
    rtt_seconds: float = 0.0,
    on_jump: Optional[Callable[[int], None]] = None,
) -> None:
    """Cập nhật mốc từ phản hồi server (heartbeat / ghép đôi)."""
    global _skew, _tz_offset, _anchor
    new_skew = srv_ts = None
    if server_utc_iso:
        try:
            srv = datetime.fromisoformat(str(server_utc_iso).replace("Z", ""))
            srv_ts = (srv - datetime(1970, 1, 1)).total_seconds() + max(0.0, rtt_seconds) / 2
            new_skew = srv_ts - time.time()
        except (TypeError, ValueError):
            new_skew = None
    jump = cache = None
    with _lock:
        if new_skew is not None and abs(new_skew - _skew) >= MIN_SKEW_UPDATE_SECONDS:
            if abs(new_skew - _skew) >= CLOCK_JUMP_ALERT_SECONDS:
                jump = int(new_skew - _skew)
            _skew = new_skew
        if new_skew is not None and (
            _anchor is None or abs(srv_ts - _trusted_now()) >= MIN_SKEW_UPDATE_SECONDS
        ):
            _anchor = (srv_ts, time.monotonic())
        if tz_offset_minutes is not None:
            try:
                tz = int(tz_offset_minutes)
                if -14 * 60 <= tz <= 14 * 60:
                    _tz_offset = tz
            except (TypeError, ValueError):
                pass
        cache = _cache
        st = {"skew": _skew, "tz_offset_minutes": _tz_offset, "source": "server"}
        if _anchor is not None:
            st["server_at"] = _trusted_now()
    if cache is not None:  # ngoài _lock, xem ghi chú ở đầu tệp
        cache.set_state(STATE_KEY, st)
    if jump is not None and on_jump:
        on_jump(jump)


def _trusted_now() -> float:
    """(đang giữ _lock)"""
    if _anchor is not None:
        return _anchor[0] + (time.monotonic() - _anchor[1])
    return time.time() + _skew


def synced() -> bool:
    """Đã có giờ server trong lần chạy này: ngày/giờ đang dùng chắc chắn đúng."""
    with _lock:
        return _anchor is not None


def utc_timestamp() -> float:
    with _lock:
        return _trusted_now()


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
