# Quyền riêng tư: dữ liệu nào, để làm gì, giữ bao lâu, ai thấy

Nguyên tắc NT2 (*tối thiểu*): chỉ thu **siêu dữ liệu** cần cho đúng 3 việc:
đếm giờ dùng máy, áp dụng luật chặn, và báo cáo cho phụ huynh **và trẻ**.

**KHÔNG BAO GIỜ thu thập:** URL đầy đủ, đường dẫn trang, tiêu đề cửa sổ, nội dung
gõ phím, ảnh chụp màn hình, nội dung tin nhắn, email hay tài liệu, vị trí,
micro, camera, danh bạ. Mã nguồn không có hàm nào đọc những dữ liệu này
(tìm `GetWindowText`, `keyboard`, `ImageGrab`, `screenshot` trong repo sẽ không thấy kết quả nào).

## 1. Sự kiện gửi lên server (lược đồ đóng, spec F3)

Mỗi sự kiện có **đúng 5 trường** do agent gửi (`shared/schemas.py::EventSchema`).
Server chỉ thêm `device_id`, `child_id` và `policy_id`. Trường lạ bị từ chối.

| Trường | Ví dụ | Mục đích |
|---|---|---|
| `ts` | `2026-11-05T08:30:00Z` | Thời điểm, UTC, để vẽ biểu đồ theo ngày |
| `type` | `app_start`, `domain_query`, `blocked_domain`... (9 loại cố định) | Phân loại sự kiện |
| `subject` | `minecraft.exe`, `youtube.com` | **Chỉ** tên tiến trình hoặc tên miền chính (eTLD+1). `www.youtube.com/watch?v=...` được lưu thành `youtube.com` |
| `duration_sec` | `1800` | Thời lượng dùng app, chỉ tính lúc app ở cửa sổ trước và trẻ đang thao tác |
| `client_event_id` | UUID | Chống trùng khi agent gửi lại |

Khử trùng: mỗi tên miền chỉ được ghi một lần trong 10 phút; mỗi lần chặn một ứng dụng chỉ được ghi một lần trong 60 giây.

## 2. Dữ liệu lưu trên server

| Bảng | Trường | Mục đích | Mã hóa khi lưu | Thời hạn | Ai xem được |
|---|---|---|---|---|---|
| `users` | tên đăng nhập, băm mật khẩu (scrypt), họ tên, vai trò (parent / child-view / admin) và trẻ gắn với tài khoản child-view, trạng thái kích hoạt, số lần đăng nhập sai và mốc hết khóa tạm, bí mật TOTP (nếu bật xác thực hai lớp), bước TOTP dùng gần nhất | Đăng nhập; phân quyền (F5); khóa 15 phút sau 5 lần sai; TOTP chống dùng mật khẩu bị lộ, bước gần nhất chống dùng lại mã | Họ tên, bí mật TOTP: AES-256-GCM | Đến khi xóa tài khoản (bí mật TOTP xóa khi tắt 2 lớp) | Chính người đó |
| `enroll_codes` | mã ghép 8 ký tự, trẻ được ghép, phụ huynh tạo mã, hạn 10 phút, lúc đã dùng | Ghép đôi máy và ghi nhận phụ huynh đồng ý (§2.3, NĐ 13/2023) | – | Hết hạn + 90 ngày | Phụ huynh |
| `user_sessions` | băm token phiên, CSRF, IP, hạn | Phiên đăng nhập (12 giờ) | Token chỉ lưu dạng băm SHA-256 | Hết hạn + 1 ngày | Không ai (nội bộ) |
| `children` | tên gọi, năm sinh | Luật mặc định theo tuổi | Tên: AES-256-GCM | Đến khi phụ huynh xóa | Phụ huynh, chính trẻ |
| `devices` | tên máy, phiên bản Windows, dấu vân tay máy (SHA-256), lần cuối online, số phút hôm nay | Ghép đôi, trạng thái | Tên máy: AES-256-GCM; refresh token chỉ lưu dạng băm | Đến khi gỡ máy | Phụ huynh, trẻ |
| `policies` | luật (hạn mức, lịch, danh sách chặn/cho phép ứng dụng, ngân sách theo nhóm, nhóm không trừ hạn mức), phiên bản, chữ ký | Áp dụng luật | Ký HMAC-SHA256 bằng khóa riêng từng máy | Đến khi gỡ máy | Phụ huynh, trẻ |
| `tasks` | nội dung nhiệm vụ, số phút thưởng, trạng thái, mốc thời gian | Thưởng giờ khi con làm xong nhiệm vụ (F1) | Nội dung: AES-256-GCM | Đến khi phụ huynh xóa dữ liệu của trẻ | Phụ huynh, trẻ |
| `events` | 5 trường ở mục 1 | Báo cáo | – | **90 ngày** | Phụ huynh, trẻ |
| `daily_usage` | ngày, số phút | Biểu đồ | – | **90 ngày** | Phụ huynh, trẻ |
| `requests` | lý do trẻ viết, ngữ cảnh (tên miền/app bị chặn, mã nhiệm vụ), phản hồi | Xin thêm giờ, báo chặn nhầm, báo xong nhiệm vụ (NT3) | Lý do, ngữ cảnh, phản hồi: AES-256-GCM | **90 ngày** | Phụ huynh, trẻ |
| `device_commands` | lệnh khóa/mở/cộng giờ | Hàng lệnh khi máy offline | – | **90 ngày** | Phụ huynh |
| `audit_log` | ai, việc gì, giá trị cũ → mới, IP, lúc nào | Minh bạch hai chiều (NT5, F4) | Chi tiết (giá trị cũ → mới, tên máy, tên nhiệm vụ…): AES-256-GCM, như cột gốc. Dòng cũ dạng rõ được mã hóa lại khi server khởi động | **90 ngày** | Phụ huynh (có IP), trẻ (**không** có IP) |

- Cột `children.notes` (ghi chú tự do) **đã bị loại khỏi lược đồ** vì không có mục đích sử dụng (spec F3: trường không giải thích được mục đích thì loại bỏ).
- Tác vụ nền xóa dữ liệu quá hạn chạy khi server khởi động và sau đó mỗi 24 giờ (`server/services/retention_service.py`).
- Nút **"Xóa toàn bộ dữ liệu của con tôi"** trên trang của trẻ xóa ngay mọi bảng liên quan trên server. Nó cũng gửi lệnh `delete_local_data` để xóa bộ đệm trên máy con.
- Khóa mã hóa (AES-GCM, JWT, HMAC) lấy từ biến môi trường hoặc tệp `.secrets/` được bảo vệ bằng Windows DPAPI. Khóa không có trong mã nguồn.

## 3. Dữ liệu lưu trên máy của trẻ

Thư mục dữ liệu: `C:\ProgramData\OGK` khi cài dạng service (ACL chỉ cho SYSTEM và Administrators), hoặc `agent\` khi chạy chế độ dev.

| Tệp | Nội dung | Thời hạn |
|---|---|---|
| `credentials.bin` | access token, refresh token, khóa ký policy của máy, mã hóa DPAPI | Đến khi gỡ máy |
| `config.json` | địa chỉ server, mã máy, dấu vân tay chứng chỉ server (không bí mật) | Đến khi gỡ |
| `local_cache.db` | sự kiện chờ gửi, luật đã ký gần nhất, số phút hôm nay, thống kê "hôm nay em đã dùng gì" (phút theo ứng dụng — cũng là bộ đếm ngân sách theo nhóm), danh sách nhiệm vụ, mốc đồng hồ tin cậy (độ lệch giờ so với server) | Sự kiện bị xóa ngay khi server nhận; thống kê tự làm mới mỗi ngày |
| `block_notifications.jsonl` | 100 thông báo chặn gần nhất (lý do, ai đặt luật) để trẻ xem lại | Tối đa 100 dòng |
| `local_token.txt` | token để biểu tượng khay nói chuyện với service qua 127.0.0.1 | Đến khi gỡ |
| `agent.log` | nhật ký kỹ thuật, không chứa nội dung | Ghi đè |
| `dns_backup.json` | DNS gốc của từng card mạng trước khi cài | Đến khi gỡ (dùng để trả lại DNS) |
| `browser_policy.json` | giá trị cũ của 2 chính sách Edge/Chrome (`QuicAllowed`, `DnsOverHttpsMode`) | Đến khi service dừng (dùng để trả lại như cũ) |

Bộ lọc DNS nhớ tạm trong RAM tên miền ↔ IP đã phân giải (tối đa 2000 mục, 15 phút) để cắt kết nối tới trang vừa bị chặn. Bộ nhớ này không ghi ra đĩa và không gửi lên server.

## 4. Mạng: dữ liệu đi đâu

- **Chỉ** tới OGK Server do phụ huynh tự cài, qua HTTPS (TLS 1.2+, chốt chứng chỉ SHA-256) và WebSocket `wss://`.
- DNS proxy chuyển truy vấn tới **DNS gốc của chính mạng đó**: bản cài tự đọc DNS gốc của từng card mạng trước khi đặt 127.0.0.1 (lưu trong `dns_backup.json` để trả lại khi gỡ); cách cài cũ lấy từ `OGK_DNS_UPSTREAM` do `scripts/set_dns.bat` lưu lại, hoặc từ registry của Windows. Đây chính là máy chủ máy tính vẫn dùng khi chưa cài OGK. Nếu không dò được, agent dùng hằng dự phòng `DNS_UPSTREAM_HOST` trong `shared/constants.py`; phụ huynh có thể đổi hằng này hoặc đặt `dns_upstream` trong `config.json`.
- Không có analytics, không có telemetry, không gọi API của bên thứ ba.

## 5. Quyền của trẻ (NT5)

Trẻ xem được **cùng** báo cáo với phụ huynh, theo hai cách:
- ở cửa sổ "🛡️" trên khay, gồm 6 tab;
- ở trang web `/me` bằng tài khoản *child-view* chỉ đọc.

Ở cả hai nơi trẻ thấy luật hiện tại, ai đặt luật, và nhật ký mọi thay đổi (giá trị cũ → mới).
Mỗi lần bị chặn, trẻ được biết **vì sao** bị chặn và **ai** đặt luật. Trẻ có thể bấm "Xin thêm giờ" hoặc "Con nghĩ bị chặn nhầm", và mọi yêu cầu đều được ghi lại kèm phản hồi.
