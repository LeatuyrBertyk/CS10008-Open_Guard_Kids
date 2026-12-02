# API Reference

Base URL: `https://<server>:8000` (dev: `http://127.0.0.1:8000`). Khi `OGK_ENV` khác `production`, Swagger UI có tại `/docs`.

## Xác thực

| Ai | Cách | Ghi chú |
|---|---|---|
| Trình duyệt (dashboard) | Cookie phiên `ogk_session` (HttpOnly) | Thao tác ghi (POST/PUT/PATCH/DELETE) phải gửi header `X-CSRF-Token` = cookie `ogk_csrf` |
| Script/CLI của phụ huynh | `Authorization: Bearer <access_token>` lấy từ `/api/auth/login` | Không cần CSRF |
| Agent | `Authorization: Bearer <device access token>` (JWT 15 phút) | Làm mới bằng `/api/devices/token/refresh` |

```bash
# Đăng nhập (form-urlencoded)
curl -X POST http://127.0.0.1:8000/api/auth/login -d "username=phuhuynh&password=<mật-khẩu>"
# → {"access_token": "...", "token_type": "bearer", "expires_in": 43200, "csrf_token": "...", "role": "parent"}
```

Lỗi thường gặp:
- `401` chưa đăng nhập hoặc token hết hạn
- `403` sai vai trò hoặc thiếu CSRF
- `404` không thuộc quyền của bạn (chống IDOR)
- `423` tài khoản đang bị tạm khóa
- `429` vượt rate-limit (có header `Retry-After`). Request của agent (token thiết bị hợp lệ) được đếm **theo thiết bị**, còn lại theo IP; `X-Forwarded-For` chỉ được tin khi bật `OGK_TRUST_PROXY=true`

## Phụ huynh / child-view (phiên đăng nhập)

| Method | Path | Mô tả |
|---|---|---|
| POST | `/api/auth/register` | `{username, password, full_name?}`, tạo tài khoản phụ huynh |
| POST | `/api/auth/login` | form `username`, `password`, `otp` (khi đã bật TOTP). Thiếu/sai mã → `401` kèm header `X-OGK-OTP-Required: 1` |
| POST | `/api/auth/totp/setup` · `/totp/enable` · `/totp/disable` | Xác thực hai lớp: `setup` → `{secret, otpauth_uri}`; `enable {code}`; `disable {password, code}` |
| POST | `/api/auth/logout` | Thu hồi phiên ở server |
| POST | `/api/auth/change-password` | `{old_password, new_password}` |
| GET | `/api/auth/me` | Người dùng hiện tại (kèm `totp_enabled`) |
| GET / POST | `/api/children` | Liệt kê / tạo trẻ `{name, birth_year?}` (luật mặc định theo tuổi) |
| GET | `/api/children/{id}?days=7&tz_offset_minutes=420` | **Báo cáo đầy đủ**: `daily`, `weekly`, `top_apps`, `top_domains`, `top_blocked`, `today`, `devices[]` (kèm `policy`), `requests` |
| PATCH | `/api/children/{id}` | Sửa `{name, birth_year}` |
| POST | `/api/children/{id}/viewer` | Tạo tài khoản child-view `{username, password}` |
| GET / POST | `/api/children/{id}/tasks` | Nhiệm vụ thưởng giờ: liệt kê / giao `{title, reward_minutes 1–120}` |
| DELETE | `/api/tasks/{task_id}` | Hủy nhiệm vụ chưa hoàn thành |
| POST | `/api/children/{id}/delete-data` | **Xóa toàn bộ dữ liệu của con** (server + lệnh xóa bộ đệm agent) |
| POST | `/api/devices/enroll-codes?child_id=N` | Mã ghép đôi 8 ký tự, dùng 1 lần, hạn 10 phút |
| GET | `/api/devices/` | Thiết bị của tôi |
| GET | `/api/devices/{id}/policy` | Luật hiện tại (đã ký) |
| PUT | `/api/policies/{id}` | Sửa luật (xem bên dưới), đẩy WebSocket ngay |
| POST | `/api/devices/{id}/lock?grace_seconds=60` · `/unlock` · `/add-time` | Lệnh khẩn qua WebSocket (< 5 giây). Nếu máy offline, lệnh nằm trong hàng chờ của heartbeat. `grace_seconds` (0–300, mặc định 60): số giây báo trước cho trẻ trước khi khóa; `0` = khóa tức thì. `/unlock` trong lúc đếm ngược = hủy lệnh khóa |
| DELETE | `/api/devices/{id}` | Gỡ máy: thu hồi token, agent tự dừng |
| GET | `/api/reports/dashboard` | Danh sách trẻ cùng thiết bị và trạng thái online/khóa |
| GET | `/api/reports/summary?child_id=&days=` | Báo cáo (giống `/api/children/{id}`) |
| GET | `/api/requests?status=pending\|approved\|rejected\|all` | Yêu cầu của con (phân trang) |
| POST | `/api/requests/{id}/respond` | `{approved, response_message, grant_minutes}`. Duyệt "chặn nhầm" sẽ thêm tên miền vào danh sách luôn cho phép. Duyệt `task_done` cộng phút thưởng của nhiệm vụ (khi `grant_minutes` = 0) cho hôm nay; từ chối thì nhiệm vụ quay lại "đang giao" |
| GET | `/api/audit?child_id=&page=&page_size=` | Nhật ký: ai, việc gì, IP, `details.changes{field:{old,new}}`. child-view không thấy IP |
| GET | `/api/events?device_id=&days=7` | Sự kiện thô của một máy (phân trang) |
| POST | `/api/events/purge` | Xóa dữ liệu quá 90 ngày ngay lập tức (chỉ admin) |

### Body của `PUT /api/policies/{device_id}`

Chỉ gửi trường muốn đổi:

```json
{
  "max_minutes_per_day": 90,
  "weekend_max_minutes_per_day": 150,
  "bedtime_start": "21:30", "bedtime_end": "06:30",
  "schedule": {"mon": "111111111111110000000001111111111111111111111111", "...": "48 ký tự: 1 = được dùng, mỗi ô 30 phút"},
  "blocked_categories": ["social", "games", "inappropriate"],
  "safesearch_enabled": true,
  "blocked_apps": ["steam.exe"],
  "blocked_app_hashes": {"game.exe": "<sha256 64 hex>"},
  "blocked_domains": ["example.org"],
  "allowed_domains": ["khanacademy.org"],
  "app_allowlist_mode": false,
  "allowed_apps": ["winword", "geogebra"],
  "allowed_app_hashes": {"winword": "<sha256 64 hex>"},
  "category_budgets": {"games": 45},
  "quota_exempt_categories": ["education"]
}
```

Một số quy ước:
- `weekend_max_minutes_per_day: ""` nghĩa là cuối tuần dùng chung hạn mức với ngày thường.
- Nhóm nội dung hợp lệ: `education`, `entertainment`, `social`, `games`, `inappropriate`, `unclassified`.
- Mỗi lần nội dung luật thực sự thay đổi, `policy_version` tăng lên.
- `app_allowlist_mode: true`: chỉ ứng dụng trong `allowed_apps` (hoặc có mã băm trong `allowed_app_hashes`) chạy được, cộng thành phần Windows và trợ năng. Tên có mã băm ghim thì tệp phải khớp mã băm.
- `category_budgets`: phút/ngày cho từng nhóm (0–1440), bộ đếm riêng, độc lập với hạn mức tổng. `quota_exempt_categories`: nhóm không trừ vào hạn mức tổng (mặc định `["education"]`).

## Agent (token thiết bị)

| Method | Path | Mô tả |
|---|---|---|
| POST | `/api/devices/enroll` | `{device_code, hostname, os_version, fingerprint}` → `{device_id, reenrolled, access_token, refresh_token, expires_in: 900, policy_signing_key, child_name, policy}`. Cùng dấu vân tay + cùng hồ sơ trẻ của cùng phụ huynh → `reenrolled: true`, dùng lại `device_id` cũ, token cũ bị thu hồi |
| POST | `/api/devices/token/refresh` | `{device_id, refresh_token}` → cặp token mới (xoay vòng; token ngay trước vẫn dùng được 24 giờ phòng khi phản hồi bị mất). `401` kèm `detail.code`: `device_revoked` = máy đã bị gỡ (agent tự dừng), `invalid_refresh_token` = token sai/cũ (agent giữ nguyên luật, chờ ghép đôi lại) |
| POST | `/api/devices/heartbeat` | `{usage_minutes_today, usage_date, is_locked, pending_events_count, policy_version, policy_signature}` + `ack_command_ids[]` → `{ack, server_time, tz_offset_minutes, policy_version, policy_updated, new_policy?, commands[], force_lock, tasks[]}`. Lệnh được trả lại cho đến khi có trong `ack_command_ids` |
| GET | `/api/devices/me/policy` | Luật đã ký (HMAC-SHA256 bằng khóa riêng của máy) |
| POST | `/api/events` | Lô sự kiện, xem bên dưới → `{accepted, duplicates, rejected}` |
| POST | `/api/events/alerts` | `{type, details, ts}` với `type` ∈ `clock_tamper`, `policy_tampered`, `offline_fail_closed`, `local_data_deleted`, `tray_unavailable`. Được ghi vào nhật ký |
| POST | `/api/requests` | `{request_type: extra_time\|report_false_block\|unlock\|task_done, reason, extra_minutes?, context?{domain,app,reason,blocked_at,task_id}}`. `unlock` = xin chưa khóa / xin mở khóa; phụ huynh duyệt thì server gửi lệnh `unlock`. `task_done` cần `context.task_id` của trẻ sở hữu máy; số phút lấy từ nhiệm vụ (không theo agent) |
| GET | `/api/agent/usage-stats` · `/api/agent/audit-log` | Trẻ xem cùng báo cáo và nhật ký với phụ huynh (NT5) |

### Lược đồ sự kiện (đóng, spec F3)

```json
{"events": [
  {"ts": "2026-11-05T01:30:00Z", "type": "app_stop", "subject": "chrome",
   "duration_sec": 300, "client_event_id": "6f1c…"}
]}
```

- `type` thuộc một trong các giá trị: `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`.
- `subject` chỉ chứa tên tiến trình hoặc tên miền chính (eTLD+1). Server tự chuẩn hóa nếu agent gửi URL.
- Gửi trùng `client_event_id` thì sự kiện được tính vào `duplicates`, không bị lưu lại lần nữa.

## WebSocket

Kết nối tới `wss://<server>/ws/agent/{device_id}` với header `Authorization: Bearer <device access token>`. Token sai hoặc không khớp `device_id` thì server đóng kết nối với mã 1008.

Server gửi xuống hai loại tin:
- `{"type":"hello"}`
- `{"type":"command","action":"lock_now|unlock|add_time|policy_update|delete_local_data","command_id":N,"by":"...","reason":"...","grace_seconds":60,"minutes":15,"policy":{...}}` (lệnh `lock_now` không có `grace_seconds` = khóa tức thì, tương thích lệnh cũ)
- `{"type":"notify","title":"...","message":"..."}`

## API cục bộ trên máy trẻ (Tray ↔ service)

API chỉ nghe trên `127.0.0.1:{LOCAL_IPC_PORT}` và yêu cầu `Authorization: Bearer <local_token.txt>`. Không bật CORS.

| Method | Path | Dùng cho |
|---|---|---|
| GET | `/state` · `/today` · `/usage-stats` · `/audit-log` · `/notifications` | Các tab của cửa sổ thông tin |
| POST | `/activity` | Khay báo thời gian rảnh tay, màn hình khóa, cửa sổ đang dùng (chỉ PID, **không** lấy tiêu đề). Chế độ service: chỉ nhận từ tiến trình khay thật, khác → `403` |
| POST | `/task-done` | Nút "Con làm xong rồi" `{task_id, note?}` → request `task_done` |
| POST | `/request-extra-time` · `/report-false-block` · `/request-unlock` | Nút "Xin thêm giờ", "Con nghĩ bị chặn nhầm" và "Xin bố mẹ chưa khóa / mở khóa". `/state` có thêm `pending_lock` `{id, by, grace_seconds, seconds_left}` khi đang đếm ngược |
| POST | `/tray-status` · `/notifications/read` | Trạng thái khay, đánh dấu đã đọc |
