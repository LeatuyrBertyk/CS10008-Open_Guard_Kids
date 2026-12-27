# Kế hoạch kiểm thử và kết quả nghiệm thu {#sec-test-plan}

Tài liệu này mô tả chiến lược kiểm thử an toàn, ma trận đối chiếu đầy đủ các yêu cầu đề bài và kết quả đo nghiệm thu của hệ thống OGK Parental Control phiên bản `1.0.0`.

Ký hiệu phương pháp kiểm thử sử dụng trong ma trận:

| Ký hiệu | Phương pháp kiểm thử |
|---|---|
| `U` | Kiểm thử đơn vị và tích hợp trong `tests/` chạy bằng `pytest` trên cơ sở dữ liệu tạm |
| `E` | Kiểm thử đầu cuối với máy chủ Uvicorn thật, agent thật, WebSocket và thư mục dữ liệu tạm |
| `S` | Kiểm tra tĩnh trên mã nguồn, cấu hình, tài liệu và bộ công cụ phân tích tự động (`ruff`, kiểm tra cú pháp) |
| `M` | Kiểm thử thủ công trên máy ảo Windows đối với các thao tác đặc quyền hệ điều hành (UAC, ACL, DNS thật, trình duyệt thật) |

## 1. Quy tắc an toàn khi kiểm thử {#sec-testing-safety-rules}

1. Mọi kịch bản kiểm thử tự động đều dùng cơ sở dữ liệu SQLite tạm, kho khóa tạm và thư mục dữ liệu agent tạm; tuyệt đối không can thiệp `server/ogk.db` hay `.secrets/` thật.
2. Các kịch bản kiểm tra dừng ứng dụng chỉ thao tác trên tiến trình mồi tạo trong thư mục tạm và lọc phạm vi `process_iter`.
3. Kiểm thử DNS Proxy chạy trên cổng cục bộ phụ, không thay đổi DNS của máy phát triển và không chạy kịch bản cài dịch vụ trên máy đang lập trình.
4. Dữ liệu kiểm thử lọc web chỉ sử dụng tên miền mô phỏng `.example` theo chuẩn RFC 2606 và không truy cập tên miền người lớn thật.

## 2. Ma trận đối chiếu yêu cầu kiểm thử {#sec-requirements-test-matrix}

### 2.1 Chất lượng mã và hồi quy {#sec-regression-matrix}

| Mã | Nội dung kiểm tra | Phương pháp | Tiêu chí đạt |
|---|---|---|---|
| R1 | Toàn bộ bộ kiểm thử tự động `pytest` (964 kịch bản) | U, E | Không lỗi logic trên nền tảng mục tiêu Windows; trên Linux toàn bộ 930 kịch bản độc lập nền tảng đạt 100% |
| R2 | Kiểm tra phong cách và định dạng bằng `ruff check .` và `ruff format --check .` | S | 0 cảnh báo, 211 tệp Python đạt chuẩn định dạng |
| R3 | Kiểm tra cú pháp JavaScript trong `server/static/app.js` và mẫu giao diện | S | 0 lỗi cú pháp |

### 2.2 Nguyên tắc NT1-NT6 và danh mục cấm {#sec-principles-test-matrix}

| Mã | Yêu cầu đối chiếu | Phương pháp | Tiêu chí đạt |
|---|---|---|---|
| NT1 | Khay luôn hiển thị, thông báo khởi động, không có chế độ ẩn; tự dừng nếu khay không thể hiển thị | U, S | Watchdog mở khóa và dừng đúng ngưỡng 180 giây / 5 phút |
| NT2 | Không thu URL đầy đủ, tiêu đề cửa sổ, phím gõ, ảnh màn hình; chuẩn hóa `subject` về eTLD+1 | S, U, E | Mọi URL nhập vào được rút gọn về eTLD+1, loại bỏ trường ngoài lược đồ |
| NT3 | Yêu cầu xin thêm giờ, báo chặn nhầm, xin mở khóa và báo xong nhiệm vụ đều được ghi nhận và phản hồi kèm lời nhắn | E | Duyệt, từ chối và hết hạn tự động hoạt động đúng vòng đời |
| NT4 | Thông báo chặn ứng dụng, trang chặn HTTP và màn hình khóa đều nêu lý do và người đặt luật; địa chỉ nền hệ thống không gây nhiễu | U, E | Hiển thị đúng lý do cho chặn trực tiếp, nhóm nội dung, danh sách cho phép và hết ngân sách |
| NT5 | Trẻ xem cùng báo cáo và nhật ký cũ sang mới qua khay hoặc tài khoản `child_view` chỉ đọc | E | Đọc 200 cho chính hồ sơ trẻ; trả 403 trên mọi điểm cuối ghi; ẩn địa chỉ IP |
| NT6 | Miễn chặn vĩnh viễn 111, `.edu.vn`, `.gov.vn`, trang trường và kho thư viện tĩnh công cộng; giữ Phone Link, công cụ trợ năng và cuộc gọi Zalo hợp lệ khi khóa | U, E, M | Truy cập khẩn cấp hoạt động cả khi khóa máy; màn hình khóa thu gọn không cho mở ứng dụng lạ |
| X1-X4 | Không đọc nội dung cá nhân, không chống gỡ, không gọi bên thứ ba và có tài liệu pháp lý kèm xác nhận đồng ý | S, U, M | Gỡ cài đặt hoạt động ngay cả khi máy khóa sau xác thực UAC quản trị |

### 2.3 Kiến trúc và chức năng F1-F5 {#sec-functional-test-matrix}

| Nhóm | Phạm vi kiểm thử chính | Phương pháp | Tiêu chí đạt |
|---|---|---|---|
| Kiến trúc A1-A11 | IPC cục bộ có token và xác thực PID; SQLite WAL; phân trang; giới hạn tần suất 429; ghép đôi một lần 10 phút; nhịp tim 60 giây; WebSocket dưới 5 giây; đồng bộ bù ngoại tuyến và khóa an toàn sau 7 ngày | U, E, S, M | Khử trùng sự kiện và lệnh đúng một lần; giao diện đáp ứng màn hình di động |
| F1 Thời gian | Hạn mức ngày thường và cuối tuần; lịch $7 \times 48$; không tính khi rảnh quá 5 phút và hoàn trả quãng rảnh; cảnh báo 10, 5, 1 phút cùng 60 giây ân hạn; chống lùi đồng hồ và đổi múi giờ; ngân sách theo nhóm và từng ứng dụng; nhiệm vụ thưởng giờ | U, E | Khóa lịch $\le 5\text{ s}$; sai số đếm giờ $\lvert\epsilon\rvert \le 30\text{ s/giờ}$; không đặt lại hạn mức khi lùi đồng hồ |
| F2 Lọc nội dung | Chặn ứng dụng theo tên và SHA-256 chống đổi tên; chế độ danh sách cho phép; DNS Proxy chặn tên miền và tên miền con; 266 mục thuộc 6 nhóm; SafeSearch 4 dịch vụ; chặn 12 điểm cuối DoH; cắt kết nối TCP đang mở | U, E, S | Đạt $\ge 95{,}00\%$ trên tập 50 tên miền phải chặn và $0{,}00\%$ chặn nhầm trên 20 tên miền giáo dục |
| F3 Dữ liệu | Lược đồ sự kiện đóng; báo cáo ngày, tuần, top 10; lưu giữ 90 ngày và xóa sạch dữ liệu vật lý bằng `VACUUM` kèm xóa bộ đệm agent | U, E, S | Khớp 100% giữa mô hình cơ sở dữ liệu và bảng công bố tại [PRIVACY.md](PRIVACY.md) |
| F4 Quản lý từ xa | Mô hình nhiều trẻ nhiều máy; tái sử dụng thiết bị khi ghép lại cùng máy; đồng bộ chính sách dưới 60 giây; ký HMAC khóa riêng; nhật ký kiểm toán trên mọi thao tác ghi | U, E | Từ chối bản chính sách sửa chữ ký; 100% thao tác ghi lưu nhật ký cũ sang mới |
| F5 Bảo mật | Mật khẩu scrypt tối thiểu 10 ký tự; khóa tạm 15 phút sau 5 lần sai; TOTP chuẩn vector RFC 6238; cookie HttpOnly và CSRF trên mọi điểm cuối ghi; TLS 1.2+ và chốt chứng chỉ SHA-256; xoay vòng token thiết bị; AES-256-GCM; chống IDOR trả 404 | U, E, S | 0 điểm cuối ghi thiếu CSRF; 0 điểm cuối rò rỉ IDOR; không lưu bản rõ cột nhạy cảm trong SQLite |

## 3. Các lỗi trọng yếu phát hiện và khắc phục trong quá trình kiểm thử {#sec-fixed-defects}

| Mã | Hạng mục | Mô tả lỗi phát hiện | Biện pháp khắc phục và kiểm thử hồi quy |
|---|---|---|---|
| BUG-01 | NT2, F3 | Yêu cầu báo chặn nhầm lưu nguyên chuỗi URL trong trường ngữ cảnh và sự kiện | Chuẩn hóa tên miền và lược bỏ tham số truy vấn trước khi lưu (`test_request_context_privacy.py`) |
| BUG-02 | F3 | Tồn tại cột ghi chú tự do `children.notes` không có mục đích sử dụng | Loại bỏ cột thừa khỏi mô hình và đồng bộ tài liệu [PRIVACY.md](PRIVACY.md) |
| BUG-03 | F1 | Nhiệm vụ ở trạng thái chờ duyệt bị kẹt vĩnh viễn khi yêu cầu tương ứng hết hạn 90 ngày | Tự động mở lại nhiệm vụ trước khi dọn yêu cầu hết hạn (`test_f3_retention.py`) |
| BUG-04 | F1 | 5 phút đầu của mỗi quãng rảnh vẫn bị cộng vào tổng thời gian gây sai số dương lớn | Bổ sung cơ chế hoàn trả toàn bộ quãng tạm tính khi thời gian rảnh vượt 300 giây (`test_screentime_f1.py`) |
| BUG-05 | F2 | Tên miền nằm trong danh sách cho phép của phụ huynh bỏ qua bước cưỡng chế SafeSearch | Tách bước kiểm tra SafeSearch chạy sau danh sách cho phép (`test_dns_proxy.py`) |
| BUG-06 | F1 | Khoảng ân hạn 60 giây sau khi hết hạn mức chạy ngầm không hiện đếm ngược cho trẻ | Hợp nhất trạng thái ân hạn vào `pending_lock` hiển thị cửa sổ đếm ngược kèm nút Xin thêm giờ |
| BUG-07 | NT6, F1 | Khóa máy đóng cả tiến trình nền Windows và trình điều khiển hệ thống | Tách cơ chế chặn mềm khi khóa chỉ đóng tiến trình người dùng có cửa sổ hiển thị (`test_lock_soft_kill.py`) |
| BUG-08 | F4 | Ghép đôi lại cùng một máy tính tạo bản ghi thiết bị trùng lặp làm phân mảnh lịch sử | Đối chiếu dấu vân tay thiết bị cùng hồ sơ trẻ để tái sử dụng bản ghi cũ và thu hồi token cũ (`test_reenroll_same_machine.py`) |
| BUG-09 | NT3, F1 | Danh sách nhiệm vụ bị khuất trên màn hình tỷ lệ phóng đại 125% ở cửa sổ cố định | Tách riêng tab Nhiệm vụ, bật thanh cuộn cho mọi tab và neo cố định hai nút gửi yêu cầu ở đáy cửa sổ (`test_tray_tasks_tab.py`) |

## 4. Kết quả đo nghiệm thu thực nghiệm {#sec-acceptance-results}

### 4.1 Kết quả bộ lọc nội dung web F2 {#sec-f2-eval-results}

Chạy kịch bản `python scripts/eval_f2.py` trên bộ dữ liệu chuẩn trong `docs/testdata/`:

| Tập kiểm thử | Số lượng | Kết quả đo | Yêu cầu | Đánh giá |
|---|---|---|---|---|
| Tên miền phải chặn (mạng xã hội, DoH, miền mô phỏng) | 50 | $48/50$ bị chặn ($96{,}00\%$; 2 tên miền lọt là `mastodon.social` và `www.kik.com`) | $\ge 95{,}00\%$ | Đạt |
| Tên miền giáo dục | 20 | $0/20$ bị chặn nhầm ($0{,}00\%$) | $0{,}00\%$ | Đạt |
| Tên miền giải trí phù hợp lứa tuổi | 10 | $0/10$ bị chặn nhầm ($0{,}00\%$) | $0{,}00\%$ | Đạt |
| Tên miền trò chơi | 7 | $7/7$ nhận diện đúng nhóm Trò chơi để tính ngân sách | Đúng nhóm | Đạt |

Tổng hợp trên tập nhị phân 70 tên miền (50 phải chặn và 20 giáo dục): $\text{Accuracy} = 97{,}14\%$, $\text{Precision} = 100{,}00\%$, $\text{Recall} = 96{,}00\%$, chỉ số $F_1 = 97{,}96\%$ và $\text{FPR} = 0{,}00\%$.

### 4.2 Kết quả đo hiệu năng và bảo mật đầu cuối {#sec-e2e-benchmarks}

| Tiêu chí nghiệm thu | Yêu cầu đề bài | Kết quả đo thực tế |
|---|---|---|
| Tổng số kịch bản kiểm thử tự động | Bao phủ F1-F5 và NT1-NT6 | 964 kịch bản (`tests/server` và `tests/agent`); kiểm tra tĩnh Ruff sạch 211 tệp |
| Hạn mức 3 phút kèm ân hạn | Khóa đúng hạn sau $60\text{ s}$ ân hạn | Hết hạn mức ở giây thứ 178, khóa máy ở giây thứ 239 |
| Khóa khi sang khung giờ cấm | $\le 5{,}00\text{ s}$ | $0{,}11\text{ s}$ qua WebSocket khi sửa lịch; tối đa $2{,}20\text{ s}$ khi tự chuyển sang khung giờ cấm |
| Sai số đếm thời gian hiệu dụng | $\lvert\epsilon\rvert \le 30\text{ s/giờ}$ | Trong đoạn $[-30,\ 0]\text{ s/giờ}$ trên kịch bản mô phỏng 1 giờ có nghỉ và khóa màn hình |
| Độ trễ lệnh khẩn WebSocket | $< 5{,}00\text{ s}$ | $0{,}13\text{ s}$ với lệnh cộng giờ; dưới $1{,}00\text{ s}$ với lệnh khóa và mở khóa |
| Độ phủ bảo vệ CSRF | 100% điểm cuối ghi dùng cookie | 21/21 điểm cuối ghi trả mã 403 khi thiếu hoặc sai mã CSRF |
| Độ phủ chống IDOR | 100% điểm cuối theo mã định danh | 0 điểm cuối rò rỉ dữ liệu sang tài khoản phụ huynh khác |
| Độ phủ nhật ký kiểm toán | 100% thao tác ghi quản trị | 10/10 nhóm thao tác ghi lưu đủ người thực hiện, IP và giá trị cũ sang mới |

## 5. Danh mục kiểm thử bộ cài trên máy ảo Windows {#sec-vm-installer-checklist}

Hai bộ cài `OGK-Setup-1.0.0.exe` và `OGK-PhuHuynh-Setup-1.0.0.exe` đã vượt qua bước tự kiểm tra `--selftest` và kiểm thử đóng gói trong `tests/agent/test_packaging.py`. Khi triển khai kiểm chứng trên máy ảo Windows, thực hiện theo danh mục sau:

1. Cài đặt `OGK-Setup-1.0.0.exe`, xác nhận UAC, màn hình điều kiện sử dụng và thư mục `C:\Program Files\OGK`.
2. Kiểm tra dịch vụ `OGKAgent` ở trạng thái Running và kiểm tra quyền ACL thư mục `C:\ProgramData\OGK` bằng `icacls`.
3. Thực hiện ghép đôi, chuyển sang tài khoản Standard của trẻ, xác nhận biểu tượng khay tự khởi chạy và không thể dừng dịch vụ hay mở cửa sổ ghép đôi nếu thiếu mật khẩu quản trị.
4. Xác minh DNS trên card mạng trỏ về `127.0.0.1` và `::1`, kiểm tra chặn web bằng `nslookup` và trình duyệt thật kèm SafeSearch.
5. Kiểm tra khởi động lại máy, kiểm tra cơ chế tự dừng khi tắt khay quá 3 lần, kiểm tra cài đè giữ nguyên ghép đôi và kiểm tra gỡ cài đặt hoàn trả DNS cùng ba chính sách trình duyệt.
