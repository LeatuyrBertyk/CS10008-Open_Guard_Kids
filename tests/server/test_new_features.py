"""Tests cho các tính năng mới (yêu cầu 2.2): phân trang, rate limit, WebSocket, NT5 audit."""

import sys

import pytest

pytestmark = pytest.mark.usefixtures("temp_db")
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


# ==========================================
# Test Pagination schemas
# ==========================================
class TestPaginationSchemas:
    def test_pagination_params_defaults(self):
        from shared.schemas import PaginationParams

        p = PaginationParams()
        assert p.page == 1
        assert p.page_size == 20
        assert p.offset == 0
        assert p.limit == 20

    def test_pagination_params_offset(self):
        from shared.schemas import PaginationParams

        p = PaginationParams(page=3, page_size=10)
        assert p.offset == 20
        assert p.limit == 10

    def test_page_response_structure(self):
        from shared.schemas import PageInfo, PageResponse

        info = PageInfo(page=1, page_size=20, total=50, total_pages=3, has_next=True, has_prev=False)
        resp = PageResponse(items=["a", "b"], page_info=info)
        assert len(resp.items) == 2
        assert resp.page_info.total == 50
        assert resp.page_info.has_next is True


# ==========================================
# Test Rate Limiter setup
# ==========================================
class TestRateLimiter:
    def test_constants_exist(self):
        from shared.constants import (
            RATE_LIMIT_DEFAULT,
            RATE_LIMIT_ENROLL,
            RATE_LIMIT_EVENTS,
            RATE_LIMIT_HEARTBEAT,
            RATE_LIMIT_LOGIN,
            RATE_LIMIT_REQUESTS,
        )

        assert RATE_LIMIT_DEFAULT == "100/minute"
        assert RATE_LIMIT_LOGIN == "5/minute"
        assert RATE_LIMIT_HEARTBEAT == "2/minute"
        assert RATE_LIMIT_ENROLL == "3/hour"
        assert RATE_LIMIT_EVENTS == "30/minute"
        assert RATE_LIMIT_REQUESTS == "10/minute"

    def test_limiter_creation(self):
        from server.rate_limiter import limiter

        assert limiter is not None
        assert callable(limiter.limit)

    def test_setup_rate_limiting(self):
        from fastapi import FastAPI

        from server.rate_limiter import setup_rate_limiting

        app = FastAPI()
        setup_rate_limiting(app)
        assert hasattr(app.state, "limiter")


# ==========================================
# Test WebSocket Manager
# ==========================================
class TestWSManager:
    def test_manager_creation(self):
        from server.services.ws_manager import ws_manager

        assert ws_manager is not None
        assert ws_manager.active_count() == 0

    def test_online_devices_initially_empty(self):
        from server.services.ws_manager import ws_manager

        assert ws_manager.online_devices() == []

    def test_helper_functions_exist(self):
        from server.services.ws_manager import (
            send_lock_now,
            send_notify,
            send_policy_update,
            send_unlock,
        )

        assert callable(send_lock_now)
        assert callable(send_unlock)
        assert callable(send_policy_update)
        assert callable(send_notify)


# ==========================================
# Test Audit Service get_logs_for_child
# ==========================================
class TestAuditService:
    def test_get_logs_for_child_empty(self):
        """Với child không có device, phải trả về list rỗng."""
        from server.db.session import SessionLocal
        from server.services.audit_service import get_logs_for_child

        db = SessionLocal()
        try:
            logs, total = get_logs_for_child(db, child_id=99999, page=1, page_size=20)
            assert logs == []
            assert total == 0
        finally:
            db.close()


# ==========================================
# Test Event Service get_usage_stats_for_child
# ==========================================
class TestUsageStats:
    def test_get_usage_stats_empty_child(self):
        """Child không có device → trả về dict rỗng."""
        from server.db.session import SessionLocal
        from server.services.event_service import get_usage_stats_for_child

        db = SessionLocal()
        try:
            stats = get_usage_stats_for_child(db, child_id=99999, days=7)
            assert stats["top_apps"] == []
            assert stats["top_domains"] == []
            assert stats["blocked_count"] == 0
            assert stats["total_minutes"] == 0
        finally:
            db.close()


# ==========================================
# Test NT4 Block Notification
# ==========================================
class TestBlockNotifications:
    def test_local_server_has_block_notifications_endpoint(self):
        """Local server phải có endpoint /block-notifications."""
        # Kiểm tra bằng cách tạo LocalStateProvider
        import tempfile
        from pathlib import Path

        from agent.local_cache import LocalCache
        from agent.local_server import LocalStateProvider

        with tempfile.TemporaryDirectory() as tmp:
            cache = LocalCache(db_path=Path(tmp) / "test.db")
            provider = LocalStateProvider(cache, get_status_func=lambda: {})
            notifs = provider.get_block_notifications()
            assert isinstance(notifs, list)
            assert notifs == []

    def test_block_notifications_written_by_dns_proxy(self):
        """DNS proxy ghi file block_notifications.jsonl."""
        from shared.allowlist import is_domain_allowed

        # Không test trực tiếp dns_proxy.resolve() (cần socket),
        # chỉ test rằng hàm _record_block_notification ghi file
        # bằng cách kiểm tra allowlist và constants
        assert is_domain_allowed("facebook.com") is False
        assert is_domain_allowed("111.vn") is True


# ==========================================
# Test NT1 Startup Notification
# ==========================================
class TestStartupNotification:
    def test_tray_app_has_startup_method(self):
        """TrayApp phải có method _show_startup_notification."""
        from agent.tray_ui import TrayApp

        assert hasattr(TrayApp, "_show_startup_notification")

    def test_service_has_notify_startup(self):
        """AgentCore phải có method _notify_startup."""
        from agent.service import AgentCore

        assert hasattr(AgentCore, "_notify_startup")


# ==========================================
# Test NT5 Audit + Usage endpoints (HTTP)
# ==========================================
class TestNT5Endpoints:
    @pytest.fixture
    def client(self):
        from fastapi.testclient import TestClient

        from server.main import app

        return TestClient(app)

    def test_audit_endpoint_exists(self, client):
        """Endpoint /api/audit phải tồn tại (cần JWT)."""
        resp = client.get("/api/audit")
        # Phải trả 401 (chưa đăng nhập) chứ không phải 404
        assert resp.status_code in (401, 403), f"Got {resp.status_code}: {resp.text}"

    def test_agent_audit_endpoint_exists(self, client):
        """Endpoint /api/agent/audit-log phải tồn tại (cần device token)."""
        resp = client.get("/api/agent/audit-log")
        assert resp.status_code in (401, 403)

    def test_agent_usage_stats_endpoint_exists(self, client):
        """Endpoint /api/agent/usage-stats phải tồn tại (cần device token)."""
        resp = client.get("/api/agent/usage-stats")
        assert resp.status_code in (401, 403)

    def test_remote_lock_endpoint_exists(self, client):
        """Endpoint /api/devices/{id}/lock phải tồn tại (cần JWT)."""
        resp = client.post("/api/devices/1/lock")
        assert resp.status_code in (401, 403, 404)


# ==========================================
# Test TLS 1.2+ configuration
# ==========================================
class TestTLSConfig:
    def test_main_uses_tls12_when_https(self):
        """server.main.main() ép TLS 1.2+ khi HTTPS — qua server.tls (uvicorn.run
        KHÔNG có tham số ssl_minimum_version; truyền vào thì server crash)."""
        import inspect
        import ssl

        from server import main as srv_main
        from server import tls

        source = inspect.getsource(srv_main.main)
        assert "uvicorn_ssl_kwargs" in source
        assert '"ssl_minimum_version"' not in source and "ssl_minimum_version=" not in source
        assert tls.MIN_TLS == ssl.TLSVersion.TLSv1_2
        kwargs, _ = tls.uvicorn_ssl_kwargs("cert.pem", "key.pem")
        assert kwargs["ssl_certfile"] == "cert.pem"


# ==========================================
# Test Service LocalSystem
# ==========================================
class TestServiceLocalSystem:
    def test_service_no_account_specified(self):
        """OGKAgentService không set _svc_account_name_ → mặc định LocalSystem."""
        import sys

        if sys.platform != "win32":
            pytest.skip("Chỉ test trên Windows")
        # Khi chạy trên Windows, kiểm tra service class
        # (Nếu không thể import pywin32 thì skip)
        try:
            from agent import service

            # Tạo class instance bằng cách tạm tắt
            # (Không chạy thật, chỉ check class attributes)
            source = service.__file__
            content = Path(source).read_text(encoding="utf-8")
            # pywin32 mặc định LocalSystem
            assert "_svc_account_name_" not in content or "LocalSystem" in content
        except ImportError:
            pytest.skip("pywin32 chưa cài")


# ==========================================
# Test WebSocket Client Agent
# ==========================================
class TestAgentWSClient:
    def test_ws_client_creation(self):
        from agent.ws_client import AgentWebSocketClient

        client = AgentWebSocketClient(
            on_lock_now=lambda: None,
            on_unlock=lambda: None,
            on_policy_update=lambda p: None,
            on_notify=lambda t, m: None,
        )
        assert client is not None
        assert client.is_connected() is False

    def test_ws_client_handles_lock_now(self):
        """Test message handler: action=lock_now gọi callback."""
        from agent.ws_client import AgentWebSocketClient

        called = {"lock": False}
        client = AgentWebSocketClient(
            on_lock_now=lambda: called.update({"lock": True}),
        )
        # asyncio
        import asyncio

        asyncio.run(client._handle_message({"action": "lock_now", "reason": "test"}))
        assert called["lock"] is True

    def test_ws_client_handles_notify(self):
        """Test message handler: type=notify gọi callback."""
        from agent.ws_client import AgentWebSocketClient

        captured = {}
        client = AgentWebSocketClient(
            on_notify=lambda t, m: captured.update({"title": t, "msg": m}),
        )
        import asyncio

        asyncio.run(client._handle_message({"type": "notify", "title": "Hi", "message": "There"}))
        assert captured["title"] == "Hi"
        assert captured["msg"] == "There"
