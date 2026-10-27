"""Windows Service cho OGK Agent.

Đăng ký service:
    python -m agent.service install
    python -m agent.service start

Service chạy nền với quyền LocalSystem, chịu trách nhiệm:
- Heartbeat mỗi 60s + WebSocket realtime
- Chặn ứng dụng
- DNS proxy
- Screen time counter
- Lưu event vào local cache
- NT1: thông báo khi khởi động

Tray UI là process RIÊNG, chạy dưới quyền user.
Hai bên giao tiếp qua LocalServer (HTTP 127.0.0.1 có token).
"""

import sys
import time
import threading
import logging
from pathlib import Path
from typing import Optional

# Đảm bảo project root trong sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ==========================================
# Class quản lý Agent (dùng chung cho service & dev mode)
# ==========================================
class AgentCore:
    """Lõi của Agent - quản lý tất cả module con."""

    def __init__(self):
        from agent.config import load_config
        from agent.client import ServerClient
        from agent.local_cache import LocalCache
        from agent.events import EventQueue
        from agent.heartbeat import HeartbeatThread
        from agent.screentime import ScreenTimeCounter
        from agent.app_controller import AppController
        from agent.local_server import LocalServer

        self.logger = logging.getLogger("ogk.agent.core")

        # Load config
        self.config = load_config()

        # Khởi tạo các thành phần
        self.client = ServerClient()
        self.cache = LocalCache()
        self.events = EventQueue(self.cache, self.client)
        self.heartbeat = HeartbeatThread(
            self.client,
            self.cache,
            on_policy_update=self._on_policy_update,
            on_force_lock=self._on_force_lock,
            on_offline_fail_closed=self._on_offline_fail_closed,
        )
        self.screentime = ScreenTimeCounter(
            self.cache,
            on_limit_exceeded=self._on_lock_exceeded,
            on_quota_warning=self._on_quota_warning,
            on_clock_tamper=self._on_clock_tamper,
            event_queue=self.events,
        )
        self.app_controller = AppController(
            self.events,
            on_block_attempt=self._on_app_blocked,
        )

        # DNS proxy - optional
        self.dns_proxy = None
        try:
            from agent.dns_proxy import DNSProxy
            self.dns_proxy = DNSProxy(
                self.events,
                on_block=self._on_web_blocked,
            )
        except ImportError:
            self.logger.warning("DNS proxy không khả dụng (thiếu dnslib)")

        # WebSocket client (yêu cầu 2.1: nhận lệnh realtime)
        self.ws_client = None
        self._ws_thread = None
        self._ws_stop = threading.Event()
        try:
            from agent.ws_client import AgentWebSocketClient
            self.ws_client = AgentWebSocketClient(
                on_lock_now=self._on_force_lock,
                on_unlock=self._on_unlock,
                on_policy_update=self._on_policy_update,
                on_notify=self._on_notify_received,
            )
        except Exception as e:
            self.logger.warning(f"WebSocket client không khả dụng: {e}")

        # Local server (cho Tray UI)
        self.local_server = LocalServer(
            self.cache,
            get_status_func=self._get_status,
            on_request_extra_time=self._handle_extra_time_request,
            on_report_false_block=self._handle_false_block_report,
        )

        # Apply policy đã lưu trong cache (nếu có)
        saved_policy = self.cache.get_state("current_policy", {})
        if saved_policy:
            self._apply_policy(saved_policy)

    # ==========================================
    # Lifecycle
    # ==========================================
    def start(self):
        """Khởi động tất cả module."""
        self.logger.info("Agent starting...")
        self.events.start()
        self.heartbeat.start()
        self.screentime.start()
        self.app_controller.start()
        if self.dns_proxy:
            try:
                self.dns_proxy.start()
            except Exception as e:
                self.logger.warning(f"DNS proxy không khởi động được: {e}")
        self.local_server.start()

        # Khởi động WebSocket client (realtime push từ server)
        if self.ws_client:
            self._start_ws_loop()

        # NT1: Thông báo cho con biết agent đang chạy
        self._notify_startup()

        self.logger.info("Agent started")

    def stop(self):
        """Dừng tất cả module."""
        self.logger.info("Agent stopping...")
        self._ws_stop.set()
        try:
            self.events.flush_now()
        except Exception:
            pass
        self.events.stop()
        self.heartbeat.stop()
        self.screentime.stop()
        self.app_controller.stop()
        if self.dns_proxy:
            self.dns_proxy.stop()
        self.local_server.stop()
        self.logger.info("Agent stopped")

    # ==========================================
    # WebSocket loop
    # ==========================================
    def _start_ws_loop(self):
        """Chạy WebSocket client trong thread riêng, tự kết nối lại khi mất."""
        def loop():
            import asyncio
            asyncio.run(self._ws_main())

        self._ws_thread = threading.Thread(target=loop, daemon=True, name="ws-client")
        self._ws_thread.start()

    async def _ws_main(self):
        """Vòng lặp chính: kết nối lại liên tục nếu rớt."""
        import asyncio
        while not self._ws_stop.is_set():
            try:
                device_id = self.cache.get_state("device_id")
                if device_id:
                    await self.ws_client.connect_and_listen(device_id)
            except Exception as e:
                self.logger.warning(f"WS client lỗi: {e}. Thử lại sau 30s")
            # Chờ rồi thử lại
            for _ in range(30):
                if self._ws_stop.is_set():
                    return
                await asyncio.sleep(1)

    # ==========================================
    # NT1: Thông báo khi khởi động
    # ==========================================
    def _notify_startup(self):
        """NT1: thông báo cho con biết agent đang chạy.

        Cách làm: ghi 1 message vào local_server, Tray UI sẽ poll/đọc và
        hiển thị balloon notification khi user mở máy.
        """
        try:
            from datetime import datetime
            self.cache.set_state("startup_notified_at", datetime.utcnow().isoformat())
            self.logger.info("NT1: Đã ghi nhận thời điểm khởi động. "
                             "Tray UI sẽ hiển thị thông báo khi user mở máy.")
        except Exception as e:
            self.logger.warning(f"Không ghi được startup notification: {e}")

    # ==========================================
    # Callback
    # ==========================================
    def _on_policy_update(self, policy: dict):
        """Khi nhận policy mới từ server (qua heartbeat HOẶC WebSocket)."""
        self._apply_policy(policy)

    def _on_force_lock(self):
        """Server yêu cầu khóa máy ngay."""
        self.logger.warning("Server yêu cầu khóa máy")
        self.cache.set_state("is_locked", True)
        self.app_controller.set_locked(True)
        if self.dns_proxy:
            self.dns_proxy.set_locked(True)
        # Ghi event để dashboard thấy
        try:
            self.events.record(
                event_type="force_locked",
                app_name="",
                duration_seconds=0,
            )
        except Exception:
            pass

    def _on_offline_fail_closed(self):
        """Offline >= N ngày (spec §2.3 - quyết định fail-closed của nhóm):

        Giữ chính sách ĐÃ CẤU (cache) + tự động khóa máy, KHÔNG mở tự do.
        Agent tiếp tục đếm giờ và đệm sự kiện trong khi offline; khi server
        trở lại, fail-closed được reset sau 1 heartbeat thành công.
        """
        self.logger.warning(
            "Fail-closed: giữ chính sách cache + khóa máy vì offline quá lâu"
        )
        # Áp lại policy cache (nếu có) để chặn app/domain vẫn hoạt động
        cached_policy = self.cache.get_state("current_policy", {})
        if cached_policy:
            self._apply_policy(cached_policy)
        self.cache.set_state("is_locked", True)
        self.app_controller.set_locked(True)
        if self.dns_proxy:
            self.dns_proxy.set_locked(True)
        try:
            self.events.record(
                event_type="offline_fail_closed",
                app_name="",
                duration_seconds=0,
            )
        except Exception:
            pass

    def _on_unlock(self):
        """Server mở khóa máy."""
        self.logger.info("Server mở khóa máy")
        self.cache.set_state("is_locked", False)
        self.app_controller.set_locked(False)
        if self.dns_proxy:
            self.dns_proxy.set_locked(False)

    def _on_notify_received(self, title: str, message: str):
        """NT1: Nhận notification từ server (qua WS), lưu để Tray UI hiển thị."""
        from datetime import datetime
        self.cache.set_state("last_notification", {
            "title": title,
            "message": message,
            "timestamp": datetime.utcnow().isoformat(),
            "read": False,
        })
        self.logger.info(f"NT1: Nhận notification: {title}")

    def _on_lock_exceeded(self):
        """Vượt giới hạn thời gian (đã qua ân hạn) → tự khóa máy."""
        self.logger.warning("Vượt giới hạn thời gian - tự khóa máy")
        self.cache.set_state("is_locked", True)
        self.app_controller.set_locked(True)
        if self.dns_proxy:
            self.dns_proxy.set_locked(True)

    def _on_quota_warning(self, remaining: int, threshold: int):
        """Cảnh báo quota (spec F1: 10/5/1 phút) - hiển thị cho con qua Tray UI."""
        self.logger.info(f"Cảnh báo quota: còn {remaining} phút (ngưỡng {threshold})")
        self.cache.set_state("quota_warning", {
            "remaining_minutes": remaining,
            "threshold": threshold,
            "grace_seconds": 60,
            "message": f"Còn {remaining} phút trước khi máy bị khóa. Hãy lưu bài nhé!",
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    def _on_clock_tamper(self, rollback_seconds: int):
        """Phát hiện lùi đồng hồ (spec F1): quota không tăng, ghi nhận sự kiện."""
        self.logger.warning(f"Đồng hồ bị lùi {rollback_seconds}s - quota không thay đổi")
        self.cache.set_state("clock_tamper_detected", {
            "rollback_seconds": rollback_seconds,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        })

    def _on_app_blocked(self, app_name: str):
        """App bị chặn (NT4: đã ghi event)."""
        self.logger.info(f"App blocked: {app_name}")

    def _on_web_blocked(self, domain: str):
        """Web bị chặn (NT4: đã ghi event)."""
        self.logger.info(f"Web blocked: {domain}")

    def _apply_policy(self, policy: dict):
        """Áp dụng policy vào các module (kiểm tra toàn vẹn F4 trước)."""
        if not policy:
            return

        # F4: kiểm tra chữ ký HMAC (spec F4: "agent từ chối chính sách
        # bị sửa đổi"). Policy KỊP có chữ ký mà SAI -> từ chối, giữ policy
        # cũ (fail-safe), ghi sự kiện + thông báo cho con (NT4).
        from shared.policy_integrity import verify_policy
        ok, reason = verify_policy(policy)
        if not ok:
            self.logger.warning(f"Từ chối policy: {reason}")
            self.cache.set_state("policy_rejected", {
                "reason": reason,
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            })
            try:
                self.events.record(event_type="policy_tampered", app_name="", domain="")
            except Exception:
                pass
            return

        self.logger.info(f"Applying policy v{policy.get('policy_version', '?')}: "
                         f"max={policy.get('max_minutes_per_day')}min")
        if "max_minutes_per_day" in policy:
            self.screentime.set_limit(policy["max_minutes_per_day"])
        if "blocked_apps" in policy:
            self.app_controller.update_policy(
                policy.get("blocked_apps", []),
                blocked_app_hashes=policy.get("blocked_app_hashes"),
            )
        if self.dns_proxy and "blocked_domains" in policy:
            self.dns_proxy.update_policy(
                policy.get("blocked_domains", []),
                policy.get("allowed_domains", []),
            )

    def _get_status(self) -> dict:
        """Trả về trạng thái hiện tại cho Tray UI."""
        policy = self.cache.get_state("current_policy", {})
        return {
            "current_policy": policy,
            "max_minutes_per_day": policy.get("max_minutes_per_day", 0),
            "is_locked": self.cache.get_state("is_locked", False),
            "startup_notified_at": self.cache.get_state("startup_notified_at"),
            "last_notification": self.cache.get_state("last_notification"),
        }

    def _handle_extra_time_request(self, body: dict):
        """Con gửi yêu cầu xin thêm giờ."""
        try:
            result = self.client.create_request(
                request_type="extra_time",
                reason=body.get("reason", "Con xin thêm giờ"),
                extra_minutes=body.get("extra_minutes", 15),
            )
            self.logger.info(f"Yêu cầu xin thêm giờ đã gửi: id={result.get('id')}")
        except Exception as e:
            self.logger.error(f"Không gửi được yêu cầu: {e}")

    def _handle_false_block_report(self, body: dict):
        """Con báo chặn nhầm."""
        try:
            self.client.create_request(
                request_type="report_false_block",
                reason=body.get("reason", "Bị chặn nhầm"),
                context=body,
            )
            self.logger.info("Báo cáo chặn nhầm đã gửi")
        except Exception as e:
            self.logger.error(f"Không gửi được báo cáo: {e}")


# ==========================================
# Windows Service wrapper (pywin32)
# ==========================================
def run_as_service():
    """Chạy Agent như một Windows Service chạy LocalSystem."""
    try:
        import win32serviceutil
        import win32service
        import win32event
        import servicemanager
    except ImportError:
        print("pywin32 chưa cài. Chạy: pip install pywin32")
        sys.exit(1)

    class OGKAgentService(win32serviceutil.ServiceFramework):
        """Windows Service thực sự.

        Chạy với quyền LocalSystem (yêu cầu 2.2: 'Chạy dưới LocalSystem').
        pywin32 mặc định chạy với LocalSystem khi không chỉ định account.
        Service Recovery được set qua scripts/install_service.bat.
        """

        _svc_name_ = "OGKAgent"
        _svc_display_name_ = "OGK Parental Control Agent"
        _svc_description_ = "Giám sát và hỗ trợ việc sử dụng máy tính của trẻ em - chạy LocalSystem"
        # pywin32 mặc định dùng LocalSystem nếu không set _svc_account_name_

        def __init__(self, args):
            win32serviceutil.ServiceFramework.__init__(self, args)
            self.stop_event = win32event.CreateEvent(None, 0, 0, 0)
            self.core: Optional[AgentCore] = None

        def SvcStop(self):
            """Được gọi khi service được yêu cầu dừng."""
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self.stop_event)
            if self.core:
                self.core.stop()

        def SvcDoRun(self):
            """Được gọi khi service bắt đầu chạy."""
            servicemanager.LogMsg(
                servicemanager.EVENTLOG_INFORMATION_TYPE,
                servicemanager.PYS_SERVICE_STARTED,
                (self._svc_name_, ""),
            )
            servicemanager.LogInfoMsg(
                "OGK Agent đang khởi động... Bố mẹ đang hỗ trợ bạn dùng máy an toàn."
            )
            try:
                self.core = AgentCore()
                self.core.start()
                # Chờ tín hiệu dừng
                win32event.WaitForSingleObject(self.stop_event, win32event.INFINITE)
            except Exception as e:
                servicemanager.LogErrorMsg(str(e))
            finally:
                if self.core:
                    self.core.stop()

    if len(sys.argv) == 1:
        # Chạy từ Service Control Manager
        try:
            servicemanager.Initialize()
            servicemanager.PrepareToHostSingle(OGKAgentService)
            servicemanager.StartServiceCtrlDispatcher()
        except Exception as e:
            print(f"Lỗi service: {e}")
            sys.exit(1)
    else:
        # Chạy từ command line: install, start, stop, remove
        win32serviceutil.HandleCommandLine(OGKAgentService)


if __name__ == "__main__":
    run_as_service()
