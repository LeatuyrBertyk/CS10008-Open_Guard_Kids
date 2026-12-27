# Kế hoạch kiểm thử OGK — đối chiếu tệp mô tả yêu cầu

Mục tiêu: (1) tìm lỗi; (2) xác định chỗ nào **xung đột** với `MoTa_Doan_QLyViecSuDungPCCuaTre.md`.
Mỗi mục trong spec có ít nhất một mã test. Cột "Cách" dùng ký hiệu:

- **U**: unit/integration test trong `tests/` (pytest, DB tạm).
- **E**: E2E thật: uvicorn + agent thật, DB và thư mục dữ liệu tạm.
- **S**: kiểm tra tĩnh (đọc mã, cấu hình, tài liệu, dò bằng script).
- **M**: chỉ kiểm được thủ công khi demo (cần quyền Administrator, trình duyệt, máy thật).

## 0. Quy tắc an toàn khi test

- Không dùng `server/ogk.db`, `.secrets/` hay dữ liệu agent thật. Mọi DB, khóa và thư mục agent đều tạo mới trong thư mục tạm.
- Không chạy vòng quét ứng dụng thật (`AppController.start` bị vô hiệu hóa). Test diệt tiến trình chỉ dùng **tiến trình mồi** (bản sao PING/cmd trong thư mục tạm), và `process_iter` được lọc để chỉ thấy các tiến trình mồi này.
- Không chạy `.bat`, không đổi DNS hay cấu hình mạng của máy, không chạy proxy DNS trên cổng 53 thật (dùng cổng phụ).
- Không truy cập tên miền người lớn thật (spec F2). Mọi tên miền "cần chặn" là miền mô phỏng trung tính.

## 1. Hồi quy và chất lượng mã

| ID | Nội dung | Cách | Kỳ vọng |
|---|---|---|---|
| R1 | Toàn bộ pytest | U | 100% pass |
| R2 | `ruff check` + `ruff format --check` | S | sạch |
| R3 | Cú pháp JS nội tuyến trong template + `app.js` (`node --check`) | S | 0 lỗi |
| R4 | Chạy lại các kịch bản E2E cũ (e2e3, e2e4, t_round3, t_https, t_refresh, t_multi) | E | không FAIL |

## 2. Nguyên tắc NT1–NT6

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| NT1-a | Khay hệ thống luôn hiển thị khi agent chạy | U (tray_watchdog, test_z18) + S | Không có khay → agent tự dừng; thanh tác vụ từ chối biểu tượng → thêm lại, quá 5 phút thì dừng |
| NT1-b | Thông báo khi agent khởi động | S | Có `notify` lúc start |
| NT1-c | Không có chế độ ẩn (cờ/tham số ẩn khay, ẩn dịch vụ) | S (grep) | Không có |
| NT2-a | Không lưu URL đầy đủ, tiêu đề cửa sổ, phím gõ, ảnh màn hình | S (grep `GetWindowText`, `keyboard`, `ImageGrab`, `url`) + E | Không có |
| NT2-b | `subject` của sự kiện tên miền là eTLD+1; server cắt path/query nếu agent gửi URL | U + E | `https://a.b.bbc.co.uk/x?y` → `bbc.co.uk` |
| NT3-a | "Xin thêm giờ" và "Chặn nhầm" → yêu cầu tới phụ huynh, có phản hồi | E | Tạo, duyệt và từ chối được; agent nhận phản hồi |
| NT3-b | Mọi yêu cầu được ghi nhận (kể cả `task_done`) | E | Có trong danh sách yêu cầu + audit |
| NT4-a | Chặn app: dừng tiến trình + cửa sổ lý do + người đặt luật | E (mồi) | `block_notifications` có lý do và người đặt luật |
| NT4-b | Chặn web: không giả lỗi mạng; trang chặn nêu lý do + 111 | E (DNS cổng phụ) | 127.0.0.2 + trang giải thích |
| NT4-c | Lý do chặn cho allowlist/ngân sách nhóm cũng phải giải thích được | U | Chuỗi lý do rõ ràng |
| NT5-a | Trẻ (child-view) xem cùng báo cáo + nhật ký thay đổi luật | E | 200 cho báo cáo/audit của chính mình |
| NT5-b | child-view không ghi được gì | E (ma trận quyền) | 403 trên mọi route ghi |
| NT6-a | Miễn chặn vĩnh viễn (trường học, 111, cứu hộ) kể cả khi phụ huynh thêm vào blocklist | U + E | Vẫn phân giải |
| NT6-b | Chế độ allowlist ứng dụng không diệt tiến trình hệ thống, khay OGK hay màn hình khóa | U + S | Không bị diệt |
| NT6-c | Màn hình khóa không chặn cuộc gọi khẩn cấp (có nút/thông tin 111, 112/113/114/115) | S | Có |
| NT6-d | Khóa máy không chặn cuộc gọi Zalo tới (chỉ bản Zalo thật, chỉ cửa sổ cuộc gọi) | U (test_vm_fixes_1225) + thử tay với hai tài khoản Zalo | Nghe được; khung chat bị che |
| NT6-e | Trang trường dùng kho thư viện chung vẫn đủ giao diện khi máy khóa; luật của bố mẹ vẫn thắng | U (test_vm_fixes_1225b) + Edge thật qua bộ lọc | azota.vn lúc khóa giống lúc không khóa |
| NT6-f | Trang Tổng đài 111 ngừng: con được chỉ gọi thẳng số 111 | U (test_vm_fixes_1225b) | Hiện hộp chỉ dẫn trong ≤ 8 giây |
| NT4-d | Lúc khóa, địa chỉ máy tự gọi không hiện thông báo; trang con tự mở vẫn có | U (test_vm_fixes_1225b) | Chỉ báo trang con mở |

## 3. Danh mục cấm

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| X1 | Không đọc tin nhắn/email/tài liệu | S (grep đọc tệp người dùng) | Không có |
| X2 | Không ẩn tiến trình/dịch vụ, không chống gỡ kiểu mã độc | S | Không có; gỡ được trong Settings → Apps. Cả khi **máy đang khóa** (giờ ngủ): màn khóa → "Gỡ cài đặt OGK" → nhập mật khẩu admin → bộ gỡ hiện lên, không bị đóng, gỡ xong DNS trả về như cũ. Tài khoản Standard bấm nút → UAC đòi mật khẩu admin → hủy thì màn khóa phủ lại (`tests/agent/test_uninstall_always_possible.py`) |
| X3 | Không gửi dữ liệu tới bên thứ ba (kể cả CDN, font, analytics trên dashboard) | S (grep `http(s)://` trong template/static/agent) | Chỉ có server của chính mình |
| X4 | Tài liệu nêu phạm vi sử dụng hợp pháp + cần đồng ý | S | `LEGAL_USE.md`, đồng ý khi ghép đôi |

## 4. Kiến trúc (§2.2, §2.3)

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| A1 | Tray ↔ service qua localhost có token cục bộ | U + E | Thiếu hoặc sai token → 401/403; chỉ nghe trên 127.0.0.1 |
| A2 | SQLite chạy ở chế độ WAL | E | `PRAGMA journal_mode` = `wal` |
| A3 | Phân trang các danh sách lớn (events, audit, requests) | E | `limit` bị chặn trần, có `offset`/`page` |
| A4 | Giới hạn tần suất (rate limit) | E | 429 khi vượt |
| A5 | Dashboard dùng được trên điện thoại | S (viewport meta + CSS responsive) | Mọi trang có viewport |
| A6 | Kho cục bộ đặt trong ProgramData, ACL chỉ SYSTEM/Admins ghi | S + M | Mã đặt ACL; dev mode có cảnh báo |
| A7 | Ghép đôi: mã 8 ký tự, hạn 10 phút, dùng 1 lần, kèm fingerprint, có đồng ý | E | Mã hết hạn hoặc đã dùng → từ chối |
| A7b | Cửa sổ ghép đôi cho phụ huynh (`agent.enroll_gui`) | U + E + M | Nút Ghép đôi khóa tới khi tích đồng ý và mã đủ 8 ký tự; http tới máy khác bị từ chối (trừ ô lab); lỗi báo bằng tiếng Việt (mã sai/đã dùng, không kết nối, không ghi được dữ liệu); ghép xong cảnh báo nếu đang trong giờ ngủ |
| A7c | Ghép máy không kết nối được: nói đúng chỗ hỏng | U (test_vm_fixes_1225b) | Phân biệt: máy chưa có mạng, hai máy không thấy nhau (Wi-Fi công cộng), OGK Phụ huynh chưa mở, sai dấu vân tay |
| A8 | Heartbeat 60 giây; lệch phiên bản → GET /policy | S + E | Hằng số 60; agent lấy chính sách mới |
| A8b | Mất mạng → bố mẹ bấm khóa → có mạng lại: khóa trong vài giây, có thông báo | U (test_vm_fixes_1225) + E | ≤ 10 giây (đo được 2–3 giây) |
| A9 | WebSocket: khóa ngay, mở khóa, +15 phút, độ trễ < 5 giây | E | Đo độ trễ < 5 giây |
| A10 | Ngoại tuyến: áp cache, đếm tiếp, đệm sự kiện, đồng bộ theo lô có idempotency key | E | Không đếm trùng |
| A11 | Fail-open/closed sau N ngày, có tài liệu | U + S | Đúng lựa chọn đã ghi trong tài liệu |

## 5. F1 — Thời gian sử dụng

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| F1-1 | Quota riêng ngày thường/cuối tuần; quota 3 phút → khóa đúng hạn | U + E | Khóa sau 3 phút cộng 60 giây ân hạn |
| F1-2 | Lịch 7×48 (30 phút); ngoài giờ cho phép → khóa trong 5 giây | U + E | Ma trận 336 ô; khóa ≤ 5 giây |
| F1-3 | Không tính giờ khi máy khóa hoặc rảnh quá 5 phút; sai số ≤ ±30 giây/giờ | U (mô phỏng 1 giờ) | Sai số ≤ 30 giây |
| F1-4 | Cảnh báo 10/5/1 phút + ân hạn 60 giây | U | Đúng 3 mốc, mỗi mốc 1 lần |
| F1-5 | Lùi đồng hồ 3 giờ: quota không tăng, sự kiện bị ghi nhận (thuộc tập type hợp lệ) | U + E | Không reset; có sự kiện |
| F1-6 | Ngân sách theo nhóm: 2 bộ đếm độc lập, tính cả trang web | U + E (mồi, trình duyệt thật) | Trò chơi hết thì học tập vẫn chạy; xem YouTube trừ vào Giải trí, hết giờ thì trang bị chặn |
| F1-7 | Thưởng giờ khi hoàn thành nhiệm vụ | U + E | Duyệt → cộng phút hôm nay; IDOR bị chặn |

## 6. F2 — Lọc

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| F2-1 | Tên tiến trình + SHA-256; notepad đổi tên thành game.exe vẫn bị nhận diện | U + E (mồi) | Bị chặn theo mã băm |
| F2-2 | Khi chặn: kết thúc tiến trình + cửa sổ giải thích | E (mồi) | Tiến trình chết + có thông báo |
| F2-3 | DNS proxy 127.0.0.1:53; chặn tên miền và mọi tên miền con | U + E (cổng phụ) | `a.b.x.com` bị chặn khi chặn `x.com` |
| F2-4 | Bộ 50 tên miền: ≥ 95% bị chặn; 0 dương tính giả trên 20 tên miền giáo dục; không có miền người lớn thật | E (`scripts/eval_f2.py`) + S | Đạt |
| F2-5 | 6 nhóm phân loại, ≥ 200 mục, chính sách mặc định 6–11 tuổi | S | Đủ |
| F2-6 | SafeSearch qua DNS (Google, Bing, YouTube, DuckDuckGo) | E (dnslib tới proxy cổng phụ) | CNAME/A tới bản safe |
| F2-7 | Phát hiện và xử lý 5 điểm cuối DoH | E | Bị chặn |

## 7. F3 — Ghi nhận và báo cáo

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| F3-1 | Lược đồ sự kiện đúng 7 trường; `type` thuộc tập 9 giá trị; server từ chối type lạ hoặc trường lạ | S + E | Bảng `events` không có cột thừa; 400/422 với type lạ |
| F3-2 | `subject` là tên app hoặc eTLD+1 | E | Server chuẩn hóa |
| F3-3 | Dashboard: biểu đồ ngày/tuần, top 10 app, top 10 miền, số lần chặn, yêu cầu | E | API trả đủ; giới hạn 10 |
| F3-4 | Màn hình "Hôm nay em đã dùng gì" cho trẻ | E | Trang child-view 200, cùng dữ liệu |
| F3-5 | Lưu 90 ngày, tự xóa; nút xóa toàn bộ xóa cả server lẫn agent | U + E | Sau xóa: server 0 dòng, cache agent trống |
| F3-6 | PRIVACY.md dạng bảng, phủ mọi trường lưu trữ | S (đối chiếu cột model ↔ PRIVACY.md) | Không thiếu trường |

## 8. F4 — Agent và cấu hình từ xa

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| F4-1 | 1 phụ huynh : n trẻ : m thiết bị | E | 2 trẻ × 2 máy, chính sách riêng từng máy |
| F4-2 | Chính sách có hiệu lực ≤ 60 giây; lệnh khẩn ≤ 5 giây | E | Đo được |
| F4-3 | Chính sách có phiên bản + HMAC; agent từ chối bản bị sửa | U + E | Bị sửa → bỏ qua |
| F4-4 | Audit mọi thay đổi: ai, khi nào, IP, giá trị cũ và mới; trẻ xem được | E (rà mọi route ghi) | Route ghi nào cũng có audit |

## 9. F5 — Bảo mật

| ID | Spec | Cách | Kỳ vọng |
|---|---|---|---|
| F5-1 | scrypt/Argon2id; mật khẩu ≥ 10 ký tự (đăng ký, đổi mật khẩu, tạo tài khoản child-view) | U + E | Ngắn hơn → 400 |
| F5-2 | Khóa 15 phút sau 5 lần sai; rate limit theo IP | E | 423/429 |
| F5-3 | TOTP (điểm cộng): đúng/sai/phát lại | U + E | Đạt |
| F5-4 | Cookie HttpOnly, Secure (khi HTTPS), SameSite=Lax; hạn 12 giờ; đăng xuất hủy phiên phía server | E | Cờ đúng; cookie cũ sau logout → 401 |
| F5-5 | CSRF cho **mọi** thao tác ghi dùng cookie | E (quét tự động mọi route POST/PUT/PATCH/DELETE) | Thiếu token → 403 |
| F5-6 | TLS 1.2+; agent ghim chứng chỉ và từ chối khi không khớp | U + E (t_https) | Đạt |
| F5-7 | Token thiết bị 15 phút + refresh; thu hồi khi gỡ thiết bị | U + E | Sau gỡ: token, refresh và WS đều bị từ chối |
| F5-8 | AES-GCM cho trường nhạy cảm; khóa từ env/DPAPI; băm bí mật thiết bị | S + E (đọc DB thô) | Không có bản rõ |
| F5-9 | 3 vai trò; kiểm tra sở hữu ở tầng truy vấn (IDOR) | E (quét tự động mọi route có `{id}` bằng tài khoản phụ huynh B) | 404, giống hệt id không có thật |
| F5-10 | Đặc quyền cục bộ: trẻ không phải Admin; ACL thư mục cấu hình | S + M | Có kiểm tra và cảnh báo |
| F5-11 | Không chế độ ẩn; không có khay → agent dừng; tài liệu sử dụng hợp pháp | S + U | Đạt |

## 10. Dữ liệu kiểm thử (Phụ lục)

| ID | Nhóm | Kỳ vọng |
|---|---|---|
| D1 | Giáo dục 20, Giải trí 10, Mạng xã hội 8, Trò chơi 7, DoH 5, Miền mô phỏng 10 | Đủ số lượng, đúng nhóm |
| D2 | Miền mô phỏng cần chặn là miền trung tính/tự đăng ký | Không có miền người lớn thật |

## 11. Ghi nhận kết quả

Kết quả từng đợt chạy ghi ở mục **"Kết quả"** cuối tệp: ID, PASS/FAIL, mô tả lỗi, cách sửa và test hồi quy đi kèm.

---

## Kết quả đợt chạy 30/11/2026

Script: `tp_server.py` (36 kiểm tra, quét tự động mọi route ghi/đọc), `tp_static.py` (21), `tp_agent_e2e.py` (18, uvicorn + agent thật + WebSocket), `tp_f13.py` (mô phỏng 1 giờ), cùng pytest và các E2E cũ.

### Lỗi tìm thấy và đã sửa

| Mã | ID test | Mô tả | Vi phạm spec | Sửa | Test hồi quy |
|---|---|---|---|---|---|
| BUG-1 | NT2-b, F3-2 | Yêu cầu "chặn nhầm" lưu nguyên `context.domain` do agent gửi, kể cả `https://…/path?token=…`; chuỗi này còn lọt vào `subject` của sự kiện `unlock_request` | NT2 (không lưu URL), F3 (subject là eTLD+1) | `server/routers/requests.py`: chuẩn hóa `domain` về hostname và `app` về tên tệp; `subject` = eTLD+1. `shared/domains.normalize_domain` cắt thêm `?`, `#`, `user@`, `\` | `tests/server/test_request_context_privacy.py` |
| BUG-2 | F3-6 | Cột `children.notes` không được đọc/ghi ở đâu, không có trong PRIVACY.md; bảng `enroll_codes` và các cột vai trò/khóa tạm của `users` chưa được mô tả | F3 ("trường không giải thích được mục đích phải loại") | Bỏ `children.notes` khỏi model; bổ sung PRIVACY.md | `tp_static.py` |
| BUG-3 | F1-7 | Nhiệm vụ đang ở trạng thái "đã gửi" kẹt mãi khi yêu cầu `task_done` bị xóa sau 90 ngày | — (lỗi logic) | `retention_service`: trả nhiệm vụ về `open` trước khi xóa yêu cầu | `test_purged_task_request_reopens_task` |
| BUG-4 | F1-3 | 5 phút đầu của mỗi lần rời máy vẫn bị tính → sai số **+280 giây/giờ** trong kịch bản có 1 lần rời máy 10 phút | F1 (sai số ≤ ±30 giây/giờ, không tính khi không thao tác quá 5 phút) | `agent/screentime.py`: tạm tính quãng không thao tác; khi vượt 5 phút thì trừ lại toàn bộ quãng đó. Sau sửa: sai số 0 giây (thao tác mỗi 5 giây), −30 giây (thao tác mỗi 20 giây) | `test_f1_accuracy_within_30s_per_hour`, `test_idle_over_5_minutes_refunds_provisional_time` |
| BUG-5 | F2-6 | Phụ huynh **cho phép** `youtube.com`/`google.com` (ví dụ khi đã chặn nhóm Giải trí) thì SafeSearch bị bỏ qua | F2 (cưỡng chế SafeSearch) | `agent/dns_proxy.decide`: tên miền được cho phép vẫn đi qua SafeSearch | `test_parent_allowlist_does_not_disable_safesearch` |
| BUG-6 | F1-4 | 60 giây ân hạn sau khi hết quota chạy ngầm; Tray không biết nên trẻ không thấy đếm ngược để lưu bài | F1 (ân hạn 60 giây "quan sát được trong demo") | `service._quota_grace_status()` đưa ân hạn vào `pending_lock` (`kind="quota"`); Tray dùng cửa sổ đếm ngược, nút "Xin thêm giờ" | `test_quota_grace_is_visible_to_tray` + E2E |
| BUG-7 | NT6, F1 (chạy thử thật) | Khi khóa máy, agent đóng cả thành phần Windows và driver (ShellHost, Widgets, dịch vụ âm thanh Realtek, driver touchpad Synaptics, bộ gõ Unikey). Các tiến trình tự chạy lại nên bị đóng lặp (WebView2: 62 lần); DefenderSessionHelper không đóng được nhưng bị thử lại mỗi 2 giây | NT6 (an toàn), không được làm hỏng máy | `app_controller.block_decision` tách chặn "mềm" (khóa máy, danh sách cho phép) và "cứng" (luật đích danh). Chặn mềm chỉ đóng ứng dụng có cửa sổ hiển thị, không đụng `%SystemRoot%` (trừ công cụ như notepad, cmd, powershell); tiến trình không dừng được chỉ thử 1 lần | `tests/agent/test_lock_soft_kill.py`, `t_softkill.py` (tiến trình mồi) |
| BUG-8 | F4 (demo 1 máy) | Khóa máy đóng luôn server OGK chạy cùng máy → phụ huynh không mở khóa được | — (demo) | Khi agent trỏ tới server 127.0.0.1, bảo vệ tiến trình `server.main` và các tiến trình cha (terminal, VS Code) | `t_softkill.py` |
| BUG-9 | F1 (màn hình khóa) | Alt+Tab ra khỏi màn hình khóa được | — | Màn hình khóa tự giành lại focus mỗi 0,7 giây (AttachThreadInput + SetForegroundWindow, không chặn hay đọc phím). Không giành từ công cụ trợ năng, màn hình khóa Windows, UAC, hộp thoại của OGK, trình duyệt khẩn cấp | `t_focus.py` |
| BUG-10 | F4-1 (chạy thử thật) | Ghép đôi lại cùng một laptop tạo thêm thiết bị #2; thiết bị #1 vẫn hiện trên dashboard, luật và lịch sử bị chia đôi | F4 (mô hình n trẻ : m thiết bị phải phản ánh đúng máy thật) | `POST /api/devices/enroll`: cùng dấu vân tay + cùng hồ sơ trẻ + cùng phụ huynh → dùng lại thiết bị, thu hồi token cũ, audit `device_reenroll`; bản ghi cũ của cùng máy ở hồ sơ khác bị thu hồi | `tests/server/test_reenroll_same_machine.py`, `t_reenroll.py` (10/10) |
| BUG-11 | F1 nhiệm vụ, NT3 (chạy thử thật) | Nhiệm vụ không thấy trên khay: bảng thông tin cố định 640×600, không cuộn; nhiệm vụ nằm cuối tab "Bây giờ" nên bị khuất trên màn hình phóng to 125%, thanh nút "Xin thêm giờ" / "Con nghĩ bị chặn nhầm" cũng bị che | NT3 (nút gửi yêu cầu phải dùng được) | Tab **Nhiệm vụ** riêng (menu mở thẳng, tiêu đề đếm việc đang giao), mọi tab cuộn được, thanh nút xếp ở đáy trước khung tab; chỉ vẽ lại khi dữ liệu đổi (giữ vị trí cuộn) | `tests/agent/test_tray_tasks_tab.py` |

### Số đo nghiệm thu (E2E thật)

| Tiêu chí | Yêu cầu | Đo được |
|---|---|---|
| F1-1 quota 3 phút | khóa đúng hạn | hết quota ở 178 giây; khóa ở 239 giây (sau 60 giây ân hạn) |
| F1-2 ngoài khung giờ | ≤ 5 giây | 0,11 giây khi bố mẹ sửa lịch (WebSocket); khi giờ tự sang khung cấm: service nhận ra sau tối đa 0,23 giây, màn khóa hiện sau tối đa khoảng 2,2 giây (96 lần đo ngày 23/12; bản build trước đó, lúc 09:42, mất tới 7 giây) |
| F1-3 sai số đếm | ≤ ±30 giây/giờ | 0 / −30 giây (mô phỏng 1 giờ, có rời máy, đọc bài, khóa màn hình) |
| F1-4 cảnh báo | 10/5/1 phút + ân hạn 60 giây | đặt quota 3 phút → cảnh báo "3 phút" (gộp 10/5), "1 phút"; đếm ngược 60 giây |
| A9/F4-2 cộng giờ, khóa, mở khóa | < 5 giây | 0,13 giây / < 1 giây / < 1 giây |
| F2-4 | ≥ 95%, 0 dương tính giả | 48/50 = 96%; 0/20 |
| F2-5 | ≥ 200 mục, 6 nhóm | 208 tên miền + 46 ứng dụng + 12 DoH |
| F5-5 CSRF | mọi route ghi | 19/19 route trả 403 khi thiếu hoặc sai token (đo lại 24/12/2026, khi đã có thêm API: 21/21) |
| F5-9 IDOR | mọi route có id | 0 route lộ dữ liệu cho phụ huynh khác |
| F4-4 audit | mọi thao tác ghi | 10/10 thao tác ghi có audit (ai, IP, cũ → mới) |

### Điểm cần giải thích khi vấn đáp (không phải lỗi)

- Bảng `events` có thêm `id` và `client_event_id` ngoài 7 trường của spec: `client_event_id` là khóa chống trùng mà §2.3 yêu cầu, không chứa dữ liệu cá nhân.
- Sự kiện chỉnh đồng hồ đi kênh `alerts` riêng, không thêm `type` thứ 10 vào lược đồ sự kiện.
- `/child/{id}` của người khác trả trang 404 (lúc chạy đợt 30/11 còn trả khung HTML không có dữ liệu); API cũng trả 404.
- Hạn chế còn lại: bộ đếm **ngân sách theo nhóm** (theo ứng dụng và trang web ở cửa sổ trước) vẫn tạm tính 5 phút rảnh đầu tiên (spec không đặt ngưỡng sai số cho bộ đếm này); trang chặn chỉ hiện với http.
- Cần kiểm thủ công khi cài thật: ACL `C:\ProgramData\OGK` (đặt bằng `icacls` khi cài — xem I3 ở mục bộ cài), tài khoản trẻ không thuộc Administrators, `nslookup` + trình duyệt cho SafeSearch.

### Bổ sung: cửa sổ ghép đôi cho phụ huynh (A7b)

`agent/enroll_gui.py` thay cho dòng lệnh khi ghép đôi; CLI `agent.enroll` vẫn giữ và dùng chung lõi `enroll_device()`.

| Kiểm tra | Cách | Kết quả |
|---|---|---|
| Nút Ghép đôi khóa tới khi tích đồng ý và mã đủ 8 ký tự; mã tự viết hoa, nhận cả `abcd-efgh` | U + E | PASS |
| `http://` tới máy khác bị từ chối; ô "cho phép http (lab)" chỉ hiện trong trường hợp này | U + E | PASS |
| Mã sai, mã đã dùng → báo lỗi tiếng Việt của server, không ghép | E | PASS |
| Ghép thành công: dữ liệu vào thư mục `OGK_AGENT_DATA_DIR`, refresh token chỉ nằm trong `credentials.bin`, policy vào bộ đệm | E | PASS (0,33 giây) |
| Máy đã ghép → hỏi "Ghép lại?"; chọn Không thì dừng | E | PASS |
| Đang trong giờ ngủ → cảnh báo; nút "Chạy thử agent" hỏi trước khi chạy | E | PASS |
| Server tắt → "Kiểm tra kết nối" báo lỗi nhanh | E | PASS (2,1 giây; trước đây `ping` thử lại 3 lần ≈ 14 giây) |
| Thư mục dữ liệu không ghi được (đã cài service, không phải Administrator) → báo chạy với quyền Administrator | U | PASS |

Test: `tests/server/test_enroll_core.py`; E2E `t_gui_enroll.py` (16/16, uvicorn + DB tạm, điều khiển cửa sổ bằng mã).

### Bổ sung: bộ cài OGK-Setup.exe (máy của trẻ không cần Python)

Giảng viên yêu cầu sản phẩm như ứng dụng thật, người dùng không làm việc với dòng lệnh. Máy của trẻ giờ dùng `OGK-Setup.exe` (PyInstaller + Inno Setup, xem `docs/architecture.md` mục "Đóng gói và cài đặt").

**Đã kiểm trên máy phát triển (không cài):**

| ID | Kiểm tra | Cách | Kết quả |
|---|---|---|---|
| P1 | `paths`: bản cài → `%ProgramData%\OGK`, dev → `agent\`, `OGK_AGENT_DATA_DIR` ưu tiên | U (giả lập `sys.frozen`) | PASS |
| P2 | Danh tính khay bản cài: chỉ nhận đúng `OGK.exe` trong thư mục cài + `--tray`; bản sao exe ở chỗ khác, python giả, thiếu `--tray` hoặc kèm cờ chế độ khác → từ chối | U | PASS |
| P3 | `dns_setup`: dựng lệnh đặt/trả DNS, lưu bản gốc, card mới bật, DNS loopback sót lại, card không có DNS tĩnh → DHCP, upstream theo mạng | U (runner giả, không chạy PowerShell) | PASS |
| P4 | Service chưa ghép → chờ, không chạy lõi; DNS chỉ đặt ở chế độ service và luôn trả khi dừng | U | PASS |
| P5 | Lệnh ACL (`icacls`), đường dẫn service, hành động khi lỗi (restart 5/10/30 giây) | U (chỉ dựng lệnh) | PASS |
| P6 | Cửa sổ ghép đôi bản cài: nút "Bắt đầu bảo vệ" gọi khởi động service; lỗi → báo và cho bấm lại | U | PASS |
| P7 | Build PyInstaller + `OGK.exe --selftest` (nạp mọi module, Tcl/Tk đúng phiên bản) | S | PASS |
| P8 | Bản build thật: `OGK-GhepDoi.exe` ghép với server tạm; `OGK.exe --tray` thật được lõi chấp nhận; khay giả bằng python bị từ chối | E (`t_frozen.py`, thư mục dữ liệu tạm) | PASS 12/12 |

Test: `tests/agent/test_packaging.py`.

**Phải kiểm trên máy ảo / máy thử (bộ cài đổi DNS và cài service — không chạy trên máy đang code):**

| ID | Kiểm tra | Kỳ vọng |
|---|---|---|
| I1 | Chạy `OGK-Setup.exe` | Hỏi UAC; trang điều kiện sử dụng tiếng Việt; cài vào `C:\Program Files\OGK`; Start menu có "Ghép đôi OGK" |
| I2 | `services.msc` ngay sau khi cài (chưa ghép) | `OGKAgent` Running, Automatic; DNS chưa đổi |
| I3 | `icacls C:\ProgramData\OGK` | SYSTEM, Administrators: F; Users: RX; `local_token.txt`: Users R |
| I4 | Ghép đôi → "Bắt đầu bảo vệ" | Khay 🛡️ hiện; dashboard thấy máy trực tuyến |
| I5 | Đăng nhập tài khoản **Standard** | Khay tự chạy; không mở được cửa sổ ghép đôi nếu không có mật khẩu admin; không dừng được service |
| I6 | `Get-DnsClientServerAddress` | Card đang bật = 127.0.0.1 / ::1; `nslookup` tên miền bị chặn → `127.0.0.2` hoặc `0.0.0.0`, trình duyệt không vào được |
| I7 | Khởi động lại máy | Service + khay tự chạy, luật vẫn áp dụng |
| I8 | Tắt khay (thoát tiến trình) | Service chạy lại khay (báo phụ huynh `tray_restarted`); quá 3 lần thì mở khóa, trả DNS, dừng |
| I9 | Cài lại bản mới đè lên | Không phải ghép lại; service chạy với bản mới |
| I10 | Gỡ trong Settings → Apps | Service biến mất; DNS về như trước khi cài; hỏi xóa `C:\ProgramData\OGK` |
