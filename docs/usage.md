# Hướng dẫn sử dụng

## Phần 1: Dành cho phụ huynh

### Đăng nhập

Mở `https://<server>:8000` để đăng nhập, hoặc **Đăng ký** nếu chưa có tài khoản.
- Mật khẩu tối thiểu 10 ký tự.
- Nhập sai 5 lần liên tiếp thì tài khoản tạm khóa 15 phút.
- Phiên đăng nhập kéo dài 12 giờ. Bấm "Đăng xuất" để hủy phiên ngay.

### Trang chủ

- **Thêm hồ sơ trẻ** bằng tên gọi và năm sinh. Năm sinh dùng để chọn luật mặc định theo tuổi:
  - 6–11 tuổi: chặn mạng xã hội và nội dung không phù hợp, bật SafeSearch;
  - 12–15 tuổi: chặn nội dung không phù hợp, bật SafeSearch.
- Mỗi trẻ có một thẻ: số phút dùng hôm nay trên tất cả các máy, và từng máy với trạng thái **trực tuyến / ngoại tuyến / đang khóa**.

### Trang của trẻ ("Xem chi tiết")

| Phần | Nội dung |
|---|---|
| Thống kê | Hôm nay, trung bình mỗi ngày, số lượt bị chặn, số máy |
| Biểu đồ | Phút mỗi ngày (chọn 7, 14 hoặc 30 ngày), phút mỗi tuần, top 10 ứng dụng, top 10 tên miền. Rê chuột để xem số; bấm **"Xem dạng bảng"** để xem dạng bảng |
| Bị chặn nhiều nhất | Ứng dụng và tên miền bị chặn, kèm số lần |
| Thiết bị | **Khóa ngay** / **Mở khóa** / **+15 phút** (tới máy trong vòng 5 giây qua WebSocket; nếu máy offline thì lệnh áp dụng khi máy kết nối lại) · **Sửa luật** · **Gỡ** (thu hồi token, agent tự dừng) |
| Ghép máy mới | Tạo mã 8 ký tự (dùng 1 lần, hạn 10 phút), rồi chạy `python -m agent.enroll --code MÃ` trên máy của trẻ |
| Tài khoản xem của con | Tạo tài khoản **chỉ đọc** để con đăng nhập web và xem cùng báo cáo với bạn |
| Xóa toàn bộ dữ liệu của con tôi | Gõ đúng tên trẻ để xác nhận. Dữ liệu bị xóa trên server **và** bộ đệm trên máy con. Không hoàn tác được |

Dashboard không bao giờ hiển thị URL, tiêu đề trang hay nội dung; chỉ có tên ứng dụng và tên miền chính (xem [PRIVACY.md](PRIVACY.md)).

### Sửa luật

| Mục | Cách dùng |
|---|---|
| Hạn mức | Số phút mỗi ngày **thường** và **cuối tuần** (để trống ô cuối tuần thì dùng chung). Con được cảnh báo trước 10, 5 và 1 phút; hết giờ có 60 giây để lưu bài rồi máy khóa. Chỉ tính thời gian con thực sự dùng máy (không tính khi rảnh tay quá 5 phút hoặc màn hình đang khóa) |
| Giờ đi ngủ | Ví dụ 21:30 → 06:30, có thể qua đêm |
| Lịch tuần | Lưới 7 ngày × 48 ô (30 phút mỗi ô): bấm hoặc kéo chuột để đổi ô xanh (được dùng) và đỏ (bị chặn). Có nút "Chặn giờ học" và "Chép lịch T2 sang T3–T6" |
| Nhóm nội dung | Giáo dục, Giải trí, Mạng xã hội, Trò chơi, Không phù hợp lứa tuổi, Chưa phân loại. Danh sách cụ thể ở [CLASSIFICATION.md](CLASSIFICATION.md) |
| SafeSearch | Ép Google, Bing, DuckDuckGo và YouTube dùng chế độ an toàn |
| Ứng dụng bị chặn | Tên tiến trình (`steam` hoặc `steam.exe`). Có thể chặn thêm theo **mã SHA-256** của file, mỗi dòng `tên=sha256`, để vẫn chặn được khi con đổi tên file. Lấy mã bằng `certutil -hashfile file.exe SHA256` |
| Tên miền | "Chặn thêm" (áp dụng cho mọi tên miền con) và "Luôn cho phép" (ưu tiên hơn nhóm bị chặn) |

- Có thể tích **"Áp dụng cho mọi máy của con"** để áp luật cho tất cả các máy cùng lúc.
- Sau khi lưu, trang hiện danh sách vừa thay đổi (cũ → mới).
- Con nhận thông báo "Bố mẹ đã cập nhật luật mới".

### Yêu cầu của con

Trang **Yêu cầu của con** liệt kê các yêu cầu, lọc được theo: chờ, đã duyệt, đã từ chối, tất cả.
- **Xin thêm giờ**: duyệt kèm số phút muốn cộng. Phút cộng chỉ có hiệu lực **hôm nay**.
- **Báo chặn nhầm**: duyệt thì tên miền được thêm vào "Luôn cho phép" của máy đó (có ghi nhật ký).
- Mọi phản hồi cần một lời nhắn cho con. Con nhận được ngay trên máy.

### Nhật ký thay đổi

Nhật ký ghi lại mọi việc: đăng nhập, sửa luật (giá trị **cũ → mới**), khóa hoặc mở máy, trả lời yêu cầu, ghép hoặc gỡ máy, và cảnh báo từ máy (đồng hồ bị chỉnh, luật bị sửa, mất kết nối lâu, khay không hiện được).
- Con xem được nhật ký này, nhưng **không** thấy địa chỉ IP.
- Không ai sửa hay xóa được dòng nhật ký. Nhật ký chỉ tự xóa sau 90 ngày.

## Phần 2: Dành cho trẻ

### Phần mềm này là gì?

Biểu tượng 🛡️ ở góc phải màn hình nghĩa là phần mềm của bố mẹ đang chạy. Biểu tượng **luôn** hiện ở đó; nếu không hiện được thì phần mềm tự tắt.

Bấm vào 🛡️ để mở bảng thông tin:

| Tab | Em thấy gì |
|---|---|
| Bây giờ | Thời gian còn lại hôm nay, máy có đang khóa không và vì sao, luật đang áp dụng, ai đặt luật |
| Hôm nay em đã dùng gì | Ứng dụng và trang web em dùng hôm nay, những lần bị chặn |
| 7 ngày qua | Biểu đồ giống hệt bố mẹ thấy |
| Bố mẹ đã thay đổi gì | Mọi thay đổi luật, kèm giá trị cũ → mới |
| Phần mềm này làm gì? | Phần mềm đếm gì, chặn gì, và **không** làm gì |

Nếu bố mẹ tạo tài khoản xem cho em, em có thể đăng nhập web để xem cùng những thông tin đó ở trang **"Báo cáo của em"**.

### Khi bị chặn

Mỗi lần bị chặn, một cửa sổ nhỏ cho em biết **cái gì** bị chặn, **vì sao**, và luật đó do **ai** đặt, lúc nào. Nếu em nghĩ trang hoặc ứng dụng đó cần cho việc học, bấm **"Con nghĩ bị chặn nhầm"**, viết lý do và gửi cho bố mẹ.

### Khi sắp hết giờ

Em được báo trước 10, 5 và 1 phút. Muốn dùng thêm thì bấm chuột phải vào 🛡️, chọn **"Xin thêm giờ"**, chọn 15, 30 hoặc 60 phút và viết lý do. Câu trả lời của bố mẹ sẽ hiện ngay trên máy.

### Khi máy bị khóa

Màn hình khóa cho biết lý do khóa (hết giờ, giờ đi ngủ, lịch tuần, hay bố mẹ khóa). Các số **khẩn cấp luôn hiện**:
- **111**: tổng đài bảo vệ trẻ em
- **113**: công an
- **114**: cứu hỏa
- **115**: cấp cứu

### Phần mềm KHÔNG làm gì

Phần mềm không đọc tin nhắn, email hay bài làm của em; không chụp màn hình; không ghi lại phím em gõ; không lưu địa chỉ trang cụ thể em xem. Nó chỉ biết tên trang (ví dụ `wikipedia.org`) và tên ứng dụng.

## Phần 3: Câu hỏi thường gặp

**Con có thể tắt phần mềm không?**
Nếu con dùng tài khoản Windows loại Standard thì không: service chạy với quyền hệ thống và tự khởi động lại khi bị tắt. Phần mềm không ẩn mình; con luôn thấy nó trong khay hệ thống và trong `services.msc`.

**Mất mạng thì sao?**
Agent vẫn áp dụng luật đã ký gần nhất và đếm giờ. Sự kiện được lưu tạm rồi gửi lên khi có mạng. Nếu offline quá 7 ngày, máy khóa an toàn (vẫn gọi khẩn cấp được) cho đến khi kết nối lại.

**Con chỉnh đồng hồ lùi lại có được thêm giờ không?**
Không. Agent phát hiện đồng hồ bị lùi, không trả lại số phút đã dùng, và báo cho bố mẹ.

**Dữ liệu được giữ bao lâu?**
90 ngày, sau đó tự xóa. Bố mẹ có thể xóa toàn bộ dữ liệu bất kỳ lúc nào ở trang của trẻ.
