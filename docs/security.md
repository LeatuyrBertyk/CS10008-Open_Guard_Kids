# Phân tích bảo mật (spec F5)

Phần mềm quản lý trẻ có quyền rất lớn trên máy, nên nó cũng dễ bị biến thành mã độc. Tài liệu này mô tả:
- các biện pháp đã làm, kèm vị trí trong mã và test chứng minh;
- những hạn chế còn lại.

## 1. Danh mục cấm — tuân thủ

| Hành vi cấm | OGK | Bằng chứng |
|---|---|---|
| Đọc nội dung tin nhắn, email, tài liệu | Không làm. Chỉ có lược đồ sự kiện đóng gồm 5 trường | `server/services/event_service.py::normalize_event`, [PRIVACY.md](PRIVACY.md) |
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
| Phân quyền | Vai trò `parent`, `admin`, `child_view` (chỉ đọc). Quyền sở hữu được kiểm tra ngay **trong truy vấn** để chống IDOR; bản ghi của người khác trả 404 giống hệt id không có thật | `server/permissions.py`, `test_child_view_read_only_and_idor`, `test_y6_other_parents_records_look_like_they_do_not_exist` |
| Token thiết bị | Access JWT 15 phút cộng refresh token **xoay vòng** (chỉ lưu dạng băm). Gỡ máy → thu hồi ngay, agent tự dừng | `server/routers/devices.py`, `test_e2e_agent.py` |
| WebSocket | Token gửi qua header `Authorization: Bearer`, không đặt trong URL nên không lộ vào access log. Token phải khớp `device_id`, sai thì đóng với mã 1008 | `test_ws_audit_security.py` |
| Header bảo mật | `X-Content-Type-Options`, `X-Frame-Options: DENY`, `Referrer-Policy`, HSTS khi chạy HTTPS | `server/main.py` |
| Rate-limit | login 5/phút, enroll 3/giờ, heartbeat 10/phút, events 30/phút, requests 10/phút, mặc định 100/phút | `server/rate_limiter.py` |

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
| Đổi tên thành tiến trình hệ thống (`svchost.exe`, `explorer.exe`) | Tên trong danh sách miễn chặn chỉ được miễn khi tệp nằm trong thư mục hệ thống (`%SystemRoot%`, Windows Defender...). Bản sao ở thư mục người dùng bị xử lý như ứng dụng thường, kể cả lúc khóa máy; các thư mục con của Windows mà tài khoản thường ghi được (`Tasks`, `Temp`, `System32\spool\drivers\color`...) cũng không được miễn (`USER_WRITABLE_WINDOWS_DIRS`, `test_allowlist_paths.py`) |
| Đổi múi giờ / giờ Windows để lấy thêm ngày mới | Agent tính ngày, lịch và giờ ngủ theo **đồng hồ tin cậy**: giờ UTC từ server (heartbeat) + múi giờ của gia đình do server gửi, không theo múi giờ Windows. Giữa hai lần heartbeat dùng đồng hồ đơn điệu, không đọc lại giờ Windows. Lệch ≥ 5 phút so với server gửi cảnh báo `clock_tamper` (`agent/clock.py`, `test_trusted_clock.py`) |
| Giả biểu tượng khay để báo "đang rảnh tay" (token cục bộ trẻ đọc được) | Ở chế độ service, `/activity` và `/tray-status` chỉ nhận kết nối từ tiến trình khay THẬT: tra PID qua bảng kết nối TCP, kiểm tra đúng trình thông dịch, cờ `-I`, đúng tệp `agent/main.py --tray`; bản cài: đúng `C:\Program Files\OGK\OGK.exe --tray` (thư mục chỉ Administrators ghi được, bản sao exe ở chỗ khác bị từ chối) (`agent/tray_identity.py`, `test_tray_identity.py`, `test_packaging.py`) |
| Chiếm cổng API cục bộ / trang chặn | Máy chủ cục bộ bind với `SO_EXCLUSIVEADDRUSE` (không dùng `SO_REUSEADDR` — trên Windows nó cho tiến trình khác bind chồng và cướp kết nối) (`test_block_page.py`) |
| Sửa mã nguồn agent (service chạy quyền SYSTEM) | Bản cài: chương trình nằm trong `C:\Program Files\OGK` (Users chỉ đọc/chạy), dữ liệu trong `C:\ProgramData\OGK` với ACL chỉ SYSTEM/Administrators ghi (`agent/installer.py`). Cách cài cũ: `install_service.bat` khóa ACL thư mục mã tương tự |
| Tắt biểu tượng khay | Service chạy lại khay (tối đa 3 lần, mỗi lần báo phụ huynh `tray_restarted`) trong phiên của người dùng (`CreateProcessAsUser`); vẫn không có khay thì mở khóa và dừng (không chạy ẩn) |
| Mất lệnh khóa khi agent sập | Lệnh được giao lại cho đến khi agent xác nhận (`ack_command_ids`) |
| Đổi DNS sang 8.8.8.8 hoặc dùng DNS-over-HTTPS | DNS proxy chặn các điểm cuối DoH đã biết và trả NXDOMAIN cho canary `use-application-dns.net` (Firefox tự tắt DoH); khi chặn thì báo cho trẻ lý do, mỗi ngày một lần. Bản cài đặt chính sách Edge/Chrome `DnsOverHttpsMode=off` (`agent/browser_policy.py`). Service đặt lại DNS = 127.0.0.1 mỗi 60 giây (`agent/dns_setup.py`). Tài khoản Standard không đổi được DNS; *trẻ có quyền admin thì vẫn vượt được*, xem H1 |
| Giữ tab đang mở để dùng tiếp trang vừa bị chặn | TTL DNS ≤ 15 giây; khi luật chặn thêm tên miền hoặc máy bị khóa, agent xóa bộ đệm DNS và cắt kết nối TCP đang mở tới IP của tên miền đó (`agent/conn_reset.py`). QUIC (UDP) không cắt được nên bản cài tắt QUIC của Edge/Chrome bằng chính sách `QuicAllowed=0` (trình duyệt hiện "do tổ chức quản lý", cần mở lại trình duyệt một lần). Firefox: vẫn có thể giữ kết nối QUIC tới khi đóng tab |
| Lùi đồng hồ | Phát hiện thời gian chạy ngược, gửi cảnh báo `clock_tamper`, và không cộng trả phút đã dùng |
| Xóa hoặc sửa dữ liệu cục bộ | Thư mục dữ liệu chỉ admin ghi được (ACL). Luật trong cache được kiểm chữ ký; sai thì fail-closed và gửi cảnh báo `policy_tampered`. Mất cache thì agent tải lại luật đã ký từ server |
| Cắt mạng để thoát luật | Agent vẫn áp dụng luật đã ký gần nhất. Offline quá 7 ngày thì khóa an toàn (`offline_fail_closed`), vẫn cho gọi khẩn cấp |
| Diệt tiến trình agent | Service Recovery tự khởi động lại sau 5, 10 và 30 giây (`sc failure`). Đây là cơ chế công khai của Windows, không phải chống gỡ |
| Gỡ OGK mà bố mẹ không biết | Không ngăn gỡ. Bộ gỡ chạy `OGK.exe --cleanup --uninstalling`, gửi cảnh báo `agent_uninstalled` lên server (chờ tối đa 10 giây; máy mất mạng thì không gửi được). Phụ huynh nhận thông báo, máy hiện **Đã gỡ OGK** (`agent/installer.py: notify_uninstalled`, `report_service.agent_removed_at`) |

## 5. An toàn cho trẻ (NT6)

- Số khẩn cấp **111** (bảo vệ trẻ em), **113**, **114**, **115** luôn hiện trên màn hình khóa.
- Màn hình khóa có nút **Mở trang Tổng đài 111**, **Mở bảng OGK của em** (bảng có sẵn trên máy: luật, nhiệm vụ, yêu cầu đã gửi) và **Mở trang web của trường** (địa chỉ bố mẹ nhập ở trang luật, `school_url`; chưa nhập thì nút mở trình duyệt trống). Trình duyệt mở lúc khóa vẫn vào được danh sách miễn chặn (.edu.vn, .gov.vn) và tên miền trang trường. Agent chỉ truyền cho trình duyệt địa chỉ `http(s)://` hoặc `about:blank`, không truyền tham số dòng lệnh (`launch_emergency_browser`). Khi đó màn khóa thu thành dải nhỏ sát trên thanh tác vụ, ghi lý do khóa, số khẩn cấp và nút **Quay lại màn khóa**, nhưng **chỉ được dùng trình duyệt khẩn cấp**: chuyển sang cửa sổ khác (File Explorer, Settings, Task Manager...) là màn khóa phủ lại ngay (`agent/tray_ui.py: LockOverlay._guard`).
- Trang bố mẹ đặt ở "Luôn cho phép" chỉ thắng luật chặn, **không** thắng lệnh khóa: khi máy khóa, các trang đó cũng đóng (`agent/dns_proxy.py: decide`). Trước 26/12/2026, duyệt "chặn nhầm" cho một trang làm trang đó mở được cả khi máy khóa.
- Trang của Tổng đài 111 có lúc ngừng hoạt động (đã gặp ngày 25/12/2026). Bấm nút thì khay thử kết nối trước ở luồng riêng (tối đa 8 giây); không vào được thì hiện hộp **Con gọi số 111 nhé** kèm nút Phone Link, thay vì để con gặp trang báo lỗi của trình duyệt (`LockOverlay._open_hotline`).
- **Thành phần dùng chung của trang trường**: nhiều trang học tải phông chữ, thư viện từ kho chung (Google Fonts, jsDelivr, cdnjs, Cloudflare Turnstile...). Lúc khóa, bộ lọc cho qua đúng danh sách tên đầy đủ `shared/allowlist.py: SCHOOL_PAGE_PARTS`, không gồm tên miền con. Kho phục vụ được cả trang web hoàn chỉnh (`unpkg.com`) thì không cho qua, vì có thể dùng để giấu trò chơi. Bố mẹ chặn tên miền nào trong số này thì luật của bố mẹ vẫn thắng.
- **Địa chỉ Windows và trình duyệt tự gọi** (đo lường, cập nhật, quảng cáo...; `shared/background_hosts.py`) lúc khóa vẫn bị chặn và vẫn ghi log, nhưng không hiện thông báo cho con và không tính vào số lượt bị chặn: con không làm gì cả. Trang con tự mở, và mọi tên miền bị luật của bố mẹ chặn, luôn có thông báo nêu lý do (NT4).
- Nút **Gọi điện (Phone Link)** mở ứng dụng Phone Link (Liên kết điện thoại) để gọi qua điện thoại đã ghép với máy. Khóa máy hay chế độ danh sách cho phép **không đóng** Phone Link, nhưng chỉ miễn đúng bản thật: tên `PhoneExperienceHost.exe` nằm trong gói `Microsoft.YourPhone_*` ở `C:\Program Files\WindowsApps` (trẻ không ghi được), xem `shared/allowlist.py: is_emergency_call_app`. Lúc màn khóa thu nhỏ, Phone Link được ở trước như trình duyệt khẩn cấp.
- **Cuộc gọi Zalo tới** vẫn nghe được khi máy khóa, nếu Zalo đang mở và đã đăng nhập (nhóm làm thêm; đề chỉ nêu cuộc gọi khẩn cấp từ hệ thống). Zalo không bị đóng, nhưng khung chat nằm dưới màn khóa; chỉ cửa sổ cuộc gọi được đặt lên trên (`agent/tray_ui.py: LockOverlay._keep_calls_on_top`). DNS chỉ mở máy chủ tín hiệu cuộc gọi, trang `chat.zalo.me` vẫn bị chặn. Chỉ miễn cho bản thật: tệp có chữ ký số của VNG và đúng là chương trình Zalo, nên đổi tên trò chơi thành `ZaloCall.exe` không có tác dụng (`agent/call_apps.py`, `agent/signature.py`). Bố mẹ đã chặn Zalo (theo tên, theo nhóm, hết giới hạn riêng, hoặc không nằm trong danh sách cho phép) thì Zalo vẫn bị đóng. Luật mặc định chặn nhóm Mạng xã hội, gồm Zalo, nên bố mẹ phải bỏ chặn nhóm này thì cuộc gọi Zalo mới tới được.
- Tên miền của server OGK không bao giờ bị DNS proxy chặn, kể cả lúc khóa, để con luôn gửi được "xin mở khóa" (`agent/dns_proxy.py: set_server_host`).
- Allowlist miễn chặn: trang chính phủ và giáo dục, Windows Update (cả tên miền con của `windowsupdate.com`, `update.microsoft.com`, `delivery.mp.microsoft.com`). Agent không bao giờ diệt tiến trình hệ thống hay tiến trình của chính nó.
- Không diệt tiến trình chạy dưới tài khoản SYSTEM hay dịch vụ; chỉ diệt tiến trình của người dùng.
- Khi khóa máy, agent chỉ đóng ứng dụng **có cửa sổ**. Service chạy ở phiên 0 nên không thấy cửa sổ của con; khay (chạy trong phiên của con) gửi danh sách PID có cửa sổ qua `/activity`, chỉ là số PID, không gửi tiêu đề cửa sổ (`agent/activity.py: ActivityProbe.window_pids`).

## 6. Hạn chế còn tồn tại

| # | Hạn chế | Hướng cải tiến |
|---|---|---|
| H1 | Trẻ có quyền admin trên máy thì đổi được DNS hoặc gỡ service | Cho trẻ dùng tài khoản **Standard** (khuyến nghị trong `installation.md`). Có thể thêm luật Windows Firewall chặn cổng 53 ra ngoài, trừ 127.0.0.1 |
| H2 | Chặn web ở mức tên miền; VPN hoặc proxy vượt được | Thêm danh sách VPN/proxy vào nhóm chặn |
| H3 | Trang chặn chỉ hiện với trang **http://**. Trang https:// báo "không kết nối được" vì agent không giả chứng chỉ (không MITM HTTPS — NT2). Lý do vẫn hiện qua popup của biểu tượng khay | Chấp nhận (MITM HTTPS vi phạm quyền riêng tư) |
| H7 | Ngân sách theo nhóm tính ứng dụng theo **tên tiến trình** và trang web theo **trang đang mở ở cửa sổ trước** của trình duyệt đã biết (Chrome, Edge, Cốc Cốc, Firefox, Opera, Brave, Vivaldi). Trang mở trong trình duyệt khác hoặc trong ứng dụng khác, và video thu nhỏ nổi trên cửa sổ khác, thì không tính. Hết giờ thì trang bị chặn bằng DNS nên phần video đã tải sẵn còn chạy thêm một lúc; trò chơi web đã tải xong có thể chạy tới khi đóng tab | Thêm trình duyệt vào `BROWSER_APPS`; chặn trình duyệt lạ bằng danh sách cho phép |
| H8 | Chế độ danh sách cho phép chặn cả trình duyệt nếu không có trong danh sách (số khẩn cấp vẫn hiện trên khay) | Phụ huynh thêm `msedge.exe` vào danh sách nếu con cần web học tập |
| H4 | SQLite không mã hóa toàn bộ file, chỉ mã hóa các trường nhạy cảm | SQLCipher |
| H5 | Chứng chỉ tự ký phải chốt bằng tay khi ghép đôi | Dùng CA nội bộ (`server_ca_file`) hoặc Let's Encrypt khi có tên miền |
| H6 | DPAPI phạm vi máy: tiến trình khác chạy với quyền admin trên cùng máy giải mã được | Đây là giới hạn đã biết; ACL thư mục giảm rủi ro khi trẻ dùng tài khoản Standard |
| H9 | Kết nối **IPv6 đang mở** không bị cắt khi chặn hoặc khóa: Windows chỉ có `SetTcpEntry` cho IPv4. Kết nối mới vẫn bị chặn (bộ lọc không trả địa chỉ AAAA thật) | Luật tường lửa tạm chặn ra tới các IPv6 vừa nhớ (tiền tố `OGK-temp-`, dọn khi service khởi động/gỡ cài) hoặc Windows Filtering Platform |
| H10 | **Firefox** không nhận chính sách tắt QUIC/HTTP3 của Edge/Chrome: tab Firefox đang mở trang vừa bị chặn có thể chạy tiếp tới khi đóng tab. Trang mới vẫn bị chặn | Chính sách `HKLM\SOFTWARE\Policies\Mozilla\Firefox` (lưu/trả giá trị cũ như `browser_policy.py`) |
| H11 | Cắt kết nối theo **địa chỉ IP**: dịch vụ dùng chung máy chủ (vd nhiều dịch vụ Google cùng dải IP) có thể bị cắt lây trong chốc lát; trình duyệt tự kết nối lại tới trang không bị chặn | Chấp nhận: chỉ cắt khi luật đổi hoặc khi khóa, không cắt liên tục |
| H12 | **Gõ thẳng địa chỉ IP** không qua DNS nên bộ lọc tên miền không thấy. Với HTTPS, phần lớn trang lớn không mở được bằng IP (sai chứng chỉ/SNI) | Tường lửa theo IP hoặc WFP (ngoài phạm vi lọc DNS) |
| H13 | **DoH của chính Windows** (Cài đặt → Mạng → DNS mã hóa) cần quyền admin để bật; tài khoản Standard của trẻ không bật được. OGK không sửa thêm registry `DoHPolicy` | Như H1: trẻ dùng tài khoản Standard |
| H15 | Trình duyệt giữ **bộ đệm DNS riêng** (tới 60 giây), từ ngoài không xóa được. Giảm bằng cách: proxy trả TTL tối đa 15 giây, chính sách Edge/Chrome `BuiltInDnsClientEnabled` để trình duyệt theo TTL đó; khi chặn, agent cắt kết nối ngay rồi cắt lại ở +10, +20, +35 và +65 giây, và chặn kèm **tên miền đi kèm** của dịch vụ (vd `googlevideo.com`, `ytimg.com` của YouTube; không chặn nếu YouTube Kids còn được phép và vừa được dùng trong 30 phút); khi bỏ chặn, agent xóa bộ đệm DNS của Windows và câu trả lời "bị chặn" chỉ sống 5 giây. Thường có hiệu lực trong 10–20 giây; trường hợp xấu nhất khoảng 1 phút, không cần tắt trình duyệt. **Game web đã tải xong** chạy hẳn trong tab, và game nối thẳng tới IP máy chủ ở cổng khác 80/443, thì cắt mạng không dừng được: phải đóng tab | Đóng tab có tiêu đề khớp trang vừa bị chặn (đọc tiêu đề cửa sổ tại máy, không lưu) |
| H16 | **Zalo khi máy khóa:** Zalo chưa mở trước lúc khóa thì không nhận được cuộc gọi. Khung tin nhắn mới của Zalo có thể lộ ra dưới 1 giây trước khi bị che. Chữ ký số chỉ bảo vệ tệp `.exe`, không bảo vệ các tệp dữ liệu đi kèm trong thư mục Zalo mà con ghi được | Dùng Phone Link cho cuộc gọi khẩn cấp; bố mẹ không muốn thì chặn `zalo.exe` |
| H14 | Agent kiểm chữ ký luật nhưng **không bắt phiên bản chỉ được tăng**: phát lại một bản luật cũ hợp lệ vẫn được nhận. Khó xảy ra vì kênh mạng chốt chứng chỉ và bản lưu trên đĩa nằm trong thư mục trẻ không ghi được | Từ chối luật có `policy_version` nhỏ hơn bản đang áp (trừ khi server chủ động đặt lại) |

## 7. Cấu hình khuyến nghị khi triển khai

```powershell
$env:OGK_ENV = "production"
$env:OGK_USE_HTTPS = "true"
$env:OGK_SERVER_HOST = "0.0.0.0"     # để máy trẻ trong LAN kết nối
python scripts\gen_cert.py           # in SHA-256 để dùng với --pin
python -m server.main
```

Khóa bí mật tự sinh vào `.secrets/` (bọc DPAPI) nếu không có biến môi trường. **Không** commit `.secrets/`, `certs/` hay `*.db` (đã có trong `.gitignore`).
