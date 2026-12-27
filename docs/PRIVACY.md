# Chính sách quyền riêng tư và tối thiểu hóa dữ liệu {#sec-privacy-policy}

Theo nguyên tắc NT2 về tối thiểu hóa dữ liệu, hệ thống OGK chỉ thu thập siêu dữ liệu cần thiết cho đúng ba mục đích: tính thời gian sử dụng máy tính, thực thi luật lọc ứng dụng và tên miền, và lập báo cáo minh bạch cho cả phụ huynh lẫn trẻ em.

Hệ thống tuyệt đối không thu thập đường dẫn URL đầy đủ, tiêu đề cửa sổ, nội dung gõ phím, ảnh chụp màn hình, nội dung tin nhắn, email, tài liệu cá nhân, vị trí địa lý, micro, camera hay danh bạ. Ngoại lệ kỹ thuật duy nhất là khi phụ huynh thiết lập ngân sách theo nhóm nội dung, tiến trình khay đọc địa chỉ trang ở trình duyệt tiền cảnh trong RAM qua Windows UI Automation để tách lấy tên miền, sau đó loại bỏ ngay địa chỉ gốc mà không ghi đĩa và không truyền lên máy chủ.

## 1. Lược đồ sự kiện đóng gửi lên máy chủ {#sec-closed-event-schema-privacy}

Mỗi sự kiện do agent gửi lên máy chủ chỉ gồm đúng 5 trường; máy chủ tự gắn thêm `device_id`, `child_id` và `policy_id`, đồng thời loại bỏ mọi trường lạ phát sinh.

| Trường | Ví dụ | Mục đích sử dụng |
|---|---|---|
| `ts` | `2026-11-05T08:30:00Z` | Thời điểm phát sinh theo chuẩn UTC để tổng hợp biểu đồ theo ngày |
| `type` | `app_start`, `domain_query`, `blocked_domain` | Phân loại sự kiện trong tập đóng 9 giá trị cố định |
| `subject` | `minecraft.exe`, `youtube.com` | Chỉ lưu tên tiến trình hoặc tên miền đăng ký eTLD+1 đã lược bỏ đường dẫn và tham số |
| `duration_sec` | `1800` | Thời lượng sử dụng ứng dụng khi ở cửa sổ tiền cảnh và trẻ đang thao tác |
| `client_event_id` | `1796264107000-9f1c2a7b3d4e` | Khóa chống ghi trùng khi đồng bộ lại lô sự kiện sau thời gian ngoại tuyến |

Để giảm thiểu dữ liệu, mỗi truy vấn tên miền chỉ được ghi tối đa một lần trong 10 phút và mỗi sự kiện chặn ứng dụng chỉ ghi một lần trong 60 giây.

## 2. Danh mục dữ liệu lưu trữ trên máy chủ {#sec-server-stored-data}

| Bảng dữ liệu | Trường lưu trữ chính | Mục đích | Bảo vệ khi lưu | Thời hạn lưu giữ | Đối tượng được xem |
|---|---|---|---|---|---|
| `users` | Tên đăng nhập, băm mật khẩu scrypt, họ tên, vai trò, liên kết `child_id`, trạng thái khóa tạm, bí mật TOTP và bước gần nhất | Xác thực, phân quyền 3 vai trò, chống dò mật khẩu và xác thực hai lớp | Họ tên và bí mật TOTP mã hóa AES-256-GCM | Đến khi xóa tài khoản (bí mật TOTP xóa khi tắt hai lớp) | Chính chủ tài khoản |
| `user_sessions` | Băm SHA-256 mã phiên, mã CSRF, địa chỉ IP, thời điểm hết hạn và thu hồi | Duy trì phiên đăng nhập web 12 giờ và bảo vệ CSRF | Chỉ lưu băm SHA-256 của mã phiên | Hết hạn cộng 1 ngày | Nội bộ hệ thống |
| `children` | Tên gọi, năm sinh, liên kết phụ huynh | Định danh hồ sơ trẻ và áp chính sách mặc định theo độ tuổi | Tên mã hóa AES-256-GCM | Đến khi phụ huynh xóa hồ sơ | Phụ huynh và chính trẻ |
| `enroll_codes` | Mã 8 ký tự, liên kết phụ huynh và trẻ, thời điểm hết hạn và đã dùng | Ghép đôi một lần và ghi nhận sự đồng ý của phụ huynh | Không chứa thông tin nhạy cảm | Hết hạn cộng 90 ngày | Phụ huynh |
| `devices` | Tên máy, phiên bản Windows, dấu vân tay máy SHA-256, băm refresh token, phiên bản token, trạng thái khóa và thời lượng hôm nay | Quản lý thiết bị, xoay vòng token và hiển thị trạng thái | Tên máy mã hóa AES-256-GCM; refresh token lưu dạng băm | Đang hoạt động: đến khi xóa; đã gỡ: 90 ngày sau thời điểm gỡ | Phụ huynh và trẻ |
| `policies` | Hạn mức ngày, lịch $7 \times 48$, giờ ngủ, danh sách chặn và cho phép, mã băm ứng dụng, ngân sách nhóm và ứng dụng, `school_url`, phiên bản | Thực thi luật trên máy của trẻ | `school_url` mã hóa AES-256-GCM; toàn bộ luật ký HMAC-SHA256 | Theo vòng đời bản ghi thiết bị | Phụ huynh và trẻ |
| `tasks` | Nội dung nhiệm vụ, số phút thưởng, trạng thái và các mốc thời gian | Vận hành tính năng nhiệm vụ thưởng giờ | Nội dung nhiệm vụ mã hóa AES-256-GCM | Đến khi phụ huynh xóa dữ liệu của trẻ | Phụ huynh và trẻ |
| `events` | Năm trường sự kiện tại [Mục 1](#sec-closed-event-schema-privacy) cùng khóa liên kết thiết bị, trẻ và chính sách | Tổng hợp báo cáo hoạt động | Không lưu URL hay nội dung | 90 ngày | Phụ huynh và trẻ |
| `daily_usage` | Ngày, tổng số phút sử dụng thực theo từng thiết bị | Vẽ biểu đồ ngày và tuần | Chỉ chứa tổng phút | 90 ngày | Phụ huynh và trẻ |
| `requests` | Loại yêu cầu, lý do, ngữ cảnh, trạng thái, phút duyệt và phản hồi phụ huynh | Giao tiếp hai chiều xin thêm giờ, báo chặn nhầm và xác nhận nhiệm vụ | Lý do, ngữ cảnh, phản hồi và thông báo mã hóa AES-256-GCM | 90 ngày | Phụ huynh và trẻ |
| `device_commands` | Loại lệnh, tham số JSON và mốc xác nhận thực thi | Hàng đợi lệnh khẩn khi thiết bị ngoại tuyến | Không chứa nội dung cá nhân | 90 ngày | Phụ huynh |
| `audit_log` | Tài khoản thực hiện, hành động, đối tượng, chi tiết cũ sang mới, địa chỉ IP và thời điểm | Minh bạch hai chiều và kiểm toán hệ thống | Trường chi tiết mã hóa AES-256-GCM | 90 ngày | Phụ huynh (đầy đủ) và trẻ (ẩn địa chỉ IP) |

Các cơ chế bảo đảm vòng đời dữ liệu trên máy chủ:

- Trường tự do không rõ mục đích như `children.notes` đã bị loại bỏ hoàn toàn khỏi mô hình dữ liệu.
- Tác vụ nền trong `server/services/retention_service.py` chạy ngay khi máy chủ khởi động và lặp lại mỗi 24 giờ để xóa dữ liệu quá 90 ngày, bao gồm bản ghi thiết bị đã gỡ và các bản sao lưu nâng cấp lược đồ.
- Thao tác "Xóa toàn bộ dữ liệu của con tôi" xóa đồng bộ tất cả bảng liên quan trên máy chủ, dựng lại tệp cơ sở dữ liệu bằng `VACUUM`, cắt gọn tệp `-wal` cùng các bản sao lưu để loại bỏ hoàn toàn dấu vết vật lý, đồng thời phát lệnh `delete_local_data` tới máy con.

## 3. Dữ liệu lưu trữ trên máy của trẻ {#sec-agent-stored-data}

Thư mục dữ liệu đặt tại `C:\ProgramData\OGK` ở bản cài đặt dịch vụ (ACL chỉ cấp quyền ghi cho `SYSTEM` và `Administrators`) hoặc `agent\` ở chế độ phát triển.

| Tệp cục bộ | Nội dung lưu trữ | Thời hạn lưu giữ |
|---|---|---|
| `credentials.bin` | Access token, refresh token và khóa ký chính sách riêng của thiết bị bọc DPAPI | Đến khi gỡ thiết bị |
| `config.json` | Địa chỉ máy chủ, mã thiết bị và dấu vân tay SHA-256 của chứng chỉ | Đến khi gỡ thiết bị |
| `local_cache.db` | Hàng đợi sự kiện chờ đồng bộ, bản chính sách đã ký, tổng phút sử dụng và bộ đếm ngân sách trong ngày, danh sách nhiệm vụ, mốc đồng hồ tin cậy | Sự kiện xóa ngay sau khi đồng bộ (tối đa 90 ngày); bộ đếm làm mới mỗi ngày |
| `block_notifications.jsonl` | Tối đa 100 thông báo chặn gần nhất nêu lý do và người đặt luật | Tối đa 100 dòng hoặc 90 ngày; xóa khi gỡ máy |
| `local_token.txt` | Mã xác thực giao tiếp nội bộ giữa tiến trình khay và dịch vụ trên `127.0.0.1` | Đến khi gỡ thiết bị |
| `agent.log` và bản xoay vòng | Nhật ký kỹ thuật, lệnh khóa và tên đối tượng bị chặn (không chứa URL hay nội dung) | Tối đa khoảng 8 MB và 90 ngày; xóa khi gỡ hoặc khi phụ huynh xóa dữ liệu |
| `%LOCALAPPDATA%\OGK\tray.log` | Nhật ký kỹ thuật hiển thị của giao diện khay (không chứa tên ứng dụng hay trang web của trẻ) | Tối đa khoảng 8 MB và 90 ngày |
| `dns_backup.json` | Cấu hình DNS gốc của từng card mạng trước khi bật DNS Proxy | Đến khi gỡ cài đặt |
| `browser_policy.json` | Giá trị gốc của ba chính sách Edge và Chrome trước khi áp dụng | Đến khi dừng dịch vụ hoặc gỡ cài đặt |

Bộ nhớ tạm ánh xạ tên miền sang địa chỉ IP trong DNS Proxy (tối đa 2.000 mục, thời hạn 6 giờ) chỉ tồn tại trong RAM, không ghi ra đĩa và không truyền lên máy chủ.

Với cơ chế đo thời gian xem trang web theo nhóm ngân sách:

| Thành phần dữ liệu | Mục đích | Vị trí lưu | Thời hạn | Quyền xem |
|---|---|---|---|---|
| Địa chỉ trang hiện tại | Tách tên miền gốc | RAM tiến trình khay | Loại bỏ ngay sau khi tách, không ghi đĩa và không truyền đi | Không ai |
| Tên miền trang tiền cảnh | Xác định nhóm nội dung của trang | RAM khay và dịch vụ cùng máy | Ghi đè sau mỗi chu kỳ 2 giây | Chỉ hiện trong thông báo chặn nếu nhóm hết giờ |
| Tổng giây xem web theo nhóm | Trừ vào ngân sách phút của nhóm | `local_cache.db` | Làm mới mỗi ngày, không gửi lên máy chủ | Trẻ xem tại tab Bây giờ |

## 4. Điểm đến của lưu lượng mạng và quyền tiếp cận của trẻ {#sec-network-destinations-and-child-rights}

- Lưu lượng quản trị chỉ giao tiếp giữa máy trẻ và máy chủ OGK do phụ huynh tự triển khai thông qua HTTPS và WSS có chốt chứng chỉ SHA-256.
- Các truy vấn DNS hợp lệ chỉ được chuyển tiếp tới máy chủ DNS gốc của chính mạng hiện tại. Hệ thống không tích hợp SDK phân tích, không gửi dữ liệu đo từ xa và không gọi dịch vụ bên thứ ba.
- Theo nguyên tắc NT5, trẻ được quyền xem cùng bộ báo cáo (7, 14, 30 ngày), luật hiện hành và nhật ký thay đổi cũ sang mới đồng nhất với phụ huynh thông qua cửa sổ 6 tab tại khay hệ thống hoặc tài khoản chỉ đọc tại trang `/me`.
