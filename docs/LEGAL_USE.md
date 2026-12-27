# Phạm vi sử dụng hợp pháp và cơ chế chống lạm dụng {#sec-legal-use}

OGK Parental Control được thiết kế như công cụ đồng hành minh bạch giữa phụ huynh và trẻ em, không phải phần mềm theo dõi bí mật.

## 1. Căn cứ pháp lý tham chiếu tại Việt Nam {#sec-legal-basis}

- Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân: việc xử lý dữ liệu cá nhân của trẻ em phải bảo đảm lợi ích tốt nhất của trẻ và có sự đồng ý của cha, mẹ hoặc người giám hộ cùng sự đồng ý của trẻ khi trẻ từ đủ 7 tuổi (Điều 20); chủ thể dữ liệu có quyền được biết, được xem và yêu cầu xóa dữ liệu (Điều 9).
- Luật Trẻ em 2016: bảo vệ quyền bất khả xâm phạm về đời sống riêng tư, bí mật cá nhân của trẻ (Điều 21) và quyền tiếp cận thông tin phù hợp lứa tuổi (Điều 33).
- Luật An ninh mạng 2018: nghiêm cấm hành vi thu thập, theo dõi và xâm phạm trái phép thông tin cá nhân của người khác trên không gian mạng.
- Nghị định 147/2024/NĐ-CP: quy định khung quản lý thời gian chơi trò chơi điện tử đối với người chơi dưới 18 tuổi (tối đa 60 phút mỗi trò chơi và tổng cộng 180 phút mỗi ngày), được OGK hỗ trợ dưới dạng mẫu cấu hình tùy chọn cho phụ huynh.

| Yêu cầu pháp lý và đạo đức | Cơ chế đáp ứng trong OGK |
|---|---|
| Sự đồng ý của phụ huynh | Bắt buộc xác nhận vai trò giám hộ khi đăng ký tài khoản và khi ghép đôi thiết bị trên giao diện đồ họa hoặc dòng lệnh |
| Quyền được biết của trẻ | Thông báo công khai khi khởi động, biểu tượng khay luôn hiện hữu, trẻ xem được cùng báo cáo và nhật ký thay đổi |
| Tối thiểu hóa dữ liệu | Chỉ thu thập tên ứng dụng, tên miền đăng ký eTLD+1 và thời lượng sử dụng; tuyệt đối không thu nội dung |
| Quyền xóa dữ liệu | Tự động xóa sau 90 ngày và cung cấp chức năng xóa toàn bộ dữ liệu của trẻ trên cả máy chủ lẫn máy con |
| Không chia sẻ bên thứ ba | Vận hành hoàn toàn trong mạng gia đình, không tích hợp dịch vụ phân tích hay máy chủ bên ngoài |

> Tài liệu này trình bày thiết kế tuân thủ ở góc độ kỹ thuật và không thay thế tư vấn pháp lý chính thức. Người sử dụng tự chịu trách nhiệm tuân thủ pháp luật hiện hành tại nơi cư trú.

## 2. Phạm vi được phép và không được phép {#sec-permitted-and-prohibited-scope}

Phạm vi sử dụng hợp pháp:

- Cha, mẹ hoặc người giám hộ hợp pháp cài đặt trên máy tính của trẻ dưới 18 tuổi thuộc quyền giám hộ trực tiếp.
- Trẻ được thông báo rõ ràng trước khi cài đặt về sự hiện diện, phạm vi hoạt động và giới hạn thu thập dữ liệu của phần mềm.
- Sử dụng trong môi trường học tập, nghiên cứu hoặc chấm đồ án trên máy ảo hoặc máy cá nhân của chính người thử nghiệm.

Các hành vi nghiêm cấm:

- Cài đặt trên máy tính của người trưởng thành (vợ, chồng, nhân viên, đồng nghiệp) hoặc bất kỳ cá nhân nào không có sự đồng ý.
- Thử nghiệm trên trẻ em thật khi chưa có sự đồng ý rõ ràng của cả phụ huynh và trẻ.
- Sửa đổi mã nguồn nhằm ẩn biểu tượng khay, ẩn tiến trình hoặc dịch vụ, ngăn cản gỡ cài đặt hoặc bổ sung tính năng đọc nội dung tin nhắn, phím gõ, ảnh chụp màn hình.
- Chuyển tiếp dữ liệu hoạt động của người dùng tới dịch vụ bên thứ ba.

## 3. Cơ chế kỹ thuật bảo đảm đúng phạm vi {#sec-technical-safeguards}

| Cơ chế bảo vệ | Vị trí hiện thực |
|---|---|
| Không tồn tại chế độ chạy ẩn; không có tham số dòng lệnh hay cấu hình nào tắt được biểu tượng khay | `agent/main.py`, `agent/tray_ui.py` |
| Tự động dừng khi không hiển thị được khay: chế độ phát triển thoát ngay với mã lỗi 2; chế độ dịch vụ mở khóa, gửi cảnh báo `tray_unavailable` và dừng sau tối đa 180 giây không nhận tín hiệu khay hoặc 5 phút thanh tác vụ từ chối biểu tượng | `agent/service.py::_tray_watchdog`, `TrayUI._keep_icon_loop` |
| Thông báo công khai ngay khi khởi động phiên người dùng | `TrayUI._show_startup_notification` |
| Dịch vụ `OGKAgent` hiển thị công khai trong `services.msc`, Task Manager và Settings; trình gỡ cài đặt khôi phục hoàn toàn DNS và chính sách trình duyệt | `packaging/ogk.iss`, `agent/installer.py`, `agent/uninstaller.py` |
| Bắt buộc xác nhận điều kiện sử dụng tại bước đăng ký tài khoản và bước ghép đôi thiết bị (nút Ghép đôi khóa cho tới khi tích xác nhận) | `server/templates/register.html`, `agent/enroll_gui.py`, `agent/enroll.py` |
| Nhật ký kiểm toán bất biến cho phép trẻ theo dõi toàn bộ thay đổi luật từ phụ huynh | `server/routers/audit.py`, giao diện khay |
| Danh sách miễn chặn NT6 và số khẩn cấp 111, 113, 114, 115 luôn khả dụng ngay cả khi máy bị khóa | `shared/allowlist.py`, `agent/tray_ui.py` |

## 4. Quy chuẩn dữ liệu kiểm thử {#sec-safe-test-data}

Nhóm nội dung Không phù hợp lứa tuổi chỉ sử dụng các tên miền mô phỏng dưới hậu tố `.example` dành riêng theo chuẩn RFC 2606 và không chứa bất kỳ tên miền nội dung người lớn thật nào trong mã nguồn, tài liệu hay bộ kiểm thử. Kịch bản đánh giá bộ lọc `scripts/eval_f2.py` chỉ gọi hàm quyết định cục bộ mà không phát sinh truy vấn mạng ra Internet.
