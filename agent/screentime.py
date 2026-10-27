"""Module đếm thời gian sử dụng máy (screen time).

Logic (spec F1):
- Mỗi SCREENTIME_CHECK_INTERVAL giây, kiểm tra session active, cộng phút
- Cảnh báo trước khi hết hạn mức: 10, 5, 1 phút (QUOTA_WARNING_THRESHOLDS)
- Khoảng ân hạn 60s (QUOTA_GRACE_SECONDS) để trẻ lưu bài trước khi khóa
- Chống chỉnh đồng hồ: nếu clock bị lùi > dung sai, KHÔNG reset quota,
  ghi nhận sự kiện 'clock_tamper' (tiêu chí nghiệm thu F1)

Cộng phút (audit #4): tích lũy phần lẻ giây, chỉ chuyển sang phút khi
đủ 60s — tránh int(elapsed//60)=0 với tick 30s.
"""

import logging
import threading
import time
from datetime import datetime
from typing import Optional, Callable, List

from shared.constants import (
    SCREENTIME_CHECK_INTERVAL,
    IDLE_THRESHOLD_SECONDS,
    QUOTA_WARNING_THRESHOLDS,
    QUOTA_GRACE_SECONDS,
    CLOCK_BACKWARD_TOLERANCE_SECONDS,
    CLOCK_TAMPER_COOLDOWN_SECONDS,
)
from agent.local_cache import LocalCache

logger = logging.getLogger("ogk.agent.screentime")


class ScreenTimeCounter:
    """Đếm thời gian sử dụng máy + cảnh báo + chống chỉnh đồng hồ."""

    def __init__(
        self,
        cache: LocalCache,
        on_limit_exceeded: Optional[Callable[[], None]] = None,
        on_quota_warning: Optional[Callable[[int, int], None]] = None,
        on_clock_tamper: Optional[Callable[[int], None]] = None,
        event_queue=None,
    ):
        """
        Args:
            cache: LocalCache
            on_limit_exceeded: callback khi hết hạn mức (sau ân hạn) → khóa máy
            on_quota_warning: callback (remaining, threshold) khi qua ngưỡng cảnh báo
            on_clock_tamper: callback (rollback_seconds) khi phát hiện lùi đồng hồ
            event_queue: EventQueue để ghi sự kiện (quota_warning, clock_tamper, locked)
        """
        self.cache = cache
        self.on_limit_exceeded = on_limit_exceeded
        self.on_quota_warning = on_quota_warning
        self.on_clock_tamper = on_clock_tamper
        self.event_queue = event_queue
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._max_minutes_per_day = 120  # cập nhật từ policy
        self._last_check_time: Optional[float] = None
        self._active_seconds = 0.0  # phần lẻ chưa đủ 1 phút (audit #4)
        # Chống chỉnh đồng hồ
        self._last_wall: Optional[float] = None
        self._last_mono: Optional[float] = None
        self._last_tamper_mono: float = 0.0

    # ==========================================
    # Config
    # ==========================================
    def set_limit(self, max_minutes: int):
        """Cập nhật giới hạn thời gian (từ policy)."""
        self._max_minutes_per_day = int(max_minutes)
        logger.info(f"Screen time limit set to {max_minutes} min/day")

    # ==========================================
    # Thread lifecycle
    # ==========================================
    def start(self):
        """Khởi động thread đếm."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_check_time = time.time()
        self._last_wall = time.time()
        self._last_mono = time.monotonic()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("ScreenTimeCounter started")

    def stop(self):
        """Dừng thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("ScreenTimeCounter stopped")

    def _loop(self):
        """Vòng lặp chính: mỗi SCREENTIME_CHECK_INTERVAL giây."""
        while not self._stop_event.is_set():
            try:
                self._tick()
            except Exception as e:
                logger.error(f"Lỗi screen time: {e}")
            self._stop_event.wait(SCREENTIME_CHECK_INTERVAL)

    def _tick(self):
        """Xử lý 1 lần kiểm tra (dùng thread)."""
        self._check_clock_tamper()

        now = time.time()
        if self._last_check_time is None:
            self._last_check_time = now
            return

        # Clock lùi → elapsed âm; không cộng (bảo vệ bởi watermark trong cache)
        elapsed = now - self._last_check_time
        self._last_check_time = now

        if 0 < elapsed < IDLE_THRESHOLD_SECONDS:
            self._active_seconds += elapsed
            to_add = int(self._active_seconds // 60)
            self._active_seconds %= 60
            if to_add > 0:
                self.cache.add_usage_minutes(to_add)

        used = self.cache.get_usage_today()
        self.check_quota(used)

    # ==========================================
    # Chống chỉnh đồng hồ (spec F1)
    # ==========================================
    def _check_clock_tamper(self):
        """Phát hiện clock lùi > dung sai.

        Lùi đồng hồ KHÔNG tăng quota vì: (1) phần elapsed âm bị chặn,
        (2) watermark ngày trong cache không reset lùi. Sự kiện
        'clock_tamper' được ghi nhận (theo tiêu chí nghiệm thu).
        """
        mono_now = time.monotonic()
        wall_now = time.time()
        if self._last_wall is not None and self._last_mono is not None:
            wall_delta = wall_now - self._last_wall
            # Monotonic luôn tiến; nếu wall lùi > dung sai => bị chỉnh
            mono_delta = mono_now - self._last_mono
            if wall_delta < -CLOCK_BACKWARD_TOLERANCE_SECONDS and mono_delta < CLOCK_BACKWARD_TOLERANCE_SECONDS * 2:
                rollback = int(-wall_delta)
                # Làm mát để không spam sự kiện
                if mono_now - self._last_tamper_mono >= CLOCK_TAMPER_COOLDOWN_SECONDS:
                    self._last_tamper_mono = mono_now
                    self._record_event("clock_tamper")
                    logger.warning(
                        f"Phát hiện đồng hồ lùi {rollback}s (> {CLOCK_BACKWARD_TOLERANCE_SECONDS}s). "
                        f"Quota KHÔNG được tăng."
                    )
                    if self.on_clock_tamper:
                        try:
                            self.on_clock_tamper(rollback)
                        except Exception as e:
                            logger.error(f"Lỗi on_clock_tamper: {e}")
        self._last_wall = wall_now
        self._last_mono = mono_now

    # ==========================================
    # Cảnh báo + ân hạn + khóa (spec F1)
    # ==========================================
    def check_quota(self, used: Optional[int] = None, now_dt: Optional[datetime] = None):
        """Đánh giá quota: cảnh báo 10/5/1, ân hạn 60s, khóa.

        Method thuần (không dùng thread) để dễ test. used: số phút đã dùng
        (nếu None, tự đọc cache). now_dt: giờ hiện tại (mặc định datetime.now()).
        """
        if used is None:
            used = self.cache.get_usage_today()
        now_dt = now_dt or datetime.now()
        remaining = self._max_minutes_per_day - used

        self._fire_warnings(used, remaining, now_dt)
        self._enforce_grace_and_lock(used, remaining, now_dt)

    def _fire_warnings(self, used: int, remaining: int, now_dt: datetime):
        """Cảnh báo tại 10/5/1 phút còn lại (mỗi ngưỡng 1 lần/ngày)."""
        day_state = self.cache.get_state(
            "quota_warn_state", {"date": "", "fired": []}
        )
        cur_day = self._watermark_day(now_dt)
        if day_state.get("date") != cur_day:
            day_state = {"date": cur_day, "fired": []}

        fired: List[int] = day_state.get("fired", [])
        changed = False
        for th in QUOTA_WARNING_THRESHOLDS:
            # Khi remaining nằm trong vùng <= th và ngưỡng này chưa cảnh báo
            if remaining <= th and th not in fired:
                fired.append(th)
                changed = True
                self._record_event("quota_warning")
                logger.info(f"Cảnh báo quota: còn {remaining} phút (ngưỡng {th})")
                if self.on_quota_warning:
                    try:
                        self.on_quota_warning(remaining, th)
                    except Exception as e:
                        logger.error(f"Lỗi on_quota_warning: {e}")

        if changed:
            day_state["fired"] = fired
            self.cache.set_state("quota_warn_state", day_state)

    def _enforce_grace_and_lock(self, used: int, remaining: int, now_dt: datetime):
        """Quá hạn mức: cho ân hạn 60s rồi mới khóa máy."""
        if remaining > 0:
            # Chưa tới hạn: dọn flag ân hạn cũ (quota đã được bổ sung)
            if self.cache.get_state("grace_started_at") is not None:
                self.cache.set_state("grace_started_at", None)
            return

        grace_started = self.cache.get_state("grace_started_at")
        if grace_started is None:
            # Lần đầu rơi vào trạng thái hết hạn: bắt đầu đồng hồ ân hạn
            self.cache.set_state("grace_started_at", now_dt.isoformat())
            logger.warning(f"Hết hạn mức ({used}/{self._max_minutes_per_day}) - ân hạn {QUOTA_GRACE_SECONDS}s")
            return

        started = datetime.fromisoformat(grace_started)
        grace_elapsed = (now_dt - started).total_seconds()
        if grace_elapsed >= QUOTA_GRACE_SECONDS:
            is_locked = self.cache.get_state("is_locked", False)
            if not is_locked:
                self.cache.set_state("is_locked", True)
                self._record_event("locked")
                logger.warning("Qua thời gian ân hạn - khóa máy")
                if self.on_limit_exceeded:
                    self.on_limit_exceeded()

    # ==========================================
    # Helpers
    # ==========================================
    def _watermark_day(self, now_dt: datetime) -> str:
        """Ngày 'logic' = max(day nước (wall-clock), ngày đã lưu).

        Chống chỉnh đồng hồ lùi: nếu wall-clock lùi về ngày trước, vẫn giữ
        ngày đã lưu (không reset quota).
        """
        today = now_dt.strftime("%Y-%m-%d")
        stored = self.cache.get_state("usage_today", {}).get("date", "")
        # So chuỗi 'YYYY-MM-DD' tương đương so ngày
        return today if today > stored else stored

    def _record_event(self, event_type: str):
        """Ghi sự kiện (nếu có event_queue)."""
        if self.event_queue is None:
            return
        try:
            self.event_queue.record(event_type=event_type, app_name="", domain="")
        except Exception as e:
            logger.debug(f"Không ghi được sự kiện {event_type}: {e}")

    # ==========================================
    # Accessors
    # ==========================================
    def get_minutes_used_today(self) -> int:
        """Lấy số phút đã dùng hôm nay."""
        return self.cache.get_usage_today()

    def get_minutes_remaining(self) -> int:
        """Lấy số phút còn lại trong ngày."""
        used = self.get_minutes_used_today()
        return max(0, self._max_minutes_per_day - used)
