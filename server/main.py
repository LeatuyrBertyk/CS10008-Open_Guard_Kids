"""OGK Server - FastAPI application chính.

Khởi động:
    uvicorn server.main:app --reload --host 0.0.0.0 --port 8000

Hoặc:
    python -m server.main

Tính năng đã tích hợp (theo yêu cầu 2.2):
- TLS 1.2+ (qua uvicorn ssl options)
- WebSocket endpoint /ws/agent cho lệnh realtime
- Rate Limiting (slowapi) cho mọi endpoint
"""

import sys
import threading
from pathlib import Path

# Đảm bảo project root nằm trong sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from server.auth import resolve_user
from server.config import (
    PROJECT_ROOT,
    SERVER_HOST,
    SERVER_PORT,
    SSL_CERTFILE,
    SSL_KEYFILE,
    USE_HTTPS,
    is_production,
    print_config,
)
from server.db.models import User
from server.db.session import get_db
from server.rate_limiter import setup_rate_limiting
from server.routers import audit as audit_router
from server.routers import auth, devices, events, policies, reports
from server.routers import children as children_router
from server.routers import requests as requests_router
from server.routers import server_info as server_info_router
from server.routers import tasks as tasks_router
from server.routers.devices import get_device_by_token
from server.services.ws_manager import ws_manager
from shared.version import VERSION

# ==========================================
# Tạo FastAPI app
# ==========================================
app = FastAPI(
    title="OGK Parental Control Server",
    description="Server quản lý thiết bị và chính sách cho phụ huynh",
    version="0.2.0",
    # Tắt docs ở production
    docs_url=None if is_production() else "/docs",
    redoc_url=None if is_production() else "/redoc",
)

# CORS: dashboard phục vụ cùng origin nên KHÔNG cần CORS. Chỉ bật khi
# cấu hình rõ danh sách origin (không bao giờ "*" kèm cookie phiên).
import os as _os

_cors = [o.strip() for o in _os.environ.get("OGK_CORS_ORIGINS", "").split(",") if o.strip()]
if _cors:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=_cors,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-CSRF-Token"],
    )


@app.middleware("http")
async def _security_headers(request: Request, call_next):
    """Header bảo mật cơ bản cho dashboard."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "same-origin")
    if USE_HTTPS:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    return response


# ==========================================
# Rate Limiting (yêu cầu 2.2: giới hạn tần suất)
# ==========================================
setup_rate_limiting(app)

# ==========================================
# Mount static files & templates
# ==========================================
STATIC_DIR = PROJECT_ROOT / "server" / "static"
TEMPLATES_DIR = PROJECT_ROOT / "server" / "templates"

if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

templates = Jinja2Templates(directory=str(TEMPLATES_DIR))
# Số phiên bản trong đường dẫn CSS/JS (style.css?v=...): đổi theo lần sửa file mới nhất,
# để trình duyệt/cửa sổ app không dùng bản cũ trong bộ nhớ đệm sau khi cập nhật OGK
templates.env.globals["static_v"] = str(
    int(max((f.stat().st_mtime for f in STATIC_DIR.glob("*") if f.is_file()), default=0))
)


# ==========================================
# Trang lỗi cho người dùng web: đường dẫn sai / không tồn tại → trang HTML
# tiếng Việt thay vì {"detail":"Not Found"}. API (/api, /ws) giữ JSON như cũ.
# ==========================================
from fastapi.exception_handlers import (  # noqa: E402
    http_exception_handler as _json_http_handler,
)
from fastapi.exception_handlers import (  # noqa: E402
    request_validation_exception_handler as _json_validation_handler,
)
from fastapi.exceptions import RequestValidationError  # noqa: E402
from starlette.exceptions import HTTPException as StarletteHTTPException  # noqa: E402


def _wants_page(request: Request) -> bool:
    p = request.url.path
    return (
        request.method == "GET"
        and not p.startswith(("/api/", "/ws", "/static/"))
        and "text/html" in request.headers.get("accept", "")
    )


def _not_found_page(request: Request):
    user = _current_user_from_request(request)
    home = "/login" if user is None else ("/me" if user.role == "child_view" else "/dashboard")
    return templates.TemplateResponse(
        request, "not_found.html", {"current_user": user, "home": home}, status_code=404
    )


@app.exception_handler(StarletteHTTPException)
async def _http_error(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 404 and _wants_page(request):
        return _not_found_page(request)
    return await _json_http_handler(request, exc)


@app.exception_handler(RequestValidationError)
async def _validation_error(request: Request, exc: RequestValidationError):
    if _wants_page(request):  # vd /child/abc
        return _not_found_page(request)
    return await _json_validation_handler(request, exc)


# ==========================================
# Include routers
# ==========================================
app.include_router(auth.router)
app.include_router(devices.router)
app.include_router(policies.router)
app.include_router(events.agent_router)
app.include_router(events.parent_router)
app.include_router(children_router.router)  # F4: 1:n:m + F3 delete-data
app.include_router(reports.router)
app.include_router(requests_router.agent_router)
app.include_router(requests_router.parent_router)
app.include_router(tasks_router.router)  # F1: nhiệm vụ thưởng giờ
app.include_router(audit_router.router)  # NT5: con xem audit log
app.include_router(server_info_router.router)  # địa chỉ + SHA-256 để ghép máy con


# ==========================================
# F3: Tác vụ purge dữ liệu hết hạn (chạy nền, 1 worker)
# - Chạy NGAY LẬP TỨC khi server khởi động
# - Sau đó lặp mỗi RETENTION_PURGE_INTERVAL_SECONDS (mặc định 1 ngày)
# Session riêng cho mỗi lần chạy (không giữ session qua các lần lặp)
# ==========================================
def _retention_purge_loop():
    """Vòng lặp purge định kỳ (chạy trong daemon thread)."""
    import logging

    from server.db.session import SessionLocal
    from server.services import retention_service
    from shared.constants import RETENTION_PURGE_INTERVAL_SECONDS

    log = logging.getLogger("ogk.server.retention")
    while True:
        try:
            db = SessionLocal()
            try:
                retention_service.purge_expired_data(db)  # tự commit
                from server.services import request_expiry

                request_expiry.expire_stale_requests(db)  # N2: yêu cầu chưa trả lời kịp
            finally:
                db.close()
        except Exception as e:
            # Không được phép crash thread vì purge lỗi (DB khóa, ...)
            log.warning(f"Purge retention thất bại (thử lại chu kỳ sau): {e}")
        import time

        time.sleep(RETENTION_PURGE_INTERVAL_SECONDS)


def _start_retention_purge():
    """Khởi tạo tác vụ purge: chạy 1 lần ngay + thread nền định kỳ."""
    from server.db.session import SessionLocal
    from server.services import retention_service

    db = SessionLocal()
    try:
        retention_service.purge_expired_data(db)  # purge ngay khi boot
    except Exception:
        import logging

        logging.getLogger("ogk.server.retention").warning(
            "Purge khi khởi động thất bại (tác vụ nền sẽ thử lại)", exc_info=True
        )
    finally:
        db.close()

    threading.Thread(
        target=_retention_purge_loop,
        name="retention-purge",
        daemon=True,
    ).start()


@app.on_event("startup")
def _on_app_startup():
    # Spec F5: production mà không có TLS → không phục vụ (kể cả khi chạy bằng
    # `uvicorn server.main:app` thay vì `python -m server.main`)
    from server.tls import transport_problem

    problem = transport_problem()
    if problem:
        raise RuntimeError(problem)
    # Lược đồ DB phải khớp phiên bản mã (DB cũ: sao lưu + tạo mới, hoặc thêm cột)
    import logging

    from server.db.init_db import ensure_schema

    try:
        if ensure_schema():
            logging.getLogger("ogk.server").warning(
                "DB cũ không tương thích đã được sao lưu (*.legacy-*.db) và tạo mới — "
                "cần tạo tài khoản và ghép đôi lại agent"
            )
    except Exception:
        logging.getLogger("ogk.server").exception("Không kiểm tra được lược đồ DB")
    _start_retention_purge()


# ==========================================
# WebSocket - server đẩy lệnh realtime xuống Agent
# (theo yêu cầu 2.1: "WebSocket | lenh gap")
# ==========================================
@app.websocket("/ws/agent/{device_id}")
async def websocket_agent_endpoint(websocket: WebSocket, device_id: int):
    """Agent kết nối để nhận lệnh realtime từ server.

    Ví dụ lệnh:
    - {"action": "lock_now"} - khóa máy ngay
    - {"action": "policy_update", "policy": {...}} - đổi policy ngay
    - {"action": "reboot_required"} - yêu cầu restart

    Xác thực (audit #15, spec F5): agent phải kèm access token thiết bị hợp
    lệ khớp với device_id trong path — ưu tiên header Authorization: Bearer
    (không lộ vào access log); ?token= chỉ để tương thích. Sai → close 1008.
    """
    auth = websocket.headers.get("authorization", "")
    token = (
        auth[7:].strip() if auth.lower().startswith("bearer ") else websocket.query_params.get("token", "")
    )
    db = next(get_db())
    try:
        device = get_device_by_token(db, token)
    finally:
        db.close()
    if device is None or device.id != device_id:
        # AG1: close() TRƯỚC accept() thì Uvicorn thật trả HTTP 403 ở bước bắt tay (chỉ
        # TestClient mới ra 1008). accept rồi close 1008 → đúng mã đóng như tài liệu ghi;
        # không gửi dữ liệu nào, agent nhận ConnectionClosed(1008) và thử lại sau 10 giây.
        await websocket.accept()
        await websocket.close(code=1008, reason="Unauthorized device token")
        return

    await ws_manager.connect(websocket, device_id)
    try:
        # Gửi hello message
        await websocket.send_json(
            {
                "type": "hello",
                "device_id": device_id,
                "message": "Kết nối thành công. Sẵn sàng nhận lệnh.",
            }
        )

        # Vòng lặp nhận message từ Agent
        while True:
            data = await websocket.receive_text()
            # Agent gửi ACK hoặc status update
            # Hiện tại chỉ echo để giữ connection alive
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        ws_manager.disconnect(websocket, device_id)
    except Exception as e:
        print(f"[WS] Error với device {device_id}: {e}")
        ws_manager.disconnect(websocket, device_id)


# ==========================================
# Health check
# ==========================================
@app.get("/api/health")
def health():
    """Endpoint kiểm tra server còn sống không."""
    return {
        "status": "ok",
        "service": "ogk-server",
        "version": VERSION,
        "features": ["websocket", "rate_limit", "pagination", "https_tls12"],
        "active_websockets": ws_manager.active_count(),
    }


# ==========================================
# Trang web (HTML) — xác thực bằng cookie phiên phía server (spec F5)
# ==========================================
def _current_user_from_request(request: Request) -> User | None:
    db = next(get_db())
    try:
        res = resolve_user(db, request)
        if not res:
            return None
        user = res[0]
        db.expunge(user)
        return user
    finally:
        db.close()


def _page(request: Request, template: str, need_login: bool = True, roles: tuple = (), **ctx):
    user = _current_user_from_request(request)
    if need_login and user is None:
        return RedirectResponse(url="/login", status_code=302)
    if user is not None and roles and user.role not in roles:
        # child-view chỉ được vào trang báo cáo của chính mình
        if user.role == "child_view" and user.child_id:
            return RedirectResponse(url="/me", status_code=302)
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(request, template, {"current_user": user, **ctx})


_WRITERS = ("parent", "admin")


def _child_page(request: Request, template: str, child_id: int, **ctx):
    """Trang của một hồ sơ trẻ: hồ sơ không tồn tại HOẶC thuộc phụ huynh khác
    → trang 404 (không phải 403, để không lộ hồ sơ của người khác có tồn tại hay không).
    Chưa đăng nhập / sai vai trò → chuyển hướng như _page."""
    user = _current_user_from_request(request)
    if user is not None and user.role in _WRITERS:
        from server.permissions import get_child_for_user

        db = next(get_db())
        try:
            get_child_for_user(db, user, child_id, write=True)
        except StarletteHTTPException:
            return _not_found_page(request)
        finally:
            db.close()
    return _page(request, template, roles=_WRITERS, child_id=child_id, **ctx)


@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    """Trang chủ: chuyển hướng đến login hoặc dashboard."""
    user = _current_user_from_request(request)
    if user is None:
        return RedirectResponse(url="/login", status_code=302)
    return RedirectResponse(url="/me" if user.role == "child_view" else "/dashboard", status_code=302)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {"current_user": None})


@app.get("/register", response_class=HTMLResponse)
def register_page(request: Request):
    return templates.TemplateResponse(request, "register.html", {"current_user": None})


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request):
    return _page(request, "dashboard.html", roles=_WRITERS)


@app.get("/child/{child_id}", response_class=HTMLResponse)
def child_detail_page(request: Request, child_id: int):
    return _child_page(request, "child_detail.html", child_id)


@app.get("/child/{child_id}/policy", response_class=HTMLResponse)
def policy_edit_page(request: Request, child_id: int, device_id: int | None = None):
    from shared.classification import APP_CATEGORIES, CAT_GAMES

    # Nút "Áp mẫu Nghị định 147": mỗi ứng dụng trò chơi OGK nhận diện được → 60 phút/ngày
    # (bỏ tên có dấu chấm như battle.net — ô ứng dụng không nhận tên giống tên miền)
    games = sorted(a for a, c in APP_CATEGORIES.items() if c == CAT_GAMES and "." not in a)
    return _child_page(request, "policy_edit.html", child_id, device_id=device_id or 0, game_apps=games)


@app.get("/requests", response_class=HTMLResponse)
def requests_page(request: Request):
    return _page(request, "requests.html", roles=_WRITERS)


@app.get("/audit", response_class=HTMLResponse)
def audit_page(request: Request):
    return _page(request, "audit.html")


@app.get("/me", response_class=HTMLResponse)
def child_view_page(request: Request):
    """Trang 'Hôm nay em đã dùng gì' cho tài khoản child-view (NT5)."""
    user = _current_user_from_request(request)
    if user is None:
        return RedirectResponse(url="/login", status_code=302)
    if user.role != "child_view":
        return RedirectResponse(url="/dashboard", status_code=302)
    return templates.TemplateResponse(
        request, "child_view.html", {"current_user": user, "child_id": user.child_id}
    )


# ==========================================
# Khởi động
# ==========================================
def main():
    """Hàm main: chạy uvicorn."""
    import uvicorn

    print_config()
    print()

    from server.tls import transport_problem

    problem = transport_problem()
    if problem:
        raise SystemExit(f"[TỪ CHỐI KHỞI ĐỘNG] {problem}")
    if _os.environ.get("OGK_ALLOW_INSECURE_HTTP", "").lower() == "true" and not USE_HTTPS:
        print("[CẢNH BÁO] Đang chạy HTTP KHÔNG mã hóa (OGK_ALLOW_INSECURE_HTTP) — chỉ dùng trong lab!")

    ssl_kwargs = {}
    reload = not is_production()
    if USE_HTTPS:
        # Spec F5: TLS 1.2+ tường minh (xem server/tls.py — uvicorn.run không có
        # tham số ssl_minimum_version, truyền vào sẽ crash khi khởi động)
        from server.tls import uvicorn_ssl_kwargs

        for f in (SSL_CERTFILE, SSL_KEYFILE):
            if not Path(f).is_file():
                raise SystemExit(f"[HTTPS] Không thấy {f}. Tạo chứng chỉ: python scripts/gen_cert.py")
        ssl_kwargs, reload_ok = uvicorn_ssl_kwargs(SSL_CERTFILE, SSL_KEYFILE)
        reload = reload and reload_ok
        print(f"[HTTPS] cert: {SSL_CERTFILE}")
        print(f"[HTTPS] key:  {SSL_KEYFILE}")
        print("[HTTPS] TLS 1.2+ enforced")

    uvicorn.run(
        "server.main:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        reload=reload,
        log_level="info",
        **ssl_kwargs,
    )


if __name__ == "__main__":
    main()
