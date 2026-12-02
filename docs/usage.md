# Hướng dẫn sử dụng

## Phần 1: Dành cho phụ huynh

### Đăng nhập

Mở `https://<server>:8000` để đăng nhập, hoặc **Đăng ký** nếu chưa có tài khoản.
- Mật khẩu tối thiểu 10 ký tự.
- Nhập sai 5 lần liên tiếp thì tài khoản tạm khóa 15 phút.
- Phiên đăng nhập kéo dài 12 giờ. Bấm "Đăng xuất" để hủy phiên ngay.
- **Xác thực hai lớp (khuyến nghị):** ở cuối Trang chủ, mục "Bảo mật tài khoản", bấm **Bật xác thực hai lớp**, nhập khóa thiết lập vào ứng dụng xác thực trên điện thoại (Google Authenticator, Microsoft Authenticator...) rồi nhập mã 6 số để xác nhận. Từ đó, mỗi lần đăng nhập cần thêm mã 6 số. Tắt cần cả mật khẩu và mã.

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
| Thiết bị | **Khóa máy (báo trước 60s)** / **Khóa tức thì** / **Mở khóa** / **+15 phút** (lệnh tới máy trong vòng 5 giây qua WebSocket; nếu máy offline thì lệnh áp dụng khi máy kết nối lại) · **Sửa luật** · **Gỡ** (thu hồi token, agent tự dừng) |
| Nhiệm vụ thưởng giờ | Giao việc cho con kèm số phút thưởng (vd "Làm xong bài tập Toán" — 20 phút). Con bấm **"Con làm xong rồi"** ở tab **Nhiệm vụ** của biểu tượng khay (giao trước hay sau khi ghép máy đều hiện); bạn duyệt ở **Yêu cầu của con** thì con được cộng số phút đó cho hôm nay. Có thể hủy nhiệm vụ chưa xong |
| Ghép máy mới | Tạo mã 8 ký tự (dùng 1 lần, hạn 10 phút). Trên máy của trẻ: cài **OGK-Setup.exe** (nếu chưa cài), mở **Ghép đôi OGK** trong Start menu, nhập địa chỉ server và mã, tích đồng ý, bấm **Ghép đôi** rồi **Bắt đầu bảo vệ**. Ghép lại **cùng máy** cho cùng hồ sơ trẻ thì dùng lại máy cũ (giữ luật, lịch sử, nhiệm vụ), không tạo thêm máy trên dashboard |
| Tài khoản xem của con | Tạo tài khoản **chỉ đọc** để con đăng nhập web và xem cùng báo cáo với bạn |
| Xóa toàn bộ dữ liệu của con tôi | Gõ đúng tên trẻ để xác nhận. Dữ liệu bị xóa trên server **và** bộ đệm trên máy con. Không hoàn tác được |

Dashboard không bao giờ hiển thị URL, tiêu đề trang hay nội dung; chỉ có tên ứng dụng và tên miền chính (xem [PRIVACY.md](PRIVACY.md)).

### Sửa luật

| Mục | Cách dùng |
|---|---|
| Giờ ngủ | Mặc định cho trẻ 6–11 tuổi: **21:30–06:00**. Trong giờ ngủ máy khóa ngay (không có 60 giây ân hạn như khi hết hạn mức; trước giờ ngủ có cảnh báo 10/5/1 phút). Khi thử buổi tối, đổi hoặc bỏ giờ ngủ trước |
| Hạn mức | Số phút mỗi ngày **thường** và **cuối tuần** (để trống ô cuối tuần thì dùng chung). Con được cảnh báo trước 10, 5 và 1 phút; hết giờ có 60 giây để lưu bài rồi máy khóa. Chỉ tính thời gian con thực sự dùng máy (không tính khi rảnh tay quá 5 phút hoặc màn hình đang khóa) |
| Giờ đi ngủ | Ví dụ 21:30 → 06:30, có thể qua đêm |
| Lịch tuần | Lưới 7 ngày × 48 ô (30 phút mỗi ô): bấm hoặc kéo chuột để đổi ô xanh (được dùng) và đỏ (bị chặn). Có nút "Chặn giờ học" và "Chép lịch T2 sang T3–T6" |
| Nhóm nội dung | Giáo dục, Giải trí, Mạng xã hội, Trò chơi, Không phù hợp lứa tuổi, Chưa phân loại. Danh sách cụ thể ở [CLASSIFICATION.md](CLASSIFICATION.md) |
| SafeSearch | Ép Google, Bing, DuckDuckGo và YouTube dùng chế độ an toàn |
| Ứng dụng bị chặn | Tên tiến trình (`steam` hoặc `steam.exe`). Có thể chặn thêm theo **mã SHA-256** của file, mỗi dòng `tên=sha256`, để vẫn chặn được khi con đổi tên file. Lấy mã bằng `certutil -hashfile file.exe SHA256` |
| Tên miền | "Chặn thêm" (áp dụng cho mọi tên miền con) và "Luôn cho phép" (ưu tiên hơn nhóm bị chặn). **Trang web nhập ở đây**, không nhập vào ô ứng dụng: lỡ gõ `youtube.com` vào ô "Ứng dụng bị chặn" thì trang tự chuyển sang ô này. Chặn có hiệu lực ngay, kể cả tab đang mở (lần đầu sau khi cài, mở lại Edge/Chrome một lần) |
| Ngân sách theo nhóm | Số phút mỗi ngày riêng cho từng nhóm ứng dụng, ví dụ Trò chơi 45 phút. Bộ đếm riêng, độc lập với hạn mức tổng: hết 45 phút thì trò chơi bị dừng (kèm lý do), ứng dụng khác vẫn dùng được |
| Không trừ vào hạn mức tổng | Nhóm được dùng không giới hạn trong hạn mức ngày, ví dụ Giáo dục (mặc định): thời gian dùng Word, GeoGebra... không trừ vào số phút của con |
| Chế độ danh sách cho phép | Tích ô này thì **chỉ** các ứng dụng trong danh sách "Ứng dụng được phép" chạy được (cộng thành phần Windows và công cụ trợ năng). Có thể ghim mã SHA-256 cho từng tên để con không đổi tên game thành tên ứng dụng được phép. Nếu con cần trình duyệt để học, nhớ thêm `msedge.exe` |

- Có thể tích **"Áp dụng cho mọi máy của con"** để áp luật cho tất cả các máy cùng lúc.
- Sau khi lưu, trang hiện danh sách vừa thay đổi (cũ → mới).
- Con nhận thông báo "Bố mẹ đã cập nhật luật mới".

### Yêu cầu của con

Trang **Yêu cầu của con** liệt kê các yêu cầu, lọc được theo: chờ, đã duyệt, đã từ chối, tất cả.
- **Xin thêm giờ**: duyệt kèm số phút muốn cộng. Phút cộng chỉ có hiệu lực **hôm nay**.
- **Báo chặn nhầm**: duyệt thì tên miền được thêm vào "Luôn cho phép" của máy đó (có ghi nhật ký).
- **Đã làm xong nhiệm vụ**: duyệt thì con được cộng đúng số phút thưởng của nhiệm vụ (có thể đổi số phút); từ chối thì nhiệm vụ quay lại "đang giao".
- **Xin chưa khóa / mở khóa**: con gửi khi bạn bấm khóa máy. Duyệt thì lệnh khóa bị hủy (nếu máy còn đang đếm ngược) hoặc máy được mở khóa (nếu đã khóa), giống nút "Mở khóa".
- Mọi phản hồi cần một lời nhắn cho con. Con nhận được ngay trên máy.

### Khóa máy từ xa

| Nút | Điều gì xảy ra trên máy của con |
|---|---|
| **Khóa máy (báo trước 60s)** | Lệnh tới máy trong vòng 5 giây. Con thấy cửa sổ đếm ngược 60 giây để lưu bài, kèm nút **"Xin bố mẹ chưa khóa"**. Hết 60 giây thì máy khóa và các ứng dụng đang mở bị đóng |
| **Khóa tức thì** | Dùng khi khẩn cấp. Máy khóa ngay, ứng dụng đang mở bị đóng ngay, **bài chưa lưu có thể mất**. Trang hỏi xác nhận trước |
| **Mở khóa** | Trong lúc đếm ngược: hủy lệnh khóa. Khi đã khóa: mở khóa máy |

- Con xin chưa khóa thì đồng hồ **vẫn tiếp tục đếm**; chỉ bạn quyết định (duyệt yêu cầu hoặc bấm "Mở khóa"). Như vậy con không thể gửi yêu cầu liên tục để hoãn khóa.
- Bấm khóa lần nữa trong lúc đang đếm ngược không kéo dài thời gian; bấm "Khóa tức thì" thì khóa ngay.
- Đếm ngược không bị ảnh hưởng nếu con chỉnh đồng hồ Windows. Nếu agent bị khởi động lại giữa lúc đếm ngược, máy khóa luôn.

### Nhật ký thay đổi

Nhật ký ghi lại mọi việc: đăng nhập, sửa luật (giá trị **cũ → mới**), khóa hoặc mở máy, trả lời yêu cầu, ghép hoặc gỡ máy, và cảnh báo từ máy (đồng hồ bị chỉnh, luật bị sửa, mất kết nối lâu, khay không hiện được).
- Con xem được nhật ký này, nhưng **không** thấy địa chỉ IP.
- Không ai sửa hay xóa được dòng nhật ký. Nhật ký chỉ tự xóa sau 90 ngày.

## Phần 2: Dành cho trẻ

### Phần mềm này là gì?

Biểu tượng 🛡️ ở góc phải màn hình nghĩa là phần mềm của bố mẹ đang chạy. Biểu tượng **luôn** hiện ở đó; nếu không hiện được thì phần mềm tự tắt.

Bấm vào 🛡️ để mở bảng thông tin. Nội dung dài thì cuộn được; hai nút **"Xin thêm giờ"** và **"Con nghĩ bị chặn nhầm"** luôn ở đáy cửa sổ:

| Tab | Em thấy gì |
|---|---|
| Bây giờ | Thời gian còn lại hôm nay, máy có đang khóa không và vì sao, luật đang áp dụng, ai đặt luật. Có nhiệm vụ mới thì có dòng nhắc ở đầu |
| Nhiệm vụ | Việc bố mẹ giao (đang giao / chờ duyệt / đã xong) và nút **"Con làm xong rồi"**. Tiêu đề tab ghi số việc đang giao, vd "Nhiệm vụ (2)" |
| Hôm nay em đã dùng gì | Ứng dụng và trang web em dùng hôm nay, những lần bị chặn |
| 7 ngày qua | Biểu đồ giống hệt bố mẹ thấy |
| Bố mẹ đã thay đổi gì | Mọi thay đổi luật, kèm giá trị cũ → mới |
| Phần mềm này làm gì? | Phần mềm đếm gì, chặn gì, và **không** làm gì |

Nếu bố mẹ tạo tài khoản xem cho em, em có thể đăng nhập web để xem cùng những thông tin đó ở trang **"Báo cáo của em"**.

### Khi bị chặn

Mỗi lần bị chặn, một cửa sổ nhỏ cho em biết **cái gì** bị chặn, **vì sao**, và luật đó do **ai** đặt, lúc nào. Nếu em nghĩ trang hoặc ứng dụng đó cần cho việc học, bấm **"Con nghĩ bị chặn nhầm"**, viết lý do và gửi cho bố mẹ.

### Khi sắp hết giờ

Em được báo trước 10, 5 và 1 phút. Muốn dùng thêm thì bấm chuột phải vào 🛡️, chọn **"Xin thêm giờ"**, chọn 15, 30 hoặc 60 phút và viết lý do. Câu trả lời của bố mẹ sẽ hiện ngay trên máy.

### Khi bố mẹ bấm khóa máy

Một cửa sổ đỏ **"Máy sắp bị khóa"** hiện ra với đồng hồ đếm ngược 60 giây. Em lưu bài và đóng ứng dụng lại nhé. Nếu em đang làm việc quan trọng (ví dụ nộp bài), bấm **"Xin bố mẹ chưa khóa"** và viết lý do. Đồng hồ vẫn chạy trong lúc chờ; nếu bố mẹ đồng ý, máy sẽ không bị khóa. Em có thể ẩn cửa sổ đi, nó sẽ hiện lại ở 10 giây cuối.

### Khi máy bị khóa

Khi máy khóa, các ứng dụng đang mở (có cửa sổ) bị đóng; driver và thành phần Windows chạy nền không bị đụng tới. Alt+Tab sang cửa sổ khác thì màn hình khóa tự hiện lên lại (trừ bàn phím ảo, kính lúp, Narrator). Màn hình khóa cho biết lý do khóa (hết giờ, giờ đi ngủ, lịch tuần, hay bố mẹ khóa). Nếu bố mẹ khóa từ xa, em bấm **"Xin bố mẹ mở khóa"**; nếu hết giờ, em bấm **"Xin bố mẹ thêm giờ"**. Các số **khẩn cấp luôn hiện**:
- **111**: tổng đài bảo vệ trẻ em
- **113**: công an
- **114**: cứu hỏa
- **115**: cấp cứu

### Phần mềm KHÔNG làm gì

Phần mềm không đọc tin nhắn, email hay bài làm của em; không chụp màn hình; không ghi lại phím em gõ; không lưu địa chỉ trang cụ thể em xem. Nó chỉ biết tên trang (ví dụ `wikipedia.org`) và tên ứng dụng.

## Phần 3: Câu hỏi thường gặp

**Con có thể tắt phần mềm không?**
Nếu con dùng tài khoản Windows loại Standard thì không: service chạy với quyền hệ thống và tự khởi động lại khi bị tắt. Phần mềm không ẩn mình; con luôn thấy nó trong khay hệ thống, trong `services.msc` và trong Settings → Apps (tên "OGK"). Chỉ người có mật khẩu Administrator mới gỡ được.

**Mất mạng thì sao?**
Agent vẫn áp dụng luật đã ký gần nhất và đếm giờ. Sự kiện được lưu tạm rồi gửi lên khi có mạng. Nếu offline quá 7 ngày, máy khóa an toàn (vẫn gọi khẩn cấp được) cho đến khi kết nối lại.

**Con chỉnh đồng hồ lùi lại có được thêm giờ không?**
Không. Agent phát hiện đồng hồ bị lùi, không trả lại số phút đã dùng, và báo cho bố mẹ.

**Dữ liệu được giữ bao lâu?**
90 ngày, sau đó tự xóa. Bố mẹ có thể xóa toàn bộ dữ liệu bất kỳ lúc nào ở trang của trẻ.
