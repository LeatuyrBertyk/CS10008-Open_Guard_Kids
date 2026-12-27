# OGK: giải pháp, công nghệ và kĩ thuật

OGK là phần mềm giúp gia đình quản lý thời gian và nội dung dùng máy tính của trẻ, làm cho đồ án cuối kỳ môn Mạng máy tính (CS10008). Tài liệu này trả lời ba câu hỏi:

1. **Giải pháp:** OGK giải quyết bài toán bằng cách nào.
2. **Công nghệ:** dùng những gì, và vì sao.
3. **Kĩ thuật:** các kĩ thuật mạng, bảo mật và hệ điều hành cụ thể đứng sau từng tính năng.

Cài đặt: [installation.md](installation.md). Cách dùng: [usage.md](usage.md). API: [api.md](api.md). Bảo mật: [security.md](security.md). Dữ liệu cá nhân: [PRIVACY.md](PRIVACY.md).

---

## Phần 1. Giải pháp

### 1.1 Bài toán

Đề bài yêu cầu quản lý **thời gian** (F1), **chặn** ứng dụng và trang web (F2), **dữ liệu** báo cáo (F3), **quản lý từ xa** (F4) và **bảo mật** (F5). Sáu nguyên tắc NT1–NT6 đặt ra: phần mềm phải minh bạch, thu thập tối thiểu, luôn nói lý do, cho trẻ tiếng nói, hai chiều và an toàn.

Khó nhất là làm cả hai vế cùng lúc: **đủ chặt** để trẻ 6–15 tuổi không vượt qua dễ dàng, nhưng **không thành phần mềm theo dõi lén**.

### 1.2 Hướng giải quyết

OGK là một **hệ thống khách–chủ chạy hoàn toàn trong mạng gia đình**:

- **Máy chủ nằm trong app của bố mẹ** ("OGK Phụ huynh" trên máy Windows của bố mẹ). Dữ liệu không rời khỏi nhà, không có dịch vụ đám mây hay bên thứ ba.
- **Agent trên máy của con** chạy như Windows Service. Nó tự thực thi luật ngay cả khi mất mạng, nhờ luật đã ký lưu tại máy.
- **Luật do server ký, agent chỉ thi hành.** Trẻ sửa tệp cấu hình thì chữ ký sai và luật bị từ chối.
- **Mọi lần chặn đều có lý do và đường phản hồi.** Trẻ thấy cái gì bị chặn, vì sao, ai đặt luật. Trẻ có nút "Xin thêm giờ" và "Con nghĩ bị chặn nhầm", và bố mẹ trả lời trên dashboard.
- **Không có gì chạy ẩn.** Biểu tượng khay luôn hiện; nếu không hiện được, agent tự dừng.

```
 Máy của con (Windows)                                   Máy của bố mẹ (OGK Phụ huynh)
┌──────────────────────────────────────────┐          ┌────────────────────────────────────┐
│ Windows Service OGKAgent (LocalSystem)   │  HTTPS   │ OGK Server (FastAPI + SQLite)       │
│  ├ screentime   đếm giờ, hạn mức, lịch   │  REST    │  ├ /api/*  REST (JSON)              │
│  ├ app_controller  chặn ứng dụng         │ ───────► │  ├ /ws/agent/{id}  WebSocket        │
│  ├ dns_proxy  127.0.0.1:53 (UDP + TCP)   │ heartbeat│  ├ dashboard web (Jinja2 + JS)      │
│  ├ heartbeat 60 giây + sự kiện theo lô   │  60s     │  ├ dọn dữ liệu sau 90 ngày          │
│  ├ ws_client  ◄── lệnh khẩn < 5 giây ─── │ ◄─────── │  └ nhật ký thay đổi (cũ → mới)      │
│  ├ local_cache.db  luật đã ký, sự kiện   │  WSS     │                                     │
│  └ API cục bộ 127.0.0.1:9999 (có token)  │          │ Cổng 8000 HTTPS: điện thoại trong   │
│          ▲ HTTP cục bộ + token           │          │   LAN, máy con                      │
│ Khay (phiên người dùng của con, Tk)      │          │ Cổng 8765 HTTP 127.0.0.1: cửa sổ    │
│  khiên xanh · popup lý do · màn khóa     │          │   app của bố mẹ                     │
│  · xin thêm giờ · báo chặn nhầm · 6 tab  │          │ Khay + thông báo + cửa sổ ghép máy  │
└──────────────────────────────────────────┘          └────────────────────────────────────┘
```

### 1.3 Thành phần

| Thành phần | Chạy ở đâu | Vai trò |
|---|---|---|
| **OGK Phụ huynh** (`parent_app/`) | Máy Windows của bố mẹ, một tiến trình | Chạy server ở hai cổng (`https://0.0.0.0:8000` cho LAN, `http://127.0.0.1:8765` cho cửa sổ app). Có khay, thông báo khi con gửi yêu cầu và cửa sổ "Ghép máy của con". Mở dashboard bằng Edge `--app` |
| **Server** (`server/`) | Trong OGK Phụ huynh, hoặc chạy riêng bằng `uvicorn` | REST API, WebSocket, dashboard web cho bố mẹ, trang `/me` cho con, ký luật, lưu báo cáo, nhật ký thay đổi |
| **Agent** (`agent/`) | Máy của con: Windows Service `OGKAgent` | Đếm giờ, khóa máy, chặn ứng dụng, lọc DNS, gửi heartbeat/sự kiện, nhận lệnh khẩn |
| **Khay** (`agent/tray_ui.py`) | Máy của con, phiên người dùng | Biểu tượng khiên, popup lý do chặn, cảnh báo sắp hết giờ, màn khóa (số khẩn cấp), 6 tab thông tin, gửi yêu cầu |
| **Ghép máy** (`agent/enroll_gui.py`) | Máy của con, lúc cài | Nhập địa chỉ server, mã ghép, SHA-256 chứng chỉ; hiện điều kiện để đồng ý |
| **Dùng chung** (`shared/`) | Cả hai phía | Phân loại tên miền, lịch 7×48, chữ ký HMAC, kho bí mật, lược đồ |

### 1.4 Luồng nghiệp vụ chính

1. **Ghép đôi.**
   - Bố mẹ tạo mã 8 ký tự, dùng một lần, hạn 10 phút.
   - Trên máy con, cửa sổ "Ghép đôi OGK" gửi `POST /api/devices/enroll` sau khi hiện điều kiện sử dụng.
   - Agent nhận ba thứ: access token (15 phút), refresh token (xoay vòng) và **khóa ký luật riêng của máy**. Cả ba được lưu bằng DPAPI.
   - Ghép lại cùng máy (so dấu vân tay MachineGuid + tên máy) thì dùng lại bản ghi thiết bị và vô hiệu token cũ.
2. **Áp dụng luật.**
   - Bố mẹ sửa luật trên web; server lưu bản cũ → mới vào nhật ký, tăng `policy_version` rồi ký HMAC.
   - Luật mới tới agent qua WebSocket (`policy_update`), hoặc ở nhịp heartbeat kế tiếp khi phiên bản/chữ ký lệch.
   - Agent kiểm chữ ký và `device_id` trước khi áp dụng.
3. **Đếm giờ và khóa.**
   - Agent chỉ đếm khi trẻ thực sự dùng máy.
   - Cảnh báo trước 10/5/1 phút, cho 60 giây ân hạn rồi khóa.
   - Lý do khóa được lưu thành tập `quota`, `schedule`, `remote`, `fail_closed`. Máy khóa khi còn ít nhất một lý do.
   - Bố mẹ mở khóa: hạn mức được bỏ qua tới hết ngày; khung giờ/giờ ngủ chỉ được bỏ qua tới hết khoảng bị khóa đang diễn ra.
   - Bố mẹ cho thêm N phút: cộng vào hạn mức hôm nay; nếu máy đang khóa vì khung giờ/giờ ngủ thì mở đúng N phút, báo trước 10/5/1 phút rồi khóa lại.
4. **Lệnh khẩn.**
   - `lock_now`, `unlock`, `add_time`, `policy_update`, `delete_local_data` đi qua WebSocket (< 5 giây).
   - Lệnh nằm trong hàng đợi `device_commands` cho tới khi agent xác nhận qua heartbeat. Máy offline thì nhận lệnh khi kết nối lại (giữ tối đa 7 ngày).
5. **Yêu cầu của con.**
   - Khay gửi "Xin thêm giờ", "Xin chưa khóa", "Con nghĩ bị chặn nhầm" hoặc "Con làm xong nhiệm vụ" lên `/api/requests`.
   - Bố mẹ nhận thông báo Windows, rồi đồng ý hoặc từ chối kèm lời nhắn (ngay trên trang Tổng quan).
   - Con nhận kết quả theo thời gian thực. Yêu cầu theo ngày tự hết hạn lúc nửa đêm.
6. **Sự kiện và báo cáo.**
   - Agent ghi sự kiện theo lược đồ đóng 5 trường, đệm trong SQLite cục bộ rồi gửi theo lô.
   - Server khử trùng và tổng hợp báo cáo ngày, tuần, top 10.
   - Số phút cuối của những ngày máy offline qua nửa đêm được gửi bù (`usage_history`).
7. **Fail-closed.**
   - Offline quá 7 ngày, hoặc luật trong cache bị sửa: máy khóa, nhưng vẫn gọi khẩn cấp được và vào được trang giáo dục/chính phủ.
   - Có lại kết nối hoặc luật hợp lệ thì agent tự gỡ khóa.

### 1.5 Nguyên tắc → hiện thực

| Nguyên tắc | Hiện thực |
|---|---|
| NT1 Con biết | Khay luôn hiện, có thông báo khi khởi động; **không hiện được khay thì agent tự dừng** (watchdog trong `service.py`) |
| NT2 Tối thiểu | Sự kiện chỉ 5 trường; chỉ lưu tên miền chính (eTLD+1); không URL đầy đủ, tiêu đề cửa sổ, phím gõ hay ảnh màn hình; tự xóa sau 90 ngày |
| NT3 Có tiếng nói | Nút xin thêm giờ / báo chặn nhầm / báo xong nhiệm vụ → bố mẹ phải trả lời kèm lời nhắn |
| NT4 Giải thích được | Popup chặn, trang chặn web, màn khóa đều ghi cái gì, vì sao, ai đặt luật, lúc nào |
| NT5 Hai chiều | Con xem đúng số liệu bố mẹ thấy: 6 tab ở khay, hoặc trang `/me` + "Bố mẹ đã thay đổi gì" bằng tài khoản chỉ xem |
| NT6 An toàn | 111/113/114/115 luôn hiện trên màn khóa; tên miền giáo dục (.edu.vn), chính phủ (.gov.vn), Tổng đài 111 và trang trường do bố mẹ cài luôn mở được, kể cả khi khóa |
| F5 Chống lạm dụng | Không có chế độ ẩn; service công khai và gỡ được; luồng đồng ý khi đăng ký và khi ghép máy ([LEGAL_USE.md](LEGAL_USE.md)) |

---

## Phần 2. Công nghệ

### 2.1 Bảng công nghệ

| Lớp | Công nghệ | Dùng để | Vì sao chọn |
|---|---|---|---|
| Ngôn ngữ | **Python ≥ 3.11** (môi trường conda `computer_network`) | Toàn bộ server, agent, app bố mẹ | Một ngôn ngữ cho cả hai phía; thư viện mạng/hệ thống đầy đủ |
| Web server | **FastAPI** + **Uvicorn** (ASGI) | REST API, WebSocket, trang HTML | Bất đồng bộ (nhiều WebSocket cùng lúc), tự kiểm tra dữ liệu vào bằng Pydantic, có tài liệu OpenAPI |
| Thời gian thực | **WebSocket** (`websockets`) | Lệnh khẩn server → agent | Đẩy lệnh < 5 giây, không phải chờ heartbeat |
| Cơ sở dữ liệu | **SQLite** + **SQLAlchemy 2** (ORM) | Người dùng, trẻ, thiết bị, luật, sự kiện, yêu cầu, nhật ký | Một tệp, không cần cài máy chủ CSDL; hợp với "chạy trong nhà" |
| Giao diện web | **Jinja2** (render phía server) + **HTML/CSS/JavaScript thuần** | Dashboard bố mẹ, trang `/me` của con | Không cần bước build, không tải gì từ mạng ngoài; chạy được trên điện thoại trong LAN |
| Biểu đồ, biểu tượng | **SVG** tự vẽ (`app.js`, `static/icons.svg`) | Biểu đồ ngày/tuần/top 10, bộ biểu tượng | Không thư viện ngoài; có bảng dữ liệu thay thế cho người không xem được màu |
| Giao diện máy con | **Tkinter** + **pystray** + **Pillow** | Khay, popup, màn khóa, cửa sổ ghép máy | Có sẵn trong Python, nhẹ, chạy được khi mạng bị khóa |
| Hệ điều hành | **pywin32** (Windows Service), **ctypes** (DPAPI, `SetTcpEntry`, Win32), **psutil** | Service, quản lý tiến trình, đo hoạt động | Cần quyền SYSTEM để chặn và đổi DNS |
| DNS | **dnslib** | Proxy DNS lọc tên miền | Phân tích/tạo gói DNS chuẩn RFC 1035 |
| Mật mã | **cryptography** (AES-GCM, X.509), `hashlib` (scrypt, SHA-256), `hmac`, **python-jose** (JWT) | Mã hóa trường, chứng chỉ TLS, băm mật khẩu, ký luật, token thiết bị | Thư viện chuẩn, đã được kiểm định |
| Xác thực hai lớp | TOTP tự cài theo RFC 6238 + **segno** (mã QR) | Đăng nhập bố mẹ | QR tạo ngay trên server, không gửi bí mật ra ngoài |
| Chống lạm dụng API | **slowapi** | Giới hạn tần suất | Chống dò mật khẩu, chống spam yêu cầu |
| HTTP client | **requests** + urllib3 | Agent gọi server | Hỗ trợ chốt chứng chỉ (`assert_fingerprint`) |
| Đóng gói | **PyInstaller** (onedir) + **Inno Setup 6.3** | `OGK-Setup.exe` (máy con), `OGK-PhuHuynh-Setup.exe` (máy bố mẹ) | Người dùng không cần cài Python |
| Kiểm thử, chất lượng | **pytest** (hơn 780 test: unit + e2e với uvicorn thật), **ruff** (lint + định dạng, dòng ≤ 110) | Kiểm tra mọi tính năng F1–F5 | Chạy được trên Windows và CI |

### 2.2 Giao thức mạng

| Giao thức | Cổng | Giữa | Nội dung |
|---|---|---|---|
| HTTPS (TLS 1.2+) | 8000 | Agent ↔ server; điện thoại ↔ server | REST: ghép đôi, heartbeat, sự kiện, yêu cầu, dashboard |
| WSS (WebSocket trên TLS) | 8000 | Server → agent | Lệnh khẩn, luật mới, phản hồi yêu cầu |
| HTTP | 8765 (chỉ 127.0.0.1) | Cửa sổ app bố mẹ ↔ server cùng máy | Dashboard trong cửa sổ Edge `--app` |
| DNS (UDP + TCP) | 53 (127.0.0.1, ::1) | Ứng dụng trên máy con → proxy OGK → DNS gốc của mạng | Lọc tên miền, SafeSearch, chặn DoH |
| HTTP cục bộ | 9999 (127.0.0.1) | Khay ↔ service | Trạng thái, gửi yêu cầu, báo hoạt động (có token) |
| HTTP cục bộ | 80 (127.0.0.1) | Trình duyệt máy con → trang chặn | Trang "Trang này đang bị chặn" kèm lý do |

### 2.3 Tổ chức mã nguồn

| Thư mục | Nội dung chính |
|---|---|
| `server/` | `main.py` (app, header bảo mật, WebSocket, trang HTML, dọn dữ liệu định kỳ); `auth.py`, `permissions.py` (scrypt, phiên + CSRF, JWT thiết bị, phân quyền, chống IDOR); `crypto_fields.py` (cột AES-GCM); `totp.py`; `certs.py`, `tls.py`; `routers/` (`auth`, `children`, `devices`, `policies`, `events`, `requests`, `reports`, `audit`, `tasks`, `server_info`); `services/` (luật, báo cáo, sự kiện, hết hạn yêu cầu, dọn dữ liệu, nhật ký, `ws_manager`); `templates/`, `static/` |
| `agent/` | **Lõi:** `main.py`, `service.py` (`AgentCore`, Windows Service, watchdog khay), `config.py`, `paths.py`, `logs.py`. **Thời gian và khóa máy (F1):** `clock.py`, `screentime.py`, `activity.py`, `browser_site.py`, `lock_state.py`, `remote_lock.py`. **Chặn (F2):** `app_controller.py`, `app_hashes.py`, `dns_proxy.py`, `dns_setup.py`, `conn_reset.py`, `browser_policy.py`, `block_page.py`, `call_apps.py`, `signature.py`. **Liên lạc với server:** `client.py`, `heartbeat.py`, `ws_client.py`, `net_watch.py`, `events.py`, `local_cache.py`. **Khay của trẻ:** `tray_ui.py`, `tray_identity.py`, `local_server.py`, `notifications.py`. **Ghép máy, cài, gỡ:** `enroll.py`, `enroll_gui.py`, `installer.py`, `uninstaller.py`, `privileges.py` |
| `parent_app/` | `main.py` (một tiến trình: hai listener + khay + thông báo), `tray.py`, `info_window.py` (Ghép máy của con), `recovery_dialog.py`, `runner.py`, `paths.py` |
| `shared/` | `classification.py` (266 tên miền/ứng dụng chia 6 nhóm, luật mặc định theo tuổi), `allowlist.py` (NT6), `background_hosts.py` (địa chỉ máy tự gọi, không báo cho con), `domains.py` (eTLD+1), `schedule.py` (7×48, giờ ngủ, hạn mức theo ngày), `policy_integrity.py` (HMAC), `secrets_store.py`, `dpapi.py`, `schemas.py`, `constants.py` |
| `packaging/` | `ogk.spec`, `ogk.iss`, `build_windows.ps1` (`-Target child|parent|all`) |
| `tests/` | `tests/server`, `tests/agent`: unit, e2e, kiểm tra F1–F5; `regression/` trong mỗi thư mục: test hồi quy của từng đợt dò lỗi |
| `scripts/` | `eval_f2.py` (đo tỉ lệ chặn F2), `gen_cert.py`, `reset_totp.py`, `try_safe_dev.py`, các tệp `.bat` chạy nhanh khi phát triển |

### 2.4 Cơ sở dữ liệu

Các bảng: `users`, `user_sessions`, `children`, `devices`, `enroll_codes`, `policies`, `events`, `daily_usage`, `device_commands`, `requests`, `tasks`, `audit_log`.

Khi khởi động, `server/db/init_db.py` so lược đồ và tự thêm cột mới vào DB cũ (`ALTER TABLE ADD COLUMN`), nên cập nhật phiên bản không làm mất dữ liệu. Trường, mục đích và thời hạn lưu: [PRIVACY.md](PRIVACY.md).

---

## Phần 3. Kĩ thuật

### 3.1 Kĩ thuật mạng

**Proxy DNS lọc tên miền** (`agent/dns_proxy.py`, F2).
- Service mở cổng 53 trên 127.0.0.1/::1, cả UDP lẫn TCP.
- `dns_setup.py` lưu DNS gốc của từng card mạng rồi đặt DNS của máy về proxy. Cứ 60 giây áp lại một lần để bắt card mới hoặc Wi-Fi mới; dừng service thì trả DNS cũ.
- Mỗi truy vấn được quyết định theo thứ tự:
  1. canary DoH của Firefox → NXDOMAIN;
  2. allowlist NT6 và trang web của trường → cho qua, kể cả khi máy khóa;
  3. danh sách "Luôn cho phép" của bố mẹ → cho qua, chỉ khi máy không khóa;
  4. máy chủ DoH đã biết → chặn;
  5. máy đang khóa → chặn;
  6. danh sách chặn;
  7. nhóm nội dung (nhóm bố mẹ tự xếp cho trang thắng bảng có sẵn);
  8. SafeSearch: trả CNAME về máy chủ "an toàn" của Google/Bing/YouTube.
- Câu trả lời có TTL ≤ 15 giây (tên miền bị chặn: 5 giây), để luật mới có hiệu lực nhanh.
- Truy vấn hợp lệ được chuyển tiếp tới DNS gốc của mạng.

**Cắt kết nối đang mở** (`agent/conn_reset.py`). Chặn bằng DNS không đóng được tab đang xem, nên agent:
- nhớ IP vừa phân giải (trong RAM, 6 giờ);
- khi luật chặn thêm hoặc máy khóa: xóa bộ đệm DNS Windows và cắt các kết nối TCP 80/443 tới IP đó bằng `SetTcpEntry(DELETE_TCB)`.

**Chặn đường vòng.**
- Đặt chính sách Edge/Chrome `DnsOverHttpsMode=off` và `QuicAllowed=0`, để trình duyệt không bỏ qua DNS hệ thống hay chạy HTTP/3 riêng; `BuiltInDnsClientEnabled=1` để trình duyệt nhớ kết quả DNS đúng theo TTL proxy trả về.
- Chặn các máy chủ DoH đã biết. Bộ dữ liệu F2 có 5 tên miền DoH để kiểm.

**Trang chặn web** (`agent/block_page.py`).
- Tên miền bị chặn được phân giải về 127.0.0.2, nơi một server HTTP nhỏ trả trang nói rõ lý do, người đặt luật và cách báo chặn nhầm.
- Với HTTPS, agent **không giả chứng chỉ**, nên trình duyệt chỉ báo "không kết nối được". Lý do vẫn hiện ở popup khay.

**Heartbeat và WebSocket bổ trợ nhau.**
- Heartbeat 60 giây (REST) mang số phút hôm nay, trạng thái khóa, phiên bản và chữ ký luật, kèm ID các lệnh đã thực thi.
- Server trả luật mới (nếu lệch) và các lệnh chưa được xác nhận.
- Mất liên lạc thì agent thử lại mỗi 5 giây. Máy có địa chỉ mạng mới (`net_watch.py`) hoặc WebSocket vừa nối lại thì gửi heartbeat ngay, nên lệnh khóa bấm lúc máy con mất mạng có hiệu lực trong vài giây sau khi có mạng.
- WebSocket chỉ để đẩy nhanh. Lệnh luôn nằm trong hàng đợi tới khi agent xác nhận (giao **ít nhất một lần**). Agent khử trùng theo `command_id` nên thực thi **đúng một lần**.

**Đồng hồ tin cậy.**
- Agent tính ngày và lịch theo **giờ của server và múi giờ gia đình** gửi qua heartbeat, không theo đồng hồ Windows (tài khoản của trẻ đổi được múi giờ).
- Giữa hai lần heartbeat, giờ được tính bằng đồng hồ đơn điệu (`time.monotonic`), nên chỉnh đồng hồ Windows không làm ngày hay khung giờ nhảy theo.
- Phát hiện đồng hồ bị lùi (cảnh báo `clock_tamper`). Bộ đếm lỡ ở ngày tương lai được kéo về hôm nay mà không cho thêm giờ.

**Một tiến trình, hai listener** (`parent_app/main.py`).
- Cùng một app FastAPI chạy hai Uvicorn server:
  - HTTPS 0.0.0.0:8000 cho LAN;
  - HTTP chỉ 127.0.0.1:8765 cho cửa sổ app.
- Cửa sổ trên chính máy bố mẹ khỏi cảnh báo chứng chỉ tự ký, còn điện thoại và máy con vẫn đi qua TLS.

### 3.2 Kĩ thuật bảo mật (F5)

| Mối đe dọa | Kĩ thuật |
|---|---|
| Nghe lén / giả server trong LAN | TLS 1.2+ (`server/tls.py`); chứng chỉ tự ký tạo một lần; agent **chốt chứng chỉ** theo SHA-256 của chứng chỉ DER (urllib3 `assert_fingerprint`), nên đổi IP không phải ghép lại |
| Trẻ sửa luật trong máy | Luật ký **HMAC-SHA256** trên JSON chuẩn hóa (`sort_keys`). Mỗi máy có khóa riêng = HMAC(khóa chủ, "ogk-policy-device:<id>"), nên lộ khóa một máy không giả được luật máy khác. Sai chữ ký thì từ chối, giữ luật cũ và cảnh báo `policy_tampered` |
| Lộ mật khẩu | **scrypt** (N=2^14, r=8, p=1, salt 16 byte), tự nâng cấp hash cũ; khóa tài khoản sau 5 lần sai; giới hạn 5 lần đăng nhập/phút |
| Mất mật khẩu vào tay người khác | **TOTP** RFC 6238 (HMAC-SHA1, 6 số, bước 30 giây, lệch ±1 bước), mỗi bước chỉ dùng một lần (chống phát lại); bí mật TOTP mã hóa AES-GCM |
| Đánh cắp phiên, XSS, CSRF | Phiên phía server; cookie `HttpOnly`, `SameSite=Lax`, `Secure` khi HTTPS hoặc loopback, hạn 12 giờ; CSRF kiểu double-submit (header `X-CSRF-Token` = cookie `ogk_csrf`); không lưu token trong `localStorage`; header `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy`; mọi dữ liệu hiển thị đi qua `escapeHtml` |
| Xem dữ liệu của gia đình khác (IDOR) | Điều kiện chủ sở hữu nằm ngay trong câu SELECT (`permissions.py`); bản ghi của người khác trả 404 y như id không có thật, nên không dò được id; tài khoản của con là vai trò chỉ đọc |
| Đánh cắp token thiết bị | Access token JWT HS256 15 phút gắn `device_id` + `token_version`; refresh token xoay vòng: mỗi lần làm mới cấp token mới, chỉ token hiện tại dùng được (token ngay trước còn nhận thêm 24 giờ, phòng phản hồi bị mất); gỡ máy thì tăng `token_version` và thu hồi; token lưu bằng **DPAPI** (LocalMachine) trong thư mục chỉ SYSTEM/Administrators ghi được |
| Lộ DB | Trường nhạy cảm (họ tên phụ huynh, tên trẻ, tên máy, bí mật TOTP, trang web của trường, nhiệm vụ, lý do và lời nhắn của yêu cầu, chi tiết nhật ký) mã hóa **AES-256-GCM**, nonce 96 bit riêng mỗi giá trị; khóa lấy từ biến môi trường hoặc kho bí mật, không hardcode |
| Mã ghép bị đoán | Mã 8 ký tự, một lần, hạn 10 phút, giới hạn 3 lần ghép/giờ |
| Spam API | slowapi: mặc định 100/phút; heartbeat 10/phút; sự kiện 30/phút; yêu cầu của con 10/phút |
| Trẻ giả tiến trình khay | Ở bản cài, service chỉ tin đúng `OGK.exe --tray` trong thư mục cài; API cục bộ 127.0.0.1:9999 cần token; socket không dùng `SO_REUSEADDR` để tiến trình khác không bind chồng cổng |

### 3.3 Kĩ thuật hệ điều hành (máy của con)

- **Windows Service** `OGKAgent` chạy LocalSystem, tự khởi động, tự chạy lại khi lỗi (pywin32).
  - Khay chạy trong phiên của trẻ, gửi hoạt động cho service qua `POST /activity`: thời gian rảnh tay, màn hình khóa, PID cửa sổ đang dùng.
  - Khi có nhóm bị giới hạn số phút, khay gửi thêm tên miền của trang đang mở (`browser_site.py`, đọc qua UI Automation, một lần đọc dưới 10 ms). `app_controller` cộng phút vào nhóm của trang; nhóm hết giờ thì `dns_proxy.set_spent_groups` chặn mọi trang của nhóm và cắt kết nối đang mở.
  - Service mở lại khay nếu khay bị tắt; không hiện được khay thì agent tự dừng (NT1).
- **Đếm giờ chỉ khi đang dùng** (`screentime.py`).
  - Màn hình khóa thì không đếm.
  - Quãng không chạm máy quá 5 phút bị trừ trọn, kể cả 5 phút đầu đã tạm tính. Sai số ≤ ±30 giây/giờ.
- **Chặn ứng dụng** (`app_controller.py`).
  - Theo tên, theo **SHA-256 của tệp .exe** (đổi tên không qua được) và theo nhóm.
  - Có chế độ "chỉ cho phép danh sách". Tên tiến trình hệ thống chỉ được miễn khi nằm trong `%SystemRoot%`.
  - Không đụng tiến trình SYSTEM, driver, bộ gõ, WebView2 hay chính agent.
- **Màn khóa toàn màn hình** (Tk): luôn nằm trên cùng, phủ lại ngay khi trẻ chuyển sang cửa sổ khác.
  - Nút "Tổng đài 111" và "Trang web của trường" mở được trình duyệt cài cho cả máy, thu nhỏ màn khóa tối đa 10 phút. Nút "Mở bảng OGK của em" mở bảng có sẵn trên máy.
- **DPAPI** qua ctypes (`shared/dpapi.py`): khóa và token chỉ giải mã được trên đúng máy đó.
- **Gỡ sạch:** bộ cài gọi `OGK.exe --cleanup` để dừng service, trả DNS và chính sách trình duyệt cũ, rồi xóa service.

### 3.4 Kĩ thuật dữ liệu (F3)

- **Lược đồ sự kiện đóng 5 trường** (`ts`, `type`, `subject`, `duration_sec`, `client_event_id`). Server chỉ đọc đúng 5 trường này, trường khác bị bỏ qua.
- **Chỉ lưu eTLD+1** (`shared/domains.py`): `www.youtube.com/watch?...` được lưu thành `youtube.com`.
- **Khử trùng** theo `client_event_id`, nên gửi lại khi mất mạng không làm tăng số liệu.
- **Tổng hợp** thành `daily_usage` (theo ngày và máy) cho biểu đồ ngày/tuần và top 10.
- **Hết hạn và xóa:**
  - dữ liệu cũ hơn 90 ngày tự xóa ở cả hai máy (vòng dọn dữ liệu định kỳ): trên server gồm cả máy đã gỡ và bản sao lưu lúc nâng cấp, trên máy con gồm nhật ký và thông báo;
  - yêu cầu theo ngày hết hạn lúc nửa đêm, yêu cầu khác sau 7 ngày; hết hạn thì máy con hiện thông báo;
  - nút "Xóa toàn bộ dữ liệu của con tôi" xóa trên server (dựng lại tệp SQLite để nội dung đã xóa không còn trong tệp) và gửi lệnh xóa bộ đệm trên máy con.
- **Phân loại tên miền** (`shared/classification.py`): 266 mục, 6 nhóm (giáo dục, giải trí, mạng xã hội, trò chơi, không phù hợp, chưa phân loại). Bố mẹ xếp thêm trang vào nhóm ở trang Sửa luật (`policies.domain_categories`, tối đa 200 trang); bản xếp nằm trong luật đã ký nên máy con áp dụng cả khi mất mạng. `scripts/eval_f2.py` đo được 96% trang cần chặn bị chặn và 0 trang giáo dục bị chặn nhầm.

### 3.5 Kĩ thuật giao diện

- **Một bộ token màu cho web và Tk** theo chuẩn Fluent:
  - phông Segoe UI có sẵn trong Windows;
  - xanh `#0f6cbd` chỉ dành cho hành động chính;
  - trạng thái: xanh lá `#107c10`, cam `#bc4b09`, đỏ `#c50f1f`;
  - mỗi con một màu avatar cố định.
- **Chế độ tối** theo `prefers-color-scheme`. Tương phản chữ ≥ 4.5:1 ở cả hai chế độ.
- **Đáp ứng màn hình:** máy tính có thanh điều hướng bên trái; màn hẹp thu thành cột biểu tượng; điện thoại 390 px chuyển thành thanh dưới.
- **Trạng thái không chỉ dựa vào màu:** huy hiệu có chữ và chấm; biểu đồ có nút "Xem dạng bảng"; thanh hạn mức có `role="meter"` và nhãn đọc được.
- **Không tải tài nguyên ngoài:** biểu tượng là sprite SVG tự vẽ, biểu đồ là SVG sinh bằng JS. Đường dẫn CSS/JS mang số phiên bản theo lần sửa tệp, nên trình duyệt không dùng bản cũ sau khi cập nhật.

### 3.6 Kiểm thử

- `python -m pytest -q`: hơn 780 test.
  - Unit test cho từng module.
  - E2E chạy uvicorn thật.
  - Kiểm tra F1–F5: đếm giờ, chặn, ký luật, IDOR, CSRF, hết hạn yêu cầu, gửi bù số phút…
- `python scripts/eval_f2.py`: tiêu chí chặn F2 theo từng nhóm của phụ lục đề bài.
- `ruff check .` và `ruff format --check .`.
- `OGK-PhuHuynh.exe --selftest` và `OGK.exe` tự kiểm tra bản build mà không mở cổng thật.
