"""Heartbeat 60 giây (spec §2.3).

Agent gửi: phút đã dùng hôm nay + ngày, trạng thái khóa, policy_version +
chữ ký policy đang áp. Server trả: policy_version mới nhất (lệch → lấy
policy mới; server gửi kèm new_policy, agent vẫn kiểm tra chữ ký HMAC),
và các LỆNH CHỜ (khóa/mở khóa/cộng giờ) chưa giao được qua WebSocket.

Fail-closed (quyết định của nhóm): mất liên lạc ≥ OFFLINE_FAIL_CLOSED_DAYS
ngày → giữ chính sách đã lưu và khóa máy, không "mở tự do" chỉ vì server
vắng mặt (NT6). Liên lạc lại thành công → callback on_online.
"""

import logging
import threading
from datetime import datetime
from typing import Callable, Optional

from shared.constants import HEARTBEAT_INTERVAL_SECONDS, OFFLINE_FAIL_CLOSED_DAYS
from agent.local_cache import LocalCache

logger = logging.getLogger("ogk.agent.heartbeat")


class HeartbeatThread:

    def __init__(
        self,
        client,
        cache: LocalCache,
        on_policy_update: Optional[Callable[[dict], None]] = None,
        on_force_lock: Optional[Callable[[], None]] = None,
        on_offline_fail_closed: Optional[Callable[[], None]] = None,
        on_command: Optional[Callable[[dict], None]] = None,
        on_online: Optional[Callable[[], None]] = None,
        on_revoked: Optional[Callable[[], None]] = None,
        current_policy: Optional[Callable[[], dict]] = None,
    ):
        self.client = client
        self.cache = cache
        self.on_policy_update = on_policy_update
        self.on_force_lock = on_force_lock
        self.on_offline_fail_closed = on_offline_fail_closed
        self.on_command = on_command
        self.on_online = on_online
        self.on_revoked = on_revoked
        self.current_policy = current_policy or (lambda: self.cache.get_state("current_policy", {}) or {})
        self._stop_event = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._beats = 0

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="heartbeat")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout=5)

    def trigger_now(self):
        """Gửi heartbeat sớm (vd sau khi nhận lệnh add_time qua WS)."""
        self._wake.set()

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                self._send_once()
            except Exception as e:
                logger.error(f"Lỗi heartbeat: {e}")
            self._wake.wait(HEARTBEAT_INTERVAL_SECONDS)
            self._wake.clear()

    def _send_once(self):
        usage = self.cache.get_usage_today()
        policy = self.current_policy() or {}
        try:
            result = self.client.heartbeat(
                usage_minutes_today=usage,
                usage_date=self.cache.get_usage_date() if hasattr(self.cache, "get_usage_date") else None,
                is_locked=bool(self.cache.get_state("is_locked", False)),
                pending_events_count=self.cache.count_pending(),
                policy_version=policy.get("policy_version"),
                policy_signature=policy.get("policy_signature"),
            )
        except Exception as e:
            if type(e).__name__ == "DeviceRevokedError":
                logger.error("Thiết bị đã bị phụ huynh gỡ — dừng agent")
                if self.on_revoked:
                    self.on_revoked()
                return
            logger.warning(f"Heartbeat thất bại: {e}")
            self._check_offline_fail_closed()
            return

        self.cache.set_state("last_heartbeat_success_at", datetime.utcnow().isoformat())
        if self.on_online:
            try:
                self.on_online()
            except Exception as e:
                logger.error(f"Lỗi on_online: {e}")

        # Policy mới (lệch phiên bản/chữ ký)
        new_pol = result.get("new_policy")
        if result.get("policy_updated") or (new_pol and new_pol.get("policy_signature")
                                            != policy.get("policy_signature")):
            if not new_pol:
                try:
                    new_pol = self.client.get_policy()
                except Exception as e:
                    logger.warning(f"Không lấy được policy mới: {e}")
                    new_pol = None
            if new_pol and self.on_policy_update:
                logger.info(f"Nhận policy v{new_pol.get('policy_version')} từ server")
                self.on_policy_update(new_pol)

        # Lệnh chờ (giao qua heartbeat khi WS không sẵn sàng)
        commands = result.get("commands") or []
        for cmd in commands:
            if self.on_command:
                try:
                    self.on_command(cmd)
                except Exception as e:
                    logger.error(f"Lỗi xử lý lệnh {cmd.get('action')}: {e}")
        if not commands and result.get("force_lock") and self.on_force_lock:
            self.on_force_lock()

        # NT5: làm mới báo cáo + nhật ký luật cho trẻ xem (mỗi 5 heartbeat)
        self._beats += 1
        if self._beats % 5 == 1:
            self.refresh_child_views()

    def refresh_child_views(self):
        try:
            stats = self.client.get_usage_stats(days=7)
            if stats and "error" not in stats:
                stats["computed_at"] = datetime.utcnow().isoformat()
                self.cache.set_state("usage_stats_7d", stats)
        except Exception as e:
            logger.debug(f"Không lấy được báo cáo: {e}")
        try:
            audit = self.client.get_audit_log(page=1, page_size=30)
            if audit and "error" not in audit:
                audit["computed_at"] = datetime.utcnow().isoformat()
                self.cache.set_state("audit_log_cache", audit)
        except Exception as e:
            logger.debug(f"Không lấy được nhật ký: {e}")

    def _check_offline_fail_closed(self):
        last = self.cache.get_state("last_heartbeat_success_at")
        if not last:
            # Chưa từng liên lạc được: chưa có policy nào đáng tin → khóa (NT6)
            if self.on_offline_fail_closed:
                self.on_offline_fail_closed()
            return
        try:
            last_dt = datetime.fromisoformat(last)
        except ValueError:
            return
        offline_days = (datetime.utcnow() - last_dt).days
        if offline_days >= OFFLINE_FAIL_CLOSED_DAYS:
            logger.warning(f"Offline {offline_days} ngày (>= {OFFLINE_FAIL_CLOSED_DAYS}) → fail-closed")
            if self.on_offline_fail_closed:
                self.on_offline_fail_closed()

    def send_once_sync(self):
        self._send_once()
