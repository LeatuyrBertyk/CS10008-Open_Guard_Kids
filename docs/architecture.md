# Kiến trúc hệ thống

## Tổng quan

OGK Parental Control gồm 2 phần chính:

```
┌─────────────────────────┐         ┌─────────────────────────┐
│   OGK-Agent             │  HTTPS  │   OGK-Server            │
│   (máy của trẻ)         │ <-----> │   (FastAPI + SQLite)    │
│                         │  60s    │                         │
│  + Service (SYSTEM)     │ heartbeat│ + Dashboard web        │
│  + Tray UI (user)       │         │ + REST API              │
└─────────────────────────┘         └─────────────────────────┘
```

## Các module trong OGK-Agent

| Module | Chức năng | Thread |
|---|---|---|
| `agent.client` | HTTP client gọi server | - |
| `agent.local_cache` | SQLite local (khi mất mạng) | - |
| `agent.events` | Hàng đợi sự kiện + flush định kỳ | ✅ |
| `agent.heartbeat` | Gửi tín hiệu mỗi 60s | ✅ |
| `agent.screentime` | Đếm thời gian dùng máy | ✅ |
| `agent.app_controller` | Chặn ứng dụng bằng psutil | ✅ |
| `agent.dns_proxy` | DNS mini server lọc domain | ✅ |
| `agent.local_server` | HTTP IPC cho Tray UI | ✅ |
| `agent.tray_ui` | Biểu tượng khay + cửa sổ | ✅ |

## Các module trong OGK-Server

| Module | Chức năng |
|---|---|
| `server.main` | FastAPI app, route chính |
| `server.auth` | JWT + bcrypt |
| `server.db.models` | SQLAlchemy ORM |
| `server.routers.*` | API endpoints theo nhóm |
| `server.services.*` | Business logic |
| `server.templates/*` | HTML cho dashboard |

## Cơ sở dữ liệu

Xem chi tiết trong `server/db/models.py`. Có 7 bảng:

- `users` - tài khoản phụ huynh
- `children` - hồ sơ trẻ
- `devices` - máy đã đăng ký
- `policies` - luật cho mỗi máy
- `events` - nhật ký hoạt động
- `requests` - yêu cầu xin thêm giờ / bị chặn nhầm
- `audit_log` - nhật ký kiểm toán

## Bảo mật

| Lớp | Cách xử lý |
|---|---|
| Mật khẩu | Bcrypt (12 rounds) |
| API cho user | JWT (HS256, 24h) |
| API cho device | Token sinh ngẫu nhiên, hash lưu DB |
| Truyền thông | HTTPS (self-signed cho demo) |
| CORS | Cho phép `*` (giới hạn trong production) |

## Đảm bảo nguyên tắc "Minh bạch với trẻ"

| NT | Cách hiện thực |
|---|---|
| NT1: Con biết | Biểu tượng khay + thông báo khởi động (`_show_startup_notification`) |
| NT2: Tối thiểu | Chỉ lưu metadata (event_type, app_name, domain, duration_seconds, timestamp) |
| NT3: Con có tiếng nói | API `/api/requests` + nút "Xin thêm giờ" / "Bị chặn nhầm?" |
| NT4: Giải thích được | `block_notifications.jsonl` ghi lý do (`shared/allowlist.py` + `app_controller.py` + `dns_proxy.py`) |
| NT5: Minh bạch 2 chiều | Dashboard + audit_log + endpoint `/api/agent/audit-log` + tab "Báo cáo của con" + tab "Lịch sử" trong Tray UI |
| NT6: An toàn | `shared/allowlist.py` với 111.vn, .gov.vn, .edu.vn, who.int, process whitelist |

## Tính năng kỹ thuật bổ sung (theo yêu cầu 2.2)

| Tính năng | Mô tả | File |
|---|---|---|
| **TLS 1.2+** | Bắt buộc khi HTTPS | `server/main.py:ssl_minimum_version` |
| **WebSocket realtime** | `/ws/agent/{device_id}` đẩy lệnh `lock_now`, `policy_update`, `notify` | `server/main.py`, `server/services/ws_manager.py`, `agent/ws_client.py` |
| **Rate Limiting** | `slowapi`: 5/min login, 2/min heartbeat, 3/h enroll, 30/min events | `server/rate_limiter.py` |
| **Phân trang** | `PageResponse[T]` với page, page_size, total, total_pages | `shared/schemas.py` |
| **Service Recovery** | Tự restart sau 5s/10s/30s khi crash | `scripts/install_service.bat:sc failure` |
| **Audit log cho con** | Endpoint `/api/agent/audit-log` + `/api/agent/usage-stats` | `server/routers/audit.py` |
| **Remote lock/unlock** | Phụ huynh khóa từ xa qua WebSocket | `server/routers/devices.py` |
