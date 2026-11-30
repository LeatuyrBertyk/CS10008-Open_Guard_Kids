# OGK Parental Control

**Công cụ đồng hành, không phải phần mềm theo dõi lén.** Đồ án cuối kỳ môn Mạng máy tính (CS10008).

> ⚠️ **Phạm vi sử dụng hợp pháp:** chỉ dành cho phụ huynh/người giám hộ, cài trên máy của chính trẻ, **có thông báo cho trẻ**. Không có chế độ ẩn: nếu không hiển thị được biểu tượng khay, agent tự dừng. Xem [docs/LEGAL_USE.md](docs/LEGAL_USE.md).

## Tính năng theo yêu cầu

| Yêu cầu | Đã làm |
|---|---|
| **F1 Thời gian** | Hạn mức ngày thường/cuối tuần; giờ ngủ; lịch tuần 7×48 ô (30 phút); cảnh báo trước 10/5/1 phút; 60 giây ân hạn; chỉ đếm khi trẻ thực sự dùng máy; phát hiện lùi đồng hồ |
| **F2 Chặn** | Ứng dụng (tên + SHA-256 của file .exe); tên miền qua DNS proxy cục bộ (266 mục phân loại thành 6 nhóm); SafeSearch; chặn DNS-over-HTTPS. `scripts/eval_f2.py`: **96%** bị chặn, **0** chặn nhầm trang giáo dục |
| **F3 Dữ liệu** | Lược đồ sự kiện đóng 5 trường; chỉ lưu eTLD+1; báo cáo ngày, tuần, top 10; tự xóa sau 90 ngày; nút "Xóa toàn bộ dữ liệu của con tôi" (server + máy) |
| **F4 Quản lý** | Dashboard nhiều trẻ × nhiều máy; ghép đôi bằng mã một lần; lệnh khẩn qua WebSocket < 5 giây; policy ký HMAC riêng từng máy; nhật ký cũ → mới |
| **F5 Bảo mật** | scrypt; phiên phía server với cookie HttpOnly + CSRF; khóa tài khoản sau 5 lần sai; vai trò child-view chỉ đọc; chống IDOR; AES-256-GCM cho trường nhạy cảm; TLS 1.2+ và chốt chứng chỉ; token thiết bị 15 phút + refresh xoay vòng; bí mật lưu bằng DPAPI; không chế độ ẩn |
| **NT1–NT6** | Khay luôn hiện; tối thiểu dữ liệu; nút "Xin thêm giờ" / "Con nghĩ bị chặn nhầm"; popup ghi lý do và người đặt luật; trẻ xem cùng báo cáo và nhật ký; số 111/113/114/115 luôn hiện |

## Chạy nhanh (demo trên 1 máy)

```bash
conda env create -f environment.yml && conda activate computer_network

python -m uvicorn server.main:app --reload     # 1. server: http://127.0.0.1:8000
# 2. Mở trình duyệt → Đăng ký → Thêm hồ sơ trẻ → Xem chi tiết → "Tạo mã ghép đôi"
python -m agent.enroll --code <MÃ>             # 3. ghép đôi (đọc điều kiện, gõ y)
python -m agent.main --dev                     # 4. agent + biểu tượng khay 🛡️
```

Hoặc dùng `python -m server.db.init_db` để tạo sẵn admin và phụ huynh demo (mật khẩu sinh ngẫu nhiên, chỉ in ra một lần).

Cài thật (HTTPS, chốt chứng chỉ, Windows Service, lọc DNS): xem [docs/installation.md](docs/installation.md).

## Kiểm thử

```bash
python -m pytest -q          # server + agent: unit, e2e với uvicorn thật, F1–F5
python scripts/eval_f2.py    # tiêu chí chặn F2
```

## Tài liệu

| Tệp | Nội dung |
|---|---|
| [docs/installation.md](docs/installation.md) | Cài đặt server, agent, service, DNS, HTTPS + `--pin` |
| [docs/usage.md](docs/usage.md) | Hướng dẫn cho phụ huynh và cho trẻ |
| [docs/architecture.md](docs/architecture.md) | Kiến trúc, luồng, module, ánh xạ nguyên tắc |
| [docs/api.md](docs/api.md) | REST, WebSocket, API cục bộ |
| [docs/security.md](docs/security.md) | Biện pháp bảo mật, chống bypass, hạn chế còn lại |
| [docs/PRIVACY.md](docs/PRIVACY.md) | Trường dữ liệu ↔ mục đích ↔ thời hạn ↔ ai thấy |
| [docs/CLASSIFICATION.md](docs/CLASSIFICATION.md) | Bảng phân loại nội dung (sinh tự động) |
| [docs/LEGAL_USE.md](docs/LEGAL_USE.md) | Phạm vi sử dụng hợp pháp, cơ chế chống lạm dụng |

## Cấu trúc

```
shared/    hằng số, lược đồ, phân loại, lịch 7×48, ký policy, DPAPI, kho bí mật
server/    FastAPI: routers/, services/, db/, templates/ + static/ (dashboard), tests/
agent/     service, screentime, app_controller, dns_proxy, heartbeat, ws_client,
           local_server, tray_ui, enroll, tests/
scripts/   run_server, init_db, gen_cert, install/uninstall_service, set_dns, eval_f2
docs/      tài liệu + testdata/ (danh sách kiểm thử F2, chỉ dùng tên miền .example)
```

## Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `OGK_SERVER_HOST` / `OGK_SERVER_PORT` | 127.0.0.1 / 8000 | Địa chỉ server (`0.0.0.0` để mở cho LAN) |
| `OGK_USE_HTTPS`, `OGK_SSL_CERT`, `OGK_SSL_KEY` | false, `certs/*.pem` | HTTPS (TLS ≥ 1.2) |
| `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY` | tự sinh vào `.secrets/` (DPAPI) | Khóa JWT, AES-GCM, ký policy |
| `OGK_ADMIN_USERNAME` / `OGK_ADMIN_PASSWORD` | admin / *ngẫu nhiên* | Tài khoản admin do `init_db` tạo |
| `OGK_DB_PATH` | `server/ogk.db` | Tệp SQLite |
| `OGK_ENV` | development | `production` tắt `/docs` và auto-reload |
| `OGK_AGENT_DATA_DIR` | `agent/` (dev), `C:\ProgramData\OGK` (service) | Thư mục dữ liệu agent |
| `OGK_DNS_UPSTREAM` | DNS gốc của mạng | Upstream cho DNS proxy (`set_dns.bat` tự đặt) |

## License

Chỉ dùng cho mục đích học tập.
