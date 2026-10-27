"""Module heartbeat: gửi tín hiệu "tôi vẫn sống" lên server mỗi 60s.

Đồng thời nhận policy mới (nếu phụ huynh vừa thay đổi) và lệnh
force_lock (nếu hết giờ).

Chế độ offline (spec §2.3, fail-closed): nếu không liên lạc được với
server >= OFFLINE_FAIL_CLOSED_DAYS ngày, agent giữ chính sách ĐÃ CẤU
(cache) và tự chuyển sang chế độ khóa — không bao giờ "mở tự do" chỉ
vì server vắng mặt (quyết định của nhóm, bảo vệ khi vấn đáp).
"""

import threading
import time
import logging
from typing import Optional, Callable
from datetime import datetime

from shared.constants import HEARTBEAT_INTERVAL_SECONDS, OFFLINE_FAIL_CLOSED_DAYS
from agent.client import ServerClient
from agent.local_cache import LocalCache

logger = logging.getLogger("ogk.agent.heartbeat")


class HeartbeatThread:
    """Thread chạy nền, gọi heartbeat mỗi HEARTBEAT_INTERVAL_SECONDS."""

    def __init__(
        self,
        client: ServerClient,
        cache: LocalCache,
        on_policy_update: Optional[Callable[[dict], None]] = None,
        on_force_lock: Optional[Callable[[], None]] = None,
        on_offline_fail_closed: Optional[Callable[[], None]] = None,
    ):
        """Khởi tạo.

        Args:
            client: ServerClient
            cache: LocalCache (để lấy usage_today, pending count, last success)
            on_policy_update: callback khi nhận policy mới
            on_force_lock: callback khi server yêu cầu khóa máy
            on_offline_fail_closed: callback khi offline >= N ngày (fail-closed)
        """
        self.client = client
        self.cache = cache
        self.on_policy_update = on_policy_update
        self.on_force_lock = on_force_lock
        self.on_offline_fail_closed = on_offline_fail_closed
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._current_policy: dict = {}

    def set_current_policy(self, policy: dict):
        """Cập nhật policy hiện tại (để so sánh)."""
        self._current_policy = policy

    def start(self):
        """Khởi động thread."""
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info(f"Heartbeat started (interval={HEARTBEAT_INTERVAL_SECONDS}s)")

    def stop(self):
        """Dừng thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("Heartbeat stopped")

    def _loop(self):
        """Vòng lặp chính."""
        while not self._stop_event.is_set():
            try:
                self._send_once()
            except Exception as e:
                logger.error(f"Lỗi heartbeat: {e}")
            self._stop_event.wait(HEARTBEAT_INTERVAL_SECONDS)

    def _send_once(self):
        """Gửi 1 lần heartbeat và xử lý response."""
        usage = self.cache.get_usage_today()
        pending = self.cache.count_pending()
        is_locked = self.cache.get_state("is_locked", False)

        try:
            result = self.client.heartbeat(
                usage_minutes_today=usage,
                is_locked=is_locked,
                pending_events_count=pending,
            )
        except Exception as e:
            logger.warning(f"Heartbeat thất bại: {e}")
            # Fail-closed (spec §2.3): theo dõi thời gian mất liên lạc;
            # khi vượt ngưỡng N ngày → khóa máy, không mở tự do.
            self._check_offline_fail_closed()
            return

        # Ghi nhận thời điểm liên lạc thành công (reset bộ đếm offline)
        self.cache.set_state(
            "last_heartbeat_success_at", datetime.utcnow().isoformat()
        )
        logger.debug(f"Heartbeat OK: usage={usage}min, pending={pending}")

        # Xử lý policy update
        if result.get("new_policy"):
            new_pol = result["new_policy"]
            if new_pol != self._current_policy:
                logger.info("Nhận policy mới từ server")
                self._current_policy = new_pol
                self.cache.set_state("current_policy", new_pol)
                if self.on_policy_update:
                    self.on_policy_update(new_pol)

        # Xử lý force lock
        if result.get("force_lock") and not is_locked:
            logger.warning("Server yêu cầu khóa máy")
            self.cache.set_state("is_locked", True)
            if self.on_force_lock:
                self.on_force_lock()

        # NT5: Mỗi heartbeat cũng lấy usage_stats cho con xem
        try:
            stats = self.client.get_usage_stats(days=7)
            if stats and "error" not in stats:
                stats["computed_at"] = datetime.utcnow().isoformat()
                self.cache.set_state("usage_stats_7d", stats)
        except Exception as e:
            logger.debug(f"Không lấy được usage stats: {e}")

        # NT5: Lấy audit log mới nhất
        try:
            audit = self.client.get_audit_log(page=1, page_size=20)
            if audit and "error" not in audit:
                audit["computed_at"] = datetime.utcnow().isoformat()
                self.cache.set_state("audit_log_cache", audit)
        except Exception as e:
            logger.debug(f"Không lấy được audit log: {e}")

    def _check_offline_fail_closed(self):
        """Nếu đã >= OFFLINE_FAIL_CLOSED_DAYS ngày không liên lạc được
        với server, kích hoạt chế độ khóa (fail-closed)."""
        last = self.cache.get_state("last_heartbeat_success_at")
        if not last:
            # Chưa từng liên lạc được (hoặc máy mới): chưa có policy nào
            # để áp → giữ chế độ khóa cho tới khi enroll + heartbeat OK.
            # Đây là hành vi fail-closed an toàn theo NT6.
            if self.on_offline_fail_closed:
                self.on_offline_fail_closed()
            return
        try:
            last_dt = datetime.fromisoformat(last)
        except ValueError:
            return
        offline_days = (datetime.utcnow() - last_dt).days
        if offline_days >= OFFLINE_FAIL_CLOSED_DAYS:
            logger.warning(
                f"Offline {offline_days} ngày (>= {OFFLINE_FAIL_CLOSED_DAYS}) "
                f"→ fail-closed: giữ chính sách cache + khóa máy"
            )
            if self.on_offline_fail_closed:
                self.on_offline_fail_closed()

    def send_once_sync(self):
        """Gửi heartbeat 1 lần (không qua thread) - dùng khi cần test."""
        self._send_once()
