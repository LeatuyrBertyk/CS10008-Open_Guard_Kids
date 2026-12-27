"""Đếm thời gian dùng máy + cưỡng chế hạn mức và lịch (spec F1).

- Đếm thời gian dùng THỰC: chỉ cộng khi phiên không khóa và người dùng có
  thao tác trong 5 phút gần nhất (IDLE_THRESHOLD_SECONDS = 300).
- Hạn mức ngày thường / cuối tuần riêng (+ phút phụ huynh cộng hôm nay).
- Lịch tuần 7x48 ô 30 phút + giờ đi ngủ: kiểm tra mỗi 5 giây, ngoài khung
  được dùng → khóa (trong ≤ 5 giây).
- Cảnh báo 10/5/1 phút trước khi hết hạn mức HOẶC trước giờ khóa theo lịch.
- Hết hạn mức: ân hạn 60 giây để lưu bài rồi mới khóa.
- Chống chỉnh đồng hồ: lùi đồng hồ không làm tăng hạn mức (ngày "watermark"
  không lùi) và bị GHI NHẬN (cảnh báo clock_tamper gửi phụ huynh).

Cộng phút (audit #4): tích lũy phần lẻ giây, đủ 60 s mới thành 1 phút.
"""

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, List, Optional

from agent import clock, lock_state
from agent.local_cache import LocalCache
from shared.constants import (
    ALERT_CLOCK_TAMPER,
    CLOCK_BACKWARD_TOLERANCE_SECONDS,
    CLOCK_TAMPER_COOLDOWN_SECONDS,
    IDLE_THRESHOLD_SECONDS,
    QUOTA_GRACE_SECONDS,
    QUOTA_WARNING_THRESHOLDS,
    SCREENTIME_CHECK_INTERVAL,
)
from shared.schedule import is_time_allowed, minutes_until_blocked, quota_for_day

logger = logging.getLogger("ogk.agent.screentime")


class ScreenTimeCounter:
    def __init__(
        self,
        cache: LocalCache,
        on_limit_exceeded: Optional[Callable[[], None]] = None,
        on_quota_warning: Optional[Callable[[int, int], None]] = None,
        on_clock_tamper: Optional[Callable[[int], None]] = None,
        event_queue=None,
        probe=None,
        on_lock_change: Optional[Callable[[], None]] = None,
        on_schedule_warning: Optional[Callable[[int, int], None]] = None,
    ):
        self.cache = cache
        self.on_limit_exceeded = on_limit_exceeded
        self.on_quota_warning = on_quota_warning
        self.on_schedule_warning = on_schedule_warning
        self.on_clock_tamper = on_clock_tamper
        self.on_lock_change = on_lock_change
        self.event_queue = event_queue
        self.probe = probe
        self._policy: Optional[dict] = None
        self._fixed_limit = 120
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last_check_mono: Optional[float] = None
        self._active_seconds = 0.0
        self._last_wall: Optional[float] = None
        self._last_mono: Optional[float] = None
        self._last_tamper_mono = -1e9
        self.last_activity: dict = {}

    # ==========================================
    # Cấu hình
    # ==========================================
    def set_limit(self, max_minutes: int):
        """Hạn mức cố định (khi chưa có policy — dùng trong test)."""
        self._fixed_limit = int(max_minutes)
        self._policy = None

    def set_policy(self, policy: dict):
        self._policy = dict(policy) if policy else None

    def limit_for(self, now: Optional[datetime] = None) -> int:
        if self._policy:
            return quota_for_day(self._policy, now)
        return self._fixed_limit

    # Tương thích tên cũ
    @property
    def _max_minutes_per_day(self) -> int:
        return self.limit_for()

    # ==========================================
    # Thread
    # ==========================================
    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._last_check_mono = time.monotonic()
        self._last_wall = time.time()
        self._last_mono = time.monotonic()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="screentime")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)

    def _loop(self):
        while not self._stop_event.is_set():
            started_at = clock.local_now()
            try:
                self._tick()
            except Exception as e:
                logger.error(f"Lỗi screen time: {e}")
            self._stop_event.wait(self._seconds_to_next_tick(started_at))

    @staticmethod
    def _seconds_to_next_tick(started_at: datetime) -> float:
        """Nghỉ một nhịp, nhưng không ngủ qua lúc sang phút mới: lịch 7×48 và giờ ngủ
        đổi đúng đầu phút, mà ngoài khung giờ phải khóa trong 5 giây (F1) — còn phải
        chừa thời gian cho khay hỏi trạng thái rồi vẽ màn khóa. Tính từ lúc lượt kiểm vừa
        rồi BẮT ĐẦU: nó có thể xét luật ngay trước mốc rồi xong ngay sau mốc."""
        next_minute = started_at.replace(second=0, microsecond=0) + timedelta(minutes=1)
        left = (next_minute - clock.local_now()).total_seconds() + 0.05
        return min(SCREENTIME_CHECK_INTERVAL, max(0.0, left))

    def is_user_active(self, sample: dict) -> bool:
        if sample.get("session_locked"):
            return False
        idle = sample.get("idle_seconds")
        return idle is None or idle < IDLE_THRESHOLD_SECONDS

    def is_quota_exempt(self, sample: dict) -> bool:
        """Ứng dụng tiền cảnh thuộc nhóm KHÔNG trừ vào hạn mức tổng (vd học tập,
        spec F1 "học tập không giới hạn"). Vẫn được đếm vào bộ đếm của nhóm."""
        exempt = set((self._policy or {}).get("quota_exempt_categories") or [])
        pid = sample.get("foreground_pid")
        if not exempt or not pid:
            return False
        try:
            import psutil

            from shared.classification import classify_app

            return classify_app(psutil.Process(int(pid)).name()) in exempt
        except Exception:
            return False

    def _tick(self):
        self._check_clock_tamper()
        mono = time.monotonic()
        elapsed = mono - (self._last_check_mono or mono)
        self._last_check_mono = mono
        # Máy ngủ/ngủ đông: chỉ tính tối đa 2 chu kỳ
        elapsed = min(max(elapsed, 0.0), SCREENTIME_CHECK_INTERVAL * 2)

        sample = self.probe.sample() if self.probe else {}
        self.last_activity = sample
        counted = (
            elapsed > 0
            and self.is_user_active(sample)
            and not lock_state.is_locked(self.cache)
            and not self.is_quota_exempt(sample)
        )
        if counted:
            self._active_seconds += elapsed
        self._track_idle_streak(sample, elapsed if counted else 0.0)
        to_add = int(self._active_seconds // 60)
        if to_add > 0:
            self._active_seconds -= to_add * 60
            self.cache.add_usage_minutes(to_add)

        self.check_quota(self.cache.get_usage_today())

    def _track_idle_streak(self, sample: dict, counted: float):
        """F1-3: "không thao tác quá 5 phút" thì KHÔNG tính cả quãng đó.

        Trong 5 phút đầu không chạm phím/chuột chưa biết trẻ đang đọc bài hay
        đã rời máy nên vẫn tạm tính. Khi quãng không thao tác vượt 5 phút, trừ
        lại phần đã tạm tính (nếu không, mỗi lần rời máy bị cộng thừa tới 300 giây,
        sai số vượt xa ±30 giây/giờ).
        """
        idle = (sample or {}).get("idle_seconds")
        if idle is None:
            return
        try:
            idle = float(idle)
        except (TypeError, ValueError):
            return
        prev = getattr(self, "_prev_idle", None)
        if prev is None or idle < prev:  # có thao tác mới → bắt đầu quãng mới
            self._idle_streak = 0.0
        self._prev_idle = idle
        if counted > 0:
            # chỉ phần thời gian SAU lần thao tác cuối thuộc quãng không thao tác
            self._idle_streak = getattr(self, "_idle_streak", 0.0) + min(counted, idle)
        elif idle >= IDLE_THRESHOLD_SECONDS and getattr(self, "_idle_streak", 0.0) > 0:
            self._refund_seconds(self._idle_streak)
            self._idle_streak = 0.0

    def _refund_seconds(self, seconds: float):
        self._active_seconds -= seconds
        while self._active_seconds < 0 and self.cache.get_usage_today() > 0:
            self.cache.add_usage_minutes(-1)
            self._active_seconds += 60
        self._active_seconds = max(self._active_seconds, 0.0)

    # ==========================================
    # Chống chỉnh đồng hồ
    # ==========================================
    def _check_clock_tamper(self):
        mono_now = time.monotonic()
        wall_now = time.time()
        if self._last_wall is not None and self._last_mono is not None:
            wall_delta = wall_now - self._last_wall
            mono_delta = mono_now - self._last_mono
            # Đồng hồ hệ thống lùi so với đồng hồ đơn điệu → bị chỉnh tay
            if wall_delta < -CLOCK_BACKWARD_TOLERANCE_SECONDS and mono_delta >= 0:
                rollback = int(-wall_delta)
                if mono_now - self._last_tamper_mono >= CLOCK_TAMPER_COOLDOWN_SECONDS:
                    self._last_tamper_mono = mono_now
                    logger.warning(f"Phát hiện đồng hồ lùi {rollback}s — hạn mức KHÔNG tăng")
                    if self.event_queue is not None:
                        try:
                            self.event_queue.alert(ALERT_CLOCK_TAMPER, {"rollback_seconds": rollback})
                        except Exception:
                            pass
                    if self.on_clock_tamper:
                        try:
                            self.on_clock_tamper(rollback)
                        except Exception as e:
                            logger.error(f"Lỗi on_clock_tamper: {e}")
        self._last_wall = wall_now
        self._last_mono = mono_now

    # ==========================================
    # Hạn mức + lịch (thuần, dễ test)
    # ==========================================
    def check_quota(self, used: Optional[int] = None, now_dt: Optional[datetime] = None):
        if used is None:
            used = self.cache.get_usage_today()
        now_dt = now_dt or clock.local_now()  # giờ tin cậy, không theo múi giờ Windows
        remaining = self.limit_for(now_dt) - used
        # Miễn riêng từng lý do (L19): mở khóa giờ ngủ lúc 00:20 không được bỏ
        # hạn mức của ngày hay giờ ngủ tối nay, và ngược lại.
        quota_override = lock_state.override_active(self.cache, now_dt)
        schedule_override = lock_state.schedule_override_active(self.cache, now_dt)

        self._fire_warnings(remaining, now_dt, quota_override)
        if self._policy:
            self._check_schedule(now_dt, schedule_override)
        self._enforce_grace_and_lock(used, remaining, now_dt, quota_override)

    def _notify_lock_change(self):
        if self.on_lock_change:
            try:
                self.on_lock_change()
            except Exception as e:
                logger.error(f"Lỗi on_lock_change: {e}")

    def _fire_warnings(self, remaining: int, now_dt: datetime, quota_override: bool = False):
        """Cảnh báo tại 10/5/1 phút còn lại (mỗi ngưỡng 1 lần/ngày; bố mẹ cho thêm
        giờ thì báo lại các ngưỡng nằm trong phần giờ mới)."""
        cur_day = self._watermark_day(now_dt)
        st = self.cache.get_state("quota_warn_state", {"date": "", "fired": []}) or {}
        if st.get("date") != cur_day:
            st = {"date": cur_day, "fired": []}
        fired: List[int] = st.get("fired", [])
        limit = self.limit_for(now_dt)
        prev_limit = st.get("limit")
        # Chỉ xét khi HẠN MỨC tăng: trừ lại phút không thao tác cũng làm số phút còn
        # lại nhích lên, nhưng không phải lý do để báo lặp
        if prev_limit is not None and limit > prev_limit:
            fired = [th for th in fired if th >= remaining]
        # Các ngưỡng vừa vượt qua: chỉ báo MỘT lần với ngưỡng nhỏ nhất (vd: phụ
        # huynh hạ hạn mức đột ngột còn 1 phút thì không bắn dồn 10/5/1).
        crossed = [th for th in QUOTA_WARNING_THRESHOLDS if remaining <= th and th not in fired]
        changed = bool(crossed) or limit != prev_limit
        if crossed:
            fired.extend(crossed)
            # Đã quá hạn thì màn khóa tự giải thích; bố mẹ đã cho dùng tới hết hôm nay thì
            # không còn "sắp hết giờ"
            if remaining > 0 and not quota_override:
                self._warn("quota", remaining, min(crossed))
        if changed:
            st["fired"], st["limit"] = fired, limit
            self.cache.set_state("quota_warn_state", st)

        if not self._policy:
            return
        mins = self.minutes_until_schedule_lock(now_dt, max(QUOTA_WARNING_THRESHOLDS))
        if not mins:
            return
        block_at = (now_dt.replace(second=0, microsecond=0)).timestamp() + mins * 60
        key = f"{cur_day}@{int(block_at)}"
        ss = self.cache.get_state("sched_warn_state", {"key": "", "fired": []}) or {}
        if ss.get("key") != key:
            ss = {"key": key, "fired": []}
        # Như hạn mức: bật lịch khi chỉ còn 3 phút thì báo một lần, không báo dồn 10 rồi 5
        crossed = [th for th in QUOTA_WARNING_THRESHOLDS if mins <= th and th not in ss["fired"]]
        if crossed:
            ss["fired"].extend(crossed)
            self._warn("schedule", mins, min(crossed))
        self.cache.set_state("sched_warn_state", ss)

    def minutes_until_schedule_lock(self, now_dt: datetime, horizon: int = 24 * 60) -> Optional[int]:
        """Số phút tới lúc máy khóa theo lịch (0 = đang ngoài giờ, None = không khóa trong
        `horizon`). Bố mẹ đang cho dùng ngoài giờ tới lúc nào thì tính từ lúc đó, để con
        vẫn được báo trước 10/5/1 phút khi quãng này sắp hết."""
        until = lock_state.schedule_override_until(self.cache)
        if until is None or until <= now_dt:
            return minutes_until_blocked(self._policy, now_dt, horizon_minutes=horizon)
        wait = int((until - now_dt.replace(second=0, microsecond=0)).total_seconds() // 60)
        if wait > horizon:
            return None
        more = minutes_until_blocked(self._policy, until, horizon_minutes=horizon - wait)
        return None if more is None else wait + more

    def _warn(self, kind: str, remaining: int, threshold: int):
        logger.info(f"Cảnh báo {kind}: còn {remaining} phút (ngưỡng {threshold})")
        if self.event_queue is not None:
            try:
                self.event_queue.quota_warning(remaining)
            except Exception:
                pass
        cb = self.on_quota_warning if kind == "quota" else (self.on_schedule_warning or self.on_quota_warning)
        if cb:
            try:
                cb(remaining, threshold)
            except Exception as e:
                logger.error(f"Lỗi callback cảnh báo: {e}")

    def _check_schedule(self, now_dt: datetime, override: bool):
        allowed, reason = is_time_allowed(self._policy, now_dt)
        if not allowed and not override:
            if lock_state.add(self.cache, lock_state.SCHEDULE, reason):
                logger.warning(f"Khóa theo lịch: {reason}")
                self._record_locked("schedule")
                self._notify_lock_change()
        elif lock_state.remove(self.cache, lock_state.SCHEDULE):
            logger.info("Vào khung giờ được dùng — mở khóa theo lịch")
            self._notify_lock_change()

    def _enforce_grace_and_lock(self, used: int, remaining: int, now_dt: datetime, override: bool):
        if remaining > 0 or override:
            if self.cache.get_state("grace_started_at") is not None:
                self.cache.set_state("grace_started_at", None)
            if lock_state.remove(self.cache, lock_state.QUOTA):
                logger.info("Còn hạn mức (được cộng giờ / ngày mới) — mở khóa")
                self._notify_lock_change()
            return

        if lock_state.QUOTA in lock_state.reasons(self.cache):
            return
        grace_started = self.cache.get_state("grace_started_at")
        if grace_started is None:
            self.cache.set_state("grace_started_at", now_dt.isoformat())
            logger.warning(f"Hết hạn mức ({used}/{self.limit_for(now_dt)}) - ân hạn {QUOTA_GRACE_SECONDS}s")
            return
        try:
            started = datetime.fromisoformat(grace_started)
        except ValueError:
            started = now_dt
        if (now_dt - started).total_seconds() >= QUOTA_GRACE_SECONDS:
            lock_state.add(
                self.cache, lock_state.QUOTA, f"Đã dùng hết {self.limit_for(now_dt)} phút của hôm nay"
            )
            self._record_locked("quota")
            logger.warning("Qua thời gian ân hạn - khóa máy")
            if self.on_limit_exceeded:
                self.on_limit_exceeded()
            self._notify_lock_change()

    # ==========================================
    # Helpers
    # ==========================================
    def _watermark_day(self, now_dt: datetime) -> str:
        today = now_dt.strftime("%Y-%m-%d")
        stored = (self.cache.get_state("usage_today", {}) or {}).get("date", "")
        return today if today > stored else stored

    def _record_locked(self, why: str):
        if self.event_queue is None:
            return
        try:
            self.event_queue.locked(why)
        except Exception:
            pass

    def get_minutes_used_today(self) -> int:
        return self.cache.get_usage_today()
