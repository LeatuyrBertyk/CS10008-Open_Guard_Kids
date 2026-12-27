"""LocalServer — kênh IPC giữa service (LocalSystem) và Tray UI (người dùng).

HTTP chỉ trên 127.0.0.1, yêu cầu token cục bộ (tệp local_token.txt trong
thư mục dữ liệu agent). Không bật CORS: trang web trong trình duyệt không
gọi được kênh này.

GET  /state                trạng thái hiện tại (giờ còn lại, khóa, luật...)
GET  /today                "Hôm nay em đã dùng gì" (tính cục bộ)
GET  /usage-stats?days=7   báo cáo 7 / 14 / 30 ngày (cùng dữ liệu phụ huynh thấy — NT5)
GET  /audit-log            nhật ký thay đổi luật (NT5)
GET  /notifications        thông báo chặn kèm lý do + ai đặt luật (NT4)
GET  /site-info?domain=x   trang x thuộc nhóm nào, có đang bị chặn không (NT4)
POST /notifications/read   đánh dấu đã xem
POST /activity             Tray gửi mẫu rảnh tay / khóa phiên / tiến trình tiền cảnh
POST /tray-status          Tray báo có hiển thị được biểu tượng hay không (F5)
POST /request-extra-time   trẻ xin thêm giờ
POST /report-false-block   trẻ báo chặn nhầm
POST /request-unlock       trẻ xin chưa khóa (đang đếm ngược) / xin mở khóa
POST /task-done            trẻ báo đã làm xong nhiệm vụ bố mẹ giao (xin phút thưởng)
"""

import hmac
import json
import logging
import secrets
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Callable, Optional
from urllib.parse import parse_qs, urlparse

from agent import notifications
from agent.local_cache import LocalCache
from shared.constants import LOCAL_IPC_HOST, LOCAL_IPC_PORT, LOCAL_TOKEN_FILE

logger = logging.getLogger("ogk.agent.local_server")

STATS_FRESH_SECONDS = 45  # báo cáo "Những ngày qua" cũ hơn mức này thì xin bản mới khi con mở


def token_path() -> Path:
    from agent.config import data_dir

    return data_dir() / Path(LOCAL_TOKEN_FILE).name


def ensure_token() -> str:
    p = token_path()
    if p.exists():
        tok = p.read_text().strip()
        if tok:
            return tok
    tok = secrets.token_urlsafe(32)
    p.write_text(tok)
    return tok


class LocalStateProvider:
    on_stats_viewed: Optional[Callable[[], None]] = None
    _stats_asked: Optional[float] = None

    def __init__(self, cache: LocalCache, get_status_func: Callable[[], dict]):
        self.cache = cache
        self.get_status = get_status_func
        self.on_request_extra_time: Optional[Callable[[dict], dict]] = None
        self.on_report_false_block: Optional[Callable[[dict], dict]] = None
        self.on_request_unlock: Optional[Callable[[dict], dict]] = None
        self.on_task_done: Optional[Callable[[dict], dict]] = None
        self.on_activity: Optional[Callable[[dict], None]] = None
        self.on_tray_status: Optional[Callable[[dict], None]] = None
        self.on_site_info: Optional[Callable[[str], dict]] = None
        self.verify_caller: Optional[Callable[[tuple], bool]] = None

    def get_full_state(self) -> dict:
        state = self.get_status()
        state.setdefault("usage_minutes_today", self.cache.get_usage_today())
        state.setdefault("is_locked", bool(self.cache.get_state("is_locked", False)))
        state["pending_events"] = self.cache.count_pending()
        return state

    def get_today(self) -> dict:
        act = self.cache.get_today_activity()
        # Làm tròn như báo cáo của bố mẹ (0,1 phút): làm tròn tới phút thì ứng dụng dùng dưới
        # 30 giây biến mất ở máy con mà vẫn có trên trang của bố mẹ (25/12)
        apps = [
            {"name": k, "minutes": round(v / 60, 1)}
            for k, v in sorted(act["apps"].items(), key=lambda x: -x[1])
        ]
        domains = sorted(
            ({"name": k, "visits": v} for k, v in act["domains"].items()), key=lambda x: -x["visits"]
        )
        return {
            "date": act["date"],
            "usage_minutes": self.cache.get_usage_today(),
            "apps": apps[:10],
            "domains": domains[:10],
            "blocked_count": act.get("blocked", 0),
            "recent_blocked": act.get("recent_blocked", []),
        }

    def get_usage_stats(self, days: int = 7) -> dict:
        cached = self.cache.get_state(f"usage_stats_{days}d")
        self._refresh_if_old(cached)
        if cached:
            return cached
        today = self.get_today()
        return {
            "total_minutes": today["usage_minutes"],
            "blocked_count": today["blocked_count"],
            "top_apps": today["apps"],
            "top_domains": today["domains"],
            "daily": [],
            "offline": True,
        }

    def _refresh_if_old(self, cached: Optional[dict]) -> None:
        """Con đang xem báo cáo mà bản lưu đã cũ: xin bản mới từ server, trả bản lưu trước
        (khay tự hỏi lại sau vài giây). Trước đây bản lưu cũ tới 5 phút."""
        if self.on_stats_viewed is None:
            return
        now = time.monotonic()
        if self._stats_asked is not None and now - self._stats_asked < STATS_FRESH_SECONDS:
            return
        try:
            age = (datetime.utcnow() - datetime.fromisoformat((cached or {})["computed_at"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            age = -1  # chưa có bản nào / không rõ lúc nào
        if not 0 <= age < STATS_FRESH_SECONDS:
            self._stats_asked = now
            self.on_stats_viewed()

    @staticmethod
    def get_block_notifications() -> list:
        return notifications.list_recent(20)

    def get_audit_log(self, page: int = 1, page_size: int = 20) -> dict:
        return self.cache.get_state("audit_log_cache") or {"items": [], "page_info": {"total": 0}}


def make_handler(provider: LocalStateProvider, expected_token: str):

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _check_auth(self) -> bool:
            auth = self.headers.get("Authorization", "")
            return auth.startswith("Bearer ") and hmac.compare_digest(auth[7:], expected_token)

        def _send_json(self, code: int, data):
            body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _body(self) -> dict:
            length = min(int(self.headers.get("Content-Length", 0) or 0), 64 * 1024)
            try:
                data = json.loads(self.rfile.read(length).decode("utf-8")) if length else {}
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

        def do_GET(self):
            if not self._check_auth():
                return self._send_json(401, {"error": "unauthorized"})
            url = urlparse(self.path)
            qs = parse_qs(url.query)
            try:
                if url.path == "/state":
                    return self._send_json(200, provider.get_full_state())
                if url.path == "/ping":
                    return self._send_json(200, {"pong": True})
                if url.path == "/today":
                    return self._send_json(200, provider.get_today())
                if url.path == "/usage-stats":
                    return self._send_json(200, provider.get_usage_stats(int(qs.get("days", [7])[0])))
                if url.path == "/audit-log":
                    return self._send_json(200, provider.get_audit_log())
                if url.path == "/site-info" and provider.on_site_info:
                    return self._send_json(200, provider.on_site_info(qs.get("domain", [""])[0][:300]))
                if url.path in ("/notifications", "/block-notifications"):
                    return self._send_json(200, {"items": notifications.list_recent(20)})
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError) as e:
                # khay hết thời gian chờ và tự đóng kết nối (máy đang bận): không phải lỗi
                logger.debug(f"LocalServer GET {url.path}: khay đã đóng kết nối ({e})")
                return None
            except Exception as e:
                logger.error(f"LocalServer GET {url.path}: {e}")
                return self._send_json(500, {"error": str(e)})
            return self._send_json(404, {"error": "not found"})

        def do_POST(self):
            if not self._check_auth():
                return self._send_json(401, {"error": "unauthorized"})
            path = urlparse(self.path).path
            body = self._body()
            try:
                # Chế độ service: chỉ khay THẬT được báo hoạt động / trạng thái khay
                # (token cục bộ trẻ đọc được — xem agent/tray_identity.py)
                if (
                    path in ("/activity", "/tray-status")
                    and provider.verify_caller
                    and not provider.verify_caller(self.client_address)
                ):
                    return self._send_json(403, {"error": "chỉ biểu tượng khay của OGK được gọi"})
                if path == "/activity":
                    if provider.on_activity:
                        provider.on_activity(body)
                    return self._send_json(200, {"ok": True})
                if path == "/tray-status":
                    if provider.on_tray_status:
                        provider.on_tray_status(body)
                    return self._send_json(200, {"ok": True})
                if path == "/notifications/read":
                    ids = body.get("ids") if isinstance(body.get("ids"), list) else None
                    return self._send_json(200, {"marked": notifications.mark_read(ids)})
                if path == "/request-extra-time" and provider.on_request_extra_time:
                    return self._send_json(200, provider.on_request_extra_time(body) or {"ok": True})
                if path == "/report-false-block" and provider.on_report_false_block:
                    return self._send_json(200, provider.on_report_false_block(body) or {"ok": True})
                if path == "/request-unlock" and provider.on_request_unlock:
                    return self._send_json(200, provider.on_request_unlock(body) or {"ok": True})
                if path == "/task-done" and provider.on_task_done:
                    return self._send_json(200, provider.on_task_done(body) or {"ok": True})
            except (ConnectionAbortedError, ConnectionResetError, BrokenPipeError) as e:
                logger.debug(f"LocalServer POST {path}: khay đã đóng kết nối ({e})")
                return None
            except Exception as e:
                logger.error(f"LocalServer POST {path}: {e}")
                return self._send_json(502, {"ok": False, "error": str(e)})
            return self._send_json(404, {"error": "not found"})

    return Handler


class LocalServer:
    def __init__(
        self,
        cache: LocalCache,
        get_status_func: Callable[[], dict],
        on_request_extra_time: Optional[Callable[[dict], dict]] = None,
        on_report_false_block: Optional[Callable[[dict], dict]] = None,
        on_request_unlock: Optional[Callable[[dict], dict]] = None,
        on_task_done: Optional[Callable[[dict], dict]] = None,
        on_activity: Optional[Callable[[dict], None]] = None,
        on_tray_status: Optional[Callable[[dict], None]] = None,
        port: int = LOCAL_IPC_PORT,
        verify_tray_caller: bool = False,
        on_stats_viewed: Optional[Callable[[], None]] = None,
        on_site_info: Optional[Callable[[str], dict]] = None,
    ):
        self.token = ensure_token()
        self.provider = LocalStateProvider(cache, get_status_func)
        self.provider.on_request_extra_time = on_request_extra_time
        self.provider.on_report_false_block = on_report_false_block
        self.provider.on_request_unlock = on_request_unlock
        self.provider.on_task_done = on_task_done
        self.provider.on_activity = on_activity
        self.provider.on_tray_status = on_tray_status
        self.provider.on_stats_viewed = on_stats_viewed
        self.provider.on_site_info = on_site_info
        self.provider.verify_caller = None
        from agent.block_page import ExclusiveHTTPServer

        self.httpd = ExclusiveHTTPServer((LOCAL_IPC_HOST, port), make_handler(self.provider, self.token))
        if verify_tray_caller:
            from agent.tray_identity import verify_caller

            server_port = self.httpd.server_address[1]
            self.provider.verify_caller = lambda addr: verify_caller(addr, server_port)
        self.httpd.daemon_threads = True
        self._thread: Optional[threading.Thread] = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self.httpd.serve_forever, daemon=True, name="local-ipc")
        self._thread.start()
        logger.info(f"LocalServer tại {LOCAL_IPC_HOST}:{self.httpd.server_address[1]}")

    def stop(self):
        try:
            # shutdown() chờ serve_forever() kết thúc — chưa start thì treo mãi
            if self._thread and self._thread.is_alive():
                self.httpd.shutdown()
            self.httpd.server_close()
        except Exception:
            pass
