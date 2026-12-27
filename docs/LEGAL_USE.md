# Phạm vi sử dụng hợp pháp (spec F5, chống lạm dụng)

OGK Parental Control là công cụ **đồng hành** giữa phụ huynh và con. Nó không phải phần mềm theo dõi lén.

## Căn cứ pháp lý (Việt Nam)

- **Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân:** xử lý dữ liệu cá nhân của trẻ em phải có sự đồng ý của trẻ (khi trẻ từ đủ 7 tuổi) **và** của cha, mẹ hoặc người giám hộ, đồng thời bảo đảm lợi ích tốt nhất của trẻ (Điều 20). Chủ thể dữ liệu có quyền được biết, được xem và yêu cầu xóa dữ liệu (Điều 9).
- **Luật Trẻ em 2016:** trẻ có quyền được bảo vệ bí mật đời sống riêng tư (Điều 21) và quyền được tiếp cận thông tin phù hợp lứa tuổi (Điều 33).
- **Luật An ninh mạng 2018:** nghiêm cấm thu thập, theo dõi trái phép thông tin của người khác.

OGK đáp ứng như sau:

| Yêu cầu | Cách đáp ứng |
|---|---|
| Đồng ý của phụ huynh | Tích xác nhận khi đăng ký; tích ô xác nhận trong cửa sổ ghép đôi (`agent/enroll_gui.py`) hoặc gõ `y` (`agent/enroll.py`) |
| Đồng ý/được biết của trẻ | Thông báo khi khởi động, biểu tượng khay luôn hiện, trẻ xem được báo cáo và nhật ký (NT1, NT5) |
| Tối thiểu hóa dữ liệu | Chỉ tên ứng dụng, eTLD+1, số phút; không nội dung (xem [PRIVACY.md](PRIVACY.md)) |
| Quyền xóa | Nút "Xóa toàn bộ dữ liệu của con tôi"; tự xóa sau 90 ngày |
| Không chuyển cho bên thứ ba | Không có SDK phân tích, không gọi dịch vụ ngoài |

> Tài liệu này không phải tư vấn pháp lý; người dùng tự chịu trách nhiệm tuân thủ pháp luật nơi mình sống.

## Được phép

- Phụ huynh hoặc người giám hộ hợp pháp cài OGK trên máy tính **của trẻ mà mình giám hộ**, với trẻ dưới 18 tuổi.
- Trẻ **được thông báo** trước rằng phần mềm đang chạy, làm gì và không làm gì. Thông báo hiện ngay khi agent khởi động, và biểu tượng 🛡️ luôn có ở khay hệ thống.
- Dùng trong lớp học hoặc phòng thí nghiệm trên máy ảo, hoặc trên máy của chính người thử nghiệm, để học và chấm đồ án.

## Không được phép

- Cài trên máy của **người lớn** (vợ/chồng, người yêu, nhân viên, đồng nghiệp...) hoặc trên máy của bất kỳ ai **không đồng ý**. Ở nhiều nơi, việc này có thể vi phạm pháp luật về quyền riêng tư và an ninh mạng.
- Thử nghiệm trên trẻ em thật mà không có sự đồng ý của phụ huynh và chính trẻ.
- Sửa mã để ẩn biểu tượng, ẩn tiến trình hoặc dịch vụ, chống gỡ cài đặt, hoặc đọc nội dung (tin nhắn, email, tài liệu, phím gõ, màn hình).
- Gửi dữ liệu tới dịch vụ bên thứ ba.

## Cơ chế kỹ thuật giữ đúng phạm vi

| Cơ chế | Ở đâu |
|---|---|
| **Không có chế độ ẩn.** Không tham số dòng lệnh hay cấu hình nào tắt được biểu tượng khay | `agent/main.py`, `agent/tray_ui.py` |
| **Không hiển thị được biểu tượng → agent tự dừng.** Ở chế độ dev, khay lỗi thì tiến trình thoát với mã 2. Ở chế độ service, nếu không có khay báo về trong 180 giây khi người dùng đã đăng nhập, agent gửi cảnh báo `tray_unavailable` cho phụ huynh, mở khóa máy rồi dừng. Khay còn chạy nhưng thanh tác vụ không nhận biểu tượng (hay gặp lúc vừa đăng nhập) thì khay thêm lại mỗi 10 giây, quá 5 phút vẫn không được cũng dừng như vậy | `AgentCore._tray_watchdog`, `_stop_no_tray` trong `agent/service.py`; `TrayUI._keep_icon_loop` |
| Thông báo khi khởi động: "Phần mềm quản lý của bố mẹ đang chạy" | `TrayUI._show_startup_notification` |
| Service tên `OGKAgent` hiện công khai trong `services.msc` và Task Manager. OGK hiện trong Settings → Apps và gỡ được hoàn toàn bằng Uninstall (trả lại DNS, xóa service và khay) | `packaging/ogk.iss`, `agent/installer.py` |
| Đăng ký tài khoản phụ huynh phải tích xác nhận là người giám hộ và sẽ cho con biết | `server/templates/register.html` |
| Ghép đôi máy cần mã một lần (hết hạn sau 10 phút) do phụ huynh tạo. Người cài phải đọc điều kiện và xác nhận ngay tại máy (tích ô trong cửa sổ hoặc gõ `y`); nút Ghép đôi bị khóa cho tới khi tích | `agent/enroll_gui.py`, `agent/enroll.py` |
| Trẻ xem được mọi thay đổi của phụ huynh (nhật ký không sửa được) | `/audit`, tab "Bố mẹ đã thay đổi gì" |
| Số khẩn cấp 111, 113, 114, 115 và trang giáo dục, chính phủ luôn dùng được, kể cả khi máy đang khóa | `shared/allowlist.py`, màn hình khóa |

## Dữ liệu thử nghiệm

- Nhóm "Không phù hợp lứa tuổi" chỉ dùng tên miền **mô phỏng** đuôi `.example` (RFC 2606). Không có tên miền nội dung người lớn thật nào trong mã, tài liệu hay tệp thử nghiệm.
- Kiểm thử chặn (`scripts/eval_f2.py`) chỉ gọi hàm quyết định cục bộ. Nó **không** truy cập mạng.
