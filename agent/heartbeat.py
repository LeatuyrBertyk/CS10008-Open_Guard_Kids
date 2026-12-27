"""Heartbeat 60 giây (spec §2.3).

Agent gửi: phút đã dùng hôm nay + ngày, trạng thái khóa, policy_version +
chữ ký policy đang áp. Server trả: policy_version mới nhất (lệch → lấy
policy mới; server gửi kèm new_policy, agent vẫn kiểm tra chữ ký HMAC),
và các LỆNH CHỜ (khóa/mở khóa/cộng giờ) chưa giao được qua WebSocket.

Mất kết nối thì thử lại sau vài giây chứ không đợi đủ 60 giây: lệnh bố mẹ bấm lúc
máy con mất mạng phải tới ngay khi có mạng lại.

Fail-closed (quyết định của nhóm): mất liên lạc ≥ OFFLINE_FAIL_CLOSED_DAYS
ngày → giữ chính sách đã lưu và khóa máy, không "mở tự do" chỉ vì server
vắng mặt (NT6). Liên lạc lại thành công → callback on_online.
"""

import logging
import threading
import time
from datetime import datetime
from typing import Callable, Optional

from agent import clock
from agent.local_cache import LocalCache
from shared.constants import CHILD_REPORT_DAYS, HEARTBEAT_INTERVAL_SECONDS, OFFLINE_FAIL_CLOSED_DAYS

logger = logging.getLogger("ogk.agent.heartbeat")

# Khóa, luật mới, câu trả lời thường tới sát nhau: gộp thành một nhịp, không gửi dồn
MIN_GAP_SECONDS = 2
# Nhịp vừa rồi không tới được server: thử lại sau bấy lâu (máy ảo 25/12: khóa chậm 1 phút)
OFFLINE_RETRY_SECONDS = 5
# Mất mạng lâu thì nhật ký chỉ ghi lần đầu và mỗi 10 phút
OFFLINE_LOG_SECONDS = 600


def store_tasks(cache, tasks) -> bool:
    """Lưu danh sách nhiệm vụ (từ heartbeat hoặc tin WS "tasks") cho khay hiện. Sai kiểu → bỏ qua."""
    if not isinstance(tasks, list):
        return False
    cache.set_state(
        "tasks",
        [
            {
                "id": t.get("id"),
                "title": str(t.get("title") or "")[:120],
                "reward_minutes": int(t.get("reward_minutes") or 0),
                "status": t.get("status"),
            }
            for t in tasks
            if isinstance(t, dict)
        ][:20],
    )
    return True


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
        on_clock_jump: Optional[Callable[[int], None]] = None,
        on_notices: Optional[Callable[[list], None]] = None,
    ):
        self.client = client
        self.cache = cache
        self.on_policy_update = on_policy_update
        self.on_force_lock = on_force_lock
        self.on_offline_fail_closed = on_offline_fail_closed
        self.on_command = on_command
        self.on_online = on_online
        self.on_revoked = on_revoked
        self.on_clock_jump = on_clock_jump
        self.on_notices = on_notices
        self.current_policy = current_policy or (lambda: self.cache.get_state("current_policy", {}) or {})
        self._stop_event = threading.Event()
        self._wake = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._beats = 0
        self._views_stale = False  # luật / yêu cầu vừa đổi → tải lại nhật ký cho trẻ ngay
        self._retry_after = 0.0  # server báo gửi quá dày (429): giây phải chờ
        self._offline = False  # nhịp vừa rồi không tới được server
        self._offline_logged_at: Optional[float] = None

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
            self._retry_after = 0.0
            self._offline = False
            try:
                self._send_once()
            except Exception as e:
                logger.error(f"Lỗi heartbeat: {e}")
            if self._retry_after:  # nhịp vừa rồi chưa tới server: gửi lại ngay khi được phép
                self._stop_event.wait(self._retry_after)
            else:
                self._stop_event.wait(MIN_GAP_SECONDS)
                gap = OFFLINE_RETRY_SECONDS if self._offline else HEARTBEAT_INTERVAL_SECONDS
                self._wake.wait(gap - MIN_GAP_SECONDS)
            self._wake.clear()

    @staticmethod
    def _retry_after_of(e: Exception) -> float:
        """Số giây server bảo chờ (429 + Retry-After); 0 nếu là lỗi khác."""
        resp = getattr(e, "response", None)
        if getattr(resp, "status_code", None) != 429:
            return 0.0
        try:
            wait = float(resp.headers.get("Retry-After"))
        except (TypeError, ValueError):
            wait = 10.0
        return min(max(wait, MIN_GAP_SECONDS), HEARTBEAT_INTERVAL_SECONDS)

    def _log_failure(self, e: Exception) -> None:
        now = time.monotonic()
        if self._offline_logged_at is not None and now - self._offline_logged_at < OFFLINE_LOG_SECONDS:
            logger.debug(f"Heartbeat vẫn thất bại: {e}")
            return
        self._offline_logged_at = now
        logger.warning(f"Heartbeat thất bại: {e}")

    def _send_once(self):
        usage = self.cache.get_usage_today()
        policy = self.current_policy() or {}
        # L18: số phút cuối của các ngày đã qua (vd máy offline qua nửa đêm)
        history = self.cache.get_unsent_usage_days() if hasattr(self.cache, "get_unsent_usage_days") else []
        kwargs = {"usage_history": history} if history else {}
        seen_notices = self.cache.get_state("seen_notices") or []
        if seen_notices:
            kwargs["ack_notice_ids"] = seen_notices[-50:]
        try:
            result = self.client.heartbeat(
                usage_minutes_today=usage,
                usage_date=self.cache.get_usage_date() if hasattr(self.cache, "get_usage_date") else None,
                is_locked=bool(self.cache.get_state("is_locked", False)),
                pending_events_count=self.cache.count_pending(),
                policy_version=policy.get("policy_version"),
                policy_signature=policy.get("policy_signature"),
                ack_command_ids=(self.cache.get_state("done_commands", []) or [])[-50:],
                **kwargs,
            )
        except Exception as e:
            if type(e).__name__ == "DeviceRevokedError":
                logger.error("Thiết bị đã bị phụ huynh gỡ — dừng agent")
                if self.on_revoked:
                    self.on_revoked()
                return
            if type(e).__name__ == "DeviceAuthRejectedError":
                # Token bị từ chối nhưng máy chưa bị gỡ: KHÔNG tự gỡ/mở khóa;
                # giữ luật hiện tại như khi mất mạng, ghi lại để báo cần ghép đôi lại
                logger.error(f"Server từ chối token thiết bị (chưa bị gỡ): {e}")
                if not self.cache.get_state("auth_rejected_at"):
                    self.cache.set_state("auth_rejected_at", datetime.utcnow().isoformat())
            else:
                self._retry_after = self._retry_after_of(e)
                # Server có trả lời (mã lỗi HTTP) thì giữ nhịp 60 giây, không dồn thêm việc
                self._offline = getattr(e, "response", None) is None
                self._log_failure(e)
            self._check_offline_fail_closed()
            return

        if self._offline_logged_at is not None:
            self._offline_logged_at = None
            logger.info("Đã liên lạc lại được với máy chủ")

        # Đồng hồ tin cậy (spec F1): mốc UTC + múi giờ gia đình từ server
        clock.on_server_time(
            result.get("server_time"),
            result.get("tz_offset_minutes"),
            float(result.get("_rtt", 0) or 0),
            on_jump=self.on_clock_jump,
        )
        # Bộ đếm lỡ ở ngày tương lai thì kéo về TRƯỚC khi bỏ hàng chờ: số phút của
        # chính hôm nay có thể đang nằm trong đó
        self.cache.get_usage_today()
        if history:
            self.cache.ack_usage_days([h["date"] for h in history])

        if self.cache.get_state("auth_rejected_at"):
            self.cache.set_state("auth_rejected_at", None)
        # F1: nhiệm vụ thưởng giờ bố mẹ giao (hiện trên biểu tượng khay)
        store_tasks(self.cache, result.get("tasks"))
        self.cache.set_state("last_heartbeat_success_at", clock.utc_now().isoformat())
        if self.on_online:
            try:
                self.on_online()
            except Exception as e:
                logger.error(f"Lỗi on_online: {e}")

        # Policy mới (lệch phiên bản/chữ ký)
        new_pol = result.get("new_policy")
        if result.get("policy_updated") or (
            new_pol and new_pol.get("policy_signature") != policy.get("policy_signature")
        ):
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

        # Câu trả lời của bố mẹ chưa chắc đã tới máy này (lúc bố mẹ trả lời máy đang rớt mạng)
        notices = result.get("notices")
        if isinstance(notices, list) and notices and self.on_notices:
            try:
                self.on_notices(notices)
            except Exception as e:
                logger.error(f"Lỗi hiện câu trả lời của bố mẹ: {e}")

        # NT5: làm mới báo cáo + nhật ký luật cho trẻ xem (mỗi 5 heartbeat, và ngay
        # sau khi luật đổi / bố mẹ trả lời — máy ảo 17/12: thông báo "bố mẹ đổi
        # luật" đã hiện mà tab "Bố mẹ đã thay đổi gì" vẫn là bản cũ tới 5 phút)
        self._beats += 1
        if self._beats % 5 == 1 or self._views_stale:
            self._views_stale = False
            self.refresh_child_views()

    def refresh_child_views_soon(self):
        """Gọi khi luật vừa đổi / có phản hồi của bố mẹ: nhịp heartbeat kế tiếp
        (gửi ngay) tải lại báo cáo và nhật ký cho trẻ."""
        self._views_stale = True
        self.trigger_now()

    def refresh_child_views(self):
        try:
            for days in CHILD_REPORT_DAYS:
                stats = self.client.get_usage_stats(days=days)
                if not stats or "error" in stats:
                    break
                stats["computed_at"] = datetime.utcnow().isoformat()
                self.cache.set_state(f"usage_stats_{days}d", stats)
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
        # Giờ tin cậy: đồng hồ Windows sai vài ngày không được tính là mất kết nối vài ngày
        offline_days = (clock.utc_now() - last_dt).days
        if offline_days >= OFFLINE_FAIL_CLOSED_DAYS:
            logger.warning(f"Offline {offline_days} ngày (>= {OFFLINE_FAIL_CLOSED_DAYS}) → fail-closed")
            if self.on_offline_fail_closed:
                self.on_offline_fail_closed()

    def send_once_sync(self):
        self._send_once()
