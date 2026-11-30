# Thông tin dự án — OGK Parental Control

> *"Công cụ đồng hành, không phải phần mềm theo dõi lén"*
>
> Đồ án cuối kỳ môn Mạng máy tính (CS10008): **Xây dựng ứng dụng hỗ trợ quản lý việc sử dụng máy tính của trẻ em**.
> Tài liệu cập nhật ngày **05/11/2026**, dựa trên mã nguồn ở nhánh `vibe-coding-branch`.

---

## 1. Tổng quan

| Hạng mục | Nội dung |
|---|---|
| Hình thức | Đồ án nhóm 3 sinh viên, thời lượng 7 tuần |
| Nền tảng agent | Windows 10/11 (x64) |
| Công nghệ | Python 3.11+, FastAPI, Uvicorn, SQLite (WAL), SQLAlchemy 2, psutil, pywin32, dnslib, pystray, websockets |
| Thành phần | **OGK-Agent** (máy của trẻ), **OGK-Server** (máy chủ LAN/VPS lab), **Dashboard web** (phụ huynh, trẻ) |
| Đề bài gốc | `MoTa_Doan_QLyViecSuDungPCCuaTre.md` (thư mục `Đồ án cuối kì/`) |
| Quy mô mã | agent ≈ 4.200 dòng · server ≈ 4.200 · shared ≈ 1.400 · web (templates + static) ≈ 1.600 · test ≈ 3.400 |

Ý tưởng cốt lõi: phụ huynh đặt luật (thời gian, lịch, ứng dụng, website). Agent áp luật trên máy của trẻ. Trẻ **luôn biết** phần mềm đang chạy, biết vì sao bị chặn, ai đặt luật, và có thể xin thêm giờ hoặc báo chặn nhầm.

---

## 2. Kiến trúc

```
   MÁY CỦA TRẺ (Windows 10/11)                        MÁY CHỦ (LAN / VPS lab)
 +-----------------------------------+   HTTPS TLS1.2+   +------------------------------+
 | OGK-Agent — Windows Service       |   + cert pinning  | OGK-Server (FastAPI/Uvicorn) |
 |  (LocalSystem)                    |<----------------->|  /api/auth  /api/devices     |
 |  - ScreenTimeCounter (F1)         |  heartbeat 60 s   |  /api/policies /api/events   |
 |  - AppController (F2: tên+SHA256) |                   |  /api/reports /api/audit     |
 |  - DNSProxy 127.0.0.1:53 (F2)     |  WebSocket        |  /api/requests /api/children |
 |  - EventQueue + LocalCache SQLite |  lệnh khẩn < 5 s  |  SQLite + SQLAlchemy (WAL)   |
 |  - LocalServer 127.0.0.1:9999     |                   +--------------^---------------+
 +----------------^------------------+                                  | HTTPS
                  | HTTP localhost + token cục bộ              +---------+----------+
 +----------------+------------------+                         | Dashboard web      |
 | Tray UI (quyền user của trẻ)      |                         | phụ huynh / trẻ    |
 |  - đồng hồ còn lại, popup lý do   |                         | (Jinja2 + JS thuần,|
 |  - "Xin thêm giờ", "Bị chặn nhầm" |                         |  dùng được trên    |
 |  - màn hình khóa + số 111/113/... |                         |  điện thoại)       |
 +-----------------------------------+                         +--------------------+
```

### 2.1. Thành phần chính

| Thư mục | Module | Trách nhiệm |
|---|---|---|
| `agent/` | `service.py` (`AgentCore`) | Ghép các thành phần lại, xử lý lệnh từ xa, fail-closed, tự dừng khi không có khay (F5) |
| | `screentime.py` | Đếm giờ dùng thực, hạn mức ngày thường/cuối tuần, lịch 7×48, cảnh báo 10/5/1 phút, ân hạn 60 s, chống lùi đồng hồ |
| | `activity.py` | Đo thời gian rảnh (`GetLastInputInfo`), phát hiện phiên Windows bị khóa |
| | `lock_state.py` | Khóa theo lý do: `quota`, `schedule`, `remote`, `fail_closed` |
| | `app_controller.py`, `app_hashes.py` | Quét tiến trình mỗi 2 s, chặn theo tên + SHA-256 + nhóm ứng dụng; khi khóa máy thì đóng mọi ứng dụng ngoài danh sách cho phép |
| | `dns_proxy.py` | DNS proxy lọc: tên miền + miền con, 6 nhóm phân loại, SafeSearch, chặn DoH |
| | `heartbeat.py`, `ws_client.py`, `client.py` | Heartbeat 60 s, WebSocket lệnh khẩn, refresh token, chốt chứng chỉ |
| | `events.py`, `local_cache.py` | Đệm sự kiện khi mất mạng, gửi theo lô có khóa chống trùng |
| | `local_server.py`, `tray_ui.py`, `notifications.py` | API cục bộ cho Tray UI, giao diện của trẻ, nhật ký thông báo chặn |
| | `enroll.py`, `config.py` | Ghép đôi (có bước đồng ý), lưu thông tin xác thực bằng DPAPI |
| `server/` | `routers/` | auth, devices, policies, events, reports, audit, requests, children, trang web |
| | `services/` | policy (ký HMAC), event, report, audit, retention (90 ngày), ws_manager |
| | `auth.py`, `permissions.py` | scrypt, phiên phía server + CSRF, token thiết bị, phân quyền + chống IDOR |
| | `crypto_fields.py` | Mã hóa trường nhạy cảm bằng AES-GCM |
| | `db/` | Mô hình dữ liệu, khởi tạo + tự di trú lược đồ |
| | `templates/`, `static/` | Dashboard, chi tiết trẻ, sửa luật, yêu cầu, nhật ký, màn hình của trẻ |
| `shared/` | `constants`, `schemas`, `schedule`, `classification`, `domains`, `policy_integrity`, `secrets_store`, `dpapi`, `allowlist` | Dùng chung cho cả server và agent |
| `scripts/` | `run_server`, `init_db`, `gen_cert`, `install_service`, `uninstall_service`, `set_dns`, `run_agent_dev`, `eval_f2.py` | Cài đặt, vận hành, đánh giá F2 |
| `docs/` | `api`, `architecture`, `installation`, `usage`, `security`, `PRIVACY`, `LEGAL_USE`, `CLASSIFICATION`, `testdata/` | Tài liệu nộp kèm |

### 2.2. Mô hình dữ liệu (server)

`User` (parent / admin / child_view) · `UserSession` · `Child` · `Device` · `EnrollCode` · `Policy` · `Event` · `DailyUsage` · `DeviceCommand` · `Request` · `AuditLog`

Quan hệ: **1 phụ huynh : n trẻ : m thiết bị** (F4). Mỗi thiết bị có một policy riêng; có thể áp một policy cho mọi thiết bị của cùng một trẻ.

**Lược đồ sự kiện (F3, đóng):** `ts, device_id, child_id, type, subject, duration_sec, policy_id`, cộng `client_event_id` làm khóa chống trùng (§2.3).
`type` ∈ `{app_start, app_stop, domain_query, blocked_app, blocked_domain, quota_warning, locked, unlock_request, override_granted}`. `subject` chỉ là tên ứng dụng hoặc tên miền cấp hai (eTLD+1), **không bao giờ là URL đầy đủ**.

---

## 3. Giao thức (§2.3)

| Giai đoạn | Đặc tả |
|---|---|
| **Ghép đôi** | Phụ huynh tạo mã 8 ký tự (bỏ các ký tự dễ nhầm I/L/O/0/1), dùng một lần, hạn 10 phút. Đây là điểm ghi nhận sự đồng ý theo **NĐ 13/2023**. Agent hiện điều khoản, trẻ hoặc phụ huynh gõ `y` để đồng ý, rồi gửi `{device_code, hostname, os_version, fingerprint}`. Server trả `{device_id, access_token (15 phút), refresh_token, policy_signing_key, child_name, policy}`. |
| **Heartbeat 60 s** | Agent gửi `{usage_minutes_today, usage_date, is_locked, pending_events_count, policy_version, policy_signature}`. Server trả `{policy_version, policy_updated, new_policy, commands[], force_lock}`. Nếu lệch phiên bản thì agent lấy policy mới (`GET /api/devices/me/policy`). |
| **Lệnh khẩn (WebSocket)** | `lock_now`, `unlock`, `add_time` (+15 phút), `policy_update`, `delete_local_data`. Token gửi qua header `Authorization: Bearer`, không đặt trong URL. Nếu agent offline, lệnh nằm trong hàng chờ và được giao ở heartbeat kế tiếp. Lệnh đã thực hiện được ghi lại theo `command_id` để không chạy hai lần. |
| **Ngoại tuyến** | Agent tiếp tục áp policy đã lưu (đã kiểm chữ ký), vẫn đếm giờ và đệm sự kiện. Khi có mạng, sự kiện được gửi theo lô `POST /api/events`, server dùng `client_event_id` để bỏ bản trùng (`accepted / duplicates / rejected`). |
| **Chính sách hết hạn** | **Fail-closed** sau `OFFLINE_FAIL_CLOSED_DAYS = 7` ngày mất kết nối: giữ luật cũ và khóa máy, đồng thời gửi cảnh báo `offline_fail_closed`. Khi liên lạc lại được, máy tự mở. Lý do chọn: nếu fail-open, trẻ chỉ cần rút mạng là thoát mọi luật. Các số khẩn cấp vẫn luôn hiển thị (NT6). |

Chi tiết các endpoint REST, WebSocket và API cục bộ: xem `docs/api.md`.

---

## 4. Đối chiếu với đề bài

Ký hiệu: ✅ đã làm và có kiểm chứng tự động · 🟡 đã làm, cần kiểm tra tay trên máy thật hoặc máy ảo · ❌ chưa làm.

### 4.1. Nguyên tắc minh bạch (NT1–NT6)

| # | Yêu cầu | Trạng thái | Cách hiện thực |
|---|---|---|---|
| NT1 | Biểu tượng khay luôn hiện; thông báo khi agent khởi động | ✅ / 🟡 hình ảnh | `tray_ui.py`, `_notify_startup()`; service tự dừng nếu không có khay (F5) |
| NT2 | Chỉ lưu siêu dữ liệu; không URL đầy đủ, tiêu đề cửa sổ, phím gõ, ảnh màn hình | ✅ | Lược đồ đóng; `subject` = eTLD+1; mã nguồn không có hook bàn phím, chụp màn hình hay đọc tiêu đề cửa sổ |
| NT3 | "Xin thêm giờ", "Con nghĩ trang này bị chặn nhầm"; yêu cầu được ghi nhận và có phản hồi | ✅ | API cục bộ `/request-extra-time`, `/report-false-block`; trang `requests.html` |
| NT4 | Khi chặn: nêu lý do và người đặt luật | ✅ | Popup: *"Ứng dụng X nằm trong danh sách bố mẹ chặn"* + *"Luật do phụ huynh 'me.lan' đặt (cập nhật …)"* |
| NT5 | Trẻ xem cùng báo cáo và nhật ký thay đổi luật | ✅ | Tài khoản child-view (`/me`), tab trong khay; nhật ký cho trẻ ẩn IP |
| NT6 | Luôn cho phép web trường học, 111, dịch vụ khẩn cấp; khóa máy không chặn cuộc gọi khẩn cấp | ✅ | `shared/allowlist.py` (`.edu.vn`, `.gov.vn`, `111.vn`…, tiến trình hệ thống `winlogon`, `lockapp`…); màn hình khóa luôn hiện 111/113/114/115 |

### 4.2. Chức năng

| Mức | Yêu cầu | Trạng thái | Kiểm chứng |
|---|---|---|---|
| **F1** BẮT BUỘC | Hạn mức ngày, riêng ngày thường và cuối tuần | ✅ | Test sản phẩm: quota 1 phút → khóa với lý do `quota` sau 60 s ân hạn |
| F1 BẮT BUỘC | Lịch tuần 7×48 (ô 30 phút); ngoài khung giờ khóa trong 5 s | ✅ | `shared/schedule.py`, kiểm tra mỗi 5 s; lưới kéo thả trên `policy_edit.html` |
| F1 BẮT BUỘC | Chỉ đếm khi dùng thực (bỏ qua máy khóa hoặc rảnh > 5 phút) | ✅ / 🟡 | `IDLE_THRESHOLD_SECONDS = 300`. **Chưa đo sai số ±30 s/giờ bằng đồng hồ bấm tay** |
| F1 BẮT BUỘC | Cảnh báo 10/5/1 phút + ân hạn 60 s | ✅ | Mỗi ngưỡng chỉ báo một lần; hạ quota đột ngột chỉ ra một cảnh báo |
| F1 BẮT BUỘC | Chống chỉnh đồng hồ | ✅ | Lùi đồng hồ không làm tăng quota (ngày "watermark"), gửi cảnh báo `clock_tamper` |
| F1 NÊN CÓ | Ngân sách theo nhóm ứng dụng (vd: trò chơi 45 phút) | ❌ | Chưa làm |
| F1 CÓ THÌ TỐT | Thưởng giờ khi hoàn thành nhiệm vụ | ❌ | Chưa làm (có "cộng 15 phút" thủ công) |
| **F2** BẮT BUỘC | Chặn ứng dụng theo tên + SHA-256 | ✅ | Bản sao đổi tên vẫn bị nhận ra và đóng (0,5 s) |
| F2 BẮT BUỘC | Đóng tiến trình + cửa sổ giải thích | ✅ / 🟡 hình ảnh | Notification ghi lý do và người đặt luật |
| F2 BẮT BUỘC | DNS proxy 127.0.0.1:53, chặn tên miền + miền con; ≥ 95% / 0 dương tính giả | ✅ | `scripts/eval_f2.py`: **48/50 = 96%**, **0/20** trang giáo dục bị chặn nhầm |
| F2 BẮT BUỘC | Phân loại 6 nhóm, mặc định cho 6–11 tuổi, ≥ 200 mục | ✅ | 208 tên miền + 46 ứng dụng + 12 điểm DoH = **266 mục** (`docs/CLASSIFICATION.md`) |
| F2 BẮT BUỘC | SafeSearch bằng bản ghi DNS | ✅ / 🟡 | `google.com` → CNAME `forcesafesearch.google.com`. **Cần thử bằng `nslookup` và trình duyệt** sau khi chạy `set_dns.bat on` |
| **F3** BẮT BUỘC | Lược đồ sự kiện đóng | ✅ | Test sản phẩm: các trường trả về đúng lược đồ, không có trường nội dung |
| F3 BẮT BUỘC | Biểu đồ ngày/tuần, top 10 ứng dụng, top 10 tên miền, số lần bị chặn, danh sách yêu cầu | ✅ | `child_detail.html`, `requests.html` |
| F3 BẮT BUỘC | Màn hình "Hôm nay em đã dùng gì" cho trẻ | ✅ | Tab trong khay + `child_view.html` |
| F3 BẮT BUỘC | Lưu 90 ngày + tự xóa; nút "Xóa toàn bộ dữ liệu của con tôi" xóa cả server và agent | ✅ | Vòng purge chạy khi server khởi động và theo chu kỳ; lệnh WS `delete_local_data` |
| F3 BẮT BUỘC | `PRIVACY.md` dạng bảng | ✅ | `docs/PRIVACY.md` |
| **F4** BẮT BUỘC | 1 phụ huynh : n trẻ : m thiết bị | ✅ | Mô hình `User` → `Child` → `Device` |
| F4 BẮT BUỘC | Policy có hiệu lực ≤ 60 s; lệnh khẩn ≤ 5 s | ✅ | WS khóa **0,11 s**, mở khóa **0,07 s**; policy đẩy qua WS, dự phòng bằng heartbeat 60 s |
| F4 BẮT BUỘC | Policy có số phiên bản + HMAC | ✅ | Khóa HMAC riêng từng thiết bị; policy sửa tay trên máy bị từ chối → fail-closed + cảnh báo `policy_tampered` |
| F4 BẮT BUỘC | Nhật ký: ai, lúc nào, IP, giá trị cũ → mới; trẻ được xem | ✅ | `audit.html`; bản cho trẻ ẩn IP |

### 4.3. Bảo mật (F5)

| Hạng mục | Trạng thái | Hiện thực |
|---|---|---|
| Mật khẩu phụ huynh | ✅ | **scrypt** (`hashlib.scrypt`); tối thiểu 10 ký tự; khóa 15 phút sau 5 lần sai (HTTP 423); giới hạn tần suất theo IP (slowapi). TOTP (điểm cộng) **chưa làm** |
| Phiên làm việc | ✅ | Cookie `ogk_session` HttpOnly, SameSite=Lax, Secure khi bật HTTPS; hạn 12 giờ; phiên lưu phía server, đăng xuất là hủy; CSRF double-submit cho mọi thao tác ghi |
| Kênh truyền | ✅ / 🟡 | TLS ≥ 1.2 (`ssl_minimum_version`), chứng chỉ tự ký (`gen_cert.py`), agent chốt SHA-256 chứng chỉ (`--pin`) và từ chối khi không khớp. Chưa chạy cả luồng HTTPS trong test sản phẩm |
| Định danh thiết bị | ✅ | Access JWT 15 phút + refresh token xoay vòng (chỉ lưu bản băm); gỡ thiết bị thì tăng `token_version` (thu hồi) |
| Dữ liệu lưu trữ | ✅ | AES-GCM cho tên trẻ, ghi chú, họ tên, hostname, nội dung yêu cầu; khóa lấy từ biến môi trường hoặc `.secrets/` bọc DPAPI; không có khóa viết cứng trong mã |
| Phân quyền | ✅ | parent / child_view / admin; kiểm tra quyền sở hữu ngay trong truy vấn (`server/permissions.py`) |
| Đặc quyền cục bộ | 🟡 | `install_service.bat` đặt ACL cho `C:\ProgramData\OGK` (chỉ SYSTEM/Administrators ghi), cấu hình tự khởi động lại bằng `sc failure`. Phụ huynh phải tự đảm bảo tài khoản của trẻ không phải admin (ghi trong `docs/installation.md`) |
| Chống lạm dụng | ✅ | Không có chế độ ẩn; không có khay trong 180 s thì gửi cảnh báo `tray_unavailable`, mở khóa và tự dừng; `docs/LEGAL_USE.md` nêu phạm vi sử dụng hợp pháp |

### 4.4. Danh mục cấm

| # | Điều cấm | Trạng thái | Căn cứ |
|---|---|---|---|
| 1 | Đọc tin nhắn, email, tài liệu | ✅ Không vi phạm | Mã nguồn không dùng `GetWindowText`, `SetWindowsHookEx`, chụp màn hình, clipboard, IMAP/POP |
| 2 | Ẩn tiến trình/dịch vụ, rootkit, chống gỡ kiểu mã độc | ✅ Không vi phạm | Service có tên và mô tả rõ ràng; có `uninstall_service.bat`; không ẩn cửa sổ hay file; thiếu khay thì tự dừng |
| 3 | Gửi dữ liệu tới bên thứ ba | ✅ Không vi phạm | Agent chỉ gọi server của phụ huynh và API cục bộ. DNS chuyển tiếp tới **DNS gốc của mạng** (đọc từ registry). Web không tải tài nguyên từ CDN ngoài |
| 4 | Thử nghiệm trên trẻ thật hoặc máy người khác không có đồng ý | ✅ Không vi phạm | Test chạy trên máy của chính nhóm, dùng thư mục tạm và tiến trình giả; dữ liệu kiểm thử F2 chỉ dùng miền mô phỏng `.example`, **không có tên miền người lớn thật** |

> **Lưu ý để bảo vệ:** nếu không đọc được DNS gốc từ registry, agent dùng dự phòng `8.8.8.8` (`shared/constants.py`, `DNS_UPSTREAM_HOST`). Đây là phân giải DNS thông thường, không gửi dữ liệu của trẻ, nhưng giảng viên có thể hỏi về điều cấm #3. Có thể đặt `OGK_DNS_UPSTREAM` hoặc `dns_upstream` thành DNS của router/trường để không phải dùng dự phòng.

---

## 5. Quyết định thiết kế (dùng khi vấn đáp)

| Quyết định | Lý do |
|---|---|
| **Fail-closed** sau 7 ngày mất kết nối | Fail-open thì trẻ chỉ cần rút mạng là thoát luật. Số khẩn cấp vẫn hiện, web trường vẫn vào được |
| Khóa theo **tập lý do** (`quota`/`schedule`/`remote`/`fail_closed`) | Các nguồn khóa không ghi đè nhau; mở một loại khóa không vô tình gỡ loại khác |
| "Mở khóa" chỉ miễn hạn mức/lịch hết ngày **khi đang khóa vì quota/schedule** | Phụ huynh khóa nhanh 5 phút rồi mở lại thì không được làm mất luôn hạn mức và giờ đi ngủ của cả ngày |
| Khóa máy là **đóng ngay** mọi ứng dụng ngoài danh sách cho phép | Đề yêu cầu khóa trong 5 giây. Đã có cảnh báo 10/5/1 phút và 60 s ân hạn để lưu bài |
| "Xóa dữ liệu của con" **giữ lại bộ đếm cưỡng chế** (policy, lý do khóa, phút đã dùng) | Nếu không, xóa dữ liệu sẽ reset quota của trẻ. Khi gỡ thiết bị thì xóa toàn bộ |
| **scrypt** thay Argon2id | Đề cho phép; có sẵn trong thư viện chuẩn, không thêm phụ thuộc |
| Phiên phía server + CSRF thay vì JWT trong localStorage | Lỗi XSS không lấy được cookie HttpOnly; đăng xuất hủy phiên thật |
| DNS upstream = DNS gốc của mạng | Không đưa thêm bên thứ ba (điều cấm #3) |
| Nhóm "không phù hợp" chỉ gồm miền `.example` mô phỏng | Đề cấm dùng tên miền nội dung người lớn thật |
| Khóa ký policy riêng từng thiết bị: `HMAC(master, "ogk-policy-device:<id>")` | Lộ khóa của một máy không giả được policy cho máy khác |
| Thu hồi thiết bị phát hiện ở heartbeat kế tiếp (~60 s) | WS báo ngay, nhưng heartbeat là đường chắc chắn; không hứa "dừng tức thì" |

---

## 6. Cài đặt và chạy

```bash
# Môi trường
conda env create -f environment.yml && conda activate computer_network

# Server (dev)
python -m server.db.init_db                    # lần đầu: tạo bảng + admin + phụ huynh demo
python -m uvicorn server.main:app --reload     # http://127.0.0.1:8000

# Dashboard: Đăng ký → Thêm hồ sơ trẻ → Chi tiết → "Tạo mã ghép đôi"

# Agent (máy của trẻ)
python -m agent.enroll --code <MÃ>             # đọc điều khoản, gõ y
python -m agent.main --dev                     # lõi + biểu tượng khay trong 1 tiến trình

# Cài thật (quyền admin, cần pywin32)
pip install pywin32 && python -m pywin32_postinstall -install
scripts\gen_cert.bat                           # HTTPS + lấy mã --pin
scripts\install_service.bat
scripts\set_dns.bat on                         # bật lọc web (off để trả lại)
scripts\uninstall_service.bat                  # gỡ
```

Chi tiết: `docs/installation.md`. Hướng dẫn dùng cho phụ huynh và trẻ: `docs/usage.md`.

### Biến môi trường

| Biến | Mặc định | Ý nghĩa |
|---|---|---|
| `OGK_SERVER_HOST` / `OGK_SERVER_PORT` | 127.0.0.1 / 8000 | Địa chỉ server |
| `OGK_USE_HTTPS`, `OGK_SSL_CERT`, `OGK_SSL_KEY` | false, `certs/*.pem` | HTTPS |
| `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY` | tự sinh vào `.secrets/` (DPAPI) | Khóa JWT, AES-GCM, ký policy |
| `OGK_SECRETS_DIR` | `.secrets/` | Thư mục khóa bí mật |
| `OGK_DB_PATH` | `server/ogk.db` | Tệp SQLite |
| `OGK_AGENT_DATA_DIR` | `agent/` (dev), `C:\ProgramData\OGK` (service) | Dữ liệu agent |
| `OGK_DNS_UPSTREAM` | DNS gốc của mạng | Upstream cho DNS proxy |
| `OGK_ADMIN_PASSWORD`, `OGK_DEMO_PASSWORD` | ngẫu nhiên | Mật khẩu do `init_db` tạo |
| `OGK_CORS_ORIGINS`, `OGK_TRUST_PROXY`, `OGK_ENV` | — | CORS, tin `X-Forwarded-For`, chế độ production |

### Hằng số quan trọng (`shared/constants.py`)

Quét ứng dụng 2 s · kiểm tra hạn mức/lịch 5 s · ngưỡng rảnh 300 s · ân hạn 60 s · cảnh báo 10/5/1 phút · heartbeat 60 s · gửi sự kiện 30 s · fail-closed sau 7 ngày · lưu dữ liệu 90 ngày · chờ khay 180 s · API cục bộ cổng 9999 · DNS 127.0.0.1:53.

---

## 7. Kiểm thử và bằng chứng

| Loại | Lệnh | Kết quả (05/11/2026) |
|---|---|---|
| Unit + tích hợp + e2e (uvicorn thật, WebSocket thật) | `python -m pytest -q -p no:cacheprovider` | **144 passed**, 0 failed (21 file test) |
| Tiêu chí F2 | `python scripts/eval_f2.py` | **96%** chặn (48/50), **0/20** chặn nhầm trang giáo dục → ĐẠT |
| Test sản phẩm thật (agent thật + server thật trên Windows, tiến trình giả trong sandbox) | harness `run_product_test.py` | **50/50 PASS** (258 s) |

Hai tên miền lọt trong bộ F2 (`mastodon.social`, `www.kik.com`) là hai mạng xã hội cố ý đưa vào nhưng không có trong bảng phân loại. Kết quả được báo cáo trung thực.

**Ba lỗi thật do test sản phẩm tìm ra (đã sửa, có test hồi quy):**
1. Mở khóa từ xa làm mất hạn mức của cả ngày → chỉ miễn khi máy đang khóa vì quota/schedule.
2. Hạ quota còn 1 phút thì bắn liền 3 cảnh báo → chỉ báo một lần với ngưỡng nhỏ nhất.
3. Gỡ thiết bị xong, sự kiện chưa gửi vẫn nằm trên máy của trẻ → xóa khi agent dừng.

---

## 8. Việc còn lại

### 8.1. Cần kiểm tra tay (không tự động hóa được)
- [ ] Biểu tượng khay, popup và màn hình khóa (`python -m agent.main --dev`).
- [ ] Windows Service chạy dưới SCM: cài `pywin32` (hiện **chưa có** trong môi trường `computer_network`), chạy `install_service.bat` trên máy ảo hoặc tài khoản thử.
- [ ] `set_dns.bat on` rồi kiểm tra SafeSearch và chặn web bằng `nslookup` **và trình duyệt** (đề yêu cầu cả hai).
- [ ] Đo sai số đếm giờ trong 1 giờ so với đồng hồ bấm tay (≤ ±30 s).
- [ ] Luồng HTTPS đầy đủ: `gen_cert.py` + `--pin`, và thử với chứng chỉ sai.
- [ ] Demo "đặt quota 3 phút → khóa đúng hạn" và "lùi đồng hồ 3 giờ" trên máy thật.

### 8.2. Để đạt điểm khá/giỏi
- [ ] **F1 NÊN CÓ:** ngân sách theo nhóm ứng dụng (hai bộ đếm độc lập, vd: học tập không giới hạn, trò chơi 45 phút).
- [ ] F5 điểm cộng: TOTP hai yếu tố.
- [ ] F1 CÓ THÌ TỐT: thưởng giờ theo nhiệm vụ.

### 8.3. Báo cáo và vấn đáp
- [ ] Đặc tả giao thức §2.3 trong báo cáo (đề bắt buộc). Lấy từ mục 3 của tài liệu này và `docs/api.md`.
- [ ] Kịch bản demo: đăng ký → ghép đôi → chặn ứng dụng/web → khóa/mở từ xa → hết quota → yêu cầu của trẻ → nhật ký → xóa dữ liệu.
- [ ] Đoạn giải thích các quyết định ở mục 5.

### 8.4. Kỹ thuật
- [ ] Commit toàn bộ thay đổi (hiện ~95 mục chưa commit trên `vibe-coding-branch`, commit cuối `b603aac`).
- [ ] `.gitignore`: thêm `block_notifications.jsonl` (dòng `agent/notifications.jsonl` hiện tại sai tên file).
- [ ] `server/ogk.db` cũ dùng lược đồ trước đây: lần chạy server đầu tiên sẽ sao lưu thành `ogk.legacy-<thời gian>.db` rồi tạo mới. Cần đăng ký và ghép đôi lại.
- [ ] Dọn khoảng 770 cảnh báo deprecation (`datetime.utcnow`, `@app.on_event`). Chỉ là thẩm mỹ.
