# Hướng dẫn sử dụng hệ thống OGK {#sec-usage-guide}

Tài liệu này hướng dẫn chi tiết cách vận hành hệ thống dành cho hai nhóm người dùng là phụ huynh và trẻ em, kèm phần giải đáp các tình huống thường gặp.

## 1. Dành cho phụ huynh {#sec-parent-guide}

### 1.1 Đăng nhập và bảo mật tài khoản {#sec-parent-login}

Truy cập `https://<dia_chi_may_chu>:8000` hoặc mở cửa sổ ứng dụng OGK Phụ huynh trên máy cài đặt.

- Mật khẩu yêu cầu tối thiểu 10 ký tự.
- Nhập sai mật khẩu 5 lần liên tiếp sẽ kích hoạt khóa tạm tài khoản trong 15 phút.
- Phiên đăng nhập có hiệu lực 12 giờ; chọn Đăng xuất để thu hồi phiên ngay lập tức trên máy chủ.
- Khuyến nghị kích hoạt xác thực hai lớp TOTP trong mục Bảo mật tài khoản ở trang chủ. Quét mã QR sinh cục bộ bằng Google Authenticator hoặc Microsoft Authenticator và nhập mã 6 chữ số để hoàn tất. Thao tác tắt xác thực hai lớp yêu cầu cả mật khẩu hiện tại và mã 6 chữ số hợp lệ.

### 1.2 Quản lý hồ sơ trẻ tại Trang chủ {#sec-parent-dashboard}

Phụ huynh tạo hồ sơ trẻ với tên gọi và năm sinh để hệ thống tự đề xuất chính sách mặc định phù hợp lứa tuổi:

- Nhóm 6-11 tuổi: chặn nhóm Mạng xã hội, nhóm Không phù hợp lứa tuổi, bật SafeSearch và đặt giờ ngủ mặc định 21:30-06:00.
- Nhóm 12-15 tuổi: chặn nhóm Không phù hợp lứa tuổi và bật SafeSearch.

Mỗi thẻ trẻ trên trang chủ hiển thị tổng số phút sử dụng trong ngày, trạng thái từng thiết bị gồm trực tuyến, ngoại tuyến hoặc đang khóa, cùng nút thao tác nhanh.

### 1.3 Trang chi tiết của từng trẻ {#sec-child-detail-page}

| Khu vực | Chức năng cụ thể |
|---|---|
| Thống kê tổng quan | Thời gian sử dụng hôm nay, trung bình ngày, số lượt bị chặn và số thiết bị đã ghép |
| Biểu đồ hoạt động | Thời gian dùng theo ngày trong 1, 7, 14 hoặc 30 ngày gần nhất; tổng hợp theo tuần; top 10 ứng dụng và top 10 tên miền kèm chế độ Xem dạng bảng |
| Bị chặn nhiều nhất | Thống kê ứng dụng và tên miền bị chặn nhiều nhất kèm số lượt |
| Điều khiển thiết bị | Khóa máy báo trước 60 giây, Khóa tức thì, Mở khóa, Cộng thêm 15 phút, Sửa luật và Gỡ thiết bị |
| Nhiệm vụ thưởng giờ | Giao nhiệm vụ kèm mức thưởng từ 1 đến 120 phút; hủy nhiệm vụ chưa hoàn thành; duyệt thưởng khi trẻ báo hoàn thành |
| Ghép máy mới | Sinh mã ghép đôi 8 ký tự dùng một lần có hạn 10 phút; ghép lại cùng máy cho cùng hồ sơ trẻ sẽ giữ nguyên thiết bị và lịch sử cũ |
| Tài khoản xem của con | Tạo tài khoản vai trò chỉ đọc để trẻ đăng nhập trang `/me` xem cùng báo cáo và nhật ký |
| Xóa toàn bộ dữ liệu | Nhập lại đúng tên trẻ để xác nhận xóa vĩnh viễn mọi dữ liệu của trẻ trên máy chủ lẫn bộ đệm máy con |

Bảng điều khiển chỉ hiển thị tên ứng dụng và tên miền chính eTLD+1; không bao giờ hiển thị URL đầy đủ, tiêu đề trang hay nội dung cá nhân. Xem thêm tại [PRIVACY.md](PRIVACY.md).

### 1.4 Cấu hình luật trên trang Sửa luật {#sec-policy-configuration}

| Tham số luật | Ý nghĩa và quy tắc áp dụng |
|---|---|
| Hạn mức ngày | Cấu hình riêng số phút tối đa cho ngày thường và cuối tuần; bỏ trống ô cuối tuần để dùng chung mức ngày thường. Trẻ nhận cảnh báo trước 10, 5 và 1 phút cùng 60 giây ân hạn trước khi khóa |
| Giờ đi ngủ | Khung giờ khóa cứng, hỗ trợ khung qua đêm như 21:30-06:30. Khi vào giờ ngủ, máy khóa ngay sau các cảnh báo 10, 5 và 1 phút |
| Lịch tuần $7 \times 48$ | Lưới 7 ngày nhân 48 ô bước 30 phút cho phép bấm hoặc kéo chọn khung giờ mở và khóa, kèm phím tắt Chặn giờ học và sao chép lịch thứ Hai sang thứ Ba đến thứ Sáu |
| Nhóm nội dung | Sáu nhóm gồm Giáo dục, Giải trí, Mạng xã hội, Trò chơi, Không phù hợp lứa tuổi và Chưa phân loại; xem đầy đủ 266 mục tại [CLASSIFICATION.md](CLASSIFICATION.md) |
| Tự xếp nhóm tên miền | Tra cứu nhóm hiện tại của một tên miền và xếp lại tối đa 200 tên miền theo nhu cầu gia đình; cấu hình này ưu tiên hơn bảng mặc định và áp dụng cho mọi tên miền con |
| SafeSearch | Cưỡng chế chế độ tìm kiếm an toàn trên Google, Bing, DuckDuckGo và YouTube |
| Ứng dụng bị chặn | Chặn theo tên tiến trình hoặc theo cặp `ten=sha256` để ngăn hành vi đổi tên tệp thực thi |
| Danh sách tên miền | Danh sách Chặn thêm và danh sách Luôn cho phép; danh sách cho phép ưu tiên hơn nhóm bị chặn nhưng vẫn đóng khi máy ở trạng thái khóa |
| Ngân sách theo nhóm | Đặt hạn mức phút riêng cho từng nhóm nội dung, tính gộp cả ứng dụng và trang web thuộc nhóm đó, vận hành độc lập với hạn mức tổng |
| Ngân sách theo từng ứng dụng | Đặt hạn mức phút riêng cho từng ứng dụng cụ thể tối đa 50 mục; hỗ trợ nút áp nhanh mẫu Nghị định 147/2024 với 180 phút nhóm trò chơi và 60 phút mỗi trò chơi |
| Nhóm miễn trừ hạn mức tổng | Ứng dụng thuộc nhóm được chọn (mặc định là Giáo dục) không trừ vào hạn mức ngày tổng; trang web vẫn được tính bình thường |
| Chế độ danh sách cho phép | Chỉ các ứng dụng được liệt kê hoặc khớp mã băm SHA-256 mới được chạy, ngoài thành phần Windows và công cụ trợ năng |
| Trang web của trường | Địa chỉ trường học mà trẻ có thể mở trực tiếp từ màn hình khóa trong trường hợp cần thiết |

Phụ huynh có thể chọn áp dụng đồng thời cho mọi máy của trẻ. Sau khi lưu, hệ thống hiển thị tóm tắt các thay đổi cũ sang mới và gửi thông báo cập nhật luật tới máy của trẻ.

### 1.5 Xử lý yêu cầu từ trẻ và khóa máy từ xa {#sec-requests-and-remote-lock}

Trang Yêu cầu của con cho phép lọc theo trạng thái chờ duyệt, đã duyệt, đã từ chối hoặc tất cả.

- Yêu cầu xin thêm giờ chung hoặc xin thêm giờ cho một nhóm, một ứng dụng cụ thể chỉ cộng phút trong ngày hiện tại.
- Yêu cầu báo chặn nhầm khi được duyệt sẽ tự động bổ sung tên miền vào danh sách Luôn cho phép của thiết bị đó kèm ghi nhật ký.
- Yêu cầu xác nhận hoàn thành nhiệm vụ khi được duyệt sẽ cộng số phút thưởng vào hạn mức hôm nay; nếu từ chối, nhiệm vụ quay về trạng thái đang giao.
- Yêu cầu xin chưa khóa hoặc xin mở khóa khi được duyệt sẽ hủy đếm ngược khóa hoặc mở khóa thiết bị ngay lập tức.

Mọi phản hồi đều yêu cầu nhập lời nhắn gửi trẻ. Khi sử dụng tính năng khóa máy từ xa:

| Lệnh điều khiển | Tác động trên máy của trẻ |
|---|---|
| Khóa máy báo trước 60 giây | Hiện cửa sổ đếm ngược 60 giây để trẻ lưu bài kèm nút Xin bố mẹ chưa khóa; hết thời gian máy tự khóa và đóng các ứng dụng đang mở |
| Khóa tức thì | Khóa ngay không có khoảng ân hạn, dùng cho tình huống khẩn cấp; yêu cầu xác nhận trước khi gửi vì bài chưa lưu có thể bị mất |
| Mở khóa | Hủy quá trình đếm ngược nếu máy chưa khóa hoặc gỡ trạng thái khóa hiện hành |

Trong thời gian trẻ gửi yêu cầu xin chưa khóa, bộ đếm ngược vẫn tiếp tục chạy cho tới khi phụ huynh chủ động duyệt hoặc bấm Mở khóa.

### 1.6 Nhật ký kiểm toán {#sec-audit-log-usage}

Nhật ký ghi nhận toàn bộ thao tác đăng nhập, sửa luật kèm giá trị cũ sang mới, khóa mở máy, xử lý yêu cầu, ghép gỡ thiết bị và các cảnh báo kỹ thuật từ máy con. Dữ liệu nhật ký không thể chỉnh sửa hay xóa lẻ và tự động hết hạn sau 90 ngày. Trẻ xem được cùng nhật ký này nhưng không thấy địa chỉ IP.

## 2. Dành cho trẻ em {#sec-child-guide}

### 2.1 Bảng thông tin tại khay hệ thống {#sec-child-tray-panel}

Biểu tượng khay luôn xuất hiện ở góc phải thanh tác vụ khi phần mềm hoạt động. Nhấn vào biểu tượng để mở bảng thông tin gồm 6 tab, cùng hai nút Xin thêm giờ và Con nghĩ bị chặn nhầm luôn cố định ở cạnh dưới:

| Tab | Nội dung trẻ theo dõi |
|---|---|
| Bây giờ | Thời gian còn lại hôm nay, trạng thái khóa và lý do, tóm tắt luật đang áp dụng và người đặt luật |
| Nhiệm vụ | Danh sách nhiệm vụ phụ huynh giao kèm số phút thưởng và nút Con làm xong rồi |
| Hôm nay em đã dùng gì | Các ứng dụng và tên miền sử dụng trong ngày cùng danh sách lượt bị chặn |
| Những ngày qua | Báo cáo chi tiết theo chu kỳ 7, 14 hoặc 30 ngày tương đồng với màn hình phụ huynh |
| Bố mẹ đã thay đổi gì | Toàn bộ lịch sử thay đổi luật theo định dạng cũ sang mới |
| Phần mềm này làm gì? | Giải thích công khai phạm vi thu thập, cơ chế chặn và danh sách dữ liệu phần mềm không thu thập |

Trẻ có thể dùng nút Trang web thuộc nhóm nào ở đáy bảng để tra cứu nhóm phân loại của một tên miền; thao tác tra cứu này không bị ghi nhật ký. Nếu phụ huynh cấp tài khoản xem chỉ đọc, trẻ cũng xem được cùng số liệu tại trang `/me`.

### 2.2 Ứng xử khi bị chặn, sắp hết giờ và khi máy khóa {#sec-child-events-and-lock}

- Khi bị chặn ứng dụng hoặc trang web, cửa sổ thông báo nêu rõ đối tượng bị chặn, lý do cụ thể và người đặt luật. Nếu cho rằng hệ thống chặn nhầm tài nguyên học tập, trẻ bấm Con nghĩ bị chặn nhầm và ghi lý do gửi phụ huynh.
- Trước khi hết hạn mức tổng hoặc vào giờ ngủ, hệ thống cảnh báo ở các mốc 10, 5 và 1 phút. Khi hết hạn mức ngày, cửa sổ đếm ngược 60 giây hiện lên để trẻ kịp lưu bài trước khi khóa.
- Khi máy khóa, các ứng dụng đang mở có cửa sổ sẽ đóng lại, ngoại trừ công cụ trợ năng, Phone Link và cuộc gọi tới của Zalo nếu Zalo không bị phụ huynh chặn.
- Trên màn hình khóa luôn hiển thị bốn số khẩn cấp 111 (Tổng đài bảo vệ trẻ em), 113 (Công an), 114 (Cứu hỏa) và 115 (Cấp cứu), cùng nút Mở trang Tổng đài 111, Mở trang web của trường và Mở bảng OGK của em. Khi mở trang khẩn cấp hoặc trang trường, màn hình khóa thu thành một dải gọn phía dưới và tự phủ lại ngay nếu chuyển sang cửa sổ không được phép.

### 2.3 Cam kết về những gì phần mềm không làm {#sec-what-ogk-never-does}

Phần mềm không đọc tin nhắn, email hay nội dung tài liệu; không chụp màn hình; không ghi nhận phím bấm; không lưu đường dẫn URL chi tiết hay tiêu đề cửa sổ.

## 3. Giải đáp các tình huống vận hành thường gặp {#sec-faq}

1. Khả năng vô hiệu hóa phần mềm từ tài khoản trẻ: trên tài khoản Windows loại Standard, trẻ không thể dừng dịch vụ `OGKAgent` chạy với quyền hệ thống hay gỡ cài đặt vì thao tác gỡ đòi hỏi mật khẩu quản trị Windows.
2. Duy trì hiệu lực luật khi mất kết nối mạng: agent tiếp tục áp dụng bản chính sách đã ký gần nhất và lưu đệm sự kiện để đồng bộ lại khi kết nối khôi phục. Nếu ngoại tuyến quá 7 ngày liên tiếp, máy chuyển sang khóa an toàn nhưng vẫn giữ mở các số khẩn cấp.
3. Tác động của việc chỉnh lùi đồng hồ Windows: agent sử dụng đồng hồ tin cậy đồng bộ theo giờ máy chủ kết hợp đồng hồ đơn điệu nên chỉnh đồng hồ Windows không đặt lại hay làm tăng hạn mức ngày và sẽ gửi cảnh báo tới phụ huynh.
4. Thời hạn lưu trữ dữ liệu hoạt động: dữ liệu sự kiện, thống kê ngày, yêu cầu và nhật ký tự động bị xóa sau 90 ngày trên cả máy chủ lẫn máy con; phụ huynh cũng có thể xóa toàn bộ dữ liệu của trẻ bất kỳ lúc nào.
