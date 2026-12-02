"""Chạy OGK Server bên trong ứng dụng OGK Phụ huynh.

Hai cổng nghe, CÙNG MỘT event loop (ws_manager đẩy lệnh qua WebSocket của agent
— khác loop thì gửi lệnh từ trang của bố mẹ sẽ lỗi):

- https://0.0.0.0:8000  — TLS 1.2+ (server/tls.py): máy con, điện thoại, LAN.
- http://127.0.0.1:8765 — CHỈ loopback, cho cửa sổ app trên chính máy bố mẹ:
  không có cảnh báo chứng chỉ tự ký, không đi ra mạng nên không trái F5.

Cấu hình server đọc từ biến môi trường lúc import → configure() phải chạy
TRƯỚC mọi import `server.*`.
"""

import asyncio
import logging
import os
import socket
import threading
from pathlib import Path
from typing import Optional

from parent_app import paths

logger = logging.getLogger("ogk.parent")

CERT_DAYS = 3650  # 10 năm: tạo lại chứng chỉ = mọi máy con phải ghép lại (lệch pin)


def lan_port() -> int:
    return int(os.environ.get("OGK_SERVER_PORT") or 8000)


def local_port() -> int:
    return int(os.environ.get("OGK_PARENT_LOCAL_PORT") or 8765)


def local_url(path: str = "/") -> str:
    return f"http://127.0.0.1:{local_port()}{path}"


def configure() -> Path:
    """Đặt biến môi trường cho server (trước khi import server.*). Trả thư mục dữ liệu."""
    data = paths.data_dir()
    for d in (data, paths.certs_dir(), paths.secrets_dir(), paths.logs_dir()):
        d.mkdir(parents=True, exist_ok=True)
    # Gán cứng theo thư mục dữ liệu (đổi chỗ chỉ qua OGK_PARENT_DATA_DIR): máy từng chạy
    # server bản dòng lệnh có thể còn OGK_DB_PATH/OGK_SSL_* cũ trong biến môi trường
    # Windows → không được dùng nhầm DB/chứng chỉ đó.
    os.environ["OGK_DB_PATH"] = str(paths.db_path())
    os.environ["OGK_SECRETS_DIR"] = str(paths.secrets_dir())
    os.environ["OGK_SSL_CERT"] = str(paths.certs_dir() / "cert.pem")
    os.environ["OGK_SSL_KEY"] = str(paths.certs_dir() / "key.pem")
    os.environ.setdefault("OGK_SERVER_HOST", "0.0.0.0")
    os.environ.setdefault("OGK_SERVER_PORT", str(lan_port()))
    # Bắt buộc trong app (không cho biến môi trường lạ hạ cấp):
    os.environ["OGK_USE_HTTPS"] = "true"  # F5: TLS cho mọi kết nối qua mạng
    os.environ["OGK_ENV"] = "production"  # tắt /docs, bắt buộc TLS
    os.environ["OGK_REGISTER_LOCAL_ONLY"] = "true"  # chỉ tạo tài khoản ngay trên máy này
    return data


def ensure_cert() -> str:
    """Chứng chỉ tự ký tạo MỘT LẦN (lần đầu chạy). Trả dấu vân tay SHA-256."""
    from server.certs import fingerprint_of, generate

    cert = Path(os.environ["OGK_SSL_CERT"])
    key = Path(os.environ["OGK_SSL_KEY"])
    if cert.is_file() and key.is_file():
        fp = fingerprint_of(cert)
        if fp:
            return fp
    fp, names = generate(cert.parent, days=CERT_DAYS)
    logger.info(f"Đã tạo chứng chỉ TLS mới (SAN: {', '.join(names)}), SHA-256 {fp}")
    return fp


def port_in_use(port: int, host: str = "0.0.0.0") -> bool:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        s.bind((host, port))
        return False
    except OSError:
        return True
    finally:
        s.close()


CONTROL_HEADER = "X-OGK-Control"
QUIT_PATH = "/api/parent-app/quit"
_quit_handler = None  # đặt bởi ServerThread (khay: hỏi rồi thoát; headless: dừng ngay)


def control_token_path() -> Path:
    return paths.data_dir() / "control.token"


def ensure_control_token() -> str:
    """Bí mật cho lệnh "Tắt OGK Phụ huynh" (OGK-PhuHuynh.exe --quit). Nằm trong
    %LOCALAPPDATA% của bố mẹ → chỉ tài khoản của bố mẹ đọc được."""
    import secrets

    p = control_token_path()
    tok = secrets.token_urlsafe(32)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(tok, encoding="utf-8")
    return tok


def _install_quit_route(app, token: str) -> None:
    """POST /api/parent-app/quit: chỉ trên cổng loopback, đúng bí mật."""
    import hmac

    from fastapi import HTTPException, Request

    app.state.ogk_control_token = token
    if getattr(app.state, "ogk_quit_route", False):
        return

    async def quit_route(request: Request):
        server = request.scope.get("server") or ("", 0)
        client = request.client.host if request.client else ""
        given = request.headers.get(CONTROL_HEADER, "")
        expected = getattr(request.app.state, "ogk_control_token", "")
        if (
            client not in ("127.0.0.1", "::1")
            or server[1] != local_port()
            or not expected
            or not hmac.compare_digest(given, expected)
        ):
            raise HTTPException(status_code=404)
        if _quit_handler is not None:
            _quit_handler()
        return {"ok": True}

    app.add_api_route(QUIT_PATH, quit_route, methods=["POST"], include_in_schema=False)
    app.state.ogk_quit_route = True


def request_quit(timeout: float = 3) -> bool:
    """Gửi lệnh tắt tới bản đang chạy. False nếu không có bản nào chạy."""
    import urllib.request

    try:
        tok = control_token_path().read_text(encoding="utf-8").strip()
    except OSError:
        return False
    req = urllib.request.Request(local_url(QUIT_PATH), data=b"", method="POST", headers={CONTROL_HEADER: tok})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


def already_running(timeout: float = 1.5) -> bool:
    """Ứng dụng đã chạy (cửa sổ thứ hai chỉ cần mở dashboard rồi thoát)."""
    import urllib.request

    try:
        with urllib.request.urlopen(local_url("/api/health"), timeout=timeout) as r:
            return r.status == 200
    except Exception:
        return False


class ServerThread(threading.Thread):
    """Chạy 2 uvicorn.Server trong một event loop ở luồng nền."""

    def __init__(self, on_quit=None):
        super().__init__(name="ogk-server", daemon=True)
        self.on_quit = on_quit  # None → lệnh tắt dừng server ngay
        self.ready = threading.Event()
        self.error: Optional[str] = None
        self._servers: list = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def preflight(self) -> Optional[str]:
        for port, host, what in (
            (lan_port(), "0.0.0.0", "máy con kết nối"),
            (local_port(), "127.0.0.1", "cửa sổ ứng dụng"),
        ):
            if port_in_use(port, host):
                return (
                    f"Cổng {port} ({what}) đang bị chương trình khác dùng.\n"
                    f"Nếu đang chạy server OGK bằng lệnh (python -m server.main) hãy tắt nó trước."
                )
        return None

    def run(self):
        try:
            self.error = self.preflight()
            if self.error:
                return
            asyncio.run(self._main())
        except BaseException as e:  # uvicorn gọi sys.exit khi khởi động lỗi
            self.error = self.error or f"Server dừng bất thường: {e.__class__.__name__}: {e}"
            logger.exception("Server dừng bất thường")
        finally:
            self.ready.set()  # không để luồng chính chờ mãi

    async def _main(self):
        import uvicorn

        from server.main import app
        from server.tls import uvicorn_ssl_kwargs

        self._loop = asyncio.get_running_loop()
        global _quit_handler
        _quit_handler = self.on_quit or self._request_stop
        _install_quit_route(app, ensure_control_token())
        ssl_kwargs, _ = uvicorn_ssl_kwargs(os.environ["OGK_SSL_CERT"], os.environ["OGK_SSL_KEY"])
        common = {"log_config": None, "access_log": False, "use_colors": False, "proxy_headers": False}
        lan = uvicorn.Server(uvicorn.Config(app, host="0.0.0.0", port=lan_port(), **common, **ssl_kwargs))
        # lifespan chỉ chạy ở MỘT server (startup: kiểm lược đồ DB, tác vụ xóa dữ liệu cũ)
        loc = uvicorn.Server(
            uvicorn.Config(app, host="127.0.0.1", port=local_port(), lifespan="off", **common)
        )
        self._servers = [lan, loc]
        t_lan = asyncio.create_task(lan.serve())
        while not lan.started and not t_lan.done():
            await asyncio.sleep(0.05)
        if t_lan.done():
            self.error = f"Không mở được cổng {lan_port()} (HTTPS)"
            return
        t_loc = asyncio.create_task(loc.serve())
        while not loc.started and not t_loc.done():
            await asyncio.sleep(0.05)
        if t_loc.done():
            self.error = f"Không mở được cổng {local_port()} (cửa sổ ứng dụng)"
            lan.should_exit = True
            await t_lan
            return
        logger.info(f"OGK Server đang chạy: https://0.0.0.0:{lan_port()} và {local_url()}")
        self.ready.set()
        await asyncio.wait({t_lan, t_loc}, return_when=asyncio.FIRST_COMPLETED)
        for s in self._servers:
            s.should_exit = True
        await asyncio.gather(t_lan, t_loc, return_exceptions=True)

    def _request_stop(self):
        for s in self._servers:
            s.should_exit = True

    def stop(self, timeout: float = 10):
        for s in self._servers:
            s.should_exit = True
        self.join(min(2.0, timeout))
        if self.is_alive() and self._loop is not None:
            # Kết nối TLS keep-alive đang rảnh (trình duyệt, agent): asyncio chờ
            # bắt tay đóng TLS tới 30 s → cắt hẳn để thoát app ngay.
            try:
                self._loop.call_soon_threadsafe(self._abort_connections)
            except RuntimeError:
                pass  # loop đã đóng
            self.join(max(timeout - 2.0, 1.0))

    def _abort_connections(self):
        for s in self._servers:
            for conn in list(s.server_state.connections):
                transport = getattr(conn, "transport", None)
                if transport is not None:
                    transport.abort()


def start_server(wait: float = 60, on_quit=None) -> ServerThread:
    """Khởi động server, chờ sẵn sàng. Kiểm tra .error sau khi gọi."""
    th = ServerThread(on_quit=on_quit)
    th.start()
    if not th.ready.wait(wait):
        th.error = th.error or "Server khởi động quá lâu"
    return th
