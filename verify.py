"""Quick verify: kiểm tra tất cả tính năng mới import + chạy được."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

results = []

def check(name, fn):
    try:
        fn()
        results.append((name, "PASS", ""))
    except Exception as e:
        results.append((name, "FAIL", str(e)))


# 1. Server main
def test_main():
    from server import main
    assert len(main.app.routes) > 10

# 2. Rate limiter
def test_rate_limiter():
    from server.rate_limiter import limiter
    assert limiter is not None

# 3. Pagination
def test_pagination():
    from shared.schemas import PaginationParams
    p = PaginationParams(page=2, page_size=10)
    assert p.offset == 10
    assert p.limit == 10

# 4. WebSocket Manager
def test_ws_manager():
    from server.services.ws_manager import ws_manager
    assert ws_manager.active_count() == 0

# 5. WebSocket Client
def test_ws_client():
    from agent.ws_client import AgentWebSocketClient
    c = AgentWebSocketClient()
    assert c.is_connected() is False

# 6. Audit service
def test_audit():
    from server.services.audit_service import get_logs_for_child
    assert callable(get_logs_for_child)

# 7. Event service
def test_events():
    from server.services.event_service import get_usage_stats_for_child, get_events_paginated
    assert callable(get_usage_stats_for_child)
    assert callable(get_events_paginated)

# 8. Local server
def test_local_server():
    from agent.local_server import LocalStateProvider
    p = LocalStateProvider.__dict__
    assert "get_block_notifications" in p
    assert "get_usage_stats" in p

# 9. Audit router
def test_audit_router():
    from server.routers.audit import router
    paths = [r.path for r in router.routes if hasattr(r, 'path')]
    assert any("audit" in p for p in paths)

# 10. WebSocket route
def test_ws_route():
    from server import main
    ws_routes = [r for r in main.app.routes if "ws" in str(type(r)).lower()]
    assert len(ws_routes) > 0


check("server.main", test_main)
check("rate_limiter", test_rate_limiter)
check("pagination", test_pagination)
check("ws_manager", test_ws_manager)
check("ws_client (agent)", test_ws_client)
check("audit_service", test_audit)
check("event_service", test_events)
check("local_server", test_local_server)
check("audit_router", test_audit_router)
check("ws_route", test_ws_route)

# Print results
print("\n" + "=" * 60)
print(f" {'TEST':<25} {'STATUS':<8} DETAIL")
print("=" * 60)
passed = 0
failed = 0
for name, status, detail in results:
    icon = "[OK]" if status == "PASS" else "[FAIL]"
    print(f" {icon} {name:<22} {status:<8} {detail}")
    if status == "PASS":
        passed += 1
    else:
        failed += 1
print("=" * 60)
print(f" Tổng: {passed} pass, {failed} fail")
print("=" * 60)
sys.exit(0 if failed == 0 else 1)
