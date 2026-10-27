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
import ssl
from pathlib import Path

# Đảm bảo project root nằm trong sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.middleware.cors import CORSMiddleware

from server.config import (
    SERVER_HOST, SERVER_PORT, USE_HTTPS, SSL_CERTFILE, SSL_KEYFILE,
    PROJECT_ROOT, print_config, is_production,
)
from server.routers import auth, devices, policies, events, reports, requests as requests_router
from server.routers.devices import get_device_by_token
from server.routers import audit as audit_router
from server.rate_limiter import setup_rate_limiting
from server.services.ws_manager import ws_manager
from server.auth import decode_access_token
from server.db.session import get_db
from server.db.models import User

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

# CORS - cho phép Agent và Dashboard gọi API
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # TODO: giới hạn trong production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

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

# ==========================================
# Include routers
# ==========================================
app.include_router(auth.router)
app.include_router(devices.router)
app.include_router(policies.router)
app.include_router(events.agent_router)
app.include_router(events.parent_router)
app.include_router(reports.router)
app.include_router(requests_router.agent_router)
app.include_router(requests_router.parent_router)
app.include_router(audit_router.router)  # NT5: con xem audit log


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

    Xác thực (audit #15, spec F5): agent phải kèm device token hợp lệ
    (?token=...) khớp với device_id trong path. Không khớp → close 1008.
    """
    token = websocket.query_params.get("token", "")
    db = next(get_db())
    try:
        device = get_device_by_token(db, token)
    finally:
        db.close()
    if device is None or device.id != device_id:
        # Từ chối ngay trước accept (hoặc close với 1008 nếu chưa accept được)
        await websocket.close(code=1008, reason="Unauthorized device token")
        return

    await ws_manager.connect(websocket, device_id)
    try:
        # Gửi hello message
        await websocket.send_json({
            "type": "hello",
            "device_id": device_id,
            "message": "Kết nối thành công. Sẵn sàng nhận lệnh.",
        })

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
        "version": "0.2.0",
        "features": ["websocket", "rate_limit", "pagination", "https_tls12"],
        "active_websockets": ws_manager.active_count(),
    }


# ==========================================
# Trang web (HTML)
# ==========================================
def _current_user_from_request(request: Request) -> User | None:
    """Lấy user hiện tại từ token trong query string (trang web render bằng cookie/localStorage).

    Các trang HTML được mở trực tiếp bằng trình duyệt, token JWT do JS lưu trong
    localStorage nên không gửi kèm header. Vì vậy các trang đọc token từ
    query string (?token=...) hoặc từ header Authorization (nếu có).

    Trả về None nếu không có token hợp lệ -> template không render navbar.
    """
    token = request.query_params.get("token")

    if not token:
        auth_header = request.headers.get("Authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()

    if not token:
        return None

    payload = decode_access_token(token)
    if not payload:
        return None

    username = payload.get("sub")
    if not username:
        return None

    db = next(get_db())
    try:
        user = db.query(User).filter(User.username == username).first()
        return user if user and user.is_active else None
    finally:
        db.close()


@app.get("/", response_class=HTMLResponse)
def root(request: Request):
    """Trang chủ: chuyển hướng đến login hoặc dashboard."""
    return RedirectResponse(url="/login", status_code=302)


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    """Trang đăng nhập."""
    return templates.TemplateResponse(request, "login.html", {})


@app.get("/dashboard", response_class=HTMLResponse)
def dashboard_page(request: Request):
    """Trang dashboard chính."""
    return templates.TemplateResponse(request, "dashboard.html", {
        "current_user": _current_user_from_request(request),
    })


@app.get("/child/{child_id}", response_class=HTMLResponse)
def child_detail_page(request: Request, child_id: int):
    """Trang chi tiết 1 trẻ."""
    return templates.TemplateResponse(request, "child_detail.html", {
        "child_id": child_id,
        "current_user": _current_user_from_request(request),
    })


@app.get("/child/{child_id}/policy", response_class=HTMLResponse)
def policy_edit_page(request: Request, child_id: int):
    """Trang chỉnh sửa policy."""
    return templates.TemplateResponse(request, "policy_edit.html", {
        "child_id": child_id,
        "current_user": _current_user_from_request(request),
    })


@app.get("/requests", response_class=HTMLResponse)
def requests_page(request: Request):
    """Trang xem các yêu cầu từ con."""
    return templates.TemplateResponse(request, "requests.html", {
        "current_user": _current_user_from_request(request),
    })


# ==========================================
# Khởi động
# ==========================================
def main():
    """Hàm main: chạy uvicorn."""
    import uvicorn

    print_config()
    print()

    ssl_kwargs = {}
    if USE_HTTPS:
        # Yêu cầu 2.1: TLS 1.2+ tường minh
        ssl_kwargs = {
            "ssl_certfile": SSL_CERTFILE,
            "ssl_keyfile": SSL_KEYFILE,
            "ssl_minimum_version": ssl.TLSVersion.TLSv1_2,  # ép dùng TLS 1.2+
            "ssl_ciphers": "TLSv1.2:!eNULL:!aNULL",  # chỉ dùng cipher an toàn
        }
        print(f"[HTTPS] cert: {SSL_CERTFILE}")
        print(f"[HTTPS] key:  {SSL_KEYFILE}")
        print(f"[HTTPS] TLS 1.2+ enforced")

    uvicorn.run(
        "server.main:app",
        host=SERVER_HOST,
        port=SERVER_PORT,
        reload=not is_production(),
        log_level="info",
        **ssl_kwargs,
    )


if __name__ == "__main__":
    main()
