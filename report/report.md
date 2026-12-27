# Báo cáo đồ án cuối kỳ môn CS10008-Mạng máy tính: Hệ thống quản lý sử dụng máy tính cho trẻ em Open Guard Kids {#sec-report-title}

| Thông tin đồ án      | Chi tiết                                            |
| -------------------- | --------------------------------------------------- |
| Tên hệ thống         | OGK Parental Control - phiên bản `1.0.0`            |
| Học phần             | CS10008 - Mạng máy tính                             |
| Giảng viên hướng dẫn | Đỗ Hoàng Cường                                      |
| Nhóm thực hiện       | Phan Gia Lộc, Nguyễn Cao Quốc Thắng, Đặng Ngọc Sang |
| Thời gian thực hiện  | Học kỳ I, năm học 2026-2027                                                                                                   |
| Mã nguồn             | [https://github.com/LeatuyrBertyk/CS10008-Open_Guard_Kids](https://github.com/LeatuyrBertyk/CS10008-Open_Guard_Kids)          |

## Tóm tắt {#sec-abstract}

Sự phổ biến của học tập trực tuyến biến máy tính cá nhân và Internet thành công cụ thiết yếu đối với trẻ em trong độ tuổi từ $6$ đến $15$, đồng thời đặt ra xung đột trực tiếp giữa hiệu quả kiểm soát và quyền riêng tư. Phần lớn giải pháp thương mại hiện hành vận hành theo mô hình đóng trên hạ tầng đám mây của bên thứ ba, thiếu minh bạch hai chiều và áp dụng các kỹ thuật xâm phạm tương tự phần mềm gián điệp như chụp ảnh màn hình, đọc tiêu đề cửa sổ hoặc giải mã lưu lượng HTTPS theo kiểu tấn công xen giữa.

Đồ án Open Guard Kids hiện thực hệ thống OGK Parental Control phiên bản `1.0.0` theo triết lý công cụ đồng hành thay cho giám sát bí mật. Hệ thống vận hành hoàn toàn trong mạng nội bộ gia đình bằng hai bộ cài Windows độc lập: ứng dụng máy phụ huynh `OGK-PhuHuynh-Setup` tích hợp máy chủ hai cổng, và dịch vụ máy trẻ `OGK-Setup` áp dụng mô hình phân tách đặc quyền giữa dịch vụ `LocalSystem` tại phiên hệ thống và tiến trình khay tại phiên người dùng.

Các cơ chế kỹ thuật cốt lõi bao gồm kênh truyền HTTPS dùng TLS từ phiên bản $1.2$ trở lên có chốt dấu vân tay chứng chỉ SHA-256, WebSocket thời gian thực độ trễ dưới $5\text{ s}$, đồng hồ tin cậy theo thuật toán Cristian neo đồng hồ đơn điệu, bộ đếm thời gian hiệu dụng có cơ chế hoàn trả quãng rảnh vượt ngưỡng $300\text{ s}$, DNS Proxy cục bộ chín tầng kết hợp ngắt kết nối TCP bằng `SetTcpEntry` và vô hiệu hóa QUIC cùng DoH trên Edge và Chrome mà không giải mã HTTPS, đi kèm lớp bảo mật nhiều tầng dựa trên `scrypt`, TOTP RFC 6238, AES-256-GCM và HMAC-SHA256 khóa riêng từng thiết bị.

Thực nghiệm trên bộ kiểm thử tự động gồm $964$ kịch bản và tập dữ liệu chuẩn $70$ tên miền ghi nhận $\text{Accuracy} = 97{,}14\%$, $\text{Precision} = 100{,}00\%$, $\text{Recall} = 96{,}00\%$, $F_1 = 97{,}96\%$, tỷ lệ chặn nhầm trang giáo dục $\text{FPR} = 0{,}00\%$, độ trễ đẩy lệnh WebSocket từ $0{,}11\text{ s}$ đến $0{,}13\text{ s}$ và sai số đếm thời gian hiệu dụng nằm trong đoạn $[-30,\ 0]\text{ s/giờ}$.

## Danh mục từ viết tắt và ký hiệu {#sec-abbreviations}

| Ký hiệu                              | Diễn giải                                                                               |
| ------------------------------------ | --------------------------------------------------------------------------------------- |
| ACL                                  | Danh sách kiểm soát truy cập tệp trên Windows thiết lập bằng `icacls`                   |
| AEAD                                 | Mã hóa xác thực kèm dữ liệu liên kết, hiện thực bằng AES-256-GCM                        |
| CSRF                                 | Giả mạo yêu cầu liên trang, phòng thủ bằng cơ chế double-submit                         |
| DoH                                  | Giao thức DNS-over-HTTPS chuẩn RFC 8484                                                 |
| DPAPI                                | Giao diện bảo vệ dữ liệu cục bộ của hệ điều hành Windows                                |
| eTLD+1                               | Tên miền đăng ký cấp hai có hiệu lực, ví dụ `youtube.com`                               |
| FSM                                  | Máy trạng thái hữu hạn                                                                  |
| HMAC                                 | Mã xác thực thông điệp dựa trên hàm băm chuẩn RFC 2104                                  |
| IDOR                                 | Tham chiếu đối tượng trực tiếp không kiểm soát quyền sở hữu                             |
| KDF                                  | Hàm dẫn xuất khóa mật khẩu, hiện thực bằng `scrypt` chuẩn RFC 7914                      |
| MITM                                 | Tấn công xen giữa trên đường truyền mạng                                                |
| PRF                                  | Hàm giả ngẫu nhiên mật mã                                                               |
| QUIC                                 | Giao thức truyền tải trên UDP làm nền cho HTTP/3                                        |
| RBAC                                 | Kiểm soát truy cập dựa trên vai trò                                                     |
| TOTP                                 | Mật khẩu dùng một lần theo thời gian chuẩn RFC 6238                                     |
| WAL                                  | Cơ chế ghi nhật ký trước của cơ sở dữ liệu SQLite                                       |
| $T_{\text{eff}},\ \theta,\ \epsilon$ | Thời gian sử dụng hiệu dụng, ngưỡng rảnh $\theta = 300\text{ s}$ và sai số đo thời gian |
| $TP,\ FP,\ TN,\ FN$                  | Các thành phần ma trận nhầm lẫn đánh giá bộ lọc nội dung web                            |

## Mục lục {#sec-toc}

1. [Chương 1: Đặt vấn đề, mục tiêu và cơ sở pháp lý, đạo đức](#sec-chapter-1)
2. [Chương 2: Cơ sở lý thuyết và khảo sát các giải pháp liên quan](#sec-chapter-2)
3. [Chương 3: Kiến trúc hệ thống và mô hình phân tách đặc quyền](#sec-chapter-3)
4. [Chương 4: Đặc tả giao thức truyền thông và cơ chế đồng bộ](#sec-chapter-4)
5. [Chương 5: Thiết kế cơ sở dữ liệu và mô hình quyền riêng tư](#sec-chapter-5)
6. [Chương 6: Mô hình hóa hình thức và hiện thực các chức năng cốt lõi](#sec-chapter-6)
7. [Chương 7: Phân tích bảo mật và phòng thủ chống vượt rào](#sec-chapter-7)
8. [Chương 8: Đóng gói triển khai, kiểm thử và đánh giá thực nghiệm](#sec-chapter-8)
9. [Chương 9: Kết luận và hướng phát triển](#sec-chapter-9)
10. [Tài liệu tham khảo](#sec-references)

## Chương 1: Đặt vấn đề, mục tiêu và cơ sở pháp lý, đạo đức {#sec-chapter-1}

### 1.1 Bối cảnh bài toán {#sec-problem-context}

Trẻ em trong độ tuổi từ $6$ đến $15$ ngày càng tiếp xúc sớm với máy tính cá nhân cho nhu cầu học tập, tra cứu và giải trí. Khi thiếu công cụ điều tiết phù hợp, thời gian sử dụng kéo dài dễ ảnh hưởng đến giấc ngủ, khả năng tập trung và làm tăng nguy cơ tiếp cận nội dung không phù hợp lứa tuổi.

Ở chiều ngược lại, các công cụ giám sát xâm phạm sâu thu thập nội dung tin nhắn, chụp màn hình hoặc ẩn tiến trình làm tổn hại niềm tin trong gia đình và mở rộng bề mặt tấn công nghiêm trọng nếu phần mềm bị lợi dụng. Bài toán đặt ra là xây dựng một hệ thống mạng máy tính vận hành cục bộ trong mạng gia đình, đủ chặt chẽ để thực thi quy tắc trên hệ điều hành Windows nhưng tuân thủ nghiêm ngặt ranh giới quyền riêng tư và an toàn cho trẻ em.

### 1.2 Mục tiêu chức năng và sáu nguyên tắc thiết kế {#sec-objectives-and-principles}

Hệ thống hướng đến đáp ứng trọn vẹn năm nhóm yêu cầu chức năng F1-F5 kết hợp sáu nguyên tắc minh bạch và an toàn NT1-NT6.

| Nhóm yêu cầu                   | Nội dung mục tiêu kỹ thuật                                                                                                                                                                                                                                                                                                                            |
| ------------------------------ | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| F1 - Quản lý thời gian         | Hạn mức riêng ngày thường và cuối tuần; khung giờ ngủ; ma trận lịch tuần $7 \times 48$ ô bước $30$ phút; cảnh báo $10$, $5$, $1$ phút kèm $60\text{ s}$ ân hạn; chỉ đếm thời gian thao tác thực với sai số $\lvert\epsilon\rvert \le 30\text{ s/giờ}$; chống chỉnh giờ và múi giờ; ngân sách theo nhóm nội dung và từng ứng dụng; nhiệm vụ thưởng giờ |
| F2 - Lọc ứng dụng và web       | Chặn ứng dụng theo tên tiến trình và mã băm SHA-256; chế độ danh sách cho phép; lọc tên miền qua DNS Proxy cục bộ phân loại tối thiểu $200$ mục thuộc $6$ nhóm; cưỡng chế SafeSearch; chặn DNS-over-HTTPS; đạt tỷ lệ chặn $\ge 95\%$ và $0\%$ chặn nhầm trang giáo dục                                                                                |
| F3 - Ghi nhận và báo cáo       | Lược đồ sự kiện đóng tối thiểu hóa dữ liệu; chuẩn hóa tên miền về eTLD+1; báo cáo ngày, tuần, top $10$ ứng dụng và tên miền; tự động xóa sau $90$ ngày; xóa toàn bộ dữ liệu của trẻ trên cả máy chủ và máy con                                                                                                                                        |
| F4 - Quản lý từ xa             | Mô hình một phụ huynh, nhiều trẻ, nhiều máy; ghép đôi bằng mã một lần có thời hạn; đẩy lệnh khẩn dưới $5\text{ s}$; ký toàn vẹn chính sách bằng HMAC; nhật ký kiểm toán lưu giá trị cũ sang mới                                                                                                                                                       |
| F5 - Bảo mật và chống lạm dụng | Băm mật khẩu bằng `scrypt`; xác thực hai lớp TOTP; phiên phía máy chủ với cookie `HttpOnly` và bảo vệ CSRF; phân quyền $3$ vai trò chống IDOR tại tầng truy vấn; mã hóa AES-256-GCM; TLS từ $1.2$ trở lên có chốt chứng chỉ; token thiết bị ngắn hạn kèm refresh token xoay vòng                                                                      |

Sáu nguyên tắc đạo đức và an toàn chi phối mọi quyết định thiết kế kiến trúc:

1. Nguyên tắc NT1 yêu cầu phần mềm không ẩn mình; biểu tượng khay hệ thống luôn hiện diện và nếu không thể hiển thị thì tiến trình agent phải tự động dừng.
2. Nguyên tắc NT2 giới hạn thu thập ở mức siêu dữ liệu tối thiểu; hệ thống không thu đường dẫn URL chi tiết, tiêu đề cửa sổ, thao tác bàn phím, ảnh chụp màn hình hay nội dung cá nhân.
3. Nguyên tắc NT3 bảo đảm trẻ có kênh phản hồi trực tiếp để xin thêm giờ, báo chặn nhầm, xin chưa khóa hoặc xác nhận nhiệm vụ, kèm phản hồi có lời nhắn từ phụ huynh.
4. Nguyên tắc NT4 bắt buộc mọi thông báo chặn ứng dụng, trang chặn web và màn hình khóa đều nêu rõ đối tượng, lý do và người đặt luật.
5. Nguyên tắc NT5 bảo đảm minh bạch hai chiều bằng cách cho trẻ xem cùng tập báo cáo và nhật ký thay đổi luật như phụ huynh.
6. Nguyên tắc NT6 đặt an toàn khẩn cấp ở mức ưu tiên tuyệt đối; màn hình khóa luôn hiển thị các số $111$, $113$, $114$, $115$ và không cản trở truy cập tài nguyên giáo dục, chính phủ thiết yếu.

### 1.3 Cơ sở pháp lý tại Việt Nam {#sec-legal-framework}

Thiết kế kỹ thuật của OGK đối chiếu trực tiếp với bốn văn bản pháp lý hiện hành tại Việt Nam.

- Nghị định 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân quy định xử lý dữ liệu trẻ em phải bảo đảm lợi ích tốt nhất của trẻ, có sự đồng ý của cha mẹ hoặc người giám hộ cùng sự đồng ý của trẻ từ đủ $7$ tuổi tại Điều $20$, đồng thời bảo đảm quyền được biết, được xem và yêu cầu xóa dữ liệu tại Điều $9$. OGK hiện thực yêu cầu này thông qua bước xác nhận đồng ý bắt buộc khi đăng ký và ghép đôi, giao diện minh bạch sáu tab và cơ chế xóa sạch toàn bộ dữ liệu.
- Luật Trẻ em 2016 bảo vệ bí mật đời sống riêng tư tại Điều $21$ và quyền tiếp cận thông tin phù hợp lứa tuổi tại Điều $33$. OGK tuân thủ bằng lược đồ sự kiện đóng không lưu nội dung và chính sách lọc mặc định theo nhóm tuổi đi kèm danh sách miễn chặn giáo dục.
- Luật An ninh mạng 2018 nghiêm cấm hành vi theo dõi trái phép thông tin cá nhân; do đó hệ thống cấm tuyệt đối chế độ chạy ẩn, giải mã HTTPS xen giữa và truyền dữ liệu tới máy chủ bên thứ ba.
- Nghị định 147/2024/NĐ-CP quy định thời gian chơi trò chơi điện tử đối với người dưới $18$ tuổi tối đa $60$ phút mỗi trò chơi và tổng cộng $180$ phút mỗi ngày; OGK tích hợp sẵn cấu hình áp nhanh theo khung này trên trang sửa luật.

## Chương 2: Cơ sở lý thuyết và khảo sát các giải pháp liên quan {#sec-chapter-2}

### 2.1 Truyền tải bảo mật trong mạng gia đình {#sec-theory-network}

Trong mạng nội bộ gia đình không sở hữu tên miền công cộng hay chứng chỉ từ nhà cung cấp CA thương mại, kết nối giữa máy con và máy phụ huynh chịu rủi ro giả mạo địa chỉ ARP và tấn công xen giữa. OGK giải quyết bài toán này bằng giao thức TLS từ phiên bản $1.2$ trở lên kết hợp chốt chứng chỉ theo dấu vân tay SHA-256 của chứng chỉ X.509 dạng DER. Việc đối chiếu dấu vân tay hoàn tất ngay sau pha bắt tay TLS và trước khi truyền bất kỳ tiêu đề xác thực nào, áp dụng đồng nhất cho cả HTTPS lẫn WSS.

Để đạt độ trễ điều khiển dưới $5\text{ s}$ mà vẫn đảm bảo độ tin cậy khi mạng gián đoạn hoặc máy ngủ đông, hệ thống kết hợp hai kênh bổ trợ: WebSocket đẩy sự kiện tức thời và nhịp tim chu kỳ $60\text{ s}$ qua REST đóng vai trò đối soát trạng thái cùng chuyển tiếp hàng đợi lệnh bền vững.

### 2.2 Lọc tên miền RFC 1035, SafeSearch và phòng chống vượt rào DoH, QUIC {#sec-theory-dns}

Lọc nội dung web ở tầng phân giải tên miền chuẩn RFC 1035 cho phép ngăn truy cập trang không phù hợp mà không xâm phạm luồng mã hóa TLS của người dùng. Trên trình duyệt hiện đại, phương pháp này cần giải quyết ba rào cản kỹ thuật chính.

1. Giao thức DNS-over-HTTPS theo RFC 8484 cho phép trình duyệt gửi truy vấn DNS bọc trong HTTPS trực tiếp tới máy chủ ngoài, bỏ qua máy chủ DNS cục bộ. OGK đối phó đồng thời bằng cách chặn $12$ điểm cuối DoH phổ biến, trả `NXDOMAIN` cho tên miền kiểm tra `use-application-dns.net` để Firefox tự tắt DoH và ghi khóa chính sách hệ thống `DnsOverHttpsMode = "off"` cho Edge và Chrome.
2. Bộ đệm DNS nội bộ và kết nối TCP bền vững khiến luật chặn mới không tự ngắt các tab đã mở trước đó. OGK giới hạn TTL trả lời ở mức tối đa $15\text{ s}$ cho tên miền cho phép và $5\text{ s}$ cho tên miền bị chặn, bật `BuiltInDnsClientEnabled = 1` để trình duyệt tuân theo TTL của proxy, đồng thời ngắt chủ động kết nối TCP cổng $80$ và $443$ bằng hàm hệ thống `SetTcpEntry`.
3. Giao thức QUIC chạy trên UDP làm nền cho HTTP/3 không thể bị ngắt bằng bảng trạng thái TCP IPv4. OGK vô hiệu hóa QUIC trên Edge và Chrome qua khóa chính sách `QuicAllowed = 0`, buộc trình duyệt chuyển sang TCP để kiểm soát tức thì.

### 2.3 Đồng bộ đồng hồ Cristian và mật mã học ứng dụng {#sec-theory-clock-crypto}

Thuật toán đồng bộ đồng hồ Cristian ước lượng mốc thời gian chuẩn UTC tại máy khách dựa trên dấu thời gian máy chủ $T_s$ và thời gian khứ hồi $\text{RTT} \ge 0$ đo tại máy khách:

$$
\hat{t}_{\text{utc}} = T_s + \frac{\text{RTT}}{2}
$$

Về mật mã ứng dụng, OGK áp dụng bốn chuẩn đã được kiểm định rộng rãi: hàm dẫn xuất khóa `scrypt` theo RFC 7914 với tham số $N = 2^{14}, r = 8, p = 1$ và muối ngẫu nhiên $16\text{ byte}$ cho mật khẩu; mã hóa xác thực AES-256-GCM theo NIST SP 800-38D với nonce ngẫu nhiên $96\text{ bit}$ cho các cột cơ sở dữ liệu nhạy cảm; mã xác thực HMAC-SHA256 theo RFC 2104 bảo vệ toàn vẹn chính sách; và thuật toán TOTP theo RFC 6238 kết hợp RFC 4226 cho xác thực hai lớp.

### 2.4 Khảo sát và so sánh các giải pháp liên quan {#sec-related-work}

| Tiêu chí so sánh                     | Microsoft Family Safety             | Qustodio / Bark                    | Net Nanny                     | OGK Parental Control                                        |
| ------------------------------------ | ----------------------------------- | ---------------------------------- | ----------------------------- | ----------------------------------------------------------- |
| Hạ tầng lưu trữ dữ liệu              | Đám mây Microsoft                   | Đám mây bên thứ ba                 | Đám mây bên thứ ba            | Hoàn toàn cục bộ trong mạng gia đình                        |
| Minh bạch hai chiều với trẻ          | Hạn chế                             | Thấp                               | Thấp                          | Cao: sáu tab trên khay và trang `/me` chỉ đọc               |
| Thu thập nội dung hoặc giải mã HTTPS | Thu lịch sử duyệt web chi tiết      | Đọc tin nhắn và phân tích nội dung | Giải mã hoặc đọc URL chi tiết | Không thu URL chi tiết, không giải mã HTTPS                 |
| Chặn ứng dụng chống đổi tên tệp      | Theo tên hoặc gói ứng dụng          | Theo tên tiến trình                | Theo tên tiến trình           | Theo tên tiến trình kết hợp mã băm SHA-256                  |
| Cơ chế bảo vệ khẩn cấp NT6           | Chưa chuyên biệt cho $111$ Việt Nam | Không có                           | Không có                      | Hiển thị $111$, $113$, $114$, $115$, Phone Link, web trường |
| Hoạt động khi mất Internet           | Hạn chế                             | Phụ thuộc đồng bộ đám mây          | Hạn chế                       | Duy trì luật đã ký cục bộ, khóa an toàn sau $7$ ngày        |

## Chương 3: Kiến trúc hệ thống và mô hình phân tách đặc quyền {#sec-chapter-3}

### 3.1 Kiến trúc tổng thể và hai bộ cài độc lập {#sec-overall-architecture}

OGK Parental Control vận hành theo kiến trúc khách-chủ cục bộ hai nút triển khai, đóng gói thành hai bộ cài Windows độc lập để người dùng phổ thông không cần thao tác với dòng lệnh hay môi trường Python.

![Kiến trúc tổng thể hệ thống OGK và mô hình phân tách đặc quyền](assets/fig-architecture.png)

Trên máy tính của phụ huynh, ứng dụng `OGK-PhuHuynh.exe` chạy hai trình lắng nghe Uvicorn dùng chung một thực thể ứng dụng FastAPI trong cùng một tiến trình. Cổng HTTPS `0.0.0.0:8000` bật TLS từ $1.2$ trở lên với chứng chỉ tự ký thời hạn $10$ năm phục vụ máy con và điện thoại trong mạng nội bộ. Cổng HTTP `127.0.0.1:8765` chỉ mở trên giao diện loopback phục vụ cửa sổ Edge chế độ ứng dụng ngay trên máy phụ huynh, loại bỏ cảnh báo chứng chỉ tự ký mà không làm suy giảm bảo mật đường truyền mạng.

### 3.2 Mô hình phân tách đặc quyền hai tiến trình trên Windows {#sec-privilege-separation}

Trên máy tính của trẻ, hệ thống tách biệt nghiêm ngặt đặc quyền thực thi và giao diện người dùng thành hai tiến trình chạy tại hai phiên cách ly của Windows.

1. Tiến trình dịch vụ `OGKAgent` chạy tại phiên hệ thống với quyền `LocalSystem`, đảm nhiệm bộ đếm thời gian hiệu dụng, đồng hồ tin cậy, máy trạng thái khóa, kiểm soát tiến trình, DNS Proxy cổng $53$, trang chặn cổng $80$, đồng bộ nhịp tim và WebSocket, cùng quyền ghi vào `C:\ProgramData\OGK` được khóa ACL bằng `icacls` chỉ cho `SYSTEM` và `Administrators`.
2. Tiến trình giao diện khay `OGK.exe --tray` chạy trong phiên người dùng với tài khoản `Standard`, đảm nhiệm hiển thị biểu tượng khay bắt buộc, cửa sổ sáu tab thông tin, thông báo lý do chặn, màn hình khóa toàn màn hình và báo cáo trạng thái hoạt động không xâm phạm gồm thời gian rảnh chuột phím, trạng thái khóa phiên Windows và danh sách PID có cửa sổ hiển thị.

Hai tiến trình giao tiếp qua kênh HTTP nội bộ `127.0.0.1:9999` được bảo vệ bởi ba lớp: cờ socket `SO_EXCLUSIVEADDRUSE` chống chiếm cổng, mã xác thực `local_token.txt` và bước đối chiếu danh tính tiến trình gọi trong `agent/tray_identity.py`. Ở chế độ dịch vụ, mọi yêu cầu gửi tới `/activity` và `/tray-status` đều bị truy ngược PID từ bảng kết nối TCP hiện hành; dịch vụ chỉ chấp nhận đúng tệp `C:\Program Files\OGK\OGK.exe --tray` nằm trong thư mục chỉ quản trị viên được quyền ghi.

### 3.3 Tổ chức mã nguồn và quy mô dự án {#sec-codebase-structure}

Toàn bộ mã nguồn dự án gồm $199$ tệp Python với $40.696$ dòng mã được phân tách theo trách nhiệm rõ ràng.

| Phân hệ                    | Số tệp Python | Tổng số dòng mã | Vai trò chính                                                                                                       |
| -------------------------- | ------------- | --------------- | ------------------------------------------------------------------------------------------------------------------- |
| `server/`                  | $38$          | $7.291$         | Máy chủ FastAPI, $11$ nhóm định tuyến, $12$ dịch vụ nghiệp vụ, mô hình SQLAlchemy, mẫu HTML và tài nguyên tĩnh      |
| `agent/`                   | $36$          | $12.146$        | Dịch vụ Windows, đồng hồ tin cậy, bộ đếm thời gian, DNS Proxy, kiểm soát ứng dụng, giao diện khay và trình ghép đôi |
| `parent_app/`              | $7$           | $1.388$         | Ứng dụng máy chủ hai cổng của phụ huynh, khay hệ thống, cửa sổ ghép máy và hộp thoại khôi phục TOTP cục bộ          |
| `shared/`                  | $13$          | $2.103$         | Phân loại $266$ mục, danh sách miễn chặn NT6, lịch $7 \times 48$, ký HMAC, chuẩn hóa eTLD+1 và bọc khóa DPAPI       |
| `packaging/` và `scripts/` | $8$           | $370$           | Tập lệnh đóng gói PyInstaller, Inno Setup, đánh giá F2, sinh chứng chỉ tự ký và đặt lại TOTP                        |
| `tests/`                   | $97$          | $17.398$        | Bộ $964$ kịch bản kiểm thử đơn vị, tích hợp, hồi quy và đầu cuối với máy chủ Uvicorn thật                           |
| Tổng cộng                  | $199$         | $40.696$        | Toàn bộ mã nguồn ứng dụng, công cụ đóng gói và bộ kiểm thử tự động                                                  |

Toàn bộ phụ thuộc Python được quản lý thống nhất trong tệp `pyproject.toml` với yêu cầu Python từ $3.11$ trở lên, tách biệt nhóm phụ thuộc vận hành, nhóm phát triển `dev` và nhóm đóng gói `packaging`, thay thế hoàn toàn tệp cấu hình riêng lẻ `environment.yml`.

## Chương 4: Đặc tả giao thức truyền thông và cơ chế đồng bộ {#sec-chapter-4}

### 4.1 Phân tầng giao thức và lưu đồ tuần tự {#sec-protocol-overview}

Hệ thống phân định sáu kênh giao tiếp với cổng và biên bảo mật tách biệt: HTTPS cổng $8000$ cho REST API, WSS cổng $8000$ cho đẩy lệnh thời gian thực, HTTP loopback cổng $8765$ cho bảng điều khiển cục bộ máy phụ huynh, DNS UDP và TCP cổng $53$ cho lọc tên miền, HTTP loopback cổng $9999$ cho giao tiếp nội bộ giữa khay và dịch vụ, cùng HTTP `127.0.0.2:80` cho trang thông báo chặn.

![Lưu đồ tuần tự giao thức truyền thông OGK](assets/fig-protocol-sequence.png)

### 4.2 Giao thức ghép đôi thiết bị và xoay vòng token {#sec-enrollment-and-tokens}

Quá trình thiết lập tin cậy ban đầu giữa máy trẻ và máy chủ thực hiện theo bốn bước tuần tự.

1. Phụ huynh sinh mã ghép đôi $8$ ký tự ngẫu nhiên lưu trong bảng `enroll_codes` có thời hạn $10$ phút và chỉ dùng một lần; điểm cuối ghép đôi bị giới hạn tối đa $3$ lần mỗi giờ theo địa chỉ IP.
2. Trên máy trẻ, người cài đọc và xác nhận điều kiện sử dụng, nhập địa chỉ máy chủ, mã ghép đôi và dấu vân tay chứng chỉ SHA-256. Agent tính dấu vân tay máy bằng băm SHA-256 của bộ định danh phần cứng hệ thống thay cho việc lưu địa chỉ MAC dạng rõ.
3. Máy chủ xác thực mã, đánh dấu tiêu thụ và cấp phát bộ ba bí mật: access token JWT HS256 thời hạn $15$ phút gắn `device_id` cùng `token_version`, refresh token dài hạn lưu băm SHA-256 trên máy chủ và khóa ký chính sách riêng $K_d$. Khi cùng một máy tính ghép lại cho cùng hồ sơ trẻ của cùng phụ huynh, máy chủ tái sử dụng `device_id` cũ và thu hồi toàn bộ token cũ.
4. Trước khi access token hết hạn, agent gọi `POST /api/devices/token/refresh` để xoay vòng cặp token mới. Nhằm tránh mất xác thực vĩnh viễn khi gói tin phản hồi bị thất lạc trên mạng, máy chủ duy trì `prev_refresh_token_hash` trong khoảng ân hạn $24$ giờ.

### 4.3 Ngữ nghĩa phân phối lệnh và chứng minh tính đúng đắn {#sec-delivery-semantics}

Xét một thiết bị $d$ và tập hữu hạn các lệnh điều khiển $\mathcal{C}_d$ do phụ huynh khởi tạo tại máy chủ, mỗi lệnh mang mã định danh nguyên dương tăng nghiêm ngặt $c \in \mathbb{N}^+$ từ cột khóa chính `device_commands.id`.

**Định nghĩa 4.1 (Giao thức hàng đợi lệnh bền vững).** Ký hiệu $\bot$ là trạng thái chưa được xác nhận (`NULL` trong cơ sở dữ liệu) và $W = 7\text{ ngày}$ là cửa sổ lưu giữ hàng đợi. Với mỗi lệnh $c \in \mathcal{C}_d$ phát sinh ở thời điểm $t_c$:

1. Máy chủ ghi bền vững bản ghi $(c, d, \text{action}_c, \text{payload}_c, \text{delivered\_at} = \bot)$ vào bảng `device_commands` trước khi đẩy thông điệp $c$ qua WebSocket.
2. Tại máy con $d$, agent duy trì tập bền vững $A_d \subseteq \mathbb{N}^+$ các mã lệnh đã thực thi trong `local_cache.db`. Khi nhận lệnh $c$, nếu $c \notin A_d$, agent thực thi hành động $\text{action}_c$, chèn $c$ vào $A_d$, rồi gửi nhịp tim chứa $c$ trong mảng `ack_command_ids`.
3. Máy chủ chỉ đặt $\text{delivered\_at} \neq \bot$ sau khi nhận `ack_command_ids` chứa $c$; trong mọi nhịp tim tiếp theo trong cửa sổ lưu giữ $W$, máy chủ trả về toàn bộ tập lệnh $U_d = \{c \in \mathcal{C}_d : \text{delivered\_at}(c) = \bot\}$.

**Định lý 4.1 (Bảo đảm giao ít nhất một lần và thực thi đúng một lần).** Giả sử kết nối mạng giữa thiết bị $d$ và máy chủ được khôi phục ít nhất một lần trong khoảng thời gian $W = 7\text{ ngày}$ sau khi lệnh $c$ được tạo, và kho cục bộ `local_cache.db` không bị mất mát dữ liệu. Khi đó, giao thức trong Định nghĩa 4.1 bảo đảm:

1. Lệnh $c$ được truyền tới thiết bị $d$ ít nhất một lần.
2. Hành động $\text{action}_c$ được thực thi đúng một lần tại thiết bị $d$.

**Chứng minh.** Chiến lược chứng minh là phân tích đầy đủ các trường hợp trạng thái kết nối mạng và thất lạc gói xác nhận dựa trên bất biến của hai tập $U_d$ và $A_d$.

Trường hợp thứ nhất, thiết bị $d$ trực tuyến tại thời điểm $t_c$, gói WebSocket mang lệnh $c$ và gói nhịp tim xác nhận `ack_command_ids` đều đến đích. Theo mục $1$ của Định nghĩa 4.1, lệnh $c$ được ghi vào `device_commands` và đẩy ngay qua WebSocket. Khi đến agent, vì $c$ là mã lệnh mới tạo nên ban đầu $c \notin A_d$; theo mục $2$, agent thực thi $\text{action}_c$ và cập nhật $A_d \leftarrow A_d \cup \{c\}$ trước khi gửi `ack_command_ids`. Khi máy chủ nhận xác nhận, mục $3$ loại $c$ khỏi $U_d$.

Trường hợp thứ hai, thiết bị $d$ ngoại tuyến tại thời điểm $t_c$, hoặc gói WebSocket bị rơi, hoặc gói nhịp tim mang `ack_command_ids` bị mất trên đường truyền. Trong cả ba tình huống này, máy chủ chưa nhận được xác nhận cho $c$, nên theo mục $3$ của Định nghĩa 4.1 ta luôn có $c \in U_d$. Theo giả thiết, thiết bị $d$ khôi phục kết nối và hoàn tất ít nhất một vòng nhịp tim trong cửa sổ $W$; khi đó máy chủ trả $c \in U_d$ trong phản hồi nhịp tim, chứng tỏ $c$ luôn đến thiết bị $d$ ít nhất một lần.

Để chứng minh tính thực thi đúng một lần, giả sử lệnh $c$ đến thiết bị $d$ tại các thời điểm $t_1 < t_2 < \dots < t_k$ ($k \ge 1$) do phát lại từ $U_d$. Tại lần đầu tiên $t_1$, do $c \notin A_d$, agent thực thi $\text{action}_c$ và ghi bền vững $c \in A_d$ vào SQLite cục bộ. Tại mọi lần nhận lặp $t_j$ với $j \ge 2$, vì $A_d$ đơn điệu tăng theo phép hợp và không bị xóa theo giả thiết, điều kiện $c \in A_d$ luôn đúng, nên theo mục $2$ agent bỏ qua việc thực thi lại và chỉ xác nhận lại $c$ trong `ack_command_ids`. Vậy $\text{action}_c$ được thực thi đúng một lần. $\square$

### 4.4 Đồng bộ bù ngoại tuyến và khử trùng sự kiện {#sec-offline-sync}

Khi mất kết nối mạng, agent đệm tối đa $10.000$ sự kiện trong `local_cache.db`, mỗi sự kiện gắn khóa chống trùng `client_event_id` kết hợp dấu thời gian mili giây và $12$ ký tự ngẫu nhiên. Khi mạng khôi phục, agent gửi theo lô $50$ sự kiện mỗi chu kỳ $30\text{ s}$ tới `POST /api/events`; ràng buộc duy nhất `(device_id, client_event_id)` trên bảng `events` ngăn ghi trùng tuyệt đối. Nếu thiết bị ngoại tuyến qua mốc nửa đêm, tổng phút sử dụng của các ngày trước đó được gửi bù qua mảng `usage_history` (tối đa $14$ ngày) trong gói nhịp tim.

## Chương 5: Thiết kế cơ sở dữ liệu và mô hình quyền riêng tư {#sec-chapter-5}

### 5.1 Mô hình thực thể liên kết $12$ bảng SQLite {#sec-er-model}

Cơ sở dữ liệu máy chủ sử dụng SQLite chế độ `WAL` cho phép nhiều phiên đọc đồng thời từ bảng điều khiển web trong khi nhiều thiết bị ghi dữ liệu nhịp tim và sự kiện. Toàn bộ $12$ bảng đều áp đặt tùy chọn `AUTOINCREMENT` ở tầng SQLAlchemy và nâng cấp tự động qua `server/db/init_db.py`, bảo đảm khóa chính của hồ sơ trẻ đã xóa không bao giờ bị cấp lại cho hồ sơ mới, ngăn rò rỉ lịch sử kiểm toán giữa các tài khoản.

![Mô hình thực thể liên kết 12 bảng cơ sở dữ liệu SQLite chế độ WAL](assets/fig-er-diagram.png)

### 5.2 Lược đồ sự kiện đóng và chuẩn hóa eTLD+1 {#sec-closed-event-privacy}

Theo yêu cầu F3 và nguyên tắc NT2, sự kiện do agent gửi bắt buộc thuộc lược đồ đóng gồm $5$ trường `ts`, `type`, `subject`, `duration_sec` và `client_event_id`; máy chủ tự gắn `device_id`, `child_id`, `policy_id` và loại bỏ mọi trường lạ phát sinh. Tập loại sự kiện `type` đóng trong đúng $9$ giá trị: `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request` và `override_granted`.

Hàm chuẩn hóa trong `shared/domains.py` và `server/services/event_service.py` loại bỏ giao thức, thông tin xác thực, đường dẫn cùng tham số truy vấn và rút gọn tên miền về eTLD+1. Để tối thiểu hóa dữ liệu ghi nhận, sự kiện `domain_query` được khử trùng mỗi $600\text{ s}$ theo tên miền và sự kiện chặn ứng dụng khử trùng mỗi $60\text{ s}$. Các cảnh báo vận hành hệ thống như `clock_tamper` và `policy_tampered` được tách sang điểm cuối `/api/events/alerts` ghi vào `audit_log`, giữ nguyên tính đóng của bảng `events`.

### 5.3 Mã hóa cột nhạy cảm và vòng đời xóa sạch dữ liệu {#sec-encryption-and-retention}

Mọi trường chứa thông tin định danh hoặc nội dung trao đổi cá nhân sử dụng kiểu cột tùy biến `EncryptedString` và `EncryptedJSON` trong `server/crypto_fields.py`, mã hóa AES-256-GCM với nonce $96\text{ bit}$ ngẫu nhiên riêng từng giá trị theo định dạng `enc:v1:<base64(nonce || ciphertext || tag)>`. Các cột được mã hóa bao gồm họ tên phụ huynh, bí mật TOTP, tên trẻ, tên máy tính, `school_url`, nội dung nhiệm vụ, lý do yêu cầu, ngữ cảnh yêu cầu, phản hồi phụ huynh, thông báo chờ gửi tới trẻ và chi tiết nhật ký kiểm toán.

Vòng đời lưu trữ được thực thi tự động bởi `server/services/retention_service.py`:

- Dữ liệu `events`, `daily_usage`, `requests`, `device_commands`, `audit_log`, bản ghi thiết bị đã gỡ và các bản sao lưu nâng cấp quá $90$ ngày bị xóa tự động khi khởi động máy chủ và định kỳ mỗi $24$ giờ.
- Khi phụ huynh kích hoạt chức năng xóa toàn bộ dữ liệu của trẻ, máy chủ xóa đồng bộ mọi bảng liên quan, thực thi `VACUUM` và `PRAGMA wal_checkpoint(TRUNCATE)` để xóa dấu vết vật lý khỏi tệp `.db` và tệp `-wal`, loại bỏ các bản sao lưu nâng cấp, đồng thời gửi lệnh `delete_local_data` để xóa bộ đệm, nhật ký và thông báo cục bộ trên máy trẻ.

## Chương 6: Mô hình hóa hình thức và hiện thực các chức năng cốt lõi {#sec-chapter-6}

### 6.1 Đồng hồ tin cậy neo đơn điệu {#sec-trusted-clock}

Trên Windows, tài khoản người dùng tiêu chuẩn vẫn có quyền thay đổi múi giờ hệ thống, làm lệch giờ địa phương tới $\pm 14$ giờ và có thể đánh lừa bộ đếm dựa vào hàm thời gian hệ thống thông thường.

**Định nghĩa 6.1 (Đồng hồ tin cậy Cristian neo đơn điệu).** Ký hiệu $t_{\text{wall}}(m)$ là mốc đồng hồ tường của hệ điều hành đọc được tại thời điểm đồng hồ đơn điệu $m$. Giả sử tại thời điểm đồng hồ đơn điệu $m_0 = \text{monotonic}()$, agent nhận được mốc UTC từ máy chủ $T_s$, độ lệch múi giờ gia đình $\tau_{\text{fam}} \in [-840,\ 840]$ tính bằng phút và đo được $\text{RTT} \ge 0$. Mốc neo UTC được thiết lập là $a_0 = T_s + \text{RTT} / 2$ và độ lệch đồng hồ ban đầu lưu cục bộ là $s_0 = a_0 - t_{\text{wall}}(m_0)$. Với mọi thời điểm đơn điệu $m \ge m_0$ cho tới kỳ đồng bộ kế tiếp, thời gian UTC tin cậy và thời gian địa phương tin cậy của agent được xác định bởi:

$$
\begin{aligned}
\hat{t}_{\text{utc}}(m) &= a_0 + (m - m_0) \\
\hat{t}_{\text{loc}}(m) &= \hat{t}_{\text{utc}}(m) + 60\,\tau_{\text{fam}}
\end{aligned}
$$

Tại lần đồng bộ kế tiếp ở thời điểm đơn điệu $m_1 > m_0$ với mốc neo mới $a_1$, agent tính độ lệch mới $s_1 = a_1 - t_{\text{wall}}(m_1)$ so với $s_0$; nếu $|s_1 - s_0| \ge \delta_{\text{jump}}$ với ngưỡng $\delta_{\text{jump}} = 300\text{ s}$, agent phát cảnh báo `clock_tamper`.

**Bổ đề 6.1 (Tính bất biến trước thao tác chỉnh giờ cục bộ).** Sau khi mốc neo $(a_0, m_0)$ và múi giờ gia đình $\tau_{\text{fam}}$ đã được thiết lập từ máy chủ, mọi thao tác chỉnh đồng hồ tường Windows thêm một lượng $\Delta w \in \mathbb{R}$ hoặc đổi múi giờ Windows sang $\tau_{\text{os}} \neq \tau_{\text{fam}}$ đều không làm thay đổi giá trị $\hat{t}_{\text{loc}}(m)$.

**Chứng minh.** Theo Định nghĩa 6.1, biểu thức $\hat{t}_{\text{loc}}(m) = a_0 + (m - m_0) + 60\,\tau_{\text{fam}}$ chỉ phụ thuộc vào bộ tham số $(a_0, m_0, \tau_{\text{fam}})$ nhận từ máy chủ và hiệu số $m - m_0$ của bộ đếm đơn điệu nhân hệ điều hành. Vì đồng hồ đơn điệu `time.monotonic()` không chịu tác động bởi các lệnh đặt giờ hệ thống hay đổi múi giờ cục bộ, đại lượng $\hat{t}_{\text{loc}}(m)$ hoàn toàn độc lập với cả $\Delta w$ và $\tau_{\text{os}}$. $\square$

### 6.2 Bộ đếm thời gian hiệu dụng và chặn sai số {#sec-f1-modeling}

Xét chuỗi thời điểm lấy mẫu $t_0 < t_1 < \dots < t_K$ trên đồng hồ đơn điệu của vòng lặp `agent/screentime.py` với bước danh định $\Delta_{\text{tick}} = 5\text{ s}$. Để tránh đột biến do máy tính ngủ đông, độ dài mỗi bước được chặn trên bởi $\Delta t_k = \min(t_k - t_{k-1},\ 2\Delta_{\text{tick}})$. Tại bước $k \in \{1, \dots, K\}$, gọi $I_k \in \mathbb{R}_{\ge 0}$ là số giây rảnh tay, $S_k \in \{0, 1\}$ là trạng thái khóa màn hình Windows, $L_k \in \{0, 1\}$ là trạng thái khóa máy của OGK và $E_k \in \{0, 1\}$ là trạng thái ứng dụng tiền cảnh thuộc nhóm miễn trừ hạn mức tổng.

**Định nghĩa 6.2 (Thời gian sử dụng hiệu dụng có hoàn trả quãng rảnh).** Ký hiệu $\mathbb{I}(\cdot) \in \{0, 1\}$ là hàm chỉ thị. Với ngưỡng rảnh $\theta = 300\text{ s}$, biến chỉ thị cộng tạm tại bước $k$ là:

$$
c_k = \mathbb{I}\!\left(S_k = 0 \land L_k = 0 \land E_k = 0 \land I_k < \theta\right)
$$

Gọi $\mathcal{R}$ là tập các quãng liên tục không thao tác có thời lượng đạt ngưỡng $I_k \ge \theta$. Với mỗi quãng $m \in \mathcal{R}$, ký hiệu $\mathcal{U}_m \subseteq \{1, \dots, K\}$ là tập chỉ số các bước đầu của quãng $m$ nơi $I_j < \theta$ trước khi vượt ngưỡng $\theta$, và đặt $P_m = \sum_{j \in \mathcal{U}_m} c_j \Delta t_j$ là tổng thời lượng đã cộng tạm trong giai đoạn đó. Thời gian sử dụng hiệu dụng tích lũy sau $K$ bước là:

$$
T_{\text{eff}} = \sum_{k=1}^{K} c_k \Delta t_k - \sum_{m \in \mathcal{R}} P_m
$$

Số phút ghi nhận vào bộ đếm ngày tại `local_cache.db` được tính bằng phép lấy phần nguyên $M_{\text{rec}} = \lfloor T_{\text{eff}} / 60 \rfloor$, phần dư $r = T_{\text{eff}} - 60 M_{\text{rec}} \in [0,\ 60)$ được giữ lại trong bộ tích lũy cho bước tiếp theo.

**Định lý 6.1 (Chặn trên sai số hệ thống của bộ đếm hiệu dụng).** Giả sử phiên làm việc gồm tập bước hoạt động thực $\mathcal{A}$ xen kẽ $q = |\mathcal{R}| \ge 0$ quãng rời máy độc lập có độ dài $D_m \ge \theta = 300\text{ s}$, được lấy mẫu theo quy tắc của Định nghĩa 6.2. Khi đó:

1. Thời gian tích lũy thỏa mãn đẳng thức chính xác $T_{\text{eff}} = \sum_{k \in \mathcal{A}} \Delta t_k$; sai số hệ thống tích lũy theo số lần rời máy $q$ bị triệt tiêu hoàn toàn, không phụ thuộc vào $q$.
2. Tại mọi thời điểm tổng kết phút nguyên, sai số làm tròn giữa thời gian ghi nhận $60 M_{\text{rec}}$ và tổng tích lũy liên tục $T_{\text{eff}}$ bị chặn trong nửa khoảng $(-60,\ 0]\text{ s}$.

**Chứng minh.** Chiến lược chứng minh là phân hoạch tập chỉ số $\{1, \dots, K\}$ thành ba tập rời nhau: tập bước hoạt động thực $\mathcal{A}$ (nơi $c_k = 1$ và không thuộc quãng rảnh đạt ngưỡng), tập bước bị loại trừ trực tiếp $\mathcal{B}$ (nơi $S_k = 1$ hoặc $L_k = 1$ hoặc $E_k = 1$ hoặc $I_k \ge \theta$), và hợp rời nhau của các đoạn đầu quãng rảnh $\bigcup_{m \in \mathcal{R}} \mathcal{U}_m$.

Với mọi $k \in \mathcal{B}$, ta có $c_k = 0$ theo Định nghĩa 6.2 nên $\sum_{k \in \mathcal{B}} c_k \Delta t_k = 0$. Tách tổng đầu tiên trong biểu thức $T_{\text{eff}}$ theo phân hoạch trên và thay $P_m = \sum_{j \in \mathcal{U}_m} c_j \Delta t_j$:

$$
\begin{aligned}
T_{\text{eff}} &= \sum_{k \in \mathcal{A}} c_k \Delta t_k + \sum_{m \in \mathcal{R}} \sum_{j \in \mathcal{U}_m} c_j \Delta t_j - \sum_{m \in \mathcal{R}} P_m \\
&= \sum_{k \in \mathcal{A}} \Delta t_k + \sum_{m \in \mathcal{R}} \left(P_m - P_m\right) = \sum_{k \in \mathcal{A}} \Delta t_k
\end{aligned}
$$

Đẳng thức cuối chứng tỏ toàn bộ lượng tạm tính $P_m$ của từng quãng rời máy đều triệt tiêu chính xác, nên $T_{\text{eff}}$ độc lập với $q$, chứng minh khẳng định thứ nhất. Đối với khẳng định thứ hai, từ định nghĩa phép lấy phần nguyên $M_{\text{rec}} = \lfloor T_{\text{eff}} / 60 \rfloor$ ta có $0 \le T_{\text{eff}} - 60 M_{\text{rec}} < 60$, suy ra $60 M_{\text{rec}} - T_{\text{eff}} \in (-60,\ 0]\text{ s}$. $\square$

Thực nghiệm trên kịch bản mô phỏng $3600\text{ s}$ trong `tests/agent/test_screentime_f1.py` gồm đọc bài, rời máy $10$ phút và khóa màn hình ghi nhận sai số đo đạt $0\text{ s/giờ}$ với nhịp thao tác $5\text{ s}$ và $-30\text{ s/giờ}$ với nhịp thao tác $20\text{ s}$, đáp ứng tiêu chí $|\epsilon| \le 30\text{ s/giờ}$ (tổng hợp tại [Mục 8.4](#sec-benchmark-summary)).

Đối với lịch tuần, chính sách mã hóa khung cho phép dưới dạng ma trận nhị phân $M \in \{0, 1\}^{7 \times 48}$ trong `shared/schedule.py`. Tại thời điểm địa phương tin cậy $(d, h, m)$, ô lịch tương ứng có chỉ số $i = 2h + \lfloor m / 30 \rfloor$. Ký hiệu $t_{\text{next\_min}}$ là mốc đầu phút nguyên kế tiếp tính theo đồng hồ tin cậy $\hat{t}_{\text{loc}}$; vòng lặp tính khoảng nghỉ đến mốc kế tiếp bằng $\min(\Delta_{\text{tick}},\ t_{\text{next\_min}} - \hat{t}_{\text{loc}} + 0{,}05)$, bảo đảm thời điểm phát hiện chuyển sang khung giờ cấm không trễ qua biên phút quá $0{,}23\text{ s}$ tại dịch vụ và màn hình khóa hiển thị trong vòng $2{,}20\text{ s}$.

### 6.3 Máy trạng thái khóa máy nhiều nguồn {#sec-lock-state-machine}

Để bốn cơ chế khóa độc lập không ghi đè lẫn nhau, `agent/lock_state.py` mô hình hóa trạng thái khóa bằng một tập lý do bền vững thay cho biến nhị phân đơn.

**Định nghĩa 6.3 (Không gian trạng thái khóa nhiều nguồn).** Gọi $\Omega = \{\text{quota},\ \text{schedule},\ \text{remote},\ \text{fail\_closed}\}$ là tập nguồn khóa. Tại thời điểm $t$, trạng thái khóa của thiết bị là tập con $\mathcal{L}(t) \subseteq \Omega$ lưu trong `local_cache.db` dưới khóa nguyên tử `cache.atomic()`. Thiết bị ở trạng thái bị khóa khi và chỉ khi $\mathcal{L}(t) \neq \emptyset$.

![Máy trạng thái khóa máy nhiều nguồn trong agent/lock_state.py](assets/fig-lock-fsm.png)

**Bổ đề 6.2 (Tính cô lập giữa các nguồn khóa).** Giả sử thiết bị đồng thời chịu hai nguồn khóa khác nhau $r_1, r_2 \in \mathcal{L}(t)$ với $r_1 \neq r_2$. Thao tác gỡ riêng nguồn $r_1$ bởi phân hệ sở hữu $r_1$ bảo toàn tính chất bị khóa của thiết bị.

**Chứng minh.** Theo Định nghĩa 6.3, mỗi phân hệ chỉ áp dụng phép hiệu tập $\mathcal{L}' = \mathcal{L}(t) \setminus \{r_1\}$ trong giao dịch nguyên tử. Vì $r_2 \in \mathcal{L}(t)$ và $r_2 \neq r_1$, suy ra $r_2 \in \mathcal{L}'$, do đó $\mathcal{L}' \neq \emptyset$ và thiết bị tiếp tục duy trì trạng thái khóa cho đến khi mọi nguồn khóa đang hiệu lực đều được giải tỏa. $\square$

Khi phụ huynh chủ động phát lệnh mở khóa, hệ thống áp dụng ngoại lệ đích danh: mở khóa lúc có `quota` đặt cờ miễn hạn mức `override_date` cho hết ngày hiện tại mà không vô hiệu hóa giờ ngủ buổi tối; mở khóa lúc có `schedule` đặt `schedule_override_until` chỉ tới hết khoảng cấm đang diễn ra.

### 6.4 Dây chuyền quyết định DNS chín tầng và kiểm soát ứng dụng {#sec-f2-dns-pipeline}

DNS Proxy cục bộ (`agent/dns_proxy.py`) lắng nghe đồng thời trên `127.0.0.1:53` và `::1:53` cho cả UDP và TCP, xử lý cờ cắt ngắn `TC` theo RFC 1035 và kích thước gói mở rộng EDNS theo RFC 6891.

**Định nghĩa 6.4 (Hàm quyết định DNS chín tầng).** Gọi $\mathcal{D}$ là tập tên miền đã chuẩn hóa và $\Sigma = (P, \mathcal{L}, B_{\text{spent}})$ là trạng thái hệ thống gồm chính sách đã ký $P$, tập trạng thái khóa $\mathcal{L} \subseteq \Omega$ và tập tên miền thuộc nhóm đã hết ngân sách $B_{\text{spent}} \subseteq \mathcal{D}$. Ký hiệu các tập tên miền thành phần:

- $A_{\text{NT6}}$ là danh sách tên miền an toàn khẩn cấp vĩnh viễn theo NT6; $h_{\text{school}}$ và $h_{\text{server}}$ lần lượt là tên miền trang trường học và tên miền máy chủ OGK;
- $A_{\text{parent}}$ là danh sách tên miền cho phép do phụ huynh khai báo trong $P$;
- $D_{\text{DoH}}$ là tập $12$ điểm cuối DNS-over-HTTPS bị chặn cố định;
- $A_{\text{call}}$ và $A_{\text{school\_parts}}$ lần lượt là tập tên miền phục vụ cuộc gọi khẩn cấp và $15$ kho thư viện tĩnh hỗ trợ hiển thị trang trường;
- $B_{\text{domain}}(P)$, $B_{\text{cat}}(P)$ và $B_{\text{comp}}$ lần lượt là tập tên miền bị chặn trực tiếp, tập tên miền thuộc các nhóm nội dung bị chặn và tập tên miền phụ trợ đi kèm dịch vụ bị chặn;
- $\text{SafeSearch}(P, q)$ là vị từ nhận giá trị đúng khi chính sách $P$ bật SafeSearch và $q$ thuộc nhóm công cụ tìm kiếm được hỗ trợ.

Với mỗi truy vấn $q \in \mathcal{D}$, hàm quyết định $\Phi(q, \Sigma)$ trả về hành động đầu tiên khớp theo thứ tự ưu tiên từ trên xuống:

$$
\Phi(q, \Sigma) =
\begin{cases}
\text{NXDOMAIN}, & q = \text{use-application-dns.net} \\
\text{ALLOW}, & q \in A_{\text{NT6}} \cup \{h_{\text{school}}, h_{\text{server}}\} \\
\text{SAFESEARCH}(q), & q \in A_{\text{parent}} \land \mathcal{L} = \emptyset \land \text{SafeSearch}(P, q) \\
\text{ALLOW}, & q \in A_{\text{parent}} \land \mathcal{L} = \emptyset \\
\text{BLOCK}, & q \in D_{\text{DoH}} \\
\text{BLOCK}, & \mathcal{L} \neq \emptyset \land q \notin (A_{\text{call}} \cup A_{\text{school\_parts}}) \\
\text{BLOCK}, & q \in B_{\text{domain}}(P) \cup B_{\text{cat}}(P) \cup B_{\text{spent}} \cup B_{\text{comp}} \\
\text{SAFESEARCH}(q), & \text{SafeSearch}(P, q) \\
\text{FORWARD}, & \text{các trường hợp còn lại}
\end{cases}
$$

![Dây chuyền quyết định 9 tầng của DNS Proxy cục bộ](assets/fig-dns-pipeline.png)

**Bổ đề 6.3 (Ưu tiên tuyệt đối của danh sách an toàn NT6 và tính bất biến của SafeSearch).** Trong hàm quyết định $\Phi$ của Định nghĩa 6.4:

1. Mọi tên miền thuộc danh sách an toàn $A_{\text{NT6}}$ hoặc trang trường $h_{\text{school}}$ đều được phân giải bất kể trạng thái khóa $\mathcal{L}$ hay danh sách chặn $B_{\text{domain}}(P)$.
2. Khi SafeSearch đang bật trong chính sách $P$, việc phụ huynh thêm tên miền tìm kiếm vào danh sách cho phép $A_{\text{parent}}$ không làm vô hiệu hóa bước chuyển hướng SafeSearch.

**Chứng minh.** Theo thứ tự phân nhánh từng phần của $\Phi(q, \Sigma)$ trong Định nghĩa 6.4, nhánh kiểm tra $q \in A_{\text{NT6}} \cup \{h_{\text{school}}, h_{\text{server}}\}$ đứng ở tầng $2$, trước mọi nhánh kiểm tra trạng thái khóa $\mathcal{L} \neq \emptyset$ tại tầng $6$ và trước mọi danh sách chặn tại tầng $7$, chứng minh khẳng định thứ nhất. Tương tự, với $q \in A_{\text{parent}}$ khi $\mathcal{L} = \emptyset$, nhánh tầng $3$ kiểm tra điều kiện $\text{SafeSearch}(P, q)$ trước khi trả về $\text{ALLOW}$ tại tầng $4$, bảo đảm mọi tên miền tìm kiếm được cho phép vẫn đi qua bản ghi CNAME an toàn. $\square$

Để luật chặn có hiệu lực tức thì với tab trình duyệt đang mở mà không giải mã HTTPS, hệ thống kết hợp giới hạn TTL tối đa $15\text{ s}$ cho phản hồi cho phép và $5\text{ s}$ cho phản hồi chặn, lưu ánh xạ tên miền sang tập IP trong RAM tối đa $6\text{ giờ}$ ($2.000$ mục), xóa bộ đệm DNS Windows và gọi `SetTcpEntry(MIB_TCP_STATE_DELETE_TCB)` ngắt các kết nối TCP IPv4 cổng $80$ và $443$ tại năm mốc $0, 10, 20, 35, 65\text{ s}$, đồng thời chặn tên miền phụ trợ đi kèm như `googlevideo.com` của YouTube và tắt QUIC, DoH trên Edge, Chrome.

Ở tầng ứng dụng, `agent/app_controller.py` quét tiến trình định kỳ mỗi $2\text{ s}$ theo tên chuẩn hóa, mã băm SHA-256 của tệp thực thi chống đổi tên (`agent/app_hashes.py`), chế độ danh sách cho phép có ghim mã băm và bộ đếm ngân sách độc lập theo nhóm nội dung cùng từng ứng dụng. Với ngân sách nhóm, khay đọc địa chỉ trang tại trình duyệt tiền cảnh qua Windows UI Automation dưới $10\text{ ms}$ trong RAM để tách tên miền rồi loại bỏ ngay địa chỉ gốc. Khi máy khóa, chế độ chặn mềm chỉ đóng các tiến trình người dùng có cửa sổ hiển thị, bảo toàn thành phần trong `%SystemRoot%`, công cụ trợ năng, Phone Link đúng gói `Microsoft.YourPhone_*` trong `WindowsApps`, cuộc gọi Zalo có chữ ký số VNG hợp lệ và bộ gỡ OGK.

### 6.5 Báo cáo thống kê, nhiệm vụ thưởng giờ và minh bạch hai chiều {#sec-f3-f4-features}

Dịch vụ báo cáo `server/services/report_service.py` tổng hợp dữ liệu từ `daily_usage` và `events` thành thống kê ngày, tuần, top $10$ ứng dụng, top $10$ tên miền và danh sách bị chặn nhiều nhất theo múi giờ gia đình. Giao diện web vẽ biểu đồ bằng SVG thuần kèm chế độ xem bảng dữ liệu thay thế, hỗ trợ chế độ tối theo hệ thống và bố cục đáp ứng màn hình di động.

Dịch vụ nhiệm vụ thưởng giờ `server/services/task_service.py` quản lý bốn trạng thái `open`, `submitted`, `done` và `cancelled`, đẩy cập nhật ngay qua WebSocket để tab Nhiệm vụ trên khay hiển thị tức thời. Mọi thao tác quản trị đều lưu vào `audit_log` kèm giá trị cũ sang mới và hiển thị đồng bộ cho cả phụ huynh lẫn trẻ.

## Chương 7: Phân tích bảo mật và phòng thủ chống vượt rào {#sec-chapter-7}

### 7.1 Phân tích mô hình mối đe dọa STRIDE {#sec-stride-analysis}

| Nhóm đe dọa            | Kịch bản tấn công cụ thể                                                                                                                         | Cơ chế phòng thủ hiện thực trong OGK                                                                                                                                                                                                          |
| ---------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------ | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Spoofing               | Giả mạo máy chủ OGK trong mạng LAN; giả mạo tài khoản phụ huynh; giả tiến trình khay gửi tín hiệu rảnh tay giả                                   | Chốt chứng chỉ TLS SHA-256 cho cả HTTPS và WSS; `scrypt` kèm khóa tạm $15$ phút và TOTP RFC 6238; xác thực PID tiến trình khay qua bảng kết nối TCP và đường dẫn cài đặt `Program Files\OGK`                                                  |
| Tampering              | Sửa tệp chính sách trong bộ đệm cục bộ; chỉnh lùi đồng hồ hoặc đổi múi giờ Windows; đổi tên tệp trò chơi thành tiến trình hệ thống               | Ký HMAC-SHA256 chính sách bằng khóa riêng từng máy và kích hoạt `fail_closed` khi sai chữ ký; đồng hồ tin cậy theo giờ máy chủ và đồng hồ đơn điệu; kiểm tra SHA-256 tệp và yêu cầu đường dẫn `%SystemRoot%` không cho tài khoản thường ghi   |
| Repudiation            | Phụ huynh thay đổi luật không minh bạch hoặc trẻ phủ nhận hành vi gỡ, can thiệp hệ thống                                                         | Nhật ký kiểm toán bất biến lưu người thực hiện, hành động, IP và giá trị cũ sang mới trong $90$ ngày; cảnh báo tự động `clock_tamper`, `policy_tampered`, `tray_restarted`, `agent_uninstalled`                                               |
| Information Disclosure | Lộ tệp `ogk.db` hoặc tệp cấu hình agent; nghe lén đường truyền LAN; tấn công IDOR xem dữ liệu gia đình khác; lộ token qua log truy cập WebSocket | Mã hóa AES-256-GCM toàn bộ cột nhạy cảm; lưu bí mật bằng DPAPI; bắt buộc TLS từ $1.2$ trở lên ở môi trường production; lọc quyền sở hữu ngay trong truy vấn SQL và trả đồng nhất mã $404$; truyền token WebSocket qua tiêu đề `Authorization` |
| Denial of Service      | Dò mật khẩu liên tục; gửi ồ ạt yêu cầu ghép đôi hoặc xin thêm giờ; chiếm cổng cục bộ $9999$ hoặc cổng $80$                                       | Giới hạn tần suất `slowapi` theo thiết bị hoặc IP (đăng nhập $5/\text{phút}$, ghép đôi $3/\text{giờ}$, nhịp tim và yêu cầu $10/\text{phút}$, sự kiện $30/\text{phút}$); cờ `SO_EXCLUSIVEADDRUSE` trên socket cục bộ                           |
| Elevation of Privilege | Tài khoản `child_view` gọi điểm cuối ghi; tấn công CSRF mượn phiên trình duyệt phụ huynh; trẻ chạy dịch vụ dưới quyền `Administrators`           | Kiểm tra vai trò `require_writer` trả $403$ trước mọi thao tác ghi; phòng thủ CSRF kiểu double-submit trên $100\%$ điểm cuối ghi; khóa ACL thư mục dữ liệu và phát cảnh báo `child_account_admin` nếu tài khoản trẻ thuộc nhóm quản trị       |

### 7.2 Dẫn xuất khóa ký chính sách và chống IDOR tại tầng truy vấn {#sec-policy-hmac-and-idor}

**Định nghĩa 7.1 (Dẫn xuất khóa ký chính sách cô lập theo thiết bị).** Ký hiệu $\parallel$ là phép nối chuỗi và $\text{canon}(P)$ là biểu diễn JSON chuẩn hóa (khóa sắp xếp theo thứ tự từ điển, không khoảng trắng thừa) của chính sách $P$. Cho khóa chủ $K_{\text{master}} \in \{0, 1\}^{256}$ được bảo vệ bởi DPAPI trên máy chủ và mã thiết bị $d \in \mathbb{N}^+$. Khóa ký riêng $K_d$ và chữ ký toàn vẹn $\sigma(P)$ trong `shared/policy_integrity.py` được định nghĩa bởi:

$$
\begin{aligned}
K_d &= \text{HMAC-SHA256}\!\left(K_{\text{master}},\ \text{"ogk-policy-device:"} \parallel d\right) \\
\sigma(P) &= \text{HMAC-SHA256}\!\left(K_d,\ \text{canon}(P)\right)
\end{aligned}
$$

**Định lý 7.1 (Tính cô lập khóa khi lộ một thiết bị).** Dưới giả thiết HMAC-SHA256 là một hàm giả ngẫu nhiên mật mã an toàn với khóa $K_{\text{master}}$ bí mật, việc kẻ tấn công chiếm được khóa $K_{d_1}$ của thiết bị $d_1$ chỉ tạo ra lợi thế không đáng kể trong việc tính toán $K_{d_2}$ hoặc giả mạo chữ ký hợp lệ $\sigma(P')$ cho bất kỳ thiết bị $d_2 \neq d_1$ nào khác.

**Chứng minh.** Chiến lược chứng minh dựa trên tính bất phân biệt của hàm giả ngẫu nhiên PRF. Vì hai chuỗi đầu vào $\text{"ogk-policy-device:"} \parallel d_1$ và $\text{"ogk-policy-device:"} \parallel d_2$ phân biệt hoàn toàn khi $d_1 \neq d_2$, theo giả thiết PRF đối với khóa bí mật $K_{\text{master}}$, giá trị $K_{d_2}$ không thể phân biệt về mặt tính toán với một chuỗi ngẫu nhiên đều $256\text{ bit}$ ngay cả khi kẻ tấn công quan sát được $K_{d_1}$. Do đó xác suất suy ngược $K_{\text{master}}$ hoặc giả mạo chữ ký $\sigma(P')$ hợp lệ cho thiết bị $d_2$ chỉ ở mức không đáng kể. $\square$

**Định nghĩa 7.2 (Vị từ kiểm soát quyền sở hữu chống IDOR).** Trong `server/permissions.py`, gọi $\mathcal{U}$ là tập tài khoản người dùng và $\mathcal{C}$ là tập hồ sơ trẻ. Với mọi $u \in \mathcal{U}$ có vai trò $r(u) \in \{\text{admin}, \text{parent}, \text{child\_view}\}$ và mọi $c \in \mathcal{C}$, vị từ sở hữu nhúng trực tiếp vào mệnh đề `WHERE` của truy vấn SQL là:

$$
\pi(u, c) =
\begin{cases}
\text{true}, & r(u) = \text{admin} \\
c.\text{parent\_id} = u.\text{id}, & r(u) = \text{parent} \\
c.\text{id} = u.\text{child\_id}, & r(u) = \text{child\_view}
\end{cases}
$$

Mọi thao tác đọc hoặc ghi đối tượng theo mã định danh chỉ trả dữ liệu khi $\pi(u, c) = \text{true}$ (và kèm $r(u) \neq \text{child\_view}$ đối với thao tác ghi, trả mã $403$ trước khi truy vấn). Khi kết quả truy vấn rỗng, máy chủ trả đồng nhất mã trạng thái HTTP $404$ cho cả hai trường hợp bản ghi không tồn tại và bản ghi thuộc gia đình khác, triệt tiêu kênh dò mã định danh hợp lệ.

### 7.3 Cơ chế chống lạm dụng và danh mục hạn chế kỹ thuật {#sec-anti-abuse-and-limitations}

Để loại bỏ nguy cơ lạm dụng phần mềm thành công cụ theo dõi bí mật, mã nguồn áp đặt bốn ràng buộc cứng: không tồn tại bất kỳ cờ cấu hình hay tham số dòng lệnh nào để chạy ẩn; luồng giám sát `_tray_watchdog` tự mở khóa và dừng toàn bộ dịch vụ sau $180\text{ s}$ không nhận tín hiệu khay hoặc sau $5$ phút thanh tác vụ từ chối biểu tượng; dịch vụ và trình gỡ hiển thị công khai trong Windows và cho phép gỡ cả khi máy khóa sau xác thực UAC quản trị; toàn bộ dữ liệu kiểm thử không chứa tên miền nội dung người lớn thật.

Hệ thống ghi nhận $16$ hạn chế kỹ thuật còn tồn tại (ký hiệu H1-H16 trong [docs/security.md](../docs/security.md)). Các giới hạn trọng yếu gồm: tài khoản trẻ có quyền quản trị Windows vẫn có thể vượt bộ lọc DNS hoặc dừng dịch vụ (H1); lọc tầng DNS không ngăn được VPN hay truy cập trực tiếp bằng địa chỉ IP (H2, H12); trang chặn cục bộ chỉ hiển thị với kết nối HTTP còn HTTPS hiển thị lỗi kết nối kèm thông báo khay do thiết kế không giải mã HTTPS (H3); hàm `SetTcpEntry` chỉ ngắt kết nối TCP IPv4 mà chưa xử lý kết nối TCP IPv6 đang mở sẵn (H9); chính sách tắt QUIC và DoH hiện áp dụng tự động cho Edge và Chrome, chưa bao phủ chính sách riêng cho Firefox (H10); và agent chưa áp đặt điều kiện tăng nghiêm ngặt cho `policy_version` để chống phát lại bản chính sách cũ (H14).

## Chương 8: Đóng gói triển khai, kiểm thử và đánh giá thực nghiệm {#sec-chapter-8}

### 8.1 Quy trình đóng gói hai bộ cài Windows {#sec-packaging-workflow}

Tập lệnh `packaging/build_windows.ps1` tự động hóa quá trình đóng gói hai sản phẩm độc lập bằng PyInstaller chế độ `onedir` và trình biên dịch bộ cài Inno Setup từ phiên bản $6.3$ trở lên.

- Bộ cài máy của trẻ `OGK-Setup-1.0.0.exe` đóng gói `OGK.exe` (hỗ trợ các chế độ `--service`, `--tray`, `--install`, `--cleanup`, `--selftest`) cùng `OGK-GhepDoi.exe`, cấu hình ACL cho `C:\ProgramData\OGK`, đăng ký dịch vụ `OGKAgent` kèm cơ chế tự khôi phục sau $5$, $10$, $30\text{ s}$ và hiển thị màn hình điều kiện sử dụng bắt buộc.
- Bộ cài máy phụ huynh `OGK-PhuHuynh-Setup-1.0.0.exe` đóng gói `OGK-PhuHuynh.exe` cùng toàn bộ mẫu giao diện và tài nguyên tĩnh, cấu hình luật tường lửa TCP cổng $8000$ giới hạn trong mạng con cục bộ và lối tắt tắt hẳn máy chủ.

Trước khi tạo bộ cài, cả hai tệp thực thi đều chạy bước tự kiểm tra `--selftest` trên thư mục dữ liệu tạm nhằm xác minh nạp đủ thư viện, giao diện Tcl/Tk, sinh chứng chỉ X.509, TLS từ $1.2$ trở lên và khởi tạo cơ sở dữ liệu mà không chạm dữ liệu thật.

### 8.2 Chiến lược kiểm thử và kết quả bộ kiểm thử tự động {#sec-automated-testing}

Dự án xây dựng bộ kiểm thử tự động gồm $97$ tệp với $964$ kịch bản bao phủ kiểm thử đơn vị, kiểm thử tích hợp, kiểm thử hồi quy và kiểm thử đầu cuối với máy chủ Uvicorn thật trên thư mục tạm. Kiểm tra tĩnh bằng `ruff check .` và `ruff format --check .` đạt $0$ cảnh báo trên toàn bộ $211$ tệp mã nguồn.

Trên nền tảng mục tiêu Windows, toàn bộ $964$ kịch bản bao gồm kiểm thử Windows Service, ACL, chữ ký Authenticode và đường dẫn `%SystemRoot%` đều được thực thi. Khi chạy đối chứng trên máy chủ Linux trong đợt rà soát toàn dự án, toàn bộ $930$ kịch bản độc lập nền tảng đạt $100\%$, $7$ kịch bản đánh dấu chỉ chạy trên Windows được bỏ qua, và $27$ kịch bản đặc thù Windows (kiểm tra đường dẫn `C:\Windows`, mô-đun `pywintypes`, chữ ký Authenticode và hai kịch bản sinh mã QR khi thiếu gói tùy chọn `segno` trong môi trường kiểm tra) phản ánh đúng ranh giới phụ thuộc hệ điều hành.

### 8.3 Đánh giá định lượng bộ lọc nội dung web F2 {#sec-f2-quantitative-eval}

Kịch bản `scripts/eval_f2.py` đánh giá hàm quyết định DNS cục bộ trên bộ dữ liệu chuẩn trong `docs/testdata/` gồm $50$ tên miền phải chặn (mạng xã hội, $5$ điểm cuối DoH và tên miền mô phỏng `.example`), $20$ tên miền giáo dục, $10$ tên miền giải trí phù hợp lứa tuổi và $7$ tên miền trò chơi.

Trên bài toán phân loại nhị phân $70$ tên miền gồm $50$ dương tính phải chặn và $20$ âm tính giáo dục, ma trận nhầm lẫn đo được có $TP = 48$, $FN = 2$ (hai tên miền lọt là `mastodon.social` và `www.kik.com`), $TN = 20$ và $FP = 0$:

$$
\begin{aligned}
\text{Accuracy} &= \frac{TP + TN}{TP + TN + FP + FN} = \frac{48 + 20}{70} = 97{,}14\% \\
\text{Precision} &= \frac{TP}{TP + FP} = \frac{48}{48 + 0} = 100{,}00\% \\
\text{Recall} &= \frac{TP}{TP + FN} = \frac{48}{48 + 2} = 96{,}00\% \\
F_1 &= \frac{2 \cdot \text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}} = 97{,}96\% \\
\text{FPR} &= \frac{FP}{FP + TN} = \frac{0}{20} = 0{,}00\%
\end{aligned}
$$

Toàn bộ $10/10$ tên miền giải trí phù hợp lứa tuổi không bị chặn nhầm ($0{,}00\%$) và $7/7$ tên miền trò chơi được nhận diện đúng nhóm Trò chơi để tính ngân sách giờ chơi.

![Kết quả đánh giá bộ lọc nội dung web F2 và độ trễ thực thi lệnh so với ngưỡng mục tiêu](assets/fig-eval-metrics.png)

### 8.4 Tổng hợp kết quả đo nghiệm thu hệ thống {#sec-benchmark-summary}

| Tiêu chí đo nghiệm thu                   | Ngưỡng yêu cầu                             | Kết quả thực nghiệm                                                      | Trạng thái |
| ---------------------------------------- | ------------------------------------------ | ------------------------------------------------------------------------ | ---------- |
| Tỷ lệ chặn bộ lọc web F2                 | $\ge 95{,}00\%$                            | $96{,}00\%$ ($48/50$ tên miền)                                           | Đạt        |
| Tỷ lệ chặn nhầm tên miền giáo dục        | $0{,}00\%$                                 | $0{,}00\%$ ($0/20$ tên miền)                                             | Đạt        |
| Quy mô bảng phân loại nội dung           | $\ge 200$ mục, $6$ nhóm                    | $266$ mục ($208$ tên miền, $46$ ứng dụng, $12$ DoH)                      | Đạt        |
| Sai số đếm thời gian hiệu dụng F1        | $\lvert\epsilon\rvert \le 30\text{ s/giờ}$ | $-30\text{ s/giờ}$ đến $0\text{ s/giờ}$                                  | Đạt        |
| Thời gian khóa khi vượt hạn mức $3$ phút | Đúng hạn sau $60\text{ s}$ ân hạn          | Hết hạn ở $178\text{ s}$, khóa máy ở $239\text{ s}$                      | Đạt        |
| Thời gian khóa khi sang khung giờ cấm    | $\le 5{,}00\text{ s}$                      | $0{,}11\text{ s}$ qua WebSocket; $\le 2{,}20\text{ s}$ khi tự chuyển giờ | Đạt        |
| Độ trễ lệnh khẩn WebSocket               | $< 5{,}00\text{ s}$                        | $0{,}13\text{ s}$ (cộng giờ); $< 1{,}00\text{ s}$ (khóa, mở khóa)        | Đạt        |
| Bảo vệ CSRF trên các điểm cuối ghi       | $100\%$ điểm cuối                          | $21/21$ điểm cuối ghi trả mã $403$ khi thiếu mã                          | Đạt        |
| Phòng thủ IDOR theo mã định danh         | $0$ điểm cuối rò rỉ                        | $0$ rò rỉ giữa các tài khoản phụ huynh                                   | Đạt        |
| Độ phủ nhật ký kiểm toán                 | $100\%$ thao tác ghi                       | $10/10$ nhóm thao tác ghi lưu đủ cũ sang mới                             | Đạt        |

## Chương 9: Kết luận và hướng phát triển {#sec-chapter-9}

Thông qua đồ án, nhóm đã thiết kế, hiện thực và kiểm chứng trọn vẹn hệ thống OGK Parental Control phiên bản `1.0.0`, đáp ứng đầy đủ năm nhóm yêu cầu chức năng F1-F5 cùng sáu nguyên tắc minh bạch và an toàn NT1-NT6. Kết quả thực nghiệm khẳng định tính khả thi của một kiến trúc quản lý sử dụng máy tính vận hành hoàn toàn cục bộ trong mạng gia đình, kết hợp chặt chẽ giao thức mạng bảo mật, phân tách đặc quyền hệ điều hành và tối thiểu hóa dữ liệu mà không cần đánh đổi quyền riêng tư của trẻ em.

Ngoài ra, nhóm còn nhận thấy tiềm năng của đồ án với bốn hướng mở rộng kỹ thuật ưu tiên cho các phiên bản tiếp theo được xác định trực tiếp từ danh mục hạn chế H1-H16:

1. Tích hợp Windows Filtering Platform để hỗ trợ ngắt kết nối TCP IPv6 đang mở sẵn (khắc phục H9) và chặn truy cập trực tiếp qua địa chỉ IP hoặc VPN trái phép (khắc phục H2, H12).
2. Mở rộng quản lý chính sách tự động cho Firefox thông qua khóa `HKLM\SOFTWARE\Policies\Mozilla\Firefox` với cơ chế sao lưu và khôi phục tương tự Edge và Chrome (khắc phục H10).
3. Bổ sung kiểm tra đơn điệu tăng đối với `policy_version` tại phía agent nhằm loại bỏ triệt để nguy cơ phát lại bản chính sách cũ hợp lệ (khắc phục H14).
4. Tích hợp mã hóa toàn tệp cơ sở dữ liệu với SQLCipher và phát triển ứng dụng di động bản địa hỗ trợ thông báo đẩy cục bộ trong mạng gia đình.

## Tài liệu tham khảo {#sec-references}

1. P. Mockapetris, _Domain Names - Implementation and Specification_, IETF RFC 1035, 1987.
2. F. Cristian, _Probabilistic Clock Synchronization_, Distributed Computing, vol. 3, no. 3, pp. 146-158, 1989.
3. H. Krawczyk, M. Bellare, and R. Canetti, _HMAC: Keyed-Hashing for Message Authentication_, IETF RFC 2104, 1997.
4. D. Eastlake and A. Panitz, _Reserved Top Level DNS Names_, IETF RFC 2606, 1999.
5. D. M'Raihi et al., _HOTP: An HMAC-Based One-Time Password Algorithm_, IETF RFC 4226, 2005.
6. M. Dworkin, _Recommendation for Block Cipher Modes of Operation: Galois/Counter Mode (GCM) and GMAC_, NIST Special Publication 800-38D, 2007.
7. D. M'Raihi et al., _TOTP: Time-Based One-Time Password Algorithm_, IETF RFC 6238, 2011.
8. J. Damas, M. Graff, and P. Vixie, _Extension Mechanisms for DNS (EDNS(0))_, IETF RFC 6891, 2013.
9. C. Percival and S. Josefsson, _The scrypt Password-Based Key Derivation Function_, IETF RFC 7914, 2016.
10. E. Rescorla, _The Transport Layer Security (TLS) Protocol Version 1.3_, IETF RFC 8446, 2018.
11. P. Hoffman and P. McManus, _DNS Queries over HTTPS (DoH)_, IETF RFC 8484, 2018.
12. Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam, _Luật Trẻ em số 102/2016/QH13_, 2016.
13. Quốc hội nước Cộng hòa xã hội chủ nghĩa Việt Nam, _Luật An ninh mạng số 24/2018/QH14_, 2018.
14. Chính phủ nước Cộng hòa xã hội chủ nghĩa Việt Nam, _Nghị định số 13/2023/NĐ-CP về bảo vệ dữ liệu cá nhân_, 2023.
15. Chính phủ nước Cộng hòa xã hội chủ nghĩa Việt Nam, _Nghị định số 147/2024/NĐ-CP quản lý, cung cấp, sử dụng dịch vụ Internet và thông tin trên mạng_, 2024.
