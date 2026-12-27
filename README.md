# OGK Parental Control

Hệ thống hỗ trợ phụ huynh quản lý thời gian và nội dung sử dụng máy tính của trẻ em theo nguyên tắc minh bạch và bảo vệ quyền riêng tư. Đồ án môn Mạng máy tính (CS10008), phiên bản `1.0.0`.

> Phạm vi sử dụng hợp pháp: phần mềm chỉ dành cho cha, mẹ hoặc người giám hộ hợp pháp cài đặt trên máy tính của trẻ vị thành niên và phải thông báo công khai cho trẻ. Hệ thống không cung cấp chế độ chạy ẩn; nếu biểu tượng khay hệ thống không thể hiển thị, tiến trình agent sẽ tự động dừng. Xem chi tiết tại [docs/LEGAL_USE.md](docs/LEGAL_USE.md).

![Tổng quan kiến trúc và hệ sinh thái OGK Parental Control](docs/assets/project-overview.svg)

## Tổng quan tính năng

Hệ thống đáp ứng đầy đủ năm nhóm chức năng F1-F5 cùng sáu nguyên tắc minh bạch và an toàn NT1-NT6.

| Nhóm yêu cầu                   | Nội dung hiện thực                                                                                                                                                                                                                                                                                                                                                                                     |
| ------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| F1 - Quản lý thời gian         | Hạn mức riêng ngày thường và cuối tuần; khung giờ ngủ; lịch tuần ma trận $7 \times 48$ ô theo bước 30 phút; cảnh báo trước 10, 5 và 1 phút; khoảng ân hạn 60 giây; chỉ đếm thời gian thao tác thực và hoàn trả quãng rảnh trên 5 phút; đồng hồ tin cậy đồng bộ từ máy chủ; ngân sách riêng theo nhóm nội dung và theo từng ứng dụng; nhiệm vụ thưởng giờ                                               |
| F2 - Lọc ứng dụng và web       | Chặn ứng dụng theo tên tiến trình và mã băm SHA-256 của tệp thực thi; chế độ danh sách cho phép; chặn tên miền qua DNS Proxy cục bộ với 266 mục thuộc 6 nhóm nội dung và hỗ trợ tự phân loại; cưỡng chế SafeSearch; chặn DNS-over-HTTPS và tắt QUIC trên Edge, Chrome; đánh giá chuẩn đạt 96% tỷ lệ chặn và 0% chặn nhầm trang giáo dục                                                                |
| F3 - Ghi nhận và báo cáo       | Lược đồ sự kiện đóng gồm 5 trường do agent gửi; chuẩn hóa tên miền về eTLD+1; báo cáo theo ngày, tuần, top 10 ứng dụng và tên miền; tự động xóa dữ liệu quá 90 ngày; cơ chế xóa toàn bộ dữ liệu của trẻ trên cả máy chủ và máy con                                                                                                                                                                     |
| F4 - Quản lý từ xa             | Mô hình một phụ huynh, nhiều trẻ, nhiều thiết bị; ghép đôi bằng mã 8 ký tự dùng một lần; đẩy lệnh khẩn qua WebSocket với độ trễ dưới 5 giây; ký toàn vẹn chính sách bằng HMAC-SHA256 khóa riêng từng máy; nhật ký kiểm toán lưu đầy đủ giá trị cũ sang mới                                                                                                                                             |
| F5 - Bảo mật và chống lạm dụng | Băm mật khẩu bằng scrypt; xác thực hai lớp TOTP chuẩn RFC 6238 tạo mã QR cục bộ; phiên đăng nhập phía máy chủ với cookie HttpOnly và bảo vệ CSRF; khóa tạm sau 5 lần nhập sai; phân quyền 3 vai trò và chống IDOR tại tầng truy vấn; mã hóa trường nhạy cảm bằng AES-256-GCM; kênh truyền TLS 1.2 trở lên có chốt chứng chỉ SHA-256; token thiết bị 15 phút kèm refresh token xoay vòng lưu bằng DPAPI |
| NT1-NT6 - Minh bạch và an toàn | Biểu tượng khay luôn hiển thị; thu thập tối thiểu dữ liệu; nút gửi yêu cầu xin thêm giờ và báo chặn nhầm kèm phản hồi có lời nhắn; thông báo chặn và trang chặn nêu rõ lý do cùng người đặt luật; trẻ xem cùng báo cáo và nhật ký như phụ huynh; màn hình khóa luôn hiển thị các số khẩn cấp 111, 113, 114, 115 và cho phép truy cập trang giáo dục, chính phủ                                         |

## Cài đặt cho người dùng cuối

Hệ thống đóng gói thành hai bộ cài Windows độc lập không yêu cầu cài đặt Python. Tải bộ cài mới nhất (kèm tệp kiểm tra toàn vẹn `SHA256SUMS.txt`) tại trang [GitHub Releases v1.0.0](https://github.com/LeatuyrBertyk/CS10008-Open_Guard_Kids/releases/tag/v1.0.0).

1. Trên máy tính của phụ huynh, chạy tệp `OGK-PhuHuynh-Setup-1.0.0.exe` trên Windows 10 hoặc 11 bản 64-bit. Ứng dụng tự khởi chạy máy chủ cục bộ, biểu tượng khay và cửa sổ bảng điều khiển. Phụ huynh đăng ký tài khoản, tạo hồ sơ trẻ và tạo mã ghép đôi 8 ký tự kèm địa chỉ máy chủ và dấu vân tay SHA-256.
2. Trên máy tính của trẻ, chạy tệp `OGK-Setup-1.0.0.exe` với quyền quản trị, đọc và xác nhận điều kiện sử dụng để hoàn tất cài đặt dịch vụ Windows `OGKAgent` cùng biểu tượng khay.
3. Trong cửa sổ Ghép đôi OGK tự động mở sau khi cài đặt, nhập địa chỉ máy chủ, mã ghép đôi và dấu vân tay SHA-256, xác nhận điều kiện sử dụng rồi chọn Ghép đôi và Bắt đầu bảo vệ.
4. Để gỡ bỏ, mở Settings, chọn Apps rồi gỡ OGK; trình gỡ sẽ dừng dịch vụ, khôi phục máy chủ DNS gốc và khôi phục ba chính sách trình duyệt về trạng thái ban đầu.

Hướng dẫn chi tiết cho từng hệ điều hành và cấu hình HTTPS xem tại [docs/installation.md](docs/installation.md).

## Chạy nhanh từ mã nguồn

Mọi phụ thuộc Python được quản lý tập trung trong tệp [pyproject.toml](pyproject.toml) (yêu cầu Python 3.11 trở lên).

### 1. Kích hoạt môi trường ảo và khởi chạy máy chủ

```bash
python -m venv .venv

# 0. Kích hoạt môi trường ảo
source .venv/bin/activate # Windows: .venv\Scripts\activate)
pip install -e ".[dev]"

# 1. Khởi chạy máy chủ phát triển tại http://127.0.0.1:8000
python -m uvicorn server.main:app --reload
```

### 2. Mở trình duyệt

Mở trình duyệt, gõ vào đường dẫn tìm kiếm `http://127.0.0.1:8000/`, đăng ký tài khoản phụ huynh, tạo hồ sơ trẻ và tạo mã ghép đôi

### 3. Ghép đôi thiết bị bằng GUI hoặc terminal

```bash
python -m agent.enroll_gui # hoặc: python -m agent.enroll --code <MA_GHEP_DOI>
```

### 4. Khởi chạy agent ở chế độ phát triển

```bash
python -m agent.main --dev
```

Để khởi tạo nhanh tài khoản quản trị và tài khoản phụ huynh mẫu với mật khẩu sinh ngẫu nhiên một lần, sử dụng lệnh sau:

```bash
python -m server.db.init_db
```

> Lưu ý khi chạy thử nghiệm vào buổi tối: chính sách mặc định cho nhóm 6-11 tuổi áp dụng giờ ngủ từ 21:30 đến 06:00. Agent khởi động trong khung giờ này sẽ kích hoạt màn hình khóa ngay lập tức. Hãy điều chỉnh hoặc tạm tắt giờ ngủ trong trang Sửa luật trước khi khởi chạy agent trên máy phát triển.

Để biên dịch hai bộ cài Windows (`dist/OGK-Setup-1.0.0.exe` và `dist/OGK-PhuHuynh-Setup-1.0.0.exe`, yêu cầu Inno Setup 6.3 trở lên và gói tùy chọn `packaging`):

```powershell
pip install -e ".[packaging]"
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target all
```

## Kiểm thử và kiểm tra chất lượng mã

Bộ kiểm thử tự động gồm 964 kịch bản kiểm tra đơn vị, tích hợp, hồi quy và đầu cuối với máy chủ Uvicorn thật.

```bash
# Chạy toàn bộ bộ kiểm thử (server và agent)
python -m pytest -q

# Chạy riêng kiểm thử agent hoặc kiểm thử hồi quy
python -m pytest tests/agent
python -m pytest tests/agent/regression tests/server/regression

# Đánh giá bộ lọc nội dung web F2 trên tập 70 tên miền chuẩn
python scripts/eval_f2.py

# Kiểm tra phong cách mã và định dạng theo chuẩn Ruff (độ dài dòng tối đa 110)
ruff check . && ruff format --check .
```

## Danh mục tài liệu kỹ thuật

| Tài liệu                                         | Nội dung chính                                                                                               |
| ------------------------------------------------ | ------------------------------------------------------------------------------------------------------------ |
| [docs/architecture.md](docs/architecture.md)     | Kiến trúc tổng thể, phân tách đặc quyền, công nghệ và cơ chế mạng, bảo mật, hệ điều hành                     |
| [docs/installation.md](docs/installation.md)     | Hướng dẫn cài đặt bộ cài người dùng cuối, triển khai máy chủ HTTPS, môi trường phát triển và khắc phục sự cố |
| [docs/usage.md](docs/usage.md)                   | Hướng dẫn vận hành đầy đủ cho phụ huynh và trẻ em                                                            |
| [docs/api.md](docs/api.md)                       | Đặc tả giao diện REST, kênh WebSocket và giao diện cục bộ giữa khay với dịch vụ                              |
| [docs/security.md](docs/security.md)             | Phân tích bảo mật F5, cơ chế phòng thủ chống vượt rào, bảo vệ an toàn NT6 và các hạn chế còn tồn tại         |
| [docs/PRIVACY.md](docs/PRIVACY.md)               | Ma trận trường dữ liệu lưu trữ, mục đích, mã hóa, thời hạn lưu giữ và quyền truy cập                         |
| [docs/CLASSIFICATION.md](docs/CLASSIFICATION.md) | Bảng phân loại 266 mục tên miền, ứng dụng và máy chủ DNS-over-HTTPS                                          |
| [docs/LEGAL_USE.md](docs/LEGAL_USE.md)           | Căn cứ pháp lý, phạm vi sử dụng hợp pháp và cơ chế kỹ thuật chống lạm dụng                                   |
| [docs/TEST_PLAN.md](docs/TEST_PLAN.md)           | Kế hoạch kiểm thử, ma trận đối chiếu yêu cầu và kết quả đo nghiệm thu                                        |
| [report/report.md](report/report.md)             | Báo cáo học thuật đầy đủ của đồ án cuối kỳ môn Mạng máy tính                                                 |

## Cấu trúc mã nguồn

Toàn bộ mã nguồn dự án được tổ chức thành các phân hệ tách biệt theo vai trò.

```text
CS10008-Open_Guard_Kids/
├── pyproject.toml                        # Cấu hình dự án, phụ thuộc PEP 621, pytest và ruff
├── conftest.py                           # Thiết lập môi trường kiểm thử dùng chung
├── README.md                             # Tổng quan dự án và hướng dẫn chạy nhanh
│
├── server/                               # OGK Server (FastAPI + SQLite WAL + Dashboard web)
│   ├── main.py                           # Điểm vào FastAPI, WebSocket, header bảo mật và tác vụ nền
│   ├── auth.py                           # scrypt, phiên phía máy chủ, cookie HttpOnly và CSRF
│   ├── permissions.py                    # Phân quyền 3 vai trò và chống IDOR tại tầng truy vấn
│   ├── crypto_fields.py                  # Kiểu cột mã hóa AES-256-GCM cho SQLAlchemy
│   ├── totp.py                           # Xác thực hai lớp TOTP (RFC 6238) và tạo mã QR cục bộ
│   ├── tls.py, certs.py                  # Cấu hình TLS 1.2+ và quản lý chứng chỉ tự ký
│   ├── rate_limiter.py                   # Giới hạn tần suất truy cập theo thiết bị và IP
│   ├── db/                               # Mô hình 12 bảng SQLite, khởi tạo và nâng cấp lược đồ
│   ├── routers/                          # Nhóm API REST (auth, children, devices, policies, events, requests, reports, audit, tasks)
│   ├── services/                         # Nghiệp vụ lõi (chính sách, báo cáo, nhiệm vụ, dọn 90 ngày, WebSocket)
│   ├── templates/                        # Mẫu giao diện HTML Jinja2 (dashboard phụ huynh và trang /me)
│   └── static/                           # Tài nguyên CSS, JavaScript thuần và biểu tượng SVG cục bộ
│
├── agent/                                # OGK Agent chạy trên máy của trẻ (Windows Service + Khay)
│   ├── service.py, main.py               # Lõi dịch vụ Session 0, vòng giám sát khay và điểm vào CLI
│   ├── clock.py, screentime.py           # Đồng hồ tin cậy, đếm thời gian hiệu dụng và lịch 7x48
│   ├── lock_state.py, remote_lock.py     # Máy trạng thái khóa nhiều nguồn và lệnh khóa từ xa
│   ├── app_controller.py, app_hashes.py  # Kiểm soát ứng dụng theo tên, SHA-256, allowlist và ngân sách
│   ├── dns_proxy.py, dns_setup.py        # DNS Proxy cục bộ 9 tầng (SafeSearch, chặn DoH, TTL ngắn)
│   ├── conn_reset.py, browser_policy.py  # Ngắt kết nối TCP đang mở và tắt QUIC/DoH trên Edge, Chrome
│   ├── block_page.py                     # Trang thông báo chặn HTTP cục bộ tại 127.0.0.2:80
│   ├── tray_ui.py, tray_identity.py      # Giao diện khay 6 tab, màn hình khóa NT6 và xác thực PID
│   ├── client.py, ws_client.py           # Giao tiếp HTTPS/WSS chốt chứng chỉ SHA-256 và nhịp tim
│   ├── local_cache.py, events.py         # Bộ đệm SQLite ngoại tuyến, hàng đợi sự kiện và luật đã ký
│   ├── enroll.py, enroll_gui.py          # Luồng ghép đôi thiết bị bằng giao diện đồ họa và CLI
│   └── installer.py, uninstaller.py      # Thiết lập dịch vụ, ACL ProgramData và gỡ sạch
│
├── parent_app/                           # Ứng dụng độc lập OGK Phụ huynh (máy chủ hai cổng + khay)
│   ├── main.py, runner.py                # Khởi chạy đồng thời cổng LAN HTTPS (:8000) và loopback (:8765)
│   ├── tray.py                           # Biểu tượng khay phụ huynh và thông báo yêu cầu thời gian thực
│   └── info_window.py, recovery_dialog.py # Cửa sổ ghép máy và tắt 2FA cục bộ khi mất điện thoại
│
├── shared/                               # Thư viện dùng chung giữa server, agent và parent_app
│   ├── classification.py                 # 266 mục phân loại nội dung (208 tên miền, 46 ứng dụng, 12 DoH)
│   ├── allowlist.py                      # Danh sách miễn chặn khẩn cấp NT6 và thành phần hệ thống
│   ├── schedule.py                       # Xử lý ma trận lịch tuần 7x48, giờ ngủ và hạn mức ngày
│   ├── policy_integrity.py               # Dẫn xuất khóa riêng từng máy và ký/xác minh HMAC-SHA256
│   ├── domains.py                        # Chuẩn hóa tên miền đăng ký eTLD+1
│   └── dpapi.py, secrets_store.py        # Bảo vệ khóa bí mật và token bằng Windows DPAPI
│
├── packaging/                            # Đóng gói PyInstaller (*.spec), Inno Setup (*.iss) và build_windows.ps1
├── scripts/                              # Tiện ích đánh giá F2, sinh chứng chỉ tự ký và đặt lại TOTP
├── tests/                                # 97 tệp kiểm thử (964 kịch bản: server, agent, E2E và regression)
├── docs/                                 # 9 tài liệu kỹ thuật, sơ đồ kiến trúc và tập tên miền kiểm thử F2
└── report/                               # Báo cáo học thuật đầy đủ (report.md, report.pdf và 6 sơ đồ assets/)
```

Các mô-đun cốt lõi trong thư mục `agent/` được phân nhóm theo chức năng như sau:

| Nhiệm vụ                           | Các mô-đun trong `agent/`                                                                                                        |
| ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------- |
| Khởi động, dịch vụ và cấu hình     | `main`, `service`, `config`, `paths`, `logs`                                                                                     |
| Quản lý thời gian và khóa máy      | `clock`, `screentime`, `activity`, `browser_site`, `lock_state`, `remote_lock`                                                   |
| Lọc ứng dụng và lọc web            | `app_controller`, `app_hashes`, `dns_proxy`, `dns_setup`, `conn_reset`, `browser_policy`, `block_page`, `call_apps`, `signature` |
| Đồng bộ với máy chủ                | `client`, `heartbeat`, `ws_client`, `net_watch`, `events`, `local_cache`                                                         |
| Giao diện khay và giao tiếp nội bộ | `tray_ui`, `tray_identity`, `local_server`, `notifications`                                                                      |
| Ghép đôi, cài đặt và gỡ bỏ         | `enroll`, `enroll_gui`, `installer`, `uninstaller`, `privileges`                                                                 |

## Biến môi trường

| Biến môi trường                                            | Giá trị mặc định                         | Mô tả                                                                                 |
| ---------------------------------------------------------- | ---------------------------------------- | ------------------------------------------------------------------------------------- |
| `OGK_SERVER_HOST` / `OGK_SERVER_PORT`                      | `127.0.0.1` / `8000`                     | Địa chỉ lắng nghe và cổng dịch vụ của máy chủ (`0.0.0.0` để phục vụ mạng nội bộ)      |
| `OGK_USE_HTTPS`                                            | `false`                                  | Bật HTTPS với TLS 1.2 trở lên                                                         |
| `OGK_SSL_CERT` / `OGK_SSL_KEY`                             | `certs/cert.pem`, `certs/key.pem`        | Đường dẫn tệp chứng chỉ và khóa riêng TLS                                             |
| `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY` | Tự sinh vào `.secrets/` (bọc DPAPI)      | Khóa ký JWT thiết bị, khóa mã hóa AES-256-GCM và khóa chủ ký chính sách               |
| `OGK_ADMIN_USERNAME` / `OGK_ADMIN_PASSWORD`                | `admin` / ngẫu nhiên                     | Tài khoản quản trị do `server.db.init_db` tạo lần đầu                                 |
| `OGK_DB_PATH`                                              | `server/ogk.db`                          | Đường dẫn tệp cơ sở dữ liệu SQLite                                                    |
| `OGK_ENV`                                                  | `development`                            | Giá trị `production` tắt `/docs`, tắt tải lại tự động và bắt buộc dùng HTTPS          |
| `OGK_TLS_EXTERNAL` / `OGK_ALLOW_INSECURE_HTTP`             | `false`                                  | Cho phép production chạy sau proxy ngược có TLS hoặc chạy HTTP trong phòng thí nghiệm |
| `OGK_TRUST_PROXY`                                          | `false`                                  | Chỉ tin tiêu đề `X-Forwarded-For` khi triển khai sau proxy ngược tin cậy              |
| `OGK_TZ_OFFSET_MINUTES`                                    | Theo múi giờ máy chủ                     | Độ lệch múi giờ gia đình so với UTC tính bằng phút (Việt Nam là `420`)                |
| `OGK_AGENT_DATA_DIR`                                       | `agent/` (dev) hoặc `C:\ProgramData\OGK` | Thư mục dữ liệu cục bộ của agent                                                      |
| `OGK_PARENT_DATA_DIR`                                      | `%LOCALAPPDATA%\OGK-PhuHuynh`            | Thư mục dữ liệu của ứng dụng OGK Phụ huynh                                            |
| `OGK_PARENT_LOCAL_PORT`                                    | `8765`                                   | Cổng loopback phục vụ cửa sổ ứng dụng trên máy phụ huynh                              |
| `OGK_REGISTER_LOCAL_ONLY`                                  | `false` (`true` ở ứng dụng phụ huynh)    | Giới hạn thao tác đăng ký tài khoản phụ huynh chỉ từ máy chủ                          |
| `OGK_PUBLIC_URL`                                           | Tự phát hiện `https://<IP_LAN>:<cổng>`   | Địa chỉ kết nối hiển thị khi ghép đôi thiết bị của trẻ                                |
| `OGK_PARENT_OPEN_WINDOW`                                   | `1`                                      | Đặt `0` để ứng dụng OGK Phụ huynh chạy nền mà không tự mở cửa sổ                      |
| `OGK_DNS_UPSTREAM`                                         | Tự đọc DNS gốc của card mạng             | Máy chủ DNS chuyển tiếp khi sử dụng phương thức cài đặt thủ công                      |

## Giấy phép

Dự án được phát hành theo giấy phép MIT (xem toàn văn tại [LICENSE](LICENSE)), phục vụ mục đích học tập và nghiên cứu môn Mạng máy tính (CS10008).
