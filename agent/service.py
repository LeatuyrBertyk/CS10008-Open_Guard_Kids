"""Lõi Agent (AgentCore) + Windows Service.

Service chạy LocalSystem (python -m agent.service install). Tray UI là tiến
trình RIÊNG trong phiên của trẻ (python -m agent.main --tray), nói chuyện
với service qua LocalServer (127.0.0.1 + token).

Chống lạm dụng (spec F5): sản phẩm KHÔNG có chế độ ẩn. Nếu biểu tượng khay
không hiển thị được (Tray báo lỗi, hoặc không có Tray nào báo về trong
TRAY_GRACE_SECONDS khi có người dùng đăng nhập), agent gửi cảnh báo
tray_unavailable cho phụ huynh rồi TỰ DỪNG.
"""

import logging
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import lock_state  # noqa: E402
from shared.constants import (  # noqa: E402
    ALERT_CHILD_IS_ADMIN,
    ALERT_CLOCK_TAMPER,
    ALERT_LOCAL_DATA_DELETED,
    ALERT_OFFLINE_FAIL_CLOSED,
    ALERT_POLICY_TAMPERED,
    ALERT_TRAY_RESTARTED,
    ALERT_TRAY_UNAVAILABLE,
    OFFLINE_FAIL_CLOSED_DAYS,
)

TRAY_GRACE_SECONDS = 180
TRAY_RELAUNCH_ATTEMPTS = 3
TRAY_RELAUNCH_WAIT_SECONDS = 45
PRIVILEGE_CHECK_SECONDS = 6 * 3600
TRAY_CHECK_SECONDS = 30
DNS_GUARD_SECONDS = 60
ENROLL_WAIT_SECONDS = 5

EMERGENCY_CONTACTS = [
    {"number": "111", "label": "Tổng đài quốc gia bảo vệ trẻ em (miễn phí, 24/7)"},
    {"number": "113", "label": "Công an"},
    {"number": "114", "label": "Cứu hỏa, cứu nạn"},
    {"number": "115", "label": "Cấp cứu y tế"},
]


class AgentCore:
    def __init__(self, require_tray: bool = False, manage_dns: bool = False):
        from agent import config as agent_config
        from agent.activity import ActivityProbe
        from agent.app_controller import AppController
        from agent.client import ServerClient
        from agent.events import EventQueue
        from agent.heartbeat import HeartbeatThread
        from agent.local_cache import LocalCache
        from agent.local_server import LocalServer
        from agent.screentime import ScreenTimeCounter

        self.logger = logging.getLogger("ogk.agent.core")
        self.agent_config = agent_config
        self.config = agent_config.load_config()
        self.require_tray = require_tray
        # Service: tự đặt DNS của máy = 127.0.0.1 và trả lại khi dừng (agent/dns_setup.py)
        self.manage_dns = manage_dns
        self.dns_manager = None
        self._dns_lock = threading.Lock()
        self._dns_released = False
        self.stopped = threading.Event()
        self._started_at = time.time()
        self._policy: dict = {}

        self.client = ServerClient()
        self.cache = LocalCache()
        from agent import clock

        clock.configure(self.cache)  # đồng hồ tin cậy (spec F1)
        self.events = EventQueue(self.cache, self.client)
        self.probe = ActivityProbe()
        self.screentime = ScreenTimeCounter(
            self.cache,
            event_queue=self.events,
            probe=self.probe,
            on_quota_warning=lambda rem, th: self._on_warning("quota", rem),
            on_schedule_warning=lambda rem, th: self._on_warning("schedule", rem),
            on_lock_change=self._sync_lock,
        )
        self.app_controller = AppController(
            self.events, probe=self.probe, cache=self.cache, is_user_active=self.screentime.is_user_active
        )
        self.dns_proxy = None
        try:
            from agent.dns_proxy import DNSProxy

            self.dns_proxy = DNSProxy(self.events)
            from urllib.parse import urlparse

            self.dns_proxy.set_server_host(urlparse(self.client.base_url).hostname)
        except ImportError:
            self.logger.warning("DNS proxy không khả dụng (thiếu dnslib)")

        self.heartbeat = HeartbeatThread(
            self.client,
            self.cache,
            on_policy_update=self._apply_policy,
            on_command=self.handle_command,
            on_offline_fail_closed=self._on_offline_fail_closed,
            on_online=self._on_online,
            on_revoked=self._on_revoked,
            current_policy=lambda: self._policy,
            on_clock_jump=self._on_clock_jump,
        )

        self.ws_client = None
        self._ws_stop = threading.Event()
        try:
            from agent.ws_client import AgentWebSocketClient

            self.ws_client = AgentWebSocketClient(
                on_command=self.handle_command,
                on_policy_update=self._apply_policy,
                on_notify=self._on_notify_received,
                on_delete_local_data=self._on_delete_local_data,
                token_provider=self.client.access_token,
            )
        except Exception as e:
            self.logger.warning(f"WebSocket client không khả dụng: {e}")

        self.local_server = LocalServer(
            self.cache,
            get_status_func=self._get_status,
            on_request_extra_time=self._handle_extra_time_request,
            on_report_false_block=self._handle_false_block_report,
            on_request_unlock=self._handle_unlock_request,
            on_task_done=self._handle_task_done,
            on_activity=self.probe.report_from_tray,
            on_tray_status=self._on_tray_status,
            # Service: chỉ khay THẬT được báo hoạt động/trạng thái (agent/tray_identity.py)
            verify_tray_caller=require_tray,
        )

        from agent.remote_lock import RemoteLockCountdown

        self.remote_lock = RemoteLockCountdown(self.cache, on_locked=self._on_remote_locked)

        self._restore_state()

    # ==========================================
    # Khởi động / dừng
    # ==========================================
    def _restore_state(self):
        saved = self.cache.get_state("current_policy", {}) or {}
        if saved:
            if not self._apply_policy(saved, persist=False, source="cache"):
                # Luật lưu trên máy bị sửa → không tin được, khóa tới khi có luật hợp lệ
                lock_state.add(
                    self.cache,
                    lock_state.FAIL_CLOSED,
                    "Luật lưu trên máy không hợp lệ — đang chờ luật mới từ bố mẹ",
                )
                self.cache.set_state("fail_closed_cause", "tamper")
        self.remote_lock.restore()  # đang đếm ngược khóa dở mà agent khởi động lại → khóa luôn
        self._sync_lock()

    def start(self):
        self.logger.info("Agent đang khởi động...")
        self._notify_startup()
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
        if self.manage_dns:
            if self.dns_proxy and self.dns_proxy.servers:
                threading.Thread(target=self._dns_guard_loop, daemon=True, name="dns-guard").start()
            else:
                self.logger.error("DNS proxy không chạy → KHÔNG đổi DNS của máy (tránh làm mất mạng)")
        if self.ws_client:
            threading.Thread(target=self._ws_thread, daemon=True, name="ws-client").start()
        threading.Thread(target=self._remote_lock_loop, daemon=True, name="remote-lock").start()
        if self.require_tray:
            threading.Thread(target=self._tray_watchdog, daemon=True, name="tray-watchdog").start()
            threading.Thread(target=self._privilege_check_loop, daemon=True, name="privilege-check").start()
        self.logger.info("Agent đã chạy (biểu tượng khay hiển thị cho trẻ — NT1)")

    def _notify_startup(self):
        """NT1: ghi mốc khởi động; Tray UI hiện thông báo 'phần mềm đang chạy'."""
        self.cache.set_state("startup_notified_at", datetime.now().isoformat(timespec="seconds"))
        self._notify("OGK đang chạy", "Phần mềm quản lý của bố mẹ đã khởi động trên máy này.")

    def stop(self):
        if self.stopped.is_set():
            return
        self.logger.info("Agent đang dừng...")
        self._ws_stop.set()
        for part in (self.app_controller, self.screentime, self.heartbeat):
            try:
                part.stop()
            except Exception:
                pass
        try:
            self.events.flush_now()
        except Exception:
            pass
        self.events.stop()
        if getattr(self, "manage_dns", False):
            self._release_dns()  # trả DNS gốc TRƯỚC khi tắt proxy → không có lúc nào mất mạng
        if self.dns_proxy:
            self.dns_proxy.stop()
        self.local_server.stop()
        if getattr(self, "_purge_on_stop", False):
            self._purge_after_revoke()
        self.stopped.set()
        self.logger.info("Agent đã dừng")

    # ==========================================
    # Lọc DNS toàn máy (chỉ ở chế độ service)
    # ==========================================
    def _dns_guard_loop(self):
        """Bật lọc DNS rồi áp lại mỗi phút (card mạng mới bật, đổi Wi-Fi)."""
        from agent.dns_setup import DnsManager

        with self._dns_lock:
            if self._dns_released:
                return
            self.dns_manager = DnsManager()
        while not self.stopped.is_set():
            with self._dns_lock:
                if self._dns_released:
                    return
                try:
                    upstream = self.dns_manager.apply()
                    resolver = self.dns_proxy.resolver
                    if upstream and upstream != resolver.upstream_host:
                        self.logger.info(f"DNS gốc của mạng: {resolver.upstream_host} → {upstream}")
                        resolver.upstream_host = upstream
                except Exception as e:
                    self.logger.error(f"Không bật được lọc DNS: {e}")
                try:  # tắt QUIC + DoH của Edge/Chrome (chỉ bản cài; xem agent/browser_policy.py)
                    from agent import browser_policy

                    browser_policy.apply()
                except Exception as e:
                    self.logger.error(f"Không đặt được chính sách trình duyệt: {e}")
            self.stopped.wait(DNS_GUARD_SECONDS)

    def _release_dns(self):
        with self._dns_lock:
            self._dns_released = True
            if self.dns_manager:
                try:
                    self.dns_manager.restore()
                except Exception as e:
                    self.logger.error(f"Không trả được DNS gốc: {e}")
                try:
                    from agent import browser_policy

                    browser_policy.remove()
                except Exception as e:
                    self.logger.error(f"Không trả được chính sách trình duyệt: {e}")

    def _ws_thread(self):
        import asyncio

        while not self._ws_stop.is_set():
            device_id = self.agent_config.get("device_id")
            if device_id:
                try:
                    asyncio.run(self.ws_client.connect_and_listen(device_id))
                except Exception as e:
                    self.logger.debug(f"WS: {e}")
            self._ws_stop.wait(10)

    # ==========================================
    # Chống lạm dụng: không có chế độ ẩn (F5)
    # ==========================================
    def _on_tray_status(self, body: dict):
        if body.get("available") is False:
            self._stop_no_tray(str(body.get("error") or "Tray UI báo không hiển thị được biểu tượng"))

    def _tray_watchdog(self):
        """F5/NT1: không có khay thì không được chạy ẩn. Nhưng trước khi dừng,
        thử chạy lại khay (trẻ tắt khay không đồng nghĩa với tắt được agent);
        chạy lại không được sau TRAY_RELAUNCH_ATTEMPTS lần mới dừng hẳn."""
        from agent.tray_identity import launch_tray

        self.stopped.wait(TRAY_GRACE_SECONDS)
        attempts = 0
        while not self.stopped.is_set():
            if not self.probe.tray_alive() and self._user_logged_on():
                if attempts < TRAY_RELAUNCH_ATTEMPTS:
                    attempts += 1
                    self.logger.warning(f"Không thấy biểu tượng khay — chạy lại (lần {attempts})")
                    launched = launch_tray()
                    self.events.alert(ALERT_TRAY_RESTARTED, {"attempt": attempts, "launched": launched})
                    self.stopped.wait(TRAY_RELAUNCH_WAIT_SECONDS)
                    continue
                self._stop_no_tray(f"Không có biểu tượng khay nào hoạt động (đã thử chạy lại {attempts} lần)")
                return
            attempts = 0
            self.stopped.wait(TRAY_CHECK_SECONDS)

    def _privilege_check_loop(self):
        """Spec F5: tài khoản của trẻ không được là Administrators — báo phụ huynh."""
        from agent.privileges import logged_on_admins

        while not self.stopped.is_set():
            try:
                admins = logged_on_admins()
                self.cache.set_state("admin_users_logged_on", admins)
                today = self.cache.get_usage_date()
                for user in admins:
                    key = f"{today}|{user}"
                    if self.cache.get_state("admin_alert_key") != key:
                        self.cache.set_state("admin_alert_key", key)
                        self.logger.warning(f"Tài khoản {user} thuộc nhóm Administrators (spec F5)")
                        self.events.alert(ALERT_CHILD_IS_ADMIN, {"user": user[-64:]})
            except Exception as e:
                self.logger.debug(f"Kiểm tra quyền tài khoản lỗi: {e}")
            self.stopped.wait(PRIVILEGE_CHECK_SECONDS)

    @staticmethod
    def _user_logged_on() -> bool:
        try:
            import psutil

            return any(
                (p.info["name"] or "").lower() == "explorer.exe" for p in psutil.process_iter(["name"])
            )
        except Exception:
            return True

    def _stop_no_tray(self, why: str):
        self.logger.error(f"KHÔNG hiển thị được biểu tượng khay → agent tự dừng (F5). {why}")
        self.events.alert(ALERT_TRAY_UNAVAILABLE, {"reason": why[:200]})
        self.events.flush_now()
        # Không để máy kẹt trong trạng thái khóa khi agent dừng
        self.remote_lock.cancel()
        self.app_controller.set_locked(False)
        if self.dns_proxy:
            self.dns_proxy.set_locked(False)
        self.stop()

    # ==========================================
    # Policy (F4: kiểm tra chữ ký HMAC bằng khóa riêng của thiết bị)
    # ==========================================
    def _apply_policy(self, policy: dict, persist: bool = True, source: str = "server") -> bool:
        if not policy:
            return False
        from shared.policy_integrity import verify_policy

        key = self.agent_config.get_policy_key()
        ok, reason = verify_policy(policy, key=key) if key else (False, "thiếu khóa ký của thiết bị")
        if (
            ok
            and self.agent_config.get("device_id")
            and policy.get("device_id") not in (None, self.agent_config.get("device_id"))
        ):
            ok, reason = False, "policy dành cho thiết bị khác"
        if not ok:
            self.logger.warning(f"TỪ CHỐI policy ({source}): {reason}")
            sig = policy.get("policy_signature")
            if self.cache.get_state("last_rejected_sig") != sig:
                self.cache.set_state("last_rejected_sig", sig)
                self.cache.set_state(
                    "policy_rejected",
                    {"reason": reason, "source": source, "timestamp": datetime.now().isoformat()},
                )
                self.events.alert(
                    ALERT_POLICY_TAMPERED,
                    {"reason": reason, "source": source, "policy_version": policy.get("policy_version")},
                )
            return False

        self._policy = dict(policy)
        if persist:
            self.cache.set_state("current_policy", self._policy)
        self.screentime.set_policy(self._policy)
        self.app_controller.update_policy(
            policy.get("blocked_apps", []),
            blocked_app_hashes=policy.get("blocked_app_hashes"),
            blocked_categories=policy.get("blocked_categories"),
            updated_by=policy.get("updated_by"),
            updated_at=policy.get("updated_at"),
            allowlist_mode=bool(policy.get("app_allowlist_mode")),
            allowed_apps=policy.get("allowed_apps"),
            allowed_app_hashes=policy.get("allowed_app_hashes"),
            category_budgets=policy.get("category_budgets"),
        )
        if self.dns_proxy:
            self.dns_proxy.update_policy(
                policy.get("blocked_domains", []),
                policy.get("allowed_domains", []),
                blocked_categories=policy.get("blocked_categories"),
                safesearch=bool(policy.get("safesearch_enabled")),
                updated_by=policy.get("updated_by"),
                updated_at=policy.get("updated_at"),
            )
        if self.cache.get_state("fail_closed_cause") == "tamper":
            lock_state.remove(self.cache, lock_state.FAIL_CLOSED)
            self.cache.set_state("fail_closed_cause", None)
        self.logger.info(f"Áp policy v{policy.get('policy_version')} ({source})")
        try:
            self.screentime.check_quota()  # đánh giá lại ngay (lịch/hạn mức mới)
        except Exception:
            pass
        self._sync_lock()
        return True

    # ==========================================
    # Khóa máy
    # ==========================================
    def _sync_lock(self):
        locked = lock_state.is_locked(self.cache)
        text = lock_state.describe(self.cache)
        self.app_controller.set_locked(locked, text)
        if self.dns_proxy:
            self.dns_proxy.set_locked(locked, text)
        # Khóa/mở vừa đổi → báo server ngay (không chờ nhịp 60 giây) để dashboard
        # của bố mẹ hiện đúng "đang khóa" và bật/tắt nút "Mở khóa" kịp thời
        if locked != getattr(self, "_last_synced_locked", None):
            self._last_synced_locked = locked
            hb = getattr(self, "heartbeat", None)
            if hb is not None:
                hb.trigger_now()

    def handle_command(self, cmd: dict):
        """Lệnh từ phụ huynh (qua WS hoặc hàng lệnh chờ trong heartbeat)."""
        cid = cmd.get("command_id") or cmd.get("id")
        if cid is not None:
            done = self.cache.get_state("done_commands", []) or []
            if cid in done:
                return
            self.cache.set_state("done_commands", (done + [cid])[-100:])
        action = cmd.get("action")
        by = cmd.get("by") or "bố mẹ"
        if action == "lock_now":
            # Lệnh cũ (không có grace_seconds) = khóa tức thì như trước
            grace = cmd.get("grace_seconds", 0)
            self.remote_lock.request(by, f"Phụ huynh '{by}' đã khóa máy từ xa", grace)
        elif action == "unlock":
            cancelled = self.remote_lock.cancel()
            active = lock_state.reasons(self.cache)
            if cancelled and not active:
                # Máy chưa khóa (đang đếm ngược) → chỉ hủy lệnh khóa
                self._notify("Bố mẹ đã hủy lệnh khóa máy", f"Phụ huynh '{by}' cho con dùng máy tiếp.")
                self._sync_lock()
                return
            lock_state.remove(self.cache, lock_state.REMOTE, lock_state.QUOTA, lock_state.SCHEDULE)
            # Chỉ miễn hạn mức/lịch cho hết ngày khi phụ huynh thật sự gỡ một khóa
            # TỰ ĐỘNG (quota/schedule). Mở một lần "Khóa ngay" thì luật ngày vẫn giữ
            # nguyên — nếu không, khóa 5 phút rồi mở lại sẽ vô tình bỏ hạn mức và
            # giờ đi ngủ của cả ngày.
            if lock_state.QUOTA in active or lock_state.SCHEDULE in active:
                lock_state.set_override_today(self.cache)
                self.cache.set_state("grace_started_at", None)
                self._notify("Máy đã được mở khóa", f"Phụ huynh '{by}' đã mở khóa cho con tới hết hôm nay.")
            else:
                self._notify("Máy đã được mở khóa", f"Phụ huynh '{by}' đã mở khóa máy.")
        elif action == "add_time":
            minutes = int(cmd.get("minutes") or 0)
            self._notify("Được cộng thêm giờ", f"Phụ huynh '{by}' cộng thêm {minutes} phút cho hôm nay.")
            self.heartbeat.trigger_now()  # lấy policy hiệu lực mới (granted_minutes_today)
        elif action == "policy_update" and cmd.get("policy"):
            self._apply_policy(cmd["policy"])
        self._sync_lock()

    def _on_remote_locked(self, by: str):
        """Lệnh khóa từ xa vừa có hiệu lực (hết đếm ngược hoặc khóa tức thì)."""
        self.events.locked("remote")
        self._notify("Máy đã bị khóa", f"Phụ huynh '{by}' đã khóa máy. Con có thể xin bố mẹ mở khóa.")
        self._sync_lock()

    def _remote_lock_loop(self):
        while not self.stopped.is_set():
            try:
                self.remote_lock.tick()
            except Exception as e:
                self.logger.error(f"Lỗi đếm ngược khóa máy: {e}")
            self.stopped.wait(0.5)

    def _on_offline_fail_closed(self):
        if lock_state.add(
            self.cache,
            lock_state.FAIL_CLOSED,
            f"Máy không liên lạc được với bố mẹ quá {OFFLINE_FAIL_CLOSED_DAYS} ngày",
        ):
            self.cache.set_state("fail_closed_cause", "offline")
            self.events.alert(ALERT_OFFLINE_FAIL_CLOSED, {"days": OFFLINE_FAIL_CLOSED_DAYS})
            self.logger.warning("Fail-closed: giữ luật đã lưu + khóa máy")
        self._sync_lock()

    def _on_online(self):
        if self.cache.get_state("fail_closed_cause") == "offline":
            lock_state.remove(self.cache, lock_state.FAIL_CLOSED)
            self.cache.set_state("fail_closed_cause", None)
            self._sync_lock()

    def _on_revoked(self):
        """Phụ huynh gỡ thiết bị: xóa thông tin xác thực, mở khóa, dừng agent."""
        self._notify("Đã gỡ khỏi tài khoản phụ huynh", "Phần mềm sẽ dừng trên máy này.")
        self.remote_lock.cancel()
        lock_state.remove(
            self.cache, lock_state.REMOTE, lock_state.QUOTA, lock_state.SCHEDULE, lock_state.FAIL_CLOSED
        )
        self._sync_lock()
        self.agent_config.clear_credentials()
        # Thiết bị đã bị gỡ: sự kiện chưa gửi không còn ai nhận (và không gửi
        # được nữa) — giữ lại chỉ là dữ liệu thừa về trẻ (NT2). Xóa khi dừng.
        self._purge_on_stop = True
        threading.Thread(target=self.stop, daemon=True).start()

    def _purge_after_revoke(self):
        from agent import notifications

        try:
            deleted = self.cache.purge_all()
            notifications.clear()
            self.logger.info(f"Đã xóa {deleted} sự kiện chưa gửi + dữ liệu hoạt động cục bộ")
        except Exception as e:
            self.logger.error(f"Không xóa được dữ liệu cục bộ sau khi gỡ: {e}")

    def _on_delete_local_data(self, reason: str = ""):
        """Spec F3: xóa đồng thời trên server VÀ bộ đệm của agent.

        Chỉ giữ lại trạng thái cần để TIẾP TỤC CƯỠNG CHẾ (luật hiện tại, lý
        do khóa, bộ đếm phút hôm nay — nếu xóa thì trẻ được "reset" hạn mức).
        """
        from agent import notifications

        keep = {
            k: self.cache.get_state(k)
            for k in (
                "current_policy",
                "lock_reasons",
                "lock_details",
                "is_locked",
                "usage_today",
                "override_date",
                "last_heartbeat_success_at",
                "fail_closed_cause",
                "done_commands",
                "pending_remote_lock",
            )
        }
        deleted = self.cache.purge_all()
        notifications.clear()
        for k, v in keep.items():
            if v is not None:
                self.cache.set_state(k, v)
        self.logger.warning(f"Đã xóa {deleted} sự kiện + dữ liệu hoạt động cục bộ ({reason})")
        self.events.alert(ALERT_LOCAL_DATA_DELETED, {"events_deleted": deleted})

    # ==========================================
    # Thông báo cho trẻ
    # ==========================================
    def _notify(self, title: str, message: str):
        self.cache.set_state(
            "last_notification",
            {
                "id": int(time.time() * 1000),
                "title": title,
                "message": message,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "read": False,
            },
        )

    def _on_notify_received(self, title: str, message: str):
        self._notify(title, message)

    def _on_warning(self, kind: str, remaining: int):
        if kind == "quota":
            msg = f"Còn {remaining} phút nữa là hết giờ dùng máy hôm nay. Con lưu bài lại nhé!"
        else:
            msg = f"Còn {remaining} phút nữa là đến giờ nghỉ theo lịch. Con lưu bài lại nhé!"
        self.cache.set_state(
            "quota_warning",
            {
                "id": int(time.time() * 1000),
                "kind": kind,
                "remaining_minutes": remaining,
                "message": msg,
                "timestamp": datetime.now().isoformat(timespec="seconds"),
            },
        )

    # ==========================================
    # Trạng thái cho Tray UI
    # ==========================================
    def _on_clock_jump(self, seconds: int):
        """Giờ máy lệch đột ngột so với server (bị chỉnh giờ) — báo phụ huynh."""
        self.logger.warning(f"Đồng hồ máy bị chỉnh {seconds:+d}s so với server — dùng giờ server")
        self.events.alert(ALERT_CLOCK_TAMPER, {"jump_seconds": seconds, "source": "server_time"})

    def _quota_grace_status(self) -> Optional[dict]:
        """F1-4: hết hạn mức → 60 giây ân hạn để lưu bài. Đưa vào 'pending_lock'
        để Tray hiện cửa sổ đếm ngược (trước đây ân hạn chạy ngầm, trẻ không thấy)."""
        from agent import clock
        from shared.constants import QUOTA_GRACE_SECONDS

        started = self.cache.get_state("grace_started_at")
        if not started or lock_state.QUOTA in lock_state.reasons(self.cache):
            return None
        try:
            elapsed = (clock.local_now() - datetime.fromisoformat(started)).total_seconds()
        except (TypeError, ValueError):
            return None
        left = max(0, int(round(QUOTA_GRACE_SECONDS - elapsed)))
        return {
            "id": f"quota-{started}",
            "kind": "quota",
            "by": "hạn mức hôm nay",
            "grace_seconds": QUOTA_GRACE_SECONDS,
            "seconds_left": left,
        }

    def _get_status(self) -> dict:
        from agent import clock
        from shared.schedule import is_time_allowed, minutes_until_blocked

        now = clock.local_now()
        policy = self._policy or {}
        limit = self.screentime.limit_for(now)
        used = self.cache.get_usage_today()
        allowed, sched_reason = is_time_allowed(policy, now) if policy else (True, "")
        last_ok = self.cache.get_state("last_heartbeat_success_at")
        return {
            "child_name": self.agent_config.get("child_name"),
            "current_policy": policy,
            "max_minutes_per_day": limit,
            "limit_today": limit,
            "usage_minutes_today": used,
            "remaining_minutes": max(0, limit - used),
            "is_weekend": now.weekday() >= 5,
            "schedule_allowed_now": allowed,
            "schedule_reason": sched_reason,
            "minutes_until_schedule_block": minutes_until_blocked(policy, now) if policy else None,
            "is_locked": lock_state.is_locked(self.cache),
            "lock_reasons": lock_state.reasons(self.cache),
            "lock_text": lock_state.describe(self.cache),
            "rule_owner": policy.get("updated_by"),
            "rule_updated_at": policy.get("updated_at"),
            "startup_notified_at": self.cache.get_state("startup_notified_at"),
            "last_notification": self.cache.get_state("last_notification"),
            "quota_warning": self.cache.get_state("quota_warning"),
            "policy_rejected": self.cache.get_state("policy_rejected"),
            "last_server_contact": last_ok,
            # Server từ chối token (máy chưa bị gỡ): cần bố mẹ ghép đôi lại
            "auth_rejected_at": self.cache.get_state("auth_rejected_at"),
            # Spec F5: tài khoản đang đăng nhập có quyền Administrators
            "admin_users_logged_on": self.cache.get_state("admin_users_logged_on") or [],
            "user_active": self.screentime.is_user_active(self.screentime.last_activity or {}),
            "emergency_contacts": EMERGENCY_CONTACTS,
            # Nút "Mở trang OGK của em" trên màn hình khóa (trang /me: luật, yêu cầu, nhiệm vụ)
            "child_portal_url": f"{self.client.base_url}/me",
            # Lệnh khóa từ xa đang đếm ngược (None nếu không có) — Tray hiện
            # cửa sổ đếm ngược + nút "Xin bố mẹ chưa khóa"
            "pending_lock": self.remote_lock.status() or self._quota_grace_status(),
            # Spec F1: ngân sách theo nhóm (bộ đếm riêng) + chế độ danh sách cho phép
            "category_budgets": self.app_controller.category_status(),
            "app_allowlist_mode": bool(policy.get("app_allowlist_mode")),
            "tasks": self.cache.get_state("tasks") or [],
        }

    # ==========================================
    # Yêu cầu của trẻ (NT3)
    # ==========================================
    def _handle_extra_time_request(self, body: dict) -> dict:
        try:
            minutes = max(5, min(120, int(body.get("extra_minutes", 15) or 15)))
        except (TypeError, ValueError):
            minutes = 15
        try:
            res = self.client.create_request(
                "extra_time", (body.get("reason") or "Con xin thêm giờ")[:500], extra_minutes=minutes
            )
            return {
                "ok": True,
                "id": res.get("id"),
                "message": "Đã gửi yêu cầu tới bố mẹ. Con chờ phản hồi nhé.",
            }
        except Exception as e:
            self.logger.error(f"Không gửi được yêu cầu: {e}")
            return {"ok": False, "error": "Chưa gửi được (máy chưa kết nối tới bố mẹ). Con thử lại sau nhé."}

    def _handle_task_done(self, body: dict) -> dict:
        """Con báo đã làm xong nhiệm vụ → yêu cầu 'task_done' (bố mẹ duyệt = thưởng giờ)."""
        try:
            task_id = int(body.get("task_id"))
        except (TypeError, ValueError):
            return {"ok": False, "error": "Thiếu nhiệm vụ"}
        tasks = self.cache.get_state("tasks") or []
        task = next((t for t in tasks if t.get("id") == task_id), None)
        if not task:
            return {"ok": False, "error": "Không tìm thấy nhiệm vụ này"}
        note = (body.get("note") or "").strip()[:300]
        reason = f"Con đã làm xong: {task.get('title')}" + (f" — {note}" if note else "")
        try:
            self.client.create_request(
                "task_done", reason[:500], extra_minutes=0, context={"task_id": task_id}
            )
        except Exception as e:
            self.logger.error(f"Không gửi được báo xong nhiệm vụ: {e}")
            return {
                "ok": False,
                "error": "Chưa gửi được (máy chưa kết nối tới bố mẹ, hoặc nhiệm vụ "
                "đã được gửi rồi). Con thử lại sau nhé.",
            }
        for t in tasks:
            if t.get("id") == task_id:
                t["status"] = "submitted"
        self.cache.set_state("tasks", tasks)
        return {
            "ok": True,
            "message": f"Đã báo bố mẹ. Nếu bố mẹ đồng ý, con được thêm "
            f"{task.get('reward_minutes')} phút hôm nay.",
        }

    def _handle_unlock_request(self, body: dict) -> dict:
        """'Xin bố mẹ chưa khóa' (lúc đang đếm ngược) / 'Xin mở khóa' (đã khóa)."""
        reason = (body.get("reason") or "").strip()[:500]
        if not reason:
            return {"ok": False, "error": "Con viết lý do ngắn gọn nhé."}
        pending = self.remote_lock.status()
        context = {"reason": "đang đếm ngược khóa máy" if pending else "máy đang khóa"}
        try:
            self.client.create_request("unlock", reason, extra_minutes=0, context=context)
            return {
                "ok": True,
                "message": "Đã gửi tới bố mẹ. Nếu bố mẹ đồng ý, máy sẽ không bị khóa."
                if pending
                else "Đã gửi tới bố mẹ. Con chờ phản hồi nhé.",
            }
        except Exception as e:
            self.logger.error(f"Không gửi được yêu cầu mở khóa: {e}")
            return {"ok": False, "error": "Chưa gửi được (máy chưa kết nối tới bố mẹ). Con thử lại sau nhé."}

    def _handle_false_block_report(self, body: dict) -> dict:
        subject = (body.get("subject") or "").strip()[:255]
        context = {"reason": (body.get("block_reason") or "")[:255]}
        if body.get("kind") == "app_blocked":
            context["app"] = subject
        elif subject:
            context["domain"] = subject
        try:
            self.client.create_request(
                "report_false_block",
                (body.get("reason") or "Con nghĩ bị chặn nhầm")[:500],
                extra_minutes=0,
                context=context,
            )
            return {"ok": True, "message": "Đã gửi tới bố mẹ. Bố mẹ sẽ xem lại và trả lời con."}
        except Exception as e:
            self.logger.error(f"Không gửi được báo cáo: {e}")
            return {"ok": False, "error": "Chưa gửi được (máy chưa kết nối tới bố mẹ). Con thử lại sau nhé."}


# ==========================================
# Windows Service (pywin32)
# ==========================================
def wait_until_enrolled(should_stop, is_enrolled, interval: float = ENROLL_WAIT_SECONDS) -> bool:
    """Service cài xong nhưng phụ huynh chưa ghép đôi: chờ (không thoát — nếu thoát,
    SCM khởi động lại liên tục). True khi đã ghép; False nếu được yêu cầu dừng.
    should_stop(timeout) → True nếu có yêu cầu dừng trong khoảng chờ."""
    while not is_enrolled():
        if should_stop(interval):
            return False
    return True


try:  # pywin32 chỉ cần cho chế độ service; dev/tray/test không cần
    import servicemanager
    import win32event
    import win32service
    import win32serviceutil

    _HAS_PYWIN32 = True
except ImportError:
    _HAS_PYWIN32 = False


if _HAS_PYWIN32:
    # Lớp service PHẢI ở cấp module: pythonservice.exe import "<module>.OGKAgentService"
    class OGKAgentService(win32serviceutil.ServiceFramework):
        _svc_name_ = "OGKAgent"
        _svc_display_name_ = "OGK Parental Control Agent"
        _svc_description_ = (
            "Hỗ trợ phụ huynh quản lý thời gian dùng máy của trẻ. Luôn hiển thị "
            "biểu tượng ở khay hệ thống; tự dừng nếu không hiển thị được."
        )

        def __init__(self, args):
            win32serviceutil.ServiceFramework.__init__(self, args)
            self.stop_event = win32event.CreateEvent(None, 0, 0, None)
            self.core: Optional[AgentCore] = None

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            win32event.SetEvent(self.stop_event)
            if self.core:
                self.core.stop()

        def _stop_requested(self, timeout: float) -> bool:
            return (
                win32event.WaitForSingleObject(self.stop_event, int(timeout * 1000))
                == win32event.WAIT_OBJECT_0
            )

        def SvcDoRun(self):
            from agent import config as agent_config

            servicemanager.LogInfoMsg("OGK Agent khởi động — biểu tượng khay sẽ hiện cho trẻ (NT1).")
            try:
                if not agent_config.is_enrolled():
                    servicemanager.LogInfoMsg("Máy chưa ghép đôi — chờ phụ huynh mở 'Ghép đôi OGK'.")
                    try:  # lần chạy trước bị tắt đột ngột khi DNS còn trỏ 127.0.0.1 → trả lại
                        from agent.dns_setup import DnsManager

                        DnsManager().restore_if_needed()
                    except Exception as e:
                        servicemanager.LogErrorMsg(f"Không trả được DNS gốc: {e}")
                    if not wait_until_enrolled(self._stop_requested, agent_config.is_enrolled):
                        return
                self.core = AgentCore(require_tray=True, manage_dns=True)
                self.core.start()
                while not self.core.stopped.is_set():
                    if win32event.WaitForSingleObject(self.stop_event, 2000) == win32event.WAIT_OBJECT_0:
                        break
            except Exception as e:
                servicemanager.LogErrorMsg(str(e))
            finally:
                if self.core:
                    self.core.stop()


def run_as_service(dispatch: bool = False):
    """dispatch=True: được SCM gọi (bản cài: OGK.exe --service). Nếu không, không có
    tham số → SCM gọi qua pythonservice; có tham số → install/start/stop/remove."""
    if not _HAS_PYWIN32:
        print("pywin32 chưa cài. Chạy: pip install pywin32  (hoặc dùng: python -m agent.main --dev)")
        sys.exit(1)
    if dispatch or len(sys.argv) == 1:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(OGKAgentService)
        servicemanager.StartServiceCtrlDispatcher()
    else:
        win32serviceutil.HandleCommandLine(OGKAgentService)


if __name__ == "__main__":
    run_as_service()
