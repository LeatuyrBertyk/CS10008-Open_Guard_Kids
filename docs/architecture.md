# Kiến trúc hệ thống, công nghệ và kỹ thuật OGK {#sec-ogk-architecture}

Tài liệu này trình bày tổng thể kiến trúc của hệ thống OGK Parental Control theo ba trụ cột: giải pháp thiết kế, ngăn xếp công nghệ và các cơ chế kỹ thuật mạng, bảo mật, hệ điều hành. Các tài liệu chuyên sâu khác gồm [hướng dẫn cài đặt](installation.md), [hướng dẫn sử dụng](usage.md), [đặc tả API](api.md), [phân tích bảo mật](security.md) và [chính sách quyền riêng tư](PRIVACY.md).

## 1. Giải pháp kiến trúc {#sec-architecture-solution}

### 1.1 Bài toán và mục tiêu thiết kế {#sec-problem-and-goals}

Hệ thống cần đồng thời đáp ứng năm nhóm yêu cầu chức năng gồm quản lý thời gian sử dụng (F1), lọc ứng dụng và nội dung web (F2), ghi nhận và báo cáo tối thiểu dữ liệu (F3), quản lý từ xa nhiều trẻ và nhiều thiết bị (F4), cùng bảo mật nhiều lớp (F5). Song song với đó, sáu nguyên tắc NT1-NT6 ràng buộc hệ thống phải minh bạch hai chiều, giải thích được lý do chặn, trao cho trẻ kênh phản hồi và tuyệt đối không vận hành theo kiểu phần mềm gián điệp.

Thách thức cốt lõi nằm ở điểm cân bằng giữa hai mục tiêu trái chiều: thực thi đủ chặt để trẻ từ 6 đến 15 tuổi không dễ vượt qua trên tài khoản Windows tiêu chuẩn, nhưng không sử dụng kỹ thuật ẩn tiến trình, không giải mã lưu lượng HTTPS và không thu thập nội dung cá nhân.

### 1.2 Kiến trúc khách-chủ cục bộ và phân tách đặc quyền {#sec-client-server-privilege}

OGK vận hành hoàn toàn theo mô hình khách-chủ trong mạng gia đình mà không phụ thuộc dịch vụ đám mây hay máy chủ bên thứ ba.

- Trên máy tính của phụ huynh, ứng dụng OGK Phụ huynh chạy máy chủ FastAPI tích hợp trong một tiến trình duy nhất mở hai cổng: cổng HTTPS `0.0.0.0:8000` phục vụ máy của trẻ và thiết bị di động trong mạng nội bộ, cùng cổng HTTP `127.0.0.1:8765` chỉ phục vụ cửa sổ ứng dụng cục bộ nhằm tránh cảnh báo chứng chỉ tự ký.
- Trên máy tính của trẻ, agent áp dụng mô hình phân tách đặc quyền hai tiến trình trên Windows. Tiến trình lõi `OGKAgent` chạy dưới dạng dịch vụ Windows tại phiên hệ thống với quyền `LocalSystem` để kiểm soát tiến trình, bộ lọc DNS và kho dữ liệu có ACL bảo vệ. Tiến trình giao diện khay `OGK.exe --tray` chạy trong phiên người dùng của trẻ với quyền tiêu chuẩn để hiển thị biểu tượng khay, màn hình khóa, thông báo lý do chặn và gửi trạng thái thao tác về dịch vụ qua kênh HTTP cục bộ `127.0.0.1:9999` được xác thực bằng token kết hợp đối chiếu PID.
- Mọi chính sách đều do máy chủ ký bằng HMAC-SHA256 sử dụng khóa riêng từng thiết bị; agent chỉ thực thi bản chính sách có chữ ký hợp lệ và duy trì thực thi cả khi mất kết nối mạng.

![Kiến trúc tổng thể hệ thống OGK và mô hình phân tách đặc quyền](assets/system-architecture.png)

### 1.3 Các phân hệ chính {#sec-system-components}

| Phân hệ | Vị trí triển khai | Vai trò chính |
|---|---|---|
| OGK Phụ huynh (`parent_app/`) | Máy Windows của phụ huynh | Quản lý vòng đời máy chủ hai cổng, biểu tượng khay phụ huynh, thông báo thời gian thực, cửa sổ ghép máy và khôi phục TOTP cục bộ |
| OGK Server (`server/`) | Nhúng trong OGK Phụ huynh hoặc chạy độc lập | Cung cấp REST API, kênh WebSocket, giao diện quản trị và trang `/me` cho trẻ, ký chính sách, tổng hợp báo cáo và lưu nhật ký kiểm toán |
| OGK Agent (`agent/`) | Dịch vụ Windows `OGKAgent` trên máy trẻ | Thực thi đồng hồ tin cậy, đếm thời gian hiệu dụng, máy trạng thái khóa, kiểm soát ứng dụng, DNS Proxy, gửi nhịp tim và lô sự kiện |
| Giao diện khay (`agent/tray_ui.py`) | Phiên người dùng trên máy trẻ | Hiển thị biểu tượng khay bắt buộc, popup lý do chặn, cảnh báo sắp hết giờ, màn hình khóa với số khẩn cấp và bảng 6 tab thông tin |
| Trình ghép đôi (`agent/enroll_gui.py`) | Máy của trẻ khi thiết lập | Thu nhận địa chỉ máy chủ, mã ghép đôi, dấu vân tay SHA-256 và bắt buộc xác nhận điều kiện sử dụng trước khi ghép đôi |
| Thư viện dùng chung (`shared/`) | Dùng chung cả hai phía | Bảng phân loại 266 mục, danh sách miễn chặn NT6, xử lý lịch $7 \times 48$, ký HMAC, chuẩn hóa tên miền eTLD+1 và bọc khóa DPAPI |

### 1.4 Các luồng nghiệp vụ trọng tâm {#sec-core-workflows}

1. Ghép đôi thiết bị: phụ huynh sinh mã 8 ký tự có hiệu lực 10 phút và dùng một lần. Trình ghép đôi hiển thị điều kiện sử dụng, yêu cầu xác nhận rồi gửi yêu cầu tới `POST /api/devices/enroll` kèm dấu vân tay phần cứng dạng băm SHA-256. Máy chủ cấp access token 15 phút, refresh token xoay vòng và khóa ký chính sách riêng cho thiết bị; cả ba được mã hóa bằng DPAPI trong tệp `credentials.bin`. Ghép đôi lại cùng một máy cho cùng hồ sơ trẻ sẽ tái sử dụng mã thiết bị cũ và thu hồi token cũ.
2. Phân phối và thực thi chính sách: khi phụ huynh cập nhật luật, máy chủ ghi nhật ký thay đổi cũ sang mới, tăng `policy_version`, ký HMAC-SHA256 rồi đẩy tức thời qua WebSocket và đồng bộ dự phòng qua nhịp tim 60 giây. Agent kiểm tra chữ ký và `device_id` trước khi lưu bộ đệm và áp dụng.
3. Đếm giờ và quản lý trạng thái khóa: agent chỉ cộng thời gian khi phiên không khóa và trẻ có thao tác thực. Các nguồn khóa được biểu diễn thành tập trạng thái `quota`, `schedule`, `remote` và `fail_closed`; máy bị khóa khi tập này khác rỗng nên các nguồn không ghi đè lẫn nhau.
4. Điều phối lệnh khẩn: các lệnh `lock_now`, `unlock`, `add_time`, `policy_update` và `delete_local_data` được lưu vào bảng `device_commands` và đẩy ngay qua WebSocket với độ trễ dưới 5 giây. Nếu máy ngoại tuyến, lệnh nằm trong hàng đợi tối đa 7 ngày và được chuyển ở nhịp tim kế tiếp cho tới khi agent xác nhận qua `ack_command_ids`.
5. Yêu cầu hai chiều từ trẻ: trẻ gửi yêu cầu xin thêm giờ, báo chặn nhầm, xin chưa khóa hoặc báo hoàn thành nhiệm vụ qua khay. Phụ huynh nhận thông báo tức thời và bắt buộc nhập lời nhắn khi duyệt hoặc từ chối. Yêu cầu theo ngày tự động hết hạn vào nửa đêm, các loại khác hết hạn sau 7 ngày.
6. Bảo vệ an toàn khi ngoại tuyến hoặc bị can thiệp: nếu thiết bị ngoại tuyến quá 7 ngày hoặc tệp chính sách trong bộ đệm cục bộ sai chữ ký, agent kích hoạt chế độ khóa an toàn `fail_closed` nhưng vẫn mở số khẩn cấp và danh sách miễn chặn NT6 cho đến khi kết nối lại và nhận chính sách hợp lệ.

### 1.5 Ánh xạ nguyên tắc NT1-NT6 vào thiết kế {#sec-principles-mapping}

| Nguyên tắc | Cơ chế kỹ thuật hiện thực |
|---|---|
| NT1 - Trẻ được biết | Biểu tượng khay luôn hiện kèm thông báo khởi động; cơ chế giám sát trong `agent/service.py` tự dừng agent nếu không thể hiển thị khay |
| NT2 - Tối thiểu hóa dữ liệu | Lược đồ sự kiện đóng 5 trường; chỉ lưu tên miền đăng ký eTLD+1; không đọc URL đầy đủ, tiêu đề cửa sổ, phím gõ hay ảnh màn hình; tự động xóa sau 90 ngày |
| NT3 - Trẻ có tiếng nói | Nút gửi yêu cầu xin thêm giờ, báo chặn nhầm và xác nhận nhiệm vụ luôn hiện hữu; mọi phản hồi đều kèm lời nhắn của phụ huynh |
| NT4 - Giải thích minh bạch | Thông báo chặn, trang chặn cục bộ và màn hình khóa đều ghi rõ đối tượng bị chặn, lý do cụ thể và người đặt luật |
| NT5 - Minh bạch hai chiều | Trẻ xem cùng báo cáo ngày, tuần, top 10 và nhật ký thay đổi cũ sang mới qua 6 tab ở khay hoặc trang `/me` bằng tài khoản chỉ đọc |
| NT6 - An toàn tuyệt đối | Số khẩn cấp 111, 113, 114, 115 luôn hiện trên màn hình khóa; tên miền giáo dục, chính phủ, Tổng đài 111 và trang trường do phụ huynh khai báo luôn mở được |

## 2. Ngăn xếp công nghệ và giao thức {#sec-tech-stack}

### 2.1 Lựa chọn công nghệ {#sec-technology-choices}

| Tầng | Công nghệ sử dụng | Lý do lựa chọn |
|---|---|---|
| Ngôn ngữ lõi | Python 3.11 trở lên (quản lý phụ thuộc bằng `pyproject.toml`) | Thống nhất ngôn ngữ cho máy chủ, agent và ứng dụng phụ huynh; hệ sinh thái thư viện mạng và hệ thống đầy đủ |
| Khung web và máy chủ | FastAPI và Uvicorn | Hỗ trợ bất đồng bộ nhiều kết nối WebSocket đồng thời, kiểm tra kiểu dữ liệu vào bằng Pydantic và hỗ trợ ép phiên bản TLS |
| Kênh thời gian thực | WebSocket (`websockets`) | Đẩy lệnh khẩn từ máy chủ tới agent với độ trễ dưới 5 giây thay vì chờ chu kỳ nhịp tim |
| Lưu trữ dữ liệu | SQLite chế độ WAL và SQLAlchemy 2 | Gọn nhẹ trong một tệp cục bộ, không cần vận hành dịch vụ cơ sở dữ liệu riêng, phù hợp mô hình chạy tại gia đình |
| Giao diện web | Jinja2, HTML, CSS và JavaScript thuần | Không phụ thuộc CDN bên ngoài, không cần quy trình biên dịch phức tạp, hiển thị tương thích tốt trên điện thoại trong LAN |
| Biểu đồ và biểu tượng | SVG sinh cục bộ | Loại bỏ hoàn toàn yêu cầu tải tài nguyên bên ngoài; cung cấp chế độ bảng số liệu thay thế tăng khả năng tiếp cận |
| Giao diện máy khách | Tkinter, pystray và Pillow | Tích hợp sẵn với Python, nhẹ và hoạt động độc lập cả khi mạng bị khóa |
| Tương tác Windows | pywin32, ctypes và psutil | Vận hành dịch vụ Windows, gọi DPAPI, ngắt kết nối TCP bằng `SetTcpEntry` và giám sát tiến trình |
| Lọc tên miền | dnslib | Phân tích và đóng gói bản tin DNS chuẩn RFC 1035 qua cả UDP và TCP |
| Mật mã và xác thực | `cryptography`, `hashlib`, `hmac`, `python-jose`, `segno`, `slowapi` | Cung cấp AES-256-GCM, chứng chỉ X.509, scrypt, HMAC-SHA256, JWT, mã QR TOTP cục bộ và giới hạn tần suất |
| Đóng gói phát hành | PyInstaller và Inno Setup 6.3 | Tạo hai bộ cài Windows hoàn chỉnh để người dùng không cần cài đặt Python |
| Kiểm thử và chất lượng | pytest (964 kịch bản) và Ruff | Bao phủ kiểm thử đơn vị, tích hợp, hồi quy và đầu cuối với máy chủ Uvicorn thật |

### 2.2 Bảng giao thức và cổng mạng {#sec-network-protocols}

| Giao thức | Cổng và địa chỉ lắng nghe | Hai đầu giao tiếp | Mục đích |
|---|---|---|---|
| HTTPS (TLS 1.2 trở lên) | `0.0.0.0:8000` | Agent hoặc trình duyệt LAN với máy chủ | REST API ghép đôi, nhịp tim, sự kiện, yêu cầu và bảng điều khiển |
| WSS (WebSocket trên TLS) | `0.0.0.0:8000` | Máy chủ với agent | Đẩy lệnh khẩn, cập nhật chính sách, nhiệm vụ và phản hồi yêu cầu |
| HTTP loopback | `127.0.0.1:8765` | Cửa sổ ứng dụng phụ huynh với máy chủ cùng máy | Phục vụ bảng điều khiển trong cửa sổ Edge mà không hiện cảnh báo chứng chỉ |
| DNS (UDP và TCP) | `127.0.0.1:53` và `::1:53` | Ứng dụng máy trẻ tới DNS Proxy rồi tới DNS gốc mạng | Lọc tên miền, cưỡng chế SafeSearch và chặn DNS-over-HTTPS |
| HTTP cục bộ có token | `127.0.0.1:9999` | Giao diện khay với dịch vụ `OGKAgent` | Truy vấn trạng thái, gửi yêu cầu của trẻ và báo cáo hoạt động |
| HTTP cục bộ trang chặn | `127.0.0.2:80` | Trình duyệt máy trẻ với máy chủ trang chặn | Hiển thị trang giải thích lý do chặn và đường dẫn báo chặn nhầm |

## 3. Các kỹ thuật cốt lõi {#sec-core-techniques}

### 3.1 Kỹ thuật mạng {#sec-network-techniques}

- Lọc DNS 9 tầng (`agent/dns_proxy.py`): dịch vụ lắng nghe đồng thời trên `127.0.0.1` và `::1` cổng 53 cho cả UDP và TCP, xử lý cờ cắt ngắn `TC` theo RFC 1035 và EDNS theo RFC 6891. Khi dịch vụ khởi chạy, `agent/dns_setup.py` sao lưu cấu hình DNS gốc của từng card mạng rồi trỏ về proxy cục bộ, đồng thời tự động áp lại mỗi 60 giây khi card mạng mới kích hoạt và khôi phục hoàn toàn khi dừng dịch vụ.
- Cắt kết nối đang mở và hạn chế TTL (`agent/conn_reset.py`): mọi phản hồi DNS cho phép bị giới hạn TTL tối đa 15 giây, còn phản hồi bị chặn có TTL 5 giây để thay đổi chính sách có hiệu lực nhanh. Proxy lưu ánh xạ tên miền tới IP trong RAM tối đa 6 giờ; khi chính sách siết chặt hoặc máy bị khóa, agent xóa bộ đệm DNS Windows và cắt các kết nối TCP IPv4 cổng 80, 443 bằng API Windows `SetTcpEntry` với cờ `MIB_TCP_STATE_DELETE_TCB` lặp lại tại các mốc 0, 10, 20, 35 và 65 giây.
- Chống vượt bộ lọc bằng DoH và QUIC (`agent/browser_policy.py`): trên bản cài dịch vụ, agent thiết lập ba khóa chính sách trong `HKLM\SOFTWARE\Policies` cho Edge và Chrome gồm `QuicAllowed = 0`, `DnsOverHttpsMode = "off"` và `BuiltInDnsClientEnabled = 1`, đồng thời sao lưu giá trị cũ vào `browser_policy.json` để khôi phục khi dừng hoặc gỡ. Với Firefox, proxy trả `NXDOMAIN` cho tên miền kiểm tra `use-application-dns.net` để trình duyệt tự tắt DoH.
- Kết hợp nhịp tim và WebSocket: nhịp tim chu kỳ 60 giây đóng vai trò nguồn đồng bộ tin cậy mang theo số phút sử dụng, phiên bản và chữ ký chính sách, mảng `ack_command_ids` cùng lịch sử số phút của các ngày ngoại tuyến `usage_history`. WebSocket chỉ đóng vai trò kênh tăng tốc độ trễ; lệnh được lưu bền vững đến khi agent xác nhận qua nhịp tim và được khử trùng theo `command_id` phía agent nhằm đảm bảo ngữ nghĩa giao ít nhất một lần và thực thi đúng một lần.
- Đồng hồ tin cậy (`agent/clock.py`): áp dụng nguyên lý đồng bộ đồng hồ Cristian, tính giờ UTC tin cậy từ mốc thời gian máy chủ cộng nửa độ trễ vòng lặp rồi neo theo đồng hồ đơn điệu `time.monotonic()`, cộng độ lệch múi giờ gia đình từ máy chủ. Cơ chế này vô hiệu hóa việc trẻ đổi múi giờ hoặc lùi giờ Windows và phát cảnh báo `clock_tamper` khi phát hiện lệch đột ngột từ 5 phút trở lên.

### 3.2 Kỹ thuật hệ điều hành và bảo mật {#sec-os-security-techniques}

- Đếm thời gian hiệu dụng chính xác (`agent/screentime.py`): bộ đếm tạm dừng khi màn hình khóa hoặc đang chạy ứng dụng thuộc nhóm miễn trừ hạn mức. Khi xuất hiện quãng không thao tác vượt ngưỡng $300\text{ s}$, bộ đếm hoàn trả toàn bộ phần thời gian đã tạm tính trong 5 phút đầu, giữ sai số trong đoạn $[-30,\ 0]\text{ s/giờ}$.
- Kiểm soát ứng dụng chống đổi tên (`agent/app_controller.py`, `agent/app_hashes.py`): hỗ trợ chặn theo tên tiến trình, theo mã băm SHA-256 của tệp thực thi, theo ngân sách nhóm, theo ngân sách từng ứng dụng và chế độ danh sách cho phép. Khi máy khóa, cơ chế chặn mềm chỉ đóng các tiến trình người dùng có cửa sổ hiển thị, giữ nguyên thành phần hệ thống trong `%SystemRoot%`, công cụ trợ năng, Phone Link hợp lệ, ứng dụng gọi Zalo có chữ ký số hợp lệ và trình gỡ cài đặt OGK.
- Bảo mật đầu cuối (`server/auth.py`, `server/permissions.py`, `server/crypto_fields.py`, `shared/policy_integrity.py`): kết hợp băm mật khẩu scrypt, TOTP RFC 6238 chống phát lại, phiên máy chủ kèm cookie `HttpOnly` và CSRF kiểu double-submit, kiểm tra quyền sở hữu trực tiếp trong truy vấn SQL để chống IDOR, mã hóa cột nhạy cảm bằng AES-256-GCM, chốt chứng chỉ TLS theo SHA-256 và bảo vệ khóa cục bộ bằng DPAPI. Chi tiết phân tích mối đe dọa xem tại [security.md](security.md).

### 3.3 Tổ chức cơ sở dữ liệu và dữ liệu tối thiểu {#sec-database-overview}

Cơ sở dữ liệu SQLite vận hành ở chế độ WAL với cờ `AUTOINCREMENT` bắt buộc trên cả 12 bảng (`users`, `user_sessions`, `children`, `devices`, `enroll_codes`, `policies`, `events`, `daily_usage`, `device_commands`, `requests`, `tasks`, `audit_log`) nhằm ngăn tái sử dụng mã định danh sau khi xóa hồ sơ. Tác vụ nâng cấp trong `server/db/init_db.py` tự động bổ sung cột mới khi cập nhật phiên bản mà không làm mất dữ liệu. Danh mục chi tiết từng trường, mã hóa và chính sách tự động xóa sau 90 ngày được trình bày tại [PRIVACY.md](PRIVACY.md).
