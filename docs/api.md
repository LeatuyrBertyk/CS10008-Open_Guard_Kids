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
- `429` vượt rate-limit. Header `Retry-After` và `retry_after` là số giây phải chờ **thật** (vd ghép đôi 3 lần/giờ → tới 3600), `detail` là câu báo cho người dùng. Request của agent (token thiết bị hợp lệ) được đếm **theo thiết bị**, còn lại theo IP; `X-Forwarded-For` chỉ được tin khi bật `OGK_TRUST_PROXY=true`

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
| GET | `/api/children/{id}?days=7&tz_offset_minutes=420` | **Báo cáo đầy đủ** của `days` ngày gần nhất, tính từ 0 giờ của ngày đầu (`days=1` = hôm nay). Không gửi `tz_offset_minutes` thì theo múi giờ của gia đình. Gồm: `daily`, `weekly`, `top_apps`, `top_domains`, `top_blocked`, `today`, `devices[]` (kèm `policy`), `requests` |
| PATCH | `/api/children/{id}` | Sửa `{name, birth_year}` |
| POST | `/api/children/{id}/lock?grace_seconds=60` | **Khóa mọi máy của con** (như "Family pause"). `grace_seconds` 0–300 (0 = tức thì). Mỗi máy 1 lệnh `lock_now` + 1 dòng nhật ký `lock_device`. Trả `{devices[], sent, queued, grace_seconds, message}` (`sent` = nhận ngay qua WS, `queued` = offline, nhận qua heartbeat). Con chưa có máy → `409` |
| POST | `/api/children/{id}/unlock` | Mở khóa mọi máy **đang khóa hoặc đang đếm ngược**; máy không khóa nằm trong `skipped`, không lỗi. Không máy nào khóa → `409` |
| POST | `/api/children/{id}/viewer` | Tạo tài khoản child-view `{username, password}` |
| GET / POST | `/api/children/{id}/tasks` | Nhiệm vụ thưởng giờ: liệt kê / giao `{title, reward_minutes 1–120}` |
| DELETE | `/api/tasks/{task_id}` | Hủy nhiệm vụ chưa hoàn thành. Con đã báo xong thì yêu cầu đang chờ được đóng (từ chối) và con nhận thông báo |
| POST | `/api/children/{id}/delete-data` | **Xóa toàn bộ dữ liệu của con** (server + lệnh xóa bộ đệm agent) |
| POST | `/api/devices/enroll-codes?child_id=N` | Mã ghép đôi 8 ký tự, dùng 1 lần, hạn 10 phút |
| GET | `/api/devices/` | Thiết bị của tôi |
| GET | `/api/devices/{id}/policy` | Luật hiện tại (đã ký) |
| PUT | `/api/policies/{id}` | Sửa luật (xem bên dưới), đẩy WebSocket ngay. Gửi kèm `policy_version` đang hiện trên trang (không bắt buộc): luật đã bị đổi từ đó → `409`, không ghi đè |
| GET | `/api/policies/site-groups` | Tên miền và ứng dụng OGK biết sẵn trong từng nhóm. Nhóm `inappropriate` chỉ có ghi chú, không liệt kê tên. Tài khoản xem của con cũng gọi được |
| GET | `/api/policies/site-group?domain=` | `{domain, category, always_open}`: nhóm **có sẵn** của một trang; `always_open` = thuộc danh sách miễn chặn. Nhóm bố mẹ tự xếp nằm trong `domain_categories` của luật từng máy. Tên sai → `400` |
| POST | `/api/devices/{id}/lock?grace_seconds=60` · `/unlock` · `/add-time` | Lệnh khẩn qua WebSocket (< 5 giây). Nếu máy offline, lệnh nằm trong hàng chờ của heartbeat. `grace_seconds` (0–300, mặc định 60): số giây báo trước cho trẻ trước khi khóa; `0` = khóa tức thì. `/unlock` trong lúc đếm ngược = hủy lệnh khóa |
| DELETE | `/api/devices/{id}` | Gỡ máy: thu hồi token, agent tự dừng |
| GET | `/api/reports/dashboard` | Danh sách trẻ cùng thiết bị và trạng thái online/khóa. Hạn mức tính **riêng từng máy**: mỗi máy có `usage_today`, `quota_today`, `remaining_today`; `usage_today`/`quota_today` của trẻ là của máy gần hết giờ nhất (`today_device` = tên máy đó khi có ≥ 2 máy), `usage_today_total` = tổng các máy |
| GET | `/api/reports/summary?child_id=&days=` | Báo cáo (giống `/api/children/{id}`) |
| GET | `/api/requests?status=pending\|approved\|rejected\|all` | Yêu cầu của con (phân trang) |
| POST | `/api/requests/{id}/respond` | `{approved, response_message, grant_minutes}`, `response_message` tối đa 500 ký tự. Duyệt "chặn nhầm" sẽ thêm tên miền vào danh sách luôn cho phép. Duyệt `task_done` cộng phút thưởng của nhiệm vụ (khi `grant_minutes` = 0) cho hôm nay; từ chối thì nhiệm vụ quay lại "đang giao" |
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
  "domain_categories": {"slither.io": "games"},
  "school_url": "thcs-abc.hcm.edu.vn",
  "app_allowlist_mode": false,
  "allowed_apps": ["winword", "geogebra"],
  "allowed_app_hashes": {"winword": "<sha256 64 hex>"},
  "category_budgets": {"games": 45},
  "quota_exempt_categories": ["education"],
  "app_budgets": {"robloxplayerbeta": 60, "steam": 60}
}
```

Một số quy ước:
- `weekend_max_minutes_per_day: ""` nghĩa là cuối tuần dùng chung hạn mức với ngày thường.
- Nhóm nội dung hợp lệ: `education`, `entertainment`, `social`, `games`, `inappropriate`, `unclassified`.
- `allowed_domains`: thắng `blocked_domains` và nhóm bị chặn, nhưng **không** thắng lệnh khóa. Máy khóa thì chỉ còn danh sách miễn chặn và `school_url` mở được.
- `domain_categories`: `{tên miền: nhóm}` bố mẹ tự xếp, gồm cả tên miền con, thắng bảng phân loại có sẵn (tối đa 200 trang). `www.a.com` và `a.com` là một trang; xếp một trang vào hai nhóm thì `400`. Chỉ dùng để chặn theo nhóm, không đếm phút.
- Mỗi lần nội dung luật thực sự thay đổi, `policy_version` tăng lên.
- `app_allowlist_mode: true`: chỉ ứng dụng trong `allowed_apps` (hoặc có mã băm trong `allowed_app_hashes`) chạy được, cộng thành phần Windows và trợ năng. Tên có mã băm ghim thì tệp phải khớp mã băm.
- `category_budgets`: phút/ngày cho từng nhóm (0–1440), bộ đếm riêng, độc lập với hạn mức tổng; ứng dụng và trang web của nhóm dùng chung. `quota_exempt_categories` chỉ xét ứng dụng. `quota_exempt_categories`: nhóm không trừ vào hạn mức tổng (mặc định `["education"]`).
- Phút bố mẹ cộng thêm hôm nay cho một nhóm hoặc một ứng dụng nằm riêng trong luật gửi cho agent: `category_extra_minutes`, `app_extra_minutes`, kèm `granted_date` (qua ngày thì agent tự bỏ). Cả ba đều được ký cùng luật; số phút đặt trong `category_budgets`, `app_budgets` không đổi.
- `app_budgets`: phút/ngày cho **từng ứng dụng** (0–1440, tối đa 50 mục), bộ đếm riêng, độc lập với `category_budgets` và hạn mức tổng; tên chuẩn hóa như `blocked_apps` (chữ thường, bỏ `.exe`); để trống số phút = bỏ mục. Agent báo trẻ trước 5 phút. Nút "Áp mẫu Nghị định 147" trên trang luật điền `games: 180` + mỗi trò chơi OGK nhận diện được 60 phút (mức của NĐ 147/2024 cho người dưới 18 tuổi).
- `school_url`: trang web của trường, mở bằng nút "Mở trang web của trường" trên màn hình khóa. Tên miền của nó (và tên miền con) được DNS proxy cho qua cả khi máy khóa. Server chuẩn hóa thành `https://…`; chỉ nhận http/https tới một tên miền (không IP, không `user:pass@`), sai thì `400`. Gửi `""` để xóa. Lưu mã hóa AES-GCM.

## Agent (token thiết bị)

| Method | Path | Mô tả |
|---|---|---|
| POST | `/api/devices/enroll` | `{device_code, hostname, os_version, fingerprint}` → `{device_id, reenrolled, access_token, refresh_token, expires_in: 900, policy_signing_key, child_name, policy}`. Cùng dấu vân tay + cùng hồ sơ trẻ của cùng phụ huynh → `reenrolled: true`, dùng lại `device_id` cũ, token cũ bị thu hồi |
| POST | `/api/devices/token/refresh` | `{device_id, refresh_token}` → cặp token mới (xoay vòng; token ngay trước vẫn dùng được 24 giờ phòng khi phản hồi bị mất). `401` kèm `detail.code`: `device_revoked` = máy đã bị gỡ (agent tự dừng), `invalid_refresh_token` = token sai/cũ (agent giữ nguyên luật, chờ ghép đôi lại). Rate limit 20 lần/phút, đếm theo IP (request này chưa có token thiết bị) |
| POST | `/api/devices/heartbeat` | `{usage_minutes_today, usage_date, is_locked, pending_events_count, policy_version, policy_signature}` + `ack_command_ids[]` + `ack_notice_ids[]?` + `usage_history[]?` (`[{date, minutes}]`: số phút cuối của các ngày trước chưa gửi kịp, vd máy offline qua nửa đêm; server nhận tối đa 14 ngày trước `usage_date`; ngày muộn hơn ngày mai bị bỏ qua) → `{ack, server_time, tz_offset_minutes, policy_version, policy_updated, new_policy?, commands[], force_lock, notices[], tasks[]}`. Lệnh được trả lại cho đến khi có trong `ack_command_ids`; câu trả lời của bố mẹ (`notices[]`: `{id, title, message}`) được trả lại tối đa 24 giờ cho đến khi có trong `ack_notice_ids` |
| GET | `/api/devices/me/policy` | Luật đã ký (HMAC-SHA256 bằng khóa riêng của máy) |
| POST | `/api/events` | Lô sự kiện, xem bên dưới → `{accepted, duplicates, rejected}` |
| POST | `/api/events/alerts` | `{type, details, ts}` với `type` ∈ `clock_tamper`, `policy_tampered`, `offline_fail_closed`, `local_data_deleted`, `tray_unavailable`, `tray_restarted` (khay mất, service tự chạy lại), `child_account_admin` (tài khoản của trẻ thuộc nhóm Administrators), `agent_uninstalled` (bộ gỡ cài báo trước khi gỡ). Được ghi vào nhật ký |
| POST | `/api/requests` | `{request_type: extra_time\|report_false_block\|unlock\|task_done, reason, extra_minutes?, client_request_id?, context?{domain,app,category,reason,blocked_at,task_id}}`. `extra_time` có `context.app` hoặc `context.category` thì phút cộng vào giới hạn riêng của ứng dụng / nhóm đó, không có thì cộng vào giờ dùng máy cả ngày; nhóm không tồn tại → `400`. `unlock` = xin chưa khóa / xin mở khóa; phụ huynh duyệt thì server gửi lệnh `unlock`. `task_done` cần `context.task_id` của trẻ sở hữu máy; số phút lấy từ nhiệm vụ (không theo agent). Gửi lại cùng `client_request_id` khi yêu cầu còn chờ → trả yêu cầu đã có, không tạo bản thứ hai |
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

Kết nối tới `wss://<server>/ws/agent/{device_id}` với header `Authorization: Bearer <device access token>`. Token sai hoặc không khớp `device_id` thì server nhận bắt tay rồi đóng ngay với mã 1008 (không trả HTTP 403). Với `wss://`, agent so SHA-256 chứng chỉ ngay sau bắt tay TLS, **trước** khi gửi request Upgrade có token; không khớp thì cắt kết nối, token không rời máy.

Server gửi xuống các loại tin:
- `{"type":"hello"}`
- `{"type":"command","action":"lock_now|unlock|add_time|policy_update|delete_local_data","command_id":N,"by":"...","reason":"...","grace_seconds":60,"minutes":15,"policy":{...}}` (lệnh `lock_now` không có `grace_seconds` = khóa tức thì, tương thích lệnh cũ). `add_time` được gửi khi bố mẹ bấm **+15 phút** hoặc duyệt "Xin thêm giờ" cho cả máy (khi đó có thêm `"via_request": true` để máy con không báo hai lần); máy đang bị khóa theo khung giờ/giờ ngủ thì mở đúng số phút đó rồi khóa lại
- `{"type":"notify","title":"...","message":"...","notice_id":12}` (`notice_id` chỉ có khi là câu trả lời một yêu cầu của con; agent dùng nó để không hiện lại câu đã nhận qua heartbeat)
- `{"type":"tasks","tasks":[{"id","title","reward_minutes","status"}]}`: danh sách nhiệm vụ mới nhất (cùng dạng heartbeat trả về), gửi khi phụ huynh giao / hủy / duyệt nhiệm vụ để khay hiện ngay. Agent cũ không biết loại tin này thì bỏ qua, vẫn nhận qua heartbeat.

## API cục bộ trên máy trẻ (Tray ↔ service)

API chỉ nghe trên `127.0.0.1:{LOCAL_IPC_PORT}` và yêu cầu `Authorization: Bearer <local_token.txt>`. Không bật CORS.

| Method | Path | Dùng cho |
|---|---|---|
| GET | `/state` · `/today` · `/usage-stats` · `/audit-log` · `/notifications` | Các tab của cửa sổ thông tin |
| GET | `/site-info?domain=` | Nút "Trang web thuộc nhóm nào?": `{ok, domain, category, label, blocked, reason}` theo đúng luật đang áp trên máy. Chỉ trả lời, không ghi nhật ký |
| POST | `/activity` | Khay báo thời gian rảnh tay, màn hình khóa, cửa sổ đang dùng (chỉ PID, **không** lấy tiêu đề), và `foreground_site`: tên miền của trang đang mở nếu cửa sổ đó là trình duyệt và có nhóm bị giới hạn số phút. Chế độ service: chỉ nhận từ tiến trình khay thật, khác → `403` |
| POST | `/task-done` | Nút "Con làm xong rồi" `{task_id, note?}` → request `task_done` |
| POST | `/request-extra-time` · `/report-false-block` · `/request-unlock` | Nút "Xin thêm giờ" (gửi kèm `app` hoặc `category` khi xin riêng cho một ứng dụng / nhóm), "Con nghĩ bị chặn nhầm" và "Xin bố mẹ chưa khóa / mở khóa". `/state` có thêm `pending_lock` `{id, by, grace_seconds, seconds_left}` khi đang đếm ngược |
| POST | `/tray-status` · `/notifications/read` | Trạng thái khay, đánh dấu đã đọc |
