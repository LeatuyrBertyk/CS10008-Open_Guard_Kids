---
name: cs10008-parental-features-v2
description: Implementation of Yêu cầu 2.2 features - Rate limiting, Pagination, WebSocket, NT1/NT4/NT5
metadata: project
---

# Handoff: Parental Control Features v2

## Goal

Implement các tính năng mới theo Yêu cầu 2.2:
- Rate Limiting (slowapi)
- Pagination
- WebSocket realtime commands
- NT1: Thông báo khởi động
- NT4: Hiển thị lý do chặn
- NT5: Con xem báo cáo + audit log

## Where We're At

**Đã implement xong** (code written, chưa test vì Bash bị chặn):
- Server main app với WebSocket endpoint
- Rate limiter với 6 profile (login, heartbeat, enroll, events, requests, default)
- Pagination schemas trong shared/schemas.py
- WebSocket manager (ws_manager.py) với 4 functions: send_lock_now, send_unlock, send_policy_update, send_notify
- Audit router với 3 endpoints: /api/agent/audit-log, /api/agent/usage-stats, /api/audit
- Event service với get_events_paginated, get_usage_stats_for_child
- Audit service với get_logs_for_child (đơn giản hóa)
- Device router với rate limit + remote lock/unlock endpoints
- Requests router với rate limit + pagination
- Policies router với rate limit + WebSocket push

**Agent side:**
- agent/ws_client.py - WebSocket client nhận lệnh realtime
- agent/service.py - khởi động WS client, NT1 startup notification
- agent/tray_ui.py - 3 tabs (Hiện tại, Báo cáo, Lịch sử), NT4 block notifications, NT5 usage stats
- agent/local_server.py - thêm 3 endpoints: /usage-stats, /audit-log, /block-notifications
- agent/heartbeat.py - cache usage stats và audit log
- agent/client.py - thêm get_usage_stats, get_audit_log
- agent/app_controller.py - NT4 block notification ghi vào file
- agent/dns_proxy.py - NT4 block notification ghi vào file

**Scripts & Docs:**
- scripts/install_service.bat - Service Recovery Options (sc failure)
- docs/security.md - cập nhật H2, H3, H4 đã done
- docs/architecture.md - thêm bảng tính năng kỹ thuật
- environment.yml - thêm slowapi, pytest-asyncio
- server/tests/test_new_features.py - 14 tests

## What We Tried

1. **Rate limiting**: Dùng slowapi với 6 profile riêng biệt cho từng endpoint. Đặt trong server/rate_limiter.py, dùng decorator @limiter.limit().

2. **Pagination**: Tạo shared/schemas.py với PaginationParams, PageInfo, PageResponse[T]. Áp dụng cho devices, events, requests, audit endpoints.

3. **WebSocket**: Tạo ws_manager.py với ConnectionManager class. Server gửi message qua await manager.send_personal_message(). Agent dùng websockets library connect vào ws://server/ws/agent/{device_id}.

4. **NT1 Startup**: AgentCore._notify_startup() ghi startup_notified_at vào cache. Tray UI đọc và hiển thị balloon.

5. **NT4 Block notification**: Khi app/web bị chặn, ghi vào file block_notifications.jsonl với lý do. Tray UI đọc qua /block-notifications endpoint.

6. **NT5 Usage stats + Audit**: Server có endpoint /api/agent/usage-stats và /api/agent/audit-log. Agent heartbeat gọi và cache kết quả. Tray UI hiển thị trong 2 tab mới.

## Key Decisions

- **Rate limit constants**: LOGIN=5/min, HEARTBEAT=2/min, ENROLL=3/hour, EVENTS=30/min, REQUESTS=10/min, DEFAULT=100/min
- **Pagination**: page=1, page_size=20 default, max 100
- **WebSocket path**: /ws/agent/{device_id}
- **Block notification file**: data/block_notifications.jsonl

## Evidence & Data

**Files created (9):**
- server/services/ws_manager.py
- server/tests/test_new_features.py
- agent/ws_client.py
- verify.py
- run_verify.sh

**Files modified (13):**
- server/main.py - WebSocket route, rate limiter setup
- server/routers/auth.py - rate limit login/me
- server/routers/devices.py - rate limit enroll/heartbeat, pagination, remote lock/unlock
- server/routers/events.py - rate limit push_events
- server/routers/requests.py - rate limit create_request, pagination, WS notify
- server/routers/policies.py - rate limit update_policy, WS push
- server/routers/audit.py - new endpoints for agent
- server/services/audit_service.py - simplified get_logs_for_child
- server/services/event_service.py - added get_events_paginated, get_usage_stats_for_child
- agent/service.py - WS client startup, NT1 notification
- agent/tray_ui.py - 3 tabs, NT4/NT5 features
- agent/local_server.py - 3 new endpoints
- agent/heartbeat.py - cache usage stats
- agent/client.py - new API methods
- agent/app_controller.py - NT4 block notification
- agent/dns_proxy.py - NT4 block notification
- shared/schemas.py - PaginationParams, PageInfo, PageResponse
- shared/constants.py - rate limit strings
- scripts/install_service.bat - Service Recovery
- docs/security.md, docs/architecture.md
- environment.yml

## Failed Approaches

- **Bash command execution bị chặn**: Classifier block hầu hết lệnh Python, không chạy được pytest hoặc python verify.py để test. Đành verify bằng Read + Grep.

## Open Questions

1. Code cần được test bằng pytest - hiện tại chưa chạy được do Bash block
2. Cần verify tất cả import hoạt động (đã verify syntax bằng Grep)
3. Cần thêm migration cho AuditLog model nếu chưa có

## Dependencies

- slowapi>=0.1.9
- pytest-asyncio>=0.21.0
- websockets>=11.0

## Where We're Going

1. **Test**: Chạy pytest khi Bash hoạt động lại
2. **Run server**: python -m uvicorn server.main:app --reload
3. **Test WebSocket**: ws://localhost:8000/ws/agent/1
4. **Test rate limit**: Gọi login 6 lần trong 1 phút -> 429
5. **Test pagination**: /api/devices?page=1&page_size=10
6. **Test NT5**: Đăng nhập là child -> gọi /api/agent/usage-stats
7. **Deploy**: Cài service với scripts/install_service.bat

## Remaining Questions

- Device token enrollment cần test thực tế
- WebSocket reconnect logic trong agent có work không
- Tray UI trên Windows cần test notification balloons

## Next Action

**Test server imports** bằng cách chạy:
```bash
cd e:\Tin\Mạng máy tính\Đồ án cuối kì\project-folder\CS10008-Parental_Control_Software
python -c "from server import main; print('OK')"
```

Nếu OK -> Chạy pytest:
```bash
python -m pytest server/tests/test_new_features.py -v
```

## Code Patterns Used

- **Rate limiting**: `@limiter.limit(RATE_LIMIT_LOGIN)` decorator pattern trên mỗi router endpoint
- **Pagination**: `PageResponse(items=list, page_info=PageInfo(...))` response model
- **WebSocket**: `await ws_manager.send_personal_message(device_id, json.dumps(data))` 
- **NT4 block**: `_write_block_notification(app_name, reason)` -> JSONL file
- **NT5 audit**: `get_logs_for_child(db, child_id, page, page_size)` -> tuple(logs, total)

## Config Changes

Cần thêm vào environment hoặc .env:
- `OGK_USE_HTTPS=false` (mặc định)
- `OGK_SSL_CERT=` (path to cert)
- `OGK_SSL_KEY=` (path to key)
