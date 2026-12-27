# OGK Parental Control

**Công cụ đồng hành, không phải phần mềm theo dõi lén.** Đồ án cuối kỳ môn Mạng máy tính (CS10008).

> ⚠️ **Phạm vi sử dụng hợp pháp:** chỉ dành cho phụ huynh/người giám hộ, cài trên máy của chính trẻ, **có thông báo cho trẻ**. Không có chế độ ẩn: nếu không hiển thị được biểu tượng khay, agent tự dừng. Xem [docs/LEGAL_USE.md](docs/LEGAL_USE.md).

## Tính năng theo yêu cầu

| Yêu cầu | Đã làm |
|---|---|
| **F1 Thời gian** | Hạn mức ngày thường/cuối tuần; giờ ngủ; lịch tuần 7×48 ô (30 phút); cảnh báo trước 10/5/1 phút; 60 giây ân hạn; chỉ đếm khi trẻ thực sự dùng máy; đồng hồ tin cậy (giờ server + múi giờ gia đình, chống lùi giờ/đổi múi giờ); **ngân sách theo nhóm**, tính cả ứng dụng lẫn trang web (vd trò chơi 45 phút, học tập không trừ giờ); **nhiệm vụ thưởng giờ** |
| **F2 Chặn** | Ứng dụng: danh sách chặn **và chế độ danh sách cho phép** (tên + SHA-256 của file .exe; tên hệ thống chỉ được miễn khi nằm trong thư mục Windows); tên miền qua DNS proxy cục bộ (266 mục phân loại thành 6 nhóm, bố mẹ xếp thêm được trang khác vào nhóm); SafeSearch; chặn DNS-over-HTTPS. `scripts/eval_f2.py`: **96%** bị chặn, **0** chặn nhầm trang giáo dục |
| **F3 Dữ liệu** | Lược đồ sự kiện đóng 5 trường; chỉ lưu eTLD+1; báo cáo ngày, tuần, top 10; tự xóa sau 90 ngày; nút "Xóa toàn bộ dữ liệu của con tôi" (server + máy) |
| **F4 Quản lý** | Dashboard nhiều trẻ × nhiều máy; ghép đôi bằng mã một lần; lệnh khẩn qua WebSocket < 5 giây; policy ký HMAC riêng từng máy; nhật ký cũ → mới |
| **F5 Bảo mật** | scrypt; **TOTP hai lớp**; phiên phía server với cookie HttpOnly + CSRF; khóa tài khoản sau 5 lần sai; vai trò child-view chỉ đọc; chống IDOR; AES-256-GCM cho trường nhạy cảm; TLS 1.2+ và chốt chứng chỉ; token thiết bị 15 phút + refresh xoay vòng; bí mật lưu bằng DPAPI; không chế độ ẩn |
| **NT1–NT6** | Khay luôn hiện; tối thiểu dữ liệu; nút "Xin thêm giờ" / "Con nghĩ bị chặn nhầm"; popup và **trang chặn** ghi lý do và người đặt luật; trẻ xem cùng báo cáo và nhật ký; số 111/113/114/115 luôn hiện |

## Cài đặt (người dùng)

1. **Máy phụ huynh:** chạy **OGK-PhuHuynh-Setup-1.0.0.exe** (Windows 10/11, không cần Python). Ứng dụng gồm server, biểu tượng khiên xanh lá ở khay và cửa sổ bảng điều khiển. Đăng ký → Thêm hồ sơ trẻ → "+ Tạo mã ghép đôi máy mới" (hiện sẵn địa chỉ + SHA-256 để chép). Con gửi yêu cầu thì có thông báo ngay. Máy không phải Windows: chạy server bằng lệnh ([docs/installation.md §3](docs/installation.md#3-server)).
2. **Máy của trẻ:** chạy **OGK-Setup-1.0.0.exe** (Windows 10/11, không cần Python) → đọc điều kiện sử dụng → Cài đặt.
3. Cửa sổ **Ghép đôi OGK** mở ra: nhập địa chỉ server, mã ghép đôi và dấu vân tay SHA-256 (chép từ OGK Phụ huynh → **Ghép máy của con**) → **Ghép đôi** → **Bắt đầu bảo vệ**. Biểu tượng 🛡️ hiện ở khay, lọc web tự bật.
4. Gỡ: Settings → Apps → OGK → Uninstall (DNS được trả về như cũ).

## Chạy nhanh từ mã nguồn (demo trên 1 máy, dành cho nhóm phát triển)

```bash
conda env create -f environment.yml && conda activate computer_network

python -m uvicorn server.main:app --reload     # 1. server: http://127.0.0.1:8000
# 2. Mở trình duyệt → Đăng ký → Thêm hồ sơ trẻ → Xem chi tiết → "Tạo mã ghép đôi"
python -m agent.enroll_gui                     # 3. ghép đôi: nhập mã, tích đồng ý (hoặc scripts\enroll_gui.bat)
python -m agent.main --dev                     # 4. agent + biểu tượng khay 🛡️ (hoặc nút "Chạy thử agent" ở bước 3)
```

Bước 3 cũng làm được bằng dòng lệnh: `python -m agent.enroll --code <MÃ>` (đọc điều kiện, gõ `y`).

> **Lưu ý khi thử buổi tối:** chính sách mặc định cho trẻ 6–11 tuổi có **giờ ngủ 21:30–06:00**. Agent vừa chạy trong khung giờ này sẽ **khóa máy ngay** và đóng các ứng dụng đang mở. Trước khi chạy agent, vào **Sửa luật** để đổi hoặc bỏ giờ ngủ (và đặt hạn mức đủ lớn). Khi demo trên một máy, server OGK và terminal chứa nó được giữ lại, nhưng các ứng dụng khác (trình duyệt, VS Code nếu không chứa server/agent...) vẫn bị đóng. Hãy lưu bài trước khi thử.

Hoặc dùng `python -m server.db.init_db` để tạo sẵn admin và phụ huynh demo (mật khẩu sinh ngẫu nhiên, chỉ in ra một lần).

Cài thật (HTTPS, chốt chứng chỉ, OGK-Setup.exe): xem [docs/installation.md](docs/installation.md).

Build bộ cài: `powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 [-Target child|parent]` → `dist\OGK-Setup-<phiên bản>.exe` (máy của trẻ) và `dist\OGK-PhuHuynh-Setup-<phiên bản>.exe` (máy bố mẹ). Cần Inno Setup 6.3+.

## Kiểm thử

```bash
python -m pytest -q          # tests/server + tests/agent: unit, e2e với uvicorn thật, F1–F5
python -m pytest tests/agent # chỉ test agent
python -m pytest tests/agent/regression tests/server/regression   # chỉ test hồi quy
python scripts/eval_f2.py    # tiêu chí chặn F2
ruff check . && ruff format --check .   # kiểm tra định dạng mã (PEP 8, dòng ≤ 110)
```

## Tài liệu

| Tệp | Nội dung |
|---|---|
| [docs/installation.md](docs/installation.md) | Cài đặt server, OGK-Setup.exe, ghép đôi, HTTPS + chốt chứng chỉ, build bộ cài |
| [docs/usage.md](docs/usage.md) | Hướng dẫn cho phụ huynh và cho trẻ |
| [docs/architecture.md](docs/architecture.md) | **Tài liệu tổng của dự án:** giải pháp (kiến trúc, luồng, nguyên tắc), công nghệ, kĩ thuật mạng/bảo mật/hệ điều hành |
| [docs/api.md](docs/api.md) | REST, WebSocket, API cục bộ |
| [docs/security.md](docs/security.md) | Biện pháp bảo mật, chống bypass, hạn chế còn lại |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Trường dữ liệu ↔ mục đích ↔ thời hạn ↔ ai thấy |
| [docs/CLASSIFICATION.md](docs/CLASSIFICATION.md) | Bảng phân loại nội dung (sinh tự động) |
| [docs/LEGAL_USE.md](docs/LEGAL_USE.md) | Phạm vi sử dụng hợp pháp, cơ chế chống lạm dụng |
| [docs/TEST_PLAN.md](docs/TEST_PLAN.md) | Kế hoạch kiểm thử, đối chiếu từng yêu cầu của đề bài |

## Cấu trúc

```
agent/        OGK Agent, chạy trên máy của trẻ
server/       OGK Server (FastAPI + SQLite) và dashboard web
  routers/      API theo nhóm: auth, children, devices, policies, events, requests, reports, audit, tasks
  services/     nghiệp vụ: luật, sự kiện, báo cáo, yêu cầu hết hạn, dọn dữ liệu, WebSocket
  db/           bảng dữ liệu, khởi tạo và nâng cấp lược đồ
  templates/    trang Jinja2          static/  CSS, JS, biểu tượng SVG
parent_app/   ứng dụng OGK Phụ huynh: chạy server, biểu tượng khay, cửa sổ ghép máy
shared/       dùng chung: hằng số, phân loại nội dung, lịch 7×48, ký luật, kho khóa bí mật
packaging/    đóng gói: PyInstaller (*.spec), Inno Setup (*.iss), build_windows.ps1
scripts/      công cụ khi phát triển: chạy server/agent, tạo chứng chỉ, đo F2, khôi phục TOTP
tests/        agent/ và server/ theo tính năng; regression/ trong mỗi thư mục: test hồi quy theo đợt dò lỗi
docs/         tài liệu; testdata/ là danh sách kiểm F2 (tên miền .example)
```

Các module của agent theo nhiệm vụ:

| Nhiệm vụ | Module trong `agent/` |
|---|---|
| Khởi động, Windows Service | `main`, `service`, `config`, `paths`, `logs` |
| Đếm giờ, khóa máy (F1) | `clock`, `screentime`, `activity`, `lock_state`, `remote_lock` |
| Chặn ứng dụng, chặn web (F2) | `app_controller`, `app_hashes`, `dns_proxy`, `dns_setup`, `conn_reset`, `browser_policy`, `block_page`, `call_apps`, `signature` |
| Liên lạc với server (F3, F4) | `client`, `heartbeat`, `ws_client`, `net_watch`, `events`, `local_cache` |
| Khay của trẻ | `tray_ui`, `tray_identity`, `local_server`, `notifications` |
| Ghép máy, cài, gỡ | `enroll`, `enroll_gui`, `installer`, `uninstaller`, `privileges` |

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `OGK_SERVER_HOST` / `OGK_SERVER_PORT` | 127.0.0.1 / 8000 | Địa chỉ server (`0.0.0.0` để mở cho LAN) |
| `OGK_USE_HTTPS`, `OGK_SSL_CERT`, `OGK_SSL_KEY` | false, `certs/*.pem` | HTTPS (TLS ≥ 1.2) |
| `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY` | tự sinh vào `.secrets/` (DPAPI) | Khóa JWT, AES-GCM, ký policy |
| `OGK_ADMIN_USERNAME` / `OGK_ADMIN_PASSWORD` | admin / *ngẫu nhiên* | Tài khoản admin do `init_db` tạo |
| `OGK_DB_PATH` | `server/ogk.db` | Tệp SQLite |
| `OGK_ENV` | development | `production` tắt `/docs` và auto-reload; **bắt buộc HTTPS** (từ chối khởi động nếu không) |
| `OGK_TLS_EXTERNAL` / `OGK_ALLOW_INSECURE_HTTP` | false | Production sau reverse proxy có TLS / cho phép HTTP trần trong lab |
| `OGK_TZ_OFFSET_MINUTES` | múi giờ của máy server | Độ lệch giờ so với UTC (Việt Nam: `420`), dùng để tính "hôm nay" cho phút được cộng thêm |
| `OGK_AGENT_DATA_DIR` | `agent/` (dev), `C:\ProgramData\OGK` (bản cài) | Thư mục dữ liệu agent |
| `OGK_PARENT_DATA_DIR` | `%LOCALAPPDATA%\OGK-PhuHuynh` | Thư mục dữ liệu của ứng dụng OGK Phụ huynh |
| `OGK_PARENT_LOCAL_PORT` | 8765 | Cổng loopback (chỉ 127.0.0.1) cho cửa sổ app của OGK Phụ huynh |
| `OGK_REGISTER_LOCAL_ONLY` | false (ứng dụng OGK Phụ huynh: true) | Chỉ cho đăng ký tài khoản phụ huynh từ chính máy chạy server |
| `OGK_PUBLIC_URL` | — | Địa chỉ máy con dùng để kết nối, hiện ở ô ghép đôi trên web và cửa sổ khay **Ghép máy của con** (mặc định tự dò `https://<IP LAN>:<cổng>`) |
| `OGK_PARENT_OPEN_WINDOW` | 1 | `0`: OGK Phụ huynh khởi động nền, không tự mở cửa sổ bảng điều khiển |
| `OGK_DNS_UPSTREAM` | DNS gốc của mạng | Upstream cho DNS proxy (bản cài tự xác định; dùng cho cách cài cũ bằng `set_dns.bat`) |

## License

Chỉ dùng cho mục đích học tập.
