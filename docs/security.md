# Phân tích bảo mật (spec F5)

Phần mềm quản lý trẻ có quyền rất lớn trên máy, nên nó cũng dễ bị biến thành mã độc. Tài liệu này mô tả:
- các biện pháp đã làm, kèm vị trí trong mã và test chứng minh;
- những hạn chế còn lại.

## 1. Danh mục cấm — tuân thủ

| Hành vi cấm | OGK | Bằng chứng |
|---|---|---|
| Đọc nội dung tin nhắn, email, tài liệu | Không làm. Chỉ có lược đồ sự kiện đóng gồm 5 trường | `shared/schemas.py::EventSchema`, [PRIVACY.md](PRIVACY.md) |
| Ẩn tiến trình, ẩn dịch vụ, rootkit, chống gỡ | Không làm. Service hiện công khai; khay luôn hiện, **không hiện được thì agent tự dừng**; gỡ được hoàn toàn. **Khóa máy không ngăn gỡ**: agent không bao giờ đóng bộ gỡ thật của OGK (so SHA-256, kể cả bản sao pha 2 `_unins.tmp` của Inno Setup), màn khóa có nút "Gỡ cài đặt OGK" và tự thu nhỏ khi bộ gỡ ở cửa sổ trước. Ai được gỡ do Windows quyết định (UAC cần mật khẩu Administrator) | [LEGAL_USE.md](LEGAL_USE.md), `agent/service.py::_tray_watchdog`, `agent/uninstaller.py` |
| Gửi dữ liệu tới bên thứ ba | Không làm. Chỉ gửi tới server của phụ huynh; DNS chuyển tới DNS gốc của mạng | `agent/dns_proxy.py::resolve_upstream_host` |
| Thử trên trẻ thật hoặc máy người khác | Không làm. Có luồng đồng ý khi đăng ký và khi ghép đôi; dữ liệu thử chỉ dùng `.example` | `register.html`, `agent/enroll.py::CONSENT_TEXT` |

## 2. Xác thực và phiên

| Biện pháp | Chi tiết | Mã / test |
|---|---|---|
| Băm mật khẩu | **scrypt** (N=2¹⁴, r=8, p=1, salt 16 byte). Mật khẩu tối thiểu 10 ký tự. Hash bcrypt cũ vẫn kiểm tra được và tự nâng cấp lên scrypt | `server/auth.py`, `test_f5_security.py::test_scrypt_hash_and_strength` |
| Khóa tài khoản | Sai 5 lần → khóa 15 phút (mã 423). Ngoài ra có rate-limit theo IP: 5 lần đăng nhập/phút | `test_login_lockout_after_failures` |
| Xác thực hai lớp (TOTP) | RFC 6238 tự cài (HMAC-SHA1, 6 số, 30 giây, lệch ±1 bước), tương thích Google/Microsoft Authenticator. Bí mật mã hóa AES-GCM; chỉ bật sau khi nhập đúng 1 mã; mỗi mã chỉ dùng **một lần** (chống phát lại); mã sai tính vào bộ đếm khóa 5 lần; tắt cần cả mật khẩu và mã. Mã QR thiết lập tạo **tại máy chủ** (segno, ảnh SVG nhúng) — khóa bí mật không đi qua dịch vụ tạo QR bên ngoài. Mất điện thoại: chỉ tắt được **ngay trên máy chủ** (menu khay OGK Phụ huynh hoặc `scripts/reset_totp.py`), tức là cần quyền vào tài khoản Windows giữ DB; không có đường khôi phục qua mạng; ghi nhật ký `totp_reset_local` | `server/totp.py`, `server/services/account_recovery.py`, `test_totp.py` (có vector chuẩn RFC 6238), `test_parent_quit_totp_audit.py` |
| Phiên web | Phiên lưu ở server (bảng `user_sessions`, chỉ lưu băm SHA-256 của token). Cookie `ogk_session` có HttpOnly, SameSite=Lax, và Secure khi chạy HTTPS; hạn 12 giờ. Đăng xuất thu hồi phiên ở server. **Không** lưu token trong localStorage | `test_session_cookie_flags_and_csrf` |
| CSRF | Double-submit: mọi thao tác ghi bằng cookie phiên phải gửi header `X-CSRF-Token` khớp cookie `ogk_csrf` | cùng test trên, `server/static/app.js` |
| Phân quyền | Vai trò `parent`, `admin`, `child_view` (chỉ đọc). Quyền sở hữu được kiểm tra ngay **trong truy vấn** để chống IDOR | `server/permissions.py`, `test_child_view_read_only_and_idor` |
| Token thiết bị | Access JWT 15 phút cộng refresh token **xoay vòng** (chỉ lưu dạng băm). Gỡ máy → thu hồi ngay, agent tự dừng | `server/routers/devices.py`, `test_e2e_agent.py` |
| WebSocket | Token gửi qua header `Authorization: Bearer`, không đặt trong URL nên không lộ vào access log. Token phải khớp `device_id`, sai thì đóng với mã 1008 | `test_ws_audit_security.py` |
| Header bảo mật | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, HSTS khi chạy HTTPS | `server/main.py` |
| Rate-limit | login 5/phút, enroll 3/giờ, heartbeat 2/phút, events 30/phút, requests 10/phút, mặc định 100/phút | `server/rate_limiter.py` |

## 3. Mã hóa

| Dữ liệu | Cách bảo vệ |
|---|---|
| Đường truyền | HTTPS/WSS, TLS ≥ 1.2. `scripts/gen_cert.py` tạo chứng chỉ có SAN (localhost, tên máy, IP LAN) và in dấu vân tay SHA-256. **Bắt buộc**: `OGK_ENV=production` mà không bật HTTPS thì server từ chối khởi động (trừ khi đặt rõ `OGK_TLS_EXTERNAL=true` — TLS ở reverse proxy — hoặc `OGK_ALLOW_INSECURE_HTTP=true` cho lab). Agent từ chối ghép đôi qua `http://` tới máy khác 127.0.0.1 trừ khi có `--allow-http` (`test_transport_policy.py`) |
| Chống MITM trong LAN | Agent **chốt chứng chỉ** khi ghép đôi (`--pin SHA256`). Sai dấu vân tay thì từ chối kết nối, cả với HTTPS lẫn WSS. Đã kiểm tra: pin đúng kết nối được; pin sai hoặc không pin với chứng chỉ tự ký đều bị từ chối |
| Trường nhạy cảm trong DB | **AES-256-GCM** cho tên trẻ, họ tên, tên máy, lý do, ngữ cảnh và phản hồi yêu cầu (`server/crypto_fields.py`). Test kiểm tra rằng SQL thô không thấy bản rõ |
| Luật (policy) | Ký **HMAC-SHA256 bằng khóa riêng của từng thiết bị**. Agent từ chối luật bị sửa và báo `policy_tampered`. Cache bị sửa thì agent khóa an toàn (fail-closed) |
| Khóa bí mật | Đọc từ biến môi trường `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY`, hoặc tự sinh vào `.secrets/` và bọc **DPAPI** (`shared/dpapi.py`). Không có khóa viết cứng (`test_no_hardcoded_secrets`) |
| Bí mật trên máy trẻ | `credentials.bin` bọc DPAPI. Khi cài service, thư mục `C:\ProgramData\OGK` có ACL chỉ cho SYSTEM và Administrators |

## 4. Chống vượt rào (bypass) và chống giả mạo

| Cách vượt | Biện pháp |
|---|---|
| Đổi tên file .exe | Chặn thêm theo **SHA-256** của file thực thi (`blocked_app_hashes`). Chế độ **danh sách cho phép** (`app_allowlist_mode`) có thể ghim mã băm cho từng tên được phép: đổi tên game thành `winword.exe` không qua được |
| Đổi tên thành tiến trình hệ thống (`svchost.exe`, `explorer.exe`) | Tên trong danh sách miễn chặn chỉ được miễn khi tệp nằm trong thư mục hệ thống (`%SystemRoot%`, Windows Defender...). Bản sao ở thư mục người dùng bị xử lý như ứng dụng thường, kể cả lúc khóa máy (`test_allowlist_paths.py`) |
| Đổi múi giờ / giờ Windows để lấy thêm ngày mới | Agent tính ngày, lịch và giờ ngủ theo **đồng hồ tin cậy**: giờ UTC từ server (heartbeat) + múi giờ của gia đình do server gửi, không theo múi giờ Windows. Lệch ≥ 5 phút so với server gửi cảnh báo `clock_tamper` (`agent/clock.py`, `test_trusted_clock.py`) |
| Giả biểu tượng khay để báo "đang rảnh tay" (token cục bộ trẻ đọc được) | Ở chế độ service, `/activity` và `/tray-status` chỉ nhận kết nối từ tiến trình khay THẬT: tra PID qua bảng kết nối TCP, kiểm tra đúng trình thông dịch, cờ `-I`, đúng tệp `agent/main.py --tray`; bản cài: đúng `C:\Program Files\OGK\OGK.exe --tray` (thư mục chỉ Administrators ghi được, bản sao exe ở chỗ khác bị từ chối) (`agent/tray_identity.py`, `test_tray_identity.py`, `test_packaging.py`) |
| Chiếm cổng API cục bộ / trang chặn | Máy chủ cục bộ bind với `SO_EXCLUSIVEADDRUSE` (không dùng `SO_REUSEADDR` — trên Windows nó cho tiến trình khác bind chồng và cướp kết nối) (`test_block_page.py`) |
| Sửa mã nguồn agent (service chạy quyền SYSTEM) | Bản cài: chương trình nằm trong `C:\Program Files\OGK` (Users chỉ đọc/chạy), dữ liệu trong `C:\ProgramData\OGK` với ACL chỉ SYSTEM/Administrators ghi (`agent/installer.py`). Cách cài cũ: `install_service.bat` khóa ACL thư mục mã tương tự |
| Tắt biểu tượng khay | Service chạy lại khay (tối đa 3 lần, mỗi lần báo phụ huynh `tray_restarted`) trong phiên của người dùng (`CreateProcessAsUser`); vẫn không có khay thì mở khóa và dừng (không chạy ẩn) |
| Mất lệnh khóa khi agent sập | Lệnh được giao lại cho đến khi agent xác nhận (`ack_command_ids`) |
| Đổi DNS sang 8.8.8.8 hoặc dùng DNS-over-HTTPS | DNS proxy chặn các điểm cuối DoH đã biết và trả NXDOMAIN cho canary `use-application-dns.net` (Firefox tự tắt DoH). Bản cài đặt chính sách Edge/Chrome `DnsOverHttpsMode=off` (`agent/browser_policy.py`). Service đặt lại DNS = 127.0.0.1 mỗi 60 giây (`agent/dns_setup.py`). Tài khoản Standard không đổi được DNS; *trẻ có quyền admin thì vẫn vượt được*, xem H1 |
| Giữ tab đang mở để dùng tiếp trang vừa bị chặn | TTL DNS ≤ 60 giây; khi luật chặn thêm tên miền hoặc máy bị khóa, agent xóa bộ đệm DNS và cắt kết nối TCP đang mở tới IP của tên miền đó (`agent/conn_reset.py`). QUIC (UDP) không cắt được nên bản cài tắt QUIC của Edge/Chrome bằng chính sách `QuicAllowed=0` (trình duyệt hiện "do tổ chức quản lý", cần mở lại trình duyệt một lần). Firefox: vẫn có thể giữ kết nối QUIC tới khi đóng tab |
| Lùi đồng hồ | Phát hiện thời gian chạy ngược, gửi cảnh báo `clock_tamper`, và không cộng trả phút đã dùng |
| Xóa hoặc sửa dữ liệu cục bộ | Thư mục dữ liệu chỉ admin ghi được (ACL). Luật trong cache được kiểm chữ ký; sai thì fail-closed và gửi cảnh báo `policy_tampered`. Mất cache thì agent tải lại luật đã ký từ server |
| Cắt mạng để thoát luật | Agent vẫn áp dụng luật đã ký gần nhất. Offline quá 7 ngày thì khóa an toàn (`offline_fail_closed`), vẫn cho gọi khẩn cấp |
| Diệt tiến trình agent | Service Recovery tự khởi động lại sau 5, 10 và 30 giây (`sc failure`). Đây là cơ chế công khai của Windows, không phải chống gỡ |

## 5. An toàn cho trẻ (NT6)

- Số khẩn cấp **111** (bảo vệ trẻ em), **113**, **114**, **115** luôn hiện trên màn hình khóa.
- Màn hình khóa có nút **Mở trang Tổng đài 111** và **Mở trang OGK của em** (`/me`). Trình duyệt mở lúc khóa vẫn vào được danh sách miễn chặn (.edu.vn, .gov.vn). Khi đó màn khóa thu thành dải nhỏ, nhưng **chỉ được dùng trình duyệt khẩn cấp**: chuyển sang cửa sổ khác (File Explorer, Settings, Task Manager...) là màn khóa phủ lại ngay (`agent/tray_ui.py: LockOverlay._guard`).
- Tên miền của server OGK không bao giờ bị DNS proxy chặn, kể cả lúc khóa, để con luôn gửi được "xin mở khóa" (`agent/dns_proxy.py: set_server_host`).
- Allowlist miễn chặn: trang chính phủ và giáo dục, Windows Update. Agent không bao giờ diệt tiến trình hệ thống hay tiến trình của chính nó.
- Không diệt tiến trình chạy dưới tài khoản SYSTEM hay dịch vụ; chỉ diệt tiến trình của người dùng.

## 6. Hạn chế còn tồn tại

| # | Hạn chế | Hướng cải tiến |
|---|---|---|
| H1 | Trẻ có quyền admin trên máy thì đổi được DNS hoặc gỡ service | Cho trẻ dùng tài khoản **Standard** (khuyến nghị trong `installation.md`). Có thể thêm luật Windows Firewall chặn cổng 53 ra ngoài, trừ 127.0.0.1 |
| H2 | Chặn web ở mức tên miền; VPN hoặc proxy vượt được | Thêm danh sách VPN/proxy vào nhóm chặn |
| H3 | Trang chặn chỉ hiện với trang **http://**. Trang https:// báo "không kết nối được" vì agent không giả chứng chỉ (không MITM HTTPS — NT2). Lý do vẫn hiện qua popup của biểu tượng khay | Chấp nhận (MITM HTTPS vi phạm quyền riêng tư) |
| H7 | Ngân sách theo nhóm tính theo **ứng dụng** (tên tiến trình); trò chơi trên web được kiểm soát bằng nhóm tên miền bị chặn, không bằng ngân sách | Thêm bộ đếm theo tên miền từ DNS proxy |
| H8 | Chế độ danh sách cho phép chặn cả trình duyệt nếu không có trong danh sách (số khẩn cấp vẫn hiện trên khay) | Phụ huynh thêm `msedge.exe` vào danh sách nếu con cần web học tập |
| H4 | SQLite không mã hóa toàn bộ file, chỉ mã hóa các trường nhạy cảm | SQLCipher |
| H5 | Chứng chỉ tự ký phải chốt bằng tay khi ghép đôi | Dùng CA nội bộ (`server_ca_file`) hoặc Let's Encrypt khi có tên miền |
| H6 | DPAPI phạm vi máy: tiến trình khác chạy với quyền admin trên cùng máy giải mã được | Đây là giới hạn đã biết; ACL thư mục giảm rủi ro khi trẻ dùng tài khoản Standard |

## 7. Cấu hình khuyến nghị khi triển khai

```powershell
$env:OGK_ENV = "production"
$env:OGK_USE_HTTPS = "true"
$env:OGK_SERVER_HOST = "0.0.0.0"     # để máy trẻ trong LAN kết nối
python scripts\gen_cert.py           # in SHA-256 để dùng với --pin
python -m server.main
```

Khóa bí mật tự sinh vào `.secrets/` (bọc DPAPI) nếu không có biến môi trường. **Không** commit `.secrets/`, `certs/` hay `*.db` (đã có trong `.gitignore`).
