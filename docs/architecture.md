# Kiến trúc hệ thống

```
 Máy của trẻ (Windows)                                   Máy phụ huynh / server
┌──────────────────────────────────────────┐          ┌────────────────────────────────┐
│ OGKAgent service (LocalSystem)           │  HTTPS   │ OGK Server (FastAPI + SQLite)  │
│  ├ screentime  (đếm giờ, hạn mức, lịch)  │  REST    │  ├ /api/*  REST                │
│  ├ app_controller (psutil, tên + SHA-256)│ ───────► │  ├ /ws/agent/{id} WebSocket    │
│  ├ dns_proxy  127.0.0.1:53 (UDP+TCP)     │ heartbeat│  ├ dashboard (Jinja2 + JS)     │
│  ├ heartbeat (60s) + events (lô)         │  60s     │  ├ retention purge (90 ngày)   │
│  ├ ws_client  ◄─── lệnh khẩn < 5s ─────  │ ◄─────── │  └ audit log (cũ → mới)        │
│  ├ local_cache.db (luật đã ký, sự kiện)  │  WSS     │                                │
│  └ local_server 127.0.0.1:9999 (token)   │          │  Phụ huynh: trình duyệt        │
│          ▲                               │          │  (cookie HttpOnly + CSRF)      │
│          │ HTTP cục bộ + token           │          │  Trẻ: tài khoản child-view     │
│ Tray UI (tài khoản của trẻ, pystray+tk)  │          │  (chỉ đọc)                     │
│  biểu tượng 🛡️ · popup lý do chặn · 6 tab│          └────────────────────────────────┘
│  · xin thêm giờ · báo chặn nhầm · màn khóa│
└──────────────────────────────────────────┘
```

Chế độ dev (`python -m agent.main --dev`) chạy lõi và khay trong **một** tiến trình.
Chế độ service tách thành hai tiến trình:
- service chạy với quyền SYSTEM;
- khay chạy dưới quyền người dùng và báo hoạt động (thời gian rảnh tay, màn hình khóa, PID cửa sổ đang dùng) cho service qua `POST /activity`.

### Đóng gói và cài đặt (OGK-Setup.exe)

Máy của trẻ không cần Python. PyInstaller (onedir, `packaging/ogk.spec`) tạo hai exe dùng chung thư viện; Inno Setup (`packaging/ogk.iss`) gói thành bộ cài.

| Thành phần | Vai trò |
|---|---|
| `C:\Program Files\OGK\OGK.exe --service` | Windows Service `OGKAgent` (LocalSystem, tự khởi động, tự chạy lại khi lỗi) |
| `OGK.exe --tray` | Khay, tự chạy khi đăng nhập (`HKLM\...\Run\OGKTray`); service cũng chạy lại khay trong phiên người dùng nếu cần |
| `OGK.exe --install` / `--cleanup` | Bộ cài gọi sau khi chép tệp / khi gỡ: tạo `C:\ProgramData\OGK` + ACL, đăng ký service; gỡ thì dừng service, trả DNS, xóa service (`agent/installer.py`) |
| `OGK-GhepDoi.exe` | Cửa sổ ghép đôi (lối tắt "Ghép đôi OGK"); nút "Bắt đầu bảo vệ" khởi động lại service và mở khay |

- `agent/paths.py` quyết định chỗ đặt dữ liệu: bản cài → `%ProgramData%\OGK`, dev → `agent\`; `OGK_AGENT_DATA_DIR` luôn được ưu tiên.
- Kiểm tra danh tính khay ở bản cài: tiến trình phải đúng `OGK.exe` trong thư mục cài (chỉ Administrators ghi được) với cờ `--tray`.
- Chưa ghép đôi thì service chỉ chờ (5 giây kiểm tra một lần), không chặn và không đổi DNS.
- **Lọc DNS tự động** (`agent/dns_setup.py`, chỉ ở chế độ service): khi DNS proxy mở được cổng 53, service lưu DNS gốc của từng card vào `dns_backup.json`, đặt DNS = 127.0.0.1/::1, chuyển truy vấn hợp lệ tới DNS gốc; áp lại mỗi 60 giây (card mới, đổi Wi-Fi). Khi service dừng thì trả lại DNS gốc (không có bản lưu → về DHCP).

## Luồng chính

1. **Ghép đôi.**
   - Phụ huynh tạo mã 8 ký tự, dùng một lần, hạn 10 phút.
   - Trên máy trẻ, phụ huynh mở cửa sổ ghép đôi "Ghép đôi OGK" (`agent.enroll_gui`; nhóm phát triển còn có lệnh `agent.enroll`). Cả hai dùng chung lõi `enroll.enroll_device()`: hiển thị điều kiện để xác nhận, rồi gửi `POST /api/devices/enroll`.
   - Agent nhận access token (15 phút), refresh token (xoay vòng) và khóa ký policy riêng của máy. Cả ba được lưu DPAPI trong `credentials.bin`.
   - **Ghép lại cùng máy.** Server so dấu vân tay (SHA-256 của MachineGuid + tên máy) trong phạm vi các hồ sơ trẻ của phụ huynh tạo mã. Cùng hồ sơ trẻ → dùng lại bản ghi thiết bị (giữ luật, lịch sử, nhiệm vụ), tăng `token_version` và xóa refresh cũ nên token cũ mất hiệu lực, audit `device_reenroll`. Bản ghi khác của cùng máy (vd đã chuyển sang hồ sơ trẻ khác) bị thu hồi. Không bao giờ đụng thiết bị của gia đình khác.
2. **Áp dụng luật.**
   - Policy được ký HMAC-SHA256 bằng khóa riêng của máy.
   - Agent kiểm tra chữ ký và `device_id` trước khi áp dụng; luật sai chữ ký bị từ chối và agent gửi cảnh báo `policy_tampered`.
   - Luật mới tới qua WebSocket (`policy_update`), hoặc qua heartbeat khi `policy_version` / `policy_signature` lệch.
3. **Khóa máy.** Lý do khóa được lưu trong `lock_reasons` (`agent/lock_state.py`), gồm `quota`, `schedule`, `remote`, `fail_closed`. Máy khóa khi còn ít nhất một lý do.
   - Phụ huynh bấm "Mở khóa" thì xóa các lý do `remote`/`quota`/`schedule`. Nếu lúc đó máy đang khóa vì hạn mức hoặc lịch, agent bỏ qua hai loại khóa này tới hết ngày hôm đó. Mở một lần "Khóa ngay" đơn thuần thì hạn mức và giờ đi ngủ của ngày vẫn giữ nguyên.
4. **Lệnh khẩn.**
   - Server gửi lệnh `lock_now`, `unlock`, `add_time`, `policy_update`, `delete_local_data` qua WebSocket.
   - Lệnh nằm trong bảng `device_commands` cho đến khi agent **xác nhận**: heartbeat gửi `ack_command_ids` (các lệnh đã thực thi), server mới đặt `delivered_at`. Lệnh chưa xác nhận được trả lại ở mỗi heartbeat trong 7 ngày (giao **ít nhất một lần** — không mất lệnh khi agent sập giữa chừng). Agent khử trùng bằng `command_id`, nên thực thi đúng một lần.
5. **Sự kiện.** Agent dùng lược đồ đóng gồm 5 trường (`ts`, `type`, `subject`, `duration_sec`, `client_event_id`).
   - Sự kiện được lưu tạm trong `local_cache.db` rồi gửi theo lô.
   - Server bỏ qua bản trùng và tổng hợp thành báo cáo theo ngày, tuần, top 10.
6. **Fail-closed.** Có hai trường hợp:
   - offline quá 7 ngày: khóa, vẫn cho gọi khẩn cấp và vào allowlist;
   - luật trong cache bị sửa: khóa chờ luật hợp lệ.

   Khi có kết nối lại, agent tự gỡ khóa.

## Module

### Agent (`agent/`)

| Module | Chức năng |
|---|---|
| `service.py` | `AgentCore`: nối mọi module, áp dụng luật đã ký, xử lý lệnh, watchdog khay (F5), Windows Service (pywin32) |
| `screentime.py` | Đếm giờ **chỉ khi trẻ đang dùng** (màn hình không khóa; quãng không thao tác quá 5 phút bị trừ trọn vẹn, kể cả 5 phút đầu đã tạm tính — sai số ≤ ±30 giây/giờ). Hạn mức ngày thường/cuối tuần, lịch 7×48, giờ ngủ, cảnh báo 10/5/1 phút, 60 giây ân hạn (Tray hiện đếm ngược), phát hiện lùi đồng hồ |
| `app_controller.py` | Chặn ứng dụng theo tên, SHA-256 và nhóm; đo thời gian app ở cửa sổ trước; không diệt tiến trình SYSTEM hay tiến trình của chính agent. Khi **khóa máy** hoặc ở **chế độ danh sách cho phép**, chỉ đóng ứng dụng có cửa sổ hiển thị; không đụng thành phần Windows/driver trong `%SystemRoot%`, tiến trình nền (driver touchpad, WebView2, bộ gõ) và server OGK chạy cùng máy (demo). Tiến trình không dừng được chỉ thử một lần |
| `dns_proxy.py` | Lọc DNS theo thứ tự: canary DoH → allowlist → miễn chặn của phụ huynh → điểm cuối DoH → khóa → danh sách chặn → nhóm → SafeSearch (CNAME). Upstream là DNS gốc của mạng. TTL trả lời ≤ 60 giây; nhớ IP vừa phân giải (RAM, 15 phút) để khi luật chặn thêm hoặc máy bị khóa thì cắt kết nối đang mở tới đó |
| `conn_reset.py` | Áp luật chặn **ngay** với trang đang mở: xóa bộ đệm DNS Windows, cắt kết nối TCP cổng 80/443 tới IP của tên miền vừa bị chặn (`SetTcpEntry` DELETE_TCB) |
| `browser_policy.py` | Bản cài: đặt chính sách Edge/Chrome `QuicAllowed=0`, `DnsOverHttpsMode=off` (HKLM\SOFTWARE\Policies); dừng service/gỡ cài thì trả lại giá trị cũ |
| `heartbeat.py`, `ws_client.py`, `client.py` | Liên lạc với server; chốt chứng chỉ SHA-256; làm mới token |
| `events.py`, `local_cache.py` | Hàng đợi sự kiện, cảnh báo, thống kê "hôm nay" |
| `activity.py`, `lock_state.py`, `notifications.py` | Đo hoạt động người dùng, mô hình lý do khóa, lịch sử thông báo chặn |
| `dns_setup.py` | Đặt/trả DNS của các card mạng (PowerShell), lưu bản gốc, chọn upstream theo mạng hiện tại |
| `installer.py`, `paths.py`, `main.py` | Các chế độ của `OGK.exe` (service, khay, cài, gỡ, tự kiểm tra); ACL thư mục dữ liệu; đăng ký service (pywin32); đường dẫn dev/bản cài |
| `local_server.py`, `tray_ui.py` | API cục bộ có token; biểu tượng khay, popup, màn khóa, 6 tab (có tab Nhiệm vụ; nội dung cuộn được) |

### Server (`server/`)

| Module | Chức năng |
|---|---|
| `main.py` | App, header bảo mật, WebSocket, trang HTML, kiểm tra lược đồ DB khi khởi động, purge định kỳ |
| `auth.py`, `permissions.py` | scrypt, phiên phía server + CSRF, JWT thiết bị, phân quyền theo vai trò và chống IDOR |
| `crypto_fields.py` | Kiểu cột AES-256-GCM |
| `routers/` | `auth`, `children`, `devices`, `policies`, `events`, `requests`, `reports`, `audit` |
| `services/` | `policy_service` (diff cũ/mới, ký), `event_service` (báo cáo), `retention_service`, `audit_service`, `ws_manager` |
| `templates/`, `static/` | Dashboard: trang chủ, trang trẻ (biểu đồ SVG + bảng), sửa luật (lưới 7×48), yêu cầu, nhật ký, trang của con |

### Dùng chung (`shared/`)

`classification.py` (266 mục phân loại, luật mặc định theo tuổi) · `allowlist.py` (NT6) · `domains.py` (eTLD+1) · `schedule.py` (7×48, giờ ngủ, hạn mức theo ngày) · `policy_integrity.py` (HMAC) · `secrets_store.py` + `dpapi.py` · `schemas.py` · `constants.py`.

## Cơ sở dữ liệu

`users`, `user_sessions`, `children`, `devices`, `enroll_codes`, `policies`, `events`, `daily_usage`, `device_commands`, `requests`, `audit_log`. Chi tiết trường, mục đích và thời hạn lưu: [PRIVACY.md](PRIVACY.md).

## Ánh xạ nguyên tắc → hiện thực

| NT | Hiện thực |
|---|---|
| NT1 Con biết | Khay luôn hiện, thông báo khi khởi động; **không hiện được khay thì agent tự dừng** |
| NT2 Tối thiểu | Lược đồ sự kiện đóng 5 trường; chỉ eTLD+1; không URL, tiêu đề, phím gõ, ảnh màn hình |
| NT3 Có tiếng nói | Nút "Xin thêm giờ" (15/30/60) và "Con nghĩ bị chặn nhầm" → `/api/requests` → phụ huynh phản hồi, con nhận realtime |
| NT4 Giải thích được | Popup chặn ghi rõ cái gì, vì sao, ai đặt luật, lúc nào (`notifications.py`, `app_controller.block_reason`, `dns_proxy.decide`) |
| NT5 Hai chiều | Trẻ xem cùng báo cáo và nhật ký (cũ → mới): ở 6 tab khay, hoặc trang `/me` + `/audit` với tài khoản child-view |
| NT6 An toàn | 111, 113, 114, 115 trên màn khóa; allowlist chính phủ/giáo dục; fail-closed vẫn cho gọi khẩn cấp |
| F5 Chống lạm dụng | Không chế độ ẩn; service công khai, gỡ được; luồng đồng ý khi đăng ký và ghép đôi ([LEGAL_USE.md](LEGAL_USE.md)) |
