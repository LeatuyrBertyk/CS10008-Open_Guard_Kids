# Phạm vi sử dụng hợp pháp (spec F5, chống lạm dụng)

OGK Parental Control là công cụ **đồng hành** giữa phụ huynh và con. Nó không phải phần mềm theo dõi lén.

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
| **Không hiển thị được biểu tượng → agent tự dừng.** Ở chế độ dev, khay lỗi thì tiến trình thoát với mã 2. Ở chế độ service, nếu không có khay báo về trong 180 giây khi người dùng đã đăng nhập, agent gửi cảnh báo `tray_unavailable` cho phụ huynh, mở khóa máy rồi dừng | `AgentCore._tray_watchdog`, `_stop_no_tray` trong `agent/service.py` |
| Thông báo khi khởi động: "Phần mềm quản lý của bố mẹ đang chạy" | `TrayUI._show_startup_notification` |
| Service tên `OGKAgent` hiện công khai trong `services.msc` và Task Manager. Gỡ được hoàn toàn bằng `scripts\uninstall_service.bat` | `scripts/` |
| Đăng ký tài khoản phụ huynh phải tích xác nhận là người giám hộ và sẽ cho con biết | `server/templates/register.html` |
| Ghép đôi máy cần mã một lần (hết hạn sau 10 phút) do phụ huynh tạo. Người cài phải đọc điều kiện và gõ `y` để xác nhận ngay tại máy | `agent/enroll.py` |
| Trẻ xem được mọi thay đổi của phụ huynh (nhật ký không sửa được) | `/audit`, tab "Bố mẹ đã thay đổi gì" |
| Số khẩn cấp 111, 113, 114, 115 và trang giáo dục, chính phủ luôn dùng được, kể cả khi máy đang khóa | `shared/allowlist.py`, màn hình khóa |

## Dữ liệu thử nghiệm

- Nhóm "Không phù hợp lứa tuổi" chỉ dùng tên miền **mô phỏng** đuôi `.example` (RFC 2606). Không có tên miền nội dung người lớn thật nào trong mã, tài liệu hay tệp thử nghiệm.
- Kiểm thử chặn (`scripts/eval_f2.py`) chỉ gọi hàm quyết định cục bộ. Nó **không** truy cập mạng.
