# Đặc tả giao diện lập trình ứng dụng {#sec-api-reference}

Địa chỉ gốc của máy chủ là `https://<dia_chi_may_chu>:8000` (hoặc `http://127.0.0.1:8000` trong môi trường phát triển). Khi `OGK_ENV` khác `production`, tài liệu OpenAPI tương tác được mở tại đường dẫn `/docs`.

## 1. Cơ chế xác thực và mã lỗi chuẩn {#sec-api-auth-and-errors}

| Đối tượng gọi | Phương thức xác thực | Yêu cầu bổ sung |
|---|---|---|
| Trình duyệt bảng điều khiển | Cookie phiên `ogk_session` có cờ `HttpOnly` | Mọi yêu cầu ghi (`POST`, `PUT`, `PATCH`, `DELETE`) phải gửi kèm tiêu đề `X-CSRF-Token` khớp cookie `ogk_csrf` |
| Kịch bản hoặc CLI của phụ huynh | Tiêu đề `Authorization: Bearer <ma_phien>` nhận từ `/api/auth/login` | Không yêu cầu tiêu đề CSRF |
| OGK Agent | Tiêu đề `Authorization: Bearer <device_access_token>` (JWT hạn 15 phút) | Làm mới định kỳ qua `/api/devices/token/refresh` |

Ví dụ đăng nhập lấy mã phiên:

```bash
curl -X POST http://127.0.0.1:8000/api/auth/login \
  -d "username=phuhuynh&password=<mat_khau>"
```

Bảng mã trạng thái lỗi chính:

| Mã HTTP | Ý nghĩa |
|---|---|
| `400` | Dữ liệu đầu vào không hợp lệ hoặc vi phạm quy tắc nghiệp vụ |
| `401` | Chưa xác thực, phiên hoặc token đã hết hạn, hoặc thiếu mã TOTP (kèm tiêu đề `X-OGK-OTP-Required: 1`) |
| `403` | Không đủ vai trò thực hiện thao tác ghi hoặc thiếu, sai mã CSRF |
| `404` | Tài nguyên không tồn tại hoặc không thuộc quyền sở hữu của người dùng (chống IDOR) |
| `409` | Xung đột phiên bản chính sách hoặc trạng thái thiết bị không phù hợp lệnh yêu cầu |
| `423` | Tài khoản đang bị khóa tạm 15 phút sau 5 lần đăng nhập sai liên tiếp |
| `429` | Vượt giới hạn tần suất; tiêu đề `Retry-After` và trường `retry_after` trả về số giây cần chờ thực tế |

Bộ đếm giới hạn tần suất áp dụng theo từng thiết bị đối với yêu cầu mang token thiết bị hợp lệ và theo địa chỉ IP đối với các yêu cầu còn lại. Tiêu đề `X-Forwarded-For` chỉ được tin cậy khi `OGK_TRUST_PROXY=true`.

## 2. Nhóm API cho phụ huynh và tài khoản chỉ đọc {#sec-parent-api}

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| `POST` | `/api/auth/register` | Tạo tài khoản phụ huynh mới `{username, password, full_name?}` |
| `POST` | `/api/auth/login` | Đăng nhập biểu mẫu `username`, `password` và `otp` nếu đã bật xác thực hai lớp |
| `POST` | `/api/auth/totp/setup`, `/totp/enable`, `/totp/disable` | Thiết lập bí mật TOTP kèm mã QR SVG cục bộ, kích hoạt và tắt xác thực hai lớp |
| `POST` | `/api/auth/logout` | Thu hồi phiên hiện tại trên máy chủ |
| `POST` | `/api/auth/change-password` | Đổi mật khẩu `{old_password, new_password}` (tối thiểu 10 ký tự) |
| `GET` | `/api/auth/me` | Thông tin tài khoản hiện tại kèm trạng thái `totp_enabled` |
| `GET`, `POST` | `/api/children` | Liệt kê và tạo hồ sơ trẻ `{name, birth_year?}` |
| `GET`, `PATCH` | `/api/children/{id}` | Xem báo cáo đầy đủ theo tham số `days` và `tz_offset_minutes`, hoặc cập nhật tên và năm sinh |
| `POST` | `/api/children/{id}/lock`, `/unlock` | Khóa toàn bộ thiết bị của trẻ với tham số `grace_seconds` (0-300) hoặc mở khóa các thiết bị đang khóa |
| `POST` | `/api/children/{id}/viewer` | Tạo tài khoản chỉ đọc vai trò `child_view` gắn với hồ sơ trẻ |
| `GET`, `POST` | `/api/children/{id}/tasks` | Liệt kê và giao nhiệm vụ thưởng giờ `{title, reward_minutes}` (1-120 phút) |
| `DELETE` | `/api/tasks/{task_id}` | Hủy nhiệm vụ chưa hoàn thành và đóng yêu cầu đang chờ nếu có |
| `POST` | `/api/children/{id}/delete-data` | Xóa toàn bộ dữ liệu của trẻ trên máy chủ kèm lệnh `delete_local_data` tới các thiết bị |
| `GET`, `POST` | `/api/devices/enroll-codes` | Liệt kê và sinh mã ghép đôi 8 ký tự dùng một lần có hạn 10 phút theo `child_id` |
| `GET` | `/api/devices/` | Danh sách thiết bị thuộc quyền quản lý |
| `GET` | `/api/devices/{id}/policy` | Lấy bản chính sách đã ký hiện tại của thiết bị |
| `PUT` | `/api/policies/{id}` | Cập nhật chính sách, tăng phiên bản, ký HMAC và đẩy qua WebSocket; hỗ trợ khóa lạc quan bằng `policy_version` |
| `GET` | `/api/policies/site-groups` | Trả danh sách tên miền và ứng dụng phân loại sẵn theo từng nhóm (trừ nhóm không phù hợp) |
| `GET` | `/api/policies/site-group?domain=` | Tra cứu nhóm mặc định và trạng thái miễn chặn của một tên miền |
| `POST` | `/api/devices/{id}/lock`, `/unlock`, `/add-time` | Gửi lệnh khẩn qua WebSocket hoặc xếp hàng đợi nhịp tim (`grace_seconds` mặc định 60) |
| `DELETE` | `/api/devices/{id}` | Gỡ thiết bị, tăng `token_version` và thu hồi toàn bộ token |
| `GET` | `/api/reports/dashboard`, `/summary` | Tổng hợp trang chủ nhiều trẻ nhiều thiết bị và báo cáo chi tiết |
| `GET` | `/api/requests` | Liệt kê yêu cầu của trẻ có phân trang và lọc `status` (`pending`, `approved`, `rejected`, `expired`, `all`) |
| `POST` | `/api/requests/{id}/respond` | Phản hồi yêu cầu `{approved, response_message, grant_minutes}` (lời nhắn tối đa 500 ký tự) |
| `GET` | `/api/audit` | Nhật ký kiểm toán có phân trang; tài khoản `child_view` không nhận trường `ip_address` |
| `GET` | `/api/events` | Danh sách sự kiện thô của thiết bị có phân trang |
| `POST` | `/api/events/purge` | Kích hoạt xóa ngay dữ liệu quá 90 ngày (chỉ dành cho vai trò `admin`) |
| `GET` | `/api/server-info` | Địa chỉ kết nối công khai và dấu vân tay SHA-256 phục vụ ghép máy |

### 2.1 Cấu trúc thân yêu cầu `PUT /api/policies/{device_id}` {#sec-policy-update-schema}

Chỉ cần gửi các trường cần thay đổi:

```json
{
  "max_minutes_per_day": 90,
  "weekend_max_minutes_per_day": 150,
  "bedtime_start": "21:30",
  "bedtime_end": "06:30",
  "schedule": {
    "mon": "111111111111110000000001111111111111111111111111"
  },
  "blocked_categories": ["social", "games", "inappropriate"],
  "safesearch_enabled": true,
  "blocked_apps": ["steam.exe"],
  "blocked_app_hashes": {"game.exe": "<sha256_64_hex>"},
  "blocked_domains": ["example.org"],
  "allowed_domains": ["khanacademy.org"],
  "domain_categories": {"slither.io": "games"},
  "school_url": "thcs-abc.hcm.edu.vn",
  "app_allowlist_mode": false,
  "allowed_apps": ["winword", "geogebra"],
  "allowed_app_hashes": {"winword": "<sha256_64_hex>"},
  "category_budgets": {"games": 45},
  "quota_exempt_categories": ["education"],
  "app_budgets": {"robloxplayerbeta": 60, "steam": 60}
}
```

Các quy ước quan trọng của cấu trúc chính sách:

- Chuỗi rỗng cho `weekend_max_minutes_per_day` quy định cuối tuần dùng chung hạn mức ngày thường.
- Các mã nhóm nội dung hợp lệ gồm `education`, `entertainment`, `social`, `games`, `inappropriate` và `unclassified`.
- Danh sách `allowed_domains` ưu tiên hơn `blocked_domains` và `blocked_categories`, nhưng không vượt qua trạng thái khóa máy và không tắt SafeSearch.
- Trường `domain_categories` cho phép phụ huynh tự xếp tối đa 200 tên miền; cấu hình này ưu tiên hơn bảng phân loại sẵn.
- Các bộ đếm `category_budgets` và `app_budgets` (tối đa 50 ứng dụng) nhận giá trị trong đoạn $[0,\ 1440]$ phút mỗi ngày và vận hành độc lập với hạn mức tổng. Phút cộng thêm trong ngày cho nhóm hoặc ứng dụng được đính kèm dưới các trường `category_extra_minutes`, `app_extra_minutes` cùng `granted_date` và được ký chung trong chữ ký chính sách.
- Trường `school_url` chỉ chấp nhận tên miền hợp lệ qua `http` hoặc `https`, không chứa địa chỉ IP hay thông tin đăng nhập, và được lưu mã hóa AES-256-GCM.

## 3. Nhóm API cho OGK Agent {#sec-agent-api}

| Phương thức | Đường dẫn | Mô tả |
|---|---|---|
| `POST` | `/api/devices/enroll` | Ghép đôi bằng `{device_code, hostname, os_version, fingerprint}` và nhận access token, refresh token, khóa ký chính sách cùng bản chính sách đầu tiên |
| `POST` | `/api/devices/token/refresh` | Xoay vòng cặp token bằng `{device_id, refresh_token}`; token liền trước còn hiệu lực 24 giờ để tránh mất kết nối do rơi gói tin phản hồi |
| `POST` | `/api/devices/heartbeat` | Gửi số phút hôm nay, trạng thái khóa, phiên bản và chữ ký chính sách, `ack_command_ids`, `ack_notice_ids` và `usage_history` (tối đa 14 ngày trước); nhận `server_time`, `tz_offset_minutes`, chính sách mới nếu lệch, hàng đợi `commands`, `notices` và `tasks` |
| `GET` | `/api/devices/me/policy` | Tải bản chính sách mới nhất đã ký HMAC-SHA256 |
| `POST` | `/api/events` | Gửi lô sự kiện theo lược đồ đóng 5 trường; trả về `{accepted, duplicates, rejected}` |
| `POST` | `/api/events/alerts` | Gửi cảnh báo hệ thống thuộc tập 8 mã hợp lệ (`clock_tamper`, `policy_tampered`, `offline_fail_closed`, `local_data_deleted`, `tray_unavailable`, `tray_restarted`, `child_account_admin`, `agent_uninstalled`) |
| `POST` | `/api/requests` | Gửi yêu cầu từ trẻ thuộc 4 loại (`extra_time`, `report_false_block`, `unlock`, `task_done`), hỗ trợ khóa chống trùng `client_request_id` |
| `GET` | `/api/agent/usage-stats`, `/api/agent/audit-log` | Phục vụ hiển thị báo cáo nhiều ngày và nhật ký thay đổi trên giao diện khay của trẻ |

### 3.1 Lược đồ sự kiện đóng {#sec-closed-event-schema}

```json
{
  "events": [
    {
      "ts": "2026-11-05T01:30:00Z",
      "type": "app_stop",
      "subject": "chrome",
      "duration_sec": 300,
      "client_event_id": "1796264107000-9f1c2a7b3d4e"
    }
  ]
}
```

Trường `type` bắt buộc thuộc tập đóng 9 giá trị: `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`. Trường `subject` được chuẩn hóa về tên ứng dụng hoặc tên miền đăng ký eTLD+1; mọi trường mở rộng ngoài lược đồ đều bị loại bỏ.

## 4. Giao thức WebSocket thời gian thực {#sec-websocket-api}

Agent kết nối tới `wss://<dia_chi_may_chu>/ws/agent/{device_id}` kèm tiêu đề `Authorization: Bearer <device_access_token>` thay vì truyền token qua chuỗi truy vấn. Với kết nối `wss://`, agent đối chiếu dấu vân tay SHA-256 của chứng chỉ máy chủ ngay sau bắt tay TLS và trước khi gửi yêu cầu nâng cấp có chứa token. Nếu token không hợp lệ hoặc không khớp `device_id`, máy chủ đóng kết nối bằng mã `1008`.

Các loại thông điệp máy chủ gửi xuống agent:

- `{"type": "hello"}`: xác nhận thiết lập kênh thành công.
- `{"type": "command", "action": "lock_now|unlock|add_time|policy_update|delete_local_data", "command_id": N, ...}`: đẩy lệnh điều khiển hoặc bản chính sách mới đã ký.
- `{"type": "notify", "title": "...", "message": "...", "notice_id": N}`: thông báo tức thời kết quả phản hồi yêu cầu từ phụ huynh.
- `{"type": "tasks", "tasks": [...]}`: đồng bộ danh sách nhiệm vụ thưởng giờ mới nhất tới khay.

## 5. API cục bộ giữa khay và dịch vụ trên máy trẻ {#sec-local-ipc-api}

Dịch vụ `OGKAgent` mở máy chủ HTTP nội bộ chỉ lắng nghe trên `127.0.0.1:9999` với cờ `SO_EXCLUSIVEADDRUSE`, không bật CORS và yêu cầu tiêu đề `Authorization: Bearer <local_token>`. Ở chế độ dịch vụ Windows, các điểm cuối ghi trạng thái hoạt động xác thực thêm PID tiến trình gọi qua bảng kết nối TCP để chỉ chấp nhận tiến trình khay hợp lệ.

| Phương thức | Đường dẫn | Mục đích |
|---|---|---|
| `GET` | `/state`, `/today`, `/usage-stats`, `/audit-log`, `/notifications` | Cung cấp dữ liệu cho 6 tab thông tin trên cửa sổ khay |
| `GET` | `/site-info?domain=` | Tra cứu nhóm phân loại và trạng thái chặn của tên miền theo luật cục bộ mà không ghi nhật ký |
| `POST` | `/activity` | Khay báo thời gian rảnh tay, trạng thái khóa màn hình, PID cửa sổ đang dùng và tên miền trình duyệt khi có ngân sách nhóm |
| `POST` | `/task-done` | Gửi xác nhận hoàn thành nhiệm vụ `{task_id, note?}` |
| `POST` | `/request-extra-time`, `/report-false-block`, `/request-unlock` | Chuyển tiếp yêu cầu của trẻ lên máy chủ |
| `POST` | `/tray-status`, `/notifications/read` | Báo cáo tình trạng hiển thị biểu tượng khay và đánh dấu đã đọc thông báo |
