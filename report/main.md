# CS10008 - Computer Network - Open Guard Kids

_OGK Parental Control - A transparent, privacy-preserving parental control system_

| Thông tin | Chi tiết |
|---|---|
| Sản phẩm | OGK Parental Control - Phiên bản `1.0.0` |
| Giảng viên hướng dẫn | Đỗ Hoàng Cường |
| Nhóm thực hiện | Phan Gia Lộc - Nguyễn Cao Quốc Thắng - Đặng Ngọc Sang |
| Thời gian thực hiện | Học kỳ I, năm học 2026-2027 |

## Tóm tắt {#sec-abstract}

Trong bối cảnh máy tính cá nhân và Internet trở thành công cụ học tập thiết yếu của trẻ em, bài toán kiểm soát thời gian sử dụng và lọc nội dung trực tuyến đặt ra xung đột giữa hiệu quả thực thi và quyền riêng tư. Phần lớn giải pháp thương mại hiện nay vận hành theo mô hình đóng, lưu trữ trên đám mây bên thứ ba, thiếu minh bạch hai chiều và áp dụng kỹ thuật tương tự phần mềm gián điệp như chụp màn hình, đọc tiêu đề cửa sổ hoặc giải mã HTTPS MITM.

Đồ án Open Guard Kids (OGK) được xây dựng theo triết lý *"công cụ đồng hành, không phải phần mềm theo dõi lén"*. Hệ thống áp dụng kiến trúc phân tách đặc quyền hai tiến trình trên Windows (`Session 0 LocalSystem` và `User Session Tray UI`), đi kèm hai bộ cài độc lập cho máy phụ huynh (`OGK-PhuHuynh-Setup`, chạy máy chủ hai cổng) và máy của trẻ (`OGK-Setup`). Kênh truyền bảo mật kết hợp HTTPS TLS 1.2 trở lên có chốt chứng chỉ SHA-256, WebSocket thời gian thực độ trễ dưới $5\text{s}$, đồng hồ tin cậy theo nguyên lý Cristian, bộ đếm thời gian hiệu dụng có cơ chế hoàn trả quãng rảnh, DNS Proxy cục bộ kèm ngắt kết nối TCP bằng `SetTcpEntry` và tắt QUIC/DoH trên Edge/Chrome để chặn tức thì không MITM HTTPS, cùng lớp bảo mật nhiều tầng gồm `scrypt`, TOTP RFC 6238, AES-256-GCM và HMAC-SHA256 khóa riêng từng máy.

Kết quả kiểm thử tự động trên toàn hệ thống và tập chuẩn 70 tên miền đạt Accuracy $= 97{,}14\%$, Precision $= 100{,}00\%$, Recall $= 96{,}00\%$, $F_1\text{-Score} = 97{,}96\%$, FPR $= 0{,}00\%$, độ trễ WebSocket từ $0{,}11\text{s}$ đến $0{,}13\text{s}$ và sai số đếm giờ trong khoảng $0$ đến $-30\text{s/giờ}$.

_Từ khóa:_ Parental Control, Network Security, Privacy-Preserving Systems, Local DNS Proxy, WebSocket, Certificate Pinning, Privilege Separation, STRIDE.

## Danh mục các từ viết tắt và ký hiệu {#sec-abbreviations}

| Ký hiệu | Diễn giải và ngữ cảnh sử dụng |
|---|---|
| ACL / DPAPI | Access Control List dùng `icacls` cho `C:\ProgramData\OGK` / Windows Data Protection API bọc `credentials.bin` |
| AEAD / HMAC | Mã hóa xác thực `AES-256-GCM` cho cột cơ sở dữ liệu / Mã xác thực thông điệp `HMAC-SHA256` theo RFC 2104 ký chính sách |
| CSRF / IDOR / RBAC | Double-Submit Cookie chống giả mạo yêu cầu / Chống truy cập trái phép theo `{id}` / Phân quyền 3 vai trò |
| DoH / QUIC | DNS-over-HTTPS theo RFC 8484 / HTTP/3 trên UDP, bị vô hiệu hóa để không vượt lọc DNS và cơ chế ngắt TCP |
| eTLD+1 | Tên miền đăng ký gốc tối thiểu hóa dữ liệu, ví dụ `youtube.com` |
| FSM / WAL | Máy trạng thái hữu hạn cho trạng thái khóa và nhiệm vụ / Write-Ahead Logging của SQLite |
| MITM / TLS / WSS | Tấn công xen giữa trên mạng LAN, phòng thủ bằng TLS $\ge 1.2$, WSS và chốt chứng chỉ SHA-256 |
| STRIDE | Spoofing, Tampering, Repudiation, Information Disclosure, Denial of Service, Elevation of Privilege |
| TOTP / KDF | Xác thực hai lớp 2FA theo RFC 6238 / Hàm dẫn xuất khóa `scrypt` theo RFC 7914 |
| $T_{\text{eff}},\ \theta,\ \epsilon$ | Thời gian sử dụng hiệu dụng, ngưỡng rảnh $\theta = 300\text{s}$, sai số đo thời gian |
| $TP, FP, TN, FN$ | Các thành phần ma trận nhầm lẫn dùng đánh giá bộ lọc nội dung web |

## Mục lục {#sec-toc}

1. [Chương 1: Đặt vấn đề, mục tiêu và cơ sở pháp lý, đạo đức](#sec-problem)
2. [Chương 2: Cơ sở lý thuyết và khảo sát các giải pháp liên quan](#sec-theory)
3. [Chương 3: Kiến trúc hệ thống và mô hình phân tách đặc quyền](#sec-architecture)
4. [Chương 4: Đặc tả hình thức giao thức truyền thông](#sec-protocol)
5. [Chương 5: Thiết kế cơ sở dữ liệu và mô hình quyền riêng tư](#sec-database)
6. [Chương 6: Mô hình hóa và hiện thực chi tiết các chức năng cốt lõi](#sec-features)
7. [Chương 7: Phân tích bảo mật và phòng thủ chống vượt rào](#sec-security)
8. [Chương 8: Đóng gói sản phẩm, phân tích hiệu năng và triển khai](#sec-deployment)
9. [Chương 9: Thực nghiệm, đánh giá định lượng và sửa lỗi hồi quy](#sec-evaluation)
10. [Chương 10: Kết luận, hạn chế và hướng nghiên cứu tiếp theo](#sec-conclusion)
11. [Tài liệu tham khảo](#sec-references)
12. [Phụ lục A: Tổng hợp biện luận các quyết định thiết kế](#sec-appendix-design)
13. [Phụ lục B: Kịch bản Demo thực nghiệm](#sec-appendix-demo)

## Chương 1: Đặt vấn đề, mục tiêu và cơ sở pháp lý, đạo đức {#sec-problem}

### 1.1. Đặt vấn đề và động lực nghiên cứu {#sec-problem-motivation}

Trong giáo dục số hóa, máy tính cá nhân là công cụ học tập thiết yếu với học sinh, song việc sử dụng thiếu định hướng dễ gây mất cân bằng thời gian và phơi nhiễm nội dung không phù hợp. Phần lớn công cụ thương mại vận hành theo triết lý giám sát bất đối xứng: theo dõi ngầm qua ghi phím gõ, chụp màn hình, lưu URL đầy đủ hoặc cài đặt Root CA giải mã HTTPS, đồng thời gửi dữ liệu lên đám mây bên thứ ba.

Dưới góc độ mạng máy tính và an toàn thông tin, mô hình này tạo ra ba rủi ro chính:

1. Mở rộng bề mặt tấn công: dịch vụ `LocalSystem` chạy ẩn dễ bị lợi dụng thành phần mềm theo dõi trái phép.
2. Phá vỡ nguyên tắc tối thiểu hóa dữ liệu: lưu trữ URL đầy đủ làm lộ mã phiên và nội dung tìm kiếm.
3. Thiếu tự chủ khi ngoại tuyến: hệ thống phụ thuộc đám mây và dễ bị vượt rào khi người dùng chỉnh đồng hồ hoặc múi giờ.

Đồ án Open Guard Kids (OGK) giải quyết ba rủi ro trên bằng kiến trúc tự chủ, minh bạch hai chiều và có thể kiểm chứng trực tiếp qua mã nguồn.

### 1.2. Mục tiêu và phạm vi đồ án {#sec-objectives-scope}

Hệ thống hướng tới bốn mục tiêu kỹ thuật cốt lõi:

1. Giao thức mạng bảo mật: sử dụng HTTPS/TLS $\ge 1.2$ chốt chứng chỉ SHA-256, WebSocket truyền lệnh khẩn dưới $5\text{s}$, đồng bộ sự kiện ngoại tuyến chống trùng lặp và chiến lược Fail-Closed sau 7 ngày.
2. Quản lý thời gian sử dụng: đếm thời gian hiệu dụng với sai số $|\epsilon| \le 30\text{s/giờ}$, lịch tuần $7 \times 48$, đồng hồ tin cậy chống chỉnh giờ hoặc múi giờ, ngân sách nhóm ứng dụng và nhiệm vụ thưởng giờ.
3. Kiểm soát ứng dụng và web: chặn ứng dụng theo tên, băm SHA-256 và chế độ Allowlist; vận hành DNS Proxy cục bộ gồm 6 nhóm nội dung, SafeSearch, vô hiệu hóa DoH/QUIC, ngắt kết nối TCP đang mở và hiển thị trang giải thích HTTP, đạt Recall $\ge 95\%$ và tỷ lệ dương tính giả $0\%$.
4. Quyền riêng tư và bảo mật: áp dụng lược đồ sự kiện đóng chỉ lưu `eTLD+1`, minh bạch hai chiều, phòng thủ mật mã nhiều lớp (`scrypt`, TOTP, AES-256-GCM, HMAC-SHA256) và đóng gói bộ cài Windows (`OGK-PhuHuynh-Setup`, `OGK-Setup`).

### 1.3. Các nguyên tắc minh bạch, danh mục cấm và cơ sở pháp lý {#sec-transparency-legal}

*Bảng 1.1: Ánh xạ 6 nguyên tắc minh bạch cốt lõi vào hiện thực kỹ thuật.*

| Nguyên tắc | Yêu cầu chuẩn mực | Hiện thực kỹ thuật trong OGK |
|---|---|---|
| Minh bạch hoạt động | Không chạy ẩn; thông báo khi hoạt động | Khay hệ thống luôn hiển thị kèm thông báo khởi động; thiếu khay quá $180\text{s}$ dịch vụ tự mở khóa, trả DNS và tự dừng (`service.py`) |
| Tối thiểu hóa dữ liệu | Chỉ lưu siêu dữ liệu, không lưu nội dung | Lược đồ sự kiện đóng 5 trường; chuẩn hóa `eTLD+1`; không dùng API đọc cửa sổ, phím gõ hay ảnh màn hình (`docs/PRIVACY.md`) |
| Tương tác hai chiều | Trẻ được gửi yêu cầu và nhận phản hồi | Nút *"Xin thêm giờ"*, *"Bị chặn nhầm"*, *"Xin chưa khóa"*, *"Làm xong nhiệm vụ"* gửi tới `/api/requests` và nhận phản hồi thời gian thực |
| Giải thích lý do chặn | Mọi hành vi chặn đều nêu lý do và người đặt | Cửa sổ thông báo khay và trang chặn `127.0.0.2:80` ghi rõ mục bị chặn, lý do, phụ huynh đặt luật và thời điểm cập nhật |
| Báo cáo đồng nhất | Trẻ xem cùng báo cáo và nhật ký | Khay 6 tab và web `/me`, `/audit` (`child_view` chỉ đọc, ẩn địa chỉ IP) hiển thị cùng biểu đồ và sai khác từ giá trị cũ sang mới |
| An toàn và khẩn cấp | Không cản trở học tập và liên lạc khẩn cấp | Allowlist cố định cho `.edu.vn`, `.gov.vn`, `111.vn`, tiến trình trong `%SystemRoot%`; màn khóa hiển thị 111/113/114/115 và cho phép mở `111.vn` |

Hệ thống cưỡng chế bốn điều cấm kỹ thuật:

1. Quét tĩnh toàn bộ mã nguồn xác nhận không gọi `GetWindowText`, `SetWindowsHookEx`, `ImageGrab`, `screenshot` và không đọc tài liệu hoặc bảng tạm của người dùng.
2. Không ẩn tiến trình hay dịch vụ; cho phép gỡ cài đặt hoàn toàn qua mục Settings đến Apps (`uninstaller.py`).
3. Không gửi dữ liệu tới bên thứ ba; DNS chuyển tiếp về DNS gốc của mạng và giao diện web không dùng CDN hay dịch vụ phân tích ngoài.
4. Bắt buộc xác nhận đồng ý giám hộ khi đăng ký và ghép đôi; nhóm tên miền nhạy cảm trong kiểm thử chỉ sử dụng tên miền mô phỏng theo RFC 2606 (`.example`).

Về cơ sở pháp lý tại Việt Nam (`docs/LEGAL_USE.md`), hệ thống tuân thủ Nghị định 13/2023/NĐ-CP [13] tại Điều 20 về sự đồng ý của người giám hộ cùng thông báo minh bạch cho trẻ từ 7 tuổi và Điều 9 về quyền xem báo cáo, xóa toàn bộ dữ liệu và tự hủy sau 90 ngày; tuân thủ Luật Trẻ em 2016 [14] tại Điều 21 và Điều 33 về bảo vệ đời sống riêng tư và phân loại nội dung theo nhóm tuổi 6-11, 12-15 và từ 16 tuổi trở lên; đồng thời tuân thủ Luật An ninh mạng 2018 [15] về việc không theo dõi bí mật.

## Chương 2: Cơ sở lý thuyết và khảo sát các giải pháp liên quan {#sec-theory}

### 2.1. Khảo sát và so sánh với các giải pháp hiện hữu {#sec-related-work}

*Bảng 2.1: So sánh đối chiếu OGK Parental Control với các giải pháp hiện hữu.*

| Tiêu chí so sánh | Microsoft Family / Google Family Link | Qustodio / Kaspersky Safe Kids | AdGuard Home / Pi-hole | OGK Parental Control |
|---|---|---|---|---|
| Hạ tầng và quyền riêng tư | Đám mây bên thứ ba | Đám mây bên thứ ba | Tự chủ DNS trong LAN | Tự chủ LAN/VPS, không gửi dữ liệu ra bên thứ ba |
| Minh bạch hai chiều và đối thoại | Hạn chế, chỉ hỗ trợ xin giờ | Không minh bạch | Không | Khay 6 tab, `/me`, nhật ký kiểm toán và 4 loại yêu cầu |
| Chặn ứng dụng chống đổi tên | Theo tên hoặc gói | Theo tên hoặc chữ ký | Không hỗ trợ | Theo tên, SHA-256 và Allowlist ghim SHA-256 |
| Lọc web không MITM HTTPS | Chặn trong trình duyệt riêng | Thường cài đặt Root CA | Lọc tầng DNS | DNS Proxy, ngắt TCP bằng `SetTcpEntry` và SafeSearch |
| Chống chỉnh múi giờ và ngoại tuyến | Một phần | Một phần | Không áp dụng | Đồng hồ Cristian và cơ chế Fail-Closed sau 7 ngày |
| Chống biến tướng thành phần mềm gián điệp | Công khai | Một số có chế độ ẩn | Không áp dụng | Cưỡng chế kỹ thuật: thiếu khay hệ thống tự dừng |

Phân tích khoảng trống thiết kế cho thấy Pi-hole và AdGuard Home bảo đảm tự chủ hạ tầng nhưng thiếu kiểm soát tiến trình, giới hạn thời gian hiệu dụng và kênh giao tiếp hai chiều; ngược lại, các nền tảng thương mại phụ thuộc đám mây bên thứ ba và thiếu minh bạch kiểm toán. OGK hợp nhất các lớp kiểm soát này vào một kiến trúc tự chủ duy nhất.

### 2.2. Cơ sở lý thuyết mạng máy tính và hệ phân tán áp dụng {#sec-network-theory}

1. Vị trí can thiệp trong ngăn xếp TCP/IP:

   - Tầng vận chuyển (TLS 1.2/1.3 [5, 6] và quản trị TCP): áp đặt tối thiểu TLS 1.2 (`TLSv1.2:!eNULL:!aNULL`) kèm chốt chứng chỉ SHA-256 X.509 chống MITM trong mạng LAN. Các dịch vụ loopback (`127.0.0.1:9999`, `127.0.0.2:80`) bật `SO_EXCLUSIVEADDRUSE`. Khi bổ sung tên miền chặn, Agent gọi `SetTcpEntry(MIB_TCP_STATE_DELETE_TCB)` để ngắt tức thì các kết nối TCP IPv4 cổng 80/443 đang mở.
   - Tầng ứng dụng (REST, WebSocket [8], DNS [1], DoH [11]): kết hợp REST heartbeat chu kỳ $60\text{s}$ và kênh WebSocket `WSS` truyền lệnh khẩn dưới $5\text{s}$. DNS Proxy cục bộ tại `127.0.0.1:53` (UDP/TCP) lọc tên miền, ép $\text{TTL} \le 60\text{s}$, viết lại bản ghi `CNAME` cho SafeSearch và vô hiệu hóa DoH/QUIC thông qua tên miền canary của Firefox, danh sách 12 điểm cuối DoH và khóa Registry của Edge/Chrome.

2. Đồng bộ đồng hồ tin cậy theo nguyên lý Cristian [12]: giả sử máy chủ trả về mốc thời gian UTC $T_{\text{srv}}$ trong gói tin heartbeat, thời gian khứ hồi đo bằng đồng hồ đơn điệu là $\text{RTT} = t_1 - t_0 \ge 0$ với độ trễ truyền tải gần đối xứng, và $\text{tz}_{\text{family}}$ là độ lệch múi giờ cố định của gia đình. Khi đó, độ lệch đồng hồ $\Delta_{\text{skew}}$ và giờ địa phương tin cậy $T_{\text{local\_trusted}}(t)$ (độc lập với múi giờ cài đặt trên Windows) được xác định bởi:

   $$
   \begin{aligned}
   \Delta_{\text{skew}} &= \left(T_{\text{srv}} + \frac{\text{RTT}}{2}\right) - T_{\text{local\_wall}}, \\
   T_{\text{local\_trusted}}(t) &= T_{\text{local\_wall}}(t) + \Delta_{\text{skew}} + \text{tz}_{\text{family}}.
   \end{aligned}
   \tag{1}
   $$

3. Ngữ nghĩa giao tin tin cậy: mọi lệnh khẩn được lưu bền trong bảng `device_commands` và phát lại qua heartbeat cho tới khi máy chủ nhận được `ack_command_ids`; ở phía máy trẻ, Agent khử trùng bằng `command_id` nhằm bảo đảm ngữ nghĩa thực thi đúng một lần. Mọi sự kiện mang định danh UUID `client_event_id` kết hợp ràng buộc duy nhất `(device_id, client_event_id)` trên máy chủ.

4. Cơ sở mật mã học ứng dụng: hệ thống sử dụng `scrypt` [10] ($N = 2^{14}, r = 8, p = 1$, tiêu thụ khoảng $16\text{ MiB}$ RAM) để băm mật khẩu; mã hóa xác thực cấp cột AES-256-GCM [16] với nonce $96\text{-bit}$ và $\text{AAD} = \texttt{"ogk"}$; ký toàn vẹn chính sách bằng HMAC-SHA256 [2] theo khóa dẫn xuất riêng $K_i$ cho từng thiết bị $i$; và xác thực hai lớp TOTP theo RFC 6238 [4, 7] dùng khóa $160\text{-bit}$, bước thời gian $X = 30\text{s}$ và điều kiện đơn điệu $C_t > C_{\text{last}}$ để chống phát lại:

   $$
   (C, T_{\text{tag}}) = \text{AES-256-GCM-Enc}(K_{\text{data}}, N, P, \text{AAD}) \tag{2}
   $$

   $$
   \begin{aligned}
   K_i &= \text{HMAC-SHA256}\big(K_{\text{master}},\ \texttt{"ogk-policy-device:"} \parallel i\big), \\
   \sigma_i &= \text{HMAC-SHA256}\big(K_i,\ \text{CanonicalJSON}(\text{Policy}_i)\big)
   \end{aligned}
   \tag{3}
   $$

   $$
   \text{TOTP}(K_{\text{totp}}, t) = \text{Truncate}\big(\text{HMAC-SHA1}(K_{\text{totp}}, C_t)\big) \bmod 10^6 \tag{4}
   $$

## Chương 3: Kiến trúc hệ thống và mô hình phân tách đặc quyền {#sec-architecture}

### 3.1. Kiến trúc tổng thể {#sec-system-architecture}

OGK áp dụng mô hình quản trị tập trung và thực thi tại biên: cấu hình, phân quyền, báo cáo và nhật ký đặt tại OGK-Server (tích hợp trong `parent_app/` hoặc chạy độc lập trên Linux/Windows), trong khi bộ luật đã ký số được cưỡng chế tự chủ bởi OGK-Agent trên máy của trẻ.

![Hình 3.1: Kiến trúc tổng thể và luồng dữ liệu của hệ thống OGK Parental Control.](assets/fig3_1_architecture.png)

### 3.2. Mô hình phân tách đặc quyền hai tiến trình trên Windows {#sec-privilege-separation}

Do cơ chế Session 0 Isolation trên Windows cách ly dịch vụ (`Session 0`) khỏi phiên desktop của người dùng (`Session` $\ge 1$), OGK phân tách thành hai tiến trình theo nguyên tắc đặc quyền tối thiểu:

1. Dịch vụ đặc quyền (`OGK.exe --service`, tài khoản `LocalSystem`): vận hành các động cơ thực thi gồm `ScreenTimeCounter`, `AppController`, `DNSProxy`, `ConnReset`, `BrowserPolicy` và `BlockPageServer`; bảo vệ `credentials.bin` bằng DPAPI và `local_cache.db` trong `C:\ProgramData\OGK` với ACL chỉ cho phép `SYSTEM` và `Administrators` ghi; đồng thời mở kênh IPC cục bộ tại `127.0.0.1:9999` với cờ `SO_EXCLUSIVEADDRUSE`.
2. Giao diện khay (`OGK.exe --tray`, tài khoản `Standard User`): tự khởi động qua `HKLM\...\Run\OGKTray` và chỉ có quyền đọc `local_token.txt`. Tiến trình này gửi mẫu hoạt động qua `POST /activity` mỗi $15\text{s}$ và đọc trạng thái qua `GET /state` mỗi $2\text{s}$. Đối với `/activity` và `/tray-status`, dịch vụ tra bảng TCP để lấy PID thực và xác minh đúng tệp thực thi `Program Files\OGK\OGK.exe --tray`. Nếu khay bị tắt, dịch vụ dùng `WTSQueryUserToken` và `CreateProcessAsUser` khởi động lại tối đa 3 lần kèm sự kiện `tray_restarted`; nếu thiếu khay quá $180\text{s}$, dịch vụ tự mở khóa, khôi phục DNS cùng chính sách trình duyệt và tự dừng.

### 3.3. Ngăn xếp công nghệ {#sec-tech-stack}

*Bảng 3.1: Ngăn xếp công nghệ chính và vai trò của từng phân hệ.*

| Phân hệ | Công nghệ chính | Vai trò |
|---|---|---|
| Máy chủ và ứng dụng phụ huynh | Python 3.11+, FastAPI, Uvicorn, SQLite WAL, SQLAlchemy 2, Jinja2, `pystray`/`tkinter` | Cung cấp REST/WSS API, Dashboard không CDN, xác thực `scrypt`/TOTP, mã hóa AES-256-GCM, khay phụ huynh báo yêu cầu và khôi phục TOTP |
| OGK-Agent trên Windows | `psutil`, `dnslib`, `pywin32`, `pystray`, `Pillow`, `tkinter`, `ctypes` (DPAPI và IP Helper) | Dịch vụ Windows, đếm giờ hiệu dụng, chặn ứng dụng theo SHA-256, DNS Proxy, ngắt TCP (`conn_reset`), chính sách trình duyệt và khay 6 tab |
| Thư viện dùng chung và kiểm thử | Pydantic v2, `hmac`, `pytest`, `httpx`, `ruff` | Bộ phân loại 266 mục, lịch $7 \times 48$, ký HMAC/DPAPI; kiểm thử tự động toàn hệ thống và kiểm tra chuẩn mã PEP 8 |
| Đóng gói và triển khai | PyInstaller (`onedir`), Inno Setup 6.3, PowerShell | Đóng gói 2 bộ cài độc lập `OGK-Setup` cho máy trẻ và `OGK-PhuHuynh-Setup` cho máy phụ huynh, kịch bản cấp chứng chỉ và đánh giá lọc web |

## Chương 4: Đặc tả hình thức giao thức truyền thông {#sec-protocol}

### 4.1. Sơ đồ tuần tự 5 pha giao thức {#sec-protocol-sequence}

![Hình 4.1: Sơ đồ tuần tự 5 pha truyền thông giữa Dashboard, OGK-Server, OGK-Agent và Tray UI.](assets/fig4_1_protocol_sequence.png)

### 4.2. Đặc tả chi tiết 5 pha giao thức và tổng hợp API {#sec-protocol-phases}

1. Ghép đôi và tái ghép đôi: máy chủ sinh mã 8 ký tự ngẫu nhiên từ tập 31 ký tự (loại bỏ `I`, `L`, `O`, `0`, `1`), có thời hạn 10 phút và chỉ dùng một lần. Agent ghi nhận xác nhận đồng ý theo Nghị định 13/2023/NĐ-CP, gửi `fingerprint = SHA-256(MachineGuid|MAC|hostname)` qua HTTPS chốt `--pin` (từ chối `http://` ngoài `127.0.0.1`), sau đó nhận Access JWT thời hạn 15 phút, Refresh Token xoay vòng (lưu `prev_refresh_token_hash` trong 24 giờ chống mất gói) và khóa HMAC riêng. Khi ghép lại trên cùng thiết bị cho cùng trẻ, hệ thống tái sử dụng `device_id` (`reenrolled: true`), thu hồi token cũ và ghi nhật ký `device_reenroll`.
2. Heartbeat chu kỳ $60\text{s}$: Agent gửi `{usage_minutes_today, usage_date, is_locked, pending_events_count, policy_version, policy_signature, ack_command_ids[]}` và nhận `{ack, server_time, tz_offset_minutes, policy_updated, new_policy?, commands[], force_lock, tasks[]}` để hiệu chỉnh đồng hồ theo Phương trình (1) và đồng bộ chính sách cùng nhiệm vụ.
3. Lệnh khẩn qua WebSocket dưới $5\text{s}$: kết nối `WSS /ws/agent/{device_id}` xác thực bằng header `Authorization: Bearer` và đóng mã `1008` nếu không hợp lệ. Giao thức hỗ trợ các lệnh `lock_now` (với `grace_seconds` từ $0$ đến $300\text{s}$), `unlock`, `add_time`, `policy_update`, `delete_local_data` và `notify` theo cơ chế giao ít nhất một lần (chờ `ack_command_ids` tối đa 7 ngày) kết hợp khử trùng theo `command_id`.
4. Vận hành ngoại tuyến và đồng bộ theo lô: Agent cưỡng chế luật cục bộ và đệm tối đa 10.000 sự kiện trong `local_cache.db`. Khi kết nối trở lại, Agent gửi lô 50 sự kiện mỗi $30\text{s}$ kèm `client_event_id` và nhận `{accepted, duplicates, rejected}`.
5. Cơ chế Fail-Closed sau 7 ngày: nếu ngoại tuyến quá 7 ngày hoặc chữ ký HMAC trong bộ đệm cục bộ không hợp lệ, Agent chuyển sang trạng thái khóa an toàn `fail_closed` (vẫn duy trì số khẩn cấp và danh sách miễn chặn) và tự mở khóa khi xác thực lại với máy chủ.

*Bảng 4.1: Tóm tắt các nhóm điểm cuối REST, WebSocket và Local IPC.*

| Nhóm API | Điểm cuối chính | Xác thực và bảo vệ |
|----------------|--------------------------------------|--------------------------------------|
| Xác thực và 2FA | `/api/auth/` (`register`, `login`, `logout`, `change-password`); `/api/auth/totp/` (`setup`, `enable`, `disable`) | Cookie `ogk_session` và CSRF; khóa tạm thời 15 phút sau 5 lần sai (`423`); giới hạn 5 yêu cầu/phút; `OGK_REGISTER_LOCAL_ONLY` |
| Quản trị và lệnh | `/api/children/{id}` (`viewer`, `tasks`, `delete-data`); `/api/devices/` (`enroll-codes`, `{id}/lock`, `{id}/unlock`, `{id}/add-time`); `PUT` `/api/policies/{id}`; `/api/requests`, `/api/reports`, `/api/audit` | Vai trò phụ huynh và CSRF (`child_view` chỉ dùng GET và ẩn IP); chống IDOR tầng SQL; ký HMAC kèm `AuditLog`; phân trang $\le 100$ |
| Agent REST và WSS | `/api/devices/` (`enroll`, `token/refresh`, `heartbeat`, `me/policy`); `/api/events`, `/api/events/alerts`; `WSS` `/ws/agent/{id}` | Device JWT hạn 15 phút; giới hạn tốc độ theo `device_id`; truyền token qua header Bearer |
| Local IPC | `127.0.0.1:9999` — `GET`: `/state`, `/today`, `/usage-stats`, `/audit-log`, `/notifications`; `POST`: `/activity`, `/task-done`, `/request-*` | `local_token.txt` kèm xác thực PID khay qua bảng TCP; bật `SO_EXCLUSIVEADDRUSE` |

## Chương 5: Thiết kế cơ sở dữ liệu và mô hình quyền riêng tư {#sec-database}

### 5.1. Lược đồ quan hệ thực thể (12 bảng) {#sec-er-diagram}

SQLite được cấu hình ở chế độ WAL và bật `sqlite_autoincrement = True` cho toàn bộ 12 bảng nhằm bảo đảm không tái sử dụng mã định danh đã xóa, tránh tình huống hồ sơ trẻ mới nhìn thấy bản ghi `AuditLog` cũ. Khi khởi động, hàm `ensure_schema()` kiểm tra lược đồ, tự động sao lưu tệp cơ sở dữ liệu không tương thích sang `ogk.legacy-<timestamp>.db` và bổ sung các cột mới.

![Hình 5.1: Sơ đồ thực thể liên kết rút gọn thuộc tính khóa và bảo mật của 12 bảng trong ogk.db.](assets/fig5_1_er_diagram.png)

### 5.2. Lược đồ sự kiện đóng và kiểm toán quyền riêng tư {#sec-closed-event-schema}

Mỗi sự kiện do Agent gửi lên tuân thủ lược đồ đóng gồm 5 trường (`ts`, `type`, `subject`, `duration_sec`, `client_event_id`) cộng 3 trường ngữ cảnh phía máy chủ (`device_id`, `child_id`, `policy_id`). Trường `type` giới hạn ở đúng 9 giá trị: `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request` và `override_granted`.

Tên miền được chuẩn hóa về `eTLD+1`, đồng thời khử trùng theo cửa sổ 10 phút cho tên miền và $60\text{s}$ cho ứng dụng bị chặn. Tác vụ `retention_service.py` chạy định kỳ mỗi 24 giờ để tự động xóa dữ liệu quá 90 ngày và mở lại các nhiệm vụ ở trạng thái `submitted` trước khi xóa yêu cầu quá hạn. Chức năng *"Xóa toàn bộ dữ liệu của con tôi"* xóa toàn bộ lịch sử ở cả máy chủ và máy trẻ (`delete_local_data`) nhưng giữ nguyên bộ đếm phút trong ngày và chính sách hiện hành.

*Bảng 5.1: Tóm tắt kiểm toán quyền riêng tư dữ liệu trích yếu từ `docs/PRIVACY.md`.*

| Nhóm dữ liệu | Bảo vệ khi lưu trữ | Thời hạn lưu | Quyền truy cập |
|---|---|---|---|
| Định danh, trao đổi và bí mật (`full_name`, `children.name`, `hostname`, `tasks.title`, `requests.*`, `password_hash`, `totp_secret`, token) | AES-256-GCM, `scrypt`, SHA-256 | Theo tài khoản; 90 ngày với `requests` | Phụ huynh và trẻ; bí mật chỉ lưu ở máy chủ |
| Hành vi và nhật ký (`events`, `daily_usage`, `audit_log`) | Lược đồ đóng, `eTLD+1`, ghi sai khác cũ sang mới | 90 ngày, tự động xóa | Phụ huynh và trẻ (`audit_log` ẩn IP với trẻ) |
| Kho cục bộ máy trẻ (`%ProgramData%\OGK`) | `credentials.bin` bọc DPAPI; ACL bằng `icacls` | Đến khi gỡ cài đặt hoặc nhận lệnh xóa | `SYSTEM`/`Administrators` ghi; `Users` chỉ đọc `local_token.txt` |

## Chương 6: Mô hình hóa và hiện thực chi tiết các chức năng cốt lõi {#sec-features}

### 6.1. Mô hình toán học bộ đếm thời gian hiệu dụng và máy trạng thái khóa {#sec-screentime-model}

**Định nghĩa 6.1** (Bộ đếm thời gian hiệu dụng và bộ tích lũy tạm tính). Xét dãy thời điểm lấy mẫu đơn điệu $\{t_k\}_{k \ge 0}$ với chu kỳ danh định $\Delta_{\text{poll}} = 5\text{s}$, ngưỡng rảnh $\theta = 300\text{s}$ và bước thời gian bị chặn trên nhằm miễn trừ trạng thái ngủ của hệ thống:

$$
\delta_k = \min\!\big(\max(t_k - t_{k-1},\ 0),\ 2\Delta_{\text{poll}}\big). \tag{5}
$$

Tại mỗi bước $k \ge 1$, hàm chỉ thị tính giờ $I_k \in \{0, 1\}$ và lượng thời gian cộng thêm $c_k = I_k \delta_k$ được xác định bởi:

$$
I_k = \mathbb{I}\!\left[\neg \text{session\_locked}_k \wedge (\text{idle}_k < \theta) \wedge \neg \text{device\_locked}_k \wedge \neg \text{quota\_exempt}_k\right]. \tag{6}
$$

Để loại bỏ sai số cộng thừa lên tới $+\theta$ mỗi lần người dùng rời máy (trước khi tối ưu đạt $+280\text{s/giờ}$), OGK duy trì bộ đếm thời gian hiệu dụng $T_{\text{eff}}^{(k)} \ge 0$ và bộ tích lũy rảnh tạm tính $S_{\text{prov}}^{(k)} \ge 0$ khởi tạo tại $0$. Gọi $\tilde{S}_k = 0$ nếu $\text{idle}_k < \text{idle}_{k-1}$ (ghi nhận thao tác mới) và $\tilde{S}_k = S_{\text{prov}}^{(k-1)}$ trong trường hợp còn lại. Quy tắc cập nhật tại bước $k$ là:

$$
\left(T_{\text{eff}}^{(k)},\ S_{\text{prov}}^{(k)}\right) =
\begin{cases}
\left(T_{\text{eff}}^{(k-1)} + c_k,\ \tilde{S}_k + \min(c_k, \text{idle}_k)\right), & \text{nếu } c_k > 0, \\
\left(\max\!\big(0,\ T_{\text{eff}}^{(k-1)} - \tilde{S}_k\big),\ 0\right), & \text{nếu } c_k = 0 \text{ và } \text{idle}_k \ge \theta \text{ và } \tilde{S}_k > 0, \\
\left(T_{\text{eff}}^{(k-1)},\ \tilde{S}_k\right), & \text{trong các trường hợp còn lại.}
\end{cases}
\tag{7}
$$

**Mệnh đề 6.1** (Khử sai số cộng thừa theo ngưỡng rảnh). Giả sử người dùng ngừng thao tác tại thời điểm $\tau_0 \in (t_{k_0-1}, t_{k_0}]$ trong trạng thái đang tính giờ, không có thao tác mới suốt khoảng thời gian $D \ge \theta$, bước lấy mẫu thỏa $t_k - t_{k-1} \le 2\Delta_{\text{poll}}$, và giá trị cảm biến thỏa $\text{idle}_k = t_k - \tau_0$ với mọi $k \in \{k_0, \dots, k_m\}$, trong đó $k_m$ là chỉ số đầu tiên thỏa $\text{idle}_{k_m} \ge \theta$. Khi đó, phép hoàn trả tại bước $k_m$ theo Phương trình (7) loại bỏ toàn bộ phần thời gian rảnh đã tạm cộng trong $[\tau_0, t_{k_m-1}]$, nên đóng góp ròng của quãng không thao tác lên $T_{\text{eff}}$ bằng $0$.

**Chứng minh.** Ta tính trực tiếp tổng tích lũy của $S_{\text{prov}}$ trên các bước $k = k_0, \dots, k_m$. Do không có thao tác mới sau $\tau_0$, dãy $\text{idle}_k = t_k - \tau_0$ tăng ngặt với $k \ge k_0$. Tại bước $k_0$, ta có $c_{k_0} = \delta_{k_0} = t_{k_0} - t_{k_0-1} \ge t_{k_0} - \tau_0 = \text{idle}_{k_0}$, suy ra $\min(c_{k_0}, \text{idle}_{k_0}) = t_{k_0} - \tau_0$. Như vậy, phần thời gian còn thao tác $(\tau_0 - t_{k_0-1})$ được giữ lại trong $T_{\text{eff}}$, còn đúng phần thời gian rảnh $(t_{k_0} - \tau_0)$ được đưa vào $S_{\text{prov}}^{(k_0)}$. Với mọi bước $k \in \{k_0 + 1, \dots, k_m - 1\}$, do $\tau_0 \le t_{k-1}$ nên $\text{idle}_k = t_k - \tau_0 \ge t_k - t_{k-1} = \delta_k = c_k$, dẫn đến $\min(c_k, \text{idle}_k) = \delta_k$. Cộng dồn theo từng bước thu được:

$$
S_{\text{prov}}^{(k_m-1)} = (t_{k_0} - \tau_0) + \sum_{k = k_0 + 1}^{k_m - 1} \delta_k = t_{k_m - 1} - \tau_0.
$$

Lượng này bằng đúng tổng thời gian rảnh đã tạm cộng vào $T_{\text{eff}}$ trong nửa khoảng $[\tau_0, t_{k_m-1}]$. Đến bước $k_m$, điều kiện $\text{idle}_{k_m} \ge \theta$ kéo theo $I_{k_m} = 0$ từ Phương trình (6), tức $c_{k_m} = 0$. Theo nhánh thứ hai của Phương trình (7), hệ thống trừ đúng $S_{\text{prov}}^{(k_m-1)}$ khỏi $T_{\text{eff}}^{(k_m-1)}$ và đặt lại $S_{\text{prov}}^{(k_m)} = 0$, triệt tiêu hoàn toàn phần thời gian rảnh đã tạm tính. Sai số còn lại trong thực tế chỉ xuất phát từ lượng tử hóa theo phút nguyên và biên lấy mẫu $15\text{s}$ từ khay hệ thống, nằm trong khoảng đo thực nghiệm từ $0$ đến $-30\text{s/giờ}$ và thỏa mãn $|\epsilon| \le 30\text{s/giờ}$.

**Định nghĩa 6.2** (Máy trạng thái khóa theo tập lý do). Trạng thái khóa của thiết bị (`lock_state.py`) được biểu diễn bởi tập lý do đang kích hoạt $R \subseteq \{\texttt{quota}, \texttt{schedule}, \texttt{remote}, \texttt{fail\_closed}\}$ với bất biến:

$$
\text{Locked}(R) \iff R \neq \emptyset. \tag{8}
$$

Từ Phương trình (8), việc gỡ bỏ một lý do $r \in R$ chỉ mở khóa thiết bị khi và chỉ khi $R \setminus \{r\} = \emptyset$, ngăn chặn xung đột giữa các nguồn khóa độc lập.

![Hình 6.1: Máy trạng thái hữu hạn điều khiển trạng thái khóa máy theo tập lý do R.](assets/fig6_1_lock_fsm.png)

Bên cạnh hai mô hình trên, hệ thống triển khai lịch $7 \times 48$ (`schedule.py`, 336 khung 30 phút, tra cứu $O(1)$) hỗ trợ hạn mức riêng cho ngày thường/cuối tuần và khung giờ ngủ qua nửa đêm; ngân sách nhóm (`category_budgets`, `quota_exempt_categories`) tách hạn mức trò chơi và miễn trừ ứng dụng học tập; cảnh báo các mốc 10, 5 và 1 phút theo cơ chế gộp ngưỡng nhỏ nhất; cùng nhiệm vụ thưởng giờ (`task_service.py`) vận hành theo máy trạng thái $\texttt{open} \to \texttt{submitted} \to \texttt{done}\ (+\text{reward\_minutes})$.

### 6.2. Kiểm soát ứng dụng, DNS Proxy và chặn tức thì trang đang mở {#sec-app-dns-enforcement}

- Kiểm soát ứng dụng (`app_controller.py`, chu kỳ quét $2\text{s}$): áp dụng 4 lớp gồm tên trong `blocked_apps`, mã băm SHA-256 trong `blocked_app_hashes` (dùng bộ đệm `(path, mtime, size)` chống đổi tên tệp), hạn mức theo nhóm và chế độ Allowlist ghim SHA-256. Cơ chế tách bạch chặn cứng (ứng dụng cấm đích danh bị đóng trực tiếp) và chặn mềm (khi khóa máy hoặc bật Allowlist chỉ đóng ứng dụng có cửa sổ, bảo vệ `%SystemRoot%`, tiến trình `SYSTEM`, trình điều khiển, Unikey, WebView2 và máy chủ thử nghiệm). Các tiến trình hệ thống như `svchost` hoặc `explorer` chỉ được miễn trừ khi nằm trong thư mục bảo vệ (`test_allowlist_paths.py`).
- DNS Proxy và chặn tức thì (`dns_proxy.py`, `conn_reset.py`, `browser_policy.py`): bộ phân loại gồm 266 mục (`classification.py`: 208 tên miền thuộc 6 nhóm, 46 ứng dụng và 12 điểm cuối DoH; cấu hình mặc định nhóm 6-11 tuổi chặn `social` và `inappropriate`). Ở bản cài đặt, OGK ghi khóa Registry Edge/Chrome `QuicAllowed=0`, `DnsOverHttpsMode=off` (tự hoàn trả khi dừng hoặc gỡ), ép $\text{TTL} \le 60\text{s}$ và lưu ánh xạ tên miền sang địa chỉ IP trong RAM 15 phút. Ngay khi thêm luật chặn hoặc khóa máy, `conn_reset.py` chạy `ipconfig /flushdns` và gọi `SetTcpEntry(MIB_TCP_STATE_DELETE_TCB)` ngắt tức thì các kết nối TCP cổng 80/443 tới IP bị chặn. Với HTTP, `BlockPageServer` (`127.0.0.2:80`) trả về trang giải thích có thoát ký tự HTML và không ghi URL. Thành phần `dns_setup.py` tự động sao lưu và khôi phục cấu hình DNS gốc.

![Hình 6.2: Lưu đồ pipeline quyết định 9 bước theo thứ tự ưu tiên của DNS Proxy cục bộ.](assets/fig6_2_dns_pipeline.png)

### 6.3. Báo cáo trực quan và giao tiếp hai chiều {#sec-reporting-interaction}

Giao diện quản trị web đáp ứng mô hình $1\text{ phụ huynh} : n\text{ trẻ} : m\text{ thiết bị}$, không phụ thuộc CDN ngoài và tương thích màn hình điện thoại, hiển thị biểu đồ SVG 7 ngày, 10 ứng dụng và tên miền dùng nhiều nhất, lưới lịch $7 \times 48$ kéo thả, danh sách duyệt yêu cầu và nhật ký sai khác từ cũ sang mới. Trẻ xem cùng nguồn dữ liệu qua `/me` (`child_view`) và khay 6 tab (*Bây giờ*, *Nhiệm vụ*, *Hôm nay*, *7 ngày qua*, *Bố mẹ đã thay đổi gì*, *Phần mềm này làm gì?*). Màn hình khóa `LockOverlay` lấy lại tiêu điểm mỗi $0{,}7\text{s}$ nhưng luôn nhường cho công cụ trợ năng, UAC và trình duyệt mở `111.vn` hoặc `/me`.

## Chương 7: Phân tích bảo mật và phòng thủ chống vượt rào {#sec-security}

### 7.1. Kiến trúc phòng thủ theo chiều sâu {#sec-defense-in-depth}

OGK triển khai phòng thủ xuyên suốt 4 tầng:

1. Tầng xác thực và phiên: băm mật khẩu bằng `scrypt` với độ dài tối thiểu $10$ ký tự, khóa tạm thời 15 phút sau 5 lần đăng nhập sai, TOTP RFC 6238 chống phát lại kèm khôi phục cục bộ (`account_recovery.py`), phiên lưu phía máy chủ với thuộc tính cookie `HttpOnly`/`SameSite=Lax`/`Secure` và CSRF, phân quyền RBAC chống IDOR ở tầng SQL, giới hạn tốc độ bằng `slowapi` và cờ `OGK_REGISTER_LOCAL_ONLY`.
2. Tầng truyền tải: cưỡng chế TLS $\ge 1.2$ trong môi trường vận hành, chốt chứng chỉ SHA-256 và các tiêu đề bảo mật HSTS, `X-Frame-Options: DENY`.
3. Tầng lưu trữ: mã hóa cột bằng AES-256-GCM, ký chính sách HMAC-SHA256 bằng khóa riêng từng máy và nạp khóa qua biến môi trường hoặc DPAPI, không gắn cứng trong mã nguồn.
4. Tầng hệ điều hành: phân tách đặc quyền `LocalSystem` và `Standard User`, thiết lập ACL bằng `icacls`, cảnh báo `child_account_admin` khi trẻ dùng tài khoản quản trị và không hỗ trợ chế độ chạy ẩn.

### 7.2. Mô hình hóa mối đe dọa theo chuẩn STRIDE {#sec-stride-model}

*Bảng 7.1: Phân tích mối đe dọa theo 6 nhóm STRIDE và biện pháp phòng thủ tương ứng.*

| STRIDE | Kịch bản tấn công hoặc vượt rào | Biện pháp phòng thủ và giảm thiểu | Kiểm chứng tự động |
|---|---|---|---|
| S - Giả mạo | Giả mạo `POST /activity` bằng `local_token.txt`; MITM trong LAN; đổi tên trò chơi thành `winword.exe`/`svchost.exe`; dò mật khẩu | Xác thực PID khay qua bảng TCP đúng `Program Files\OGK\OGK.exe --tray`; TLS $\ge 1.2$ kèm `--pin`; chặn SHA-256 và kiểm đường dẫn `%SystemRoot%`; `scrypt` kèm khóa tạm thời (`423`) | `test_tray_identity.py`, `test_tls_config.py`, `test_allowlist_paths.py` |
| T - Sửa đổi | Sửa `local_cache.db`; đổi múi giờ hoặc lùi đồng hồ Windows; khởi động lại Agent giữa đếm ngược khóa | Kiểm chứng HMAC-SHA256 (sai chuyển sang `fail-closed`); đồng hồ Cristian ghi nhận `clock_tamper`; lưu bền đếm ngược nên khởi động lại sẽ khóa ngay | `test_f4_policy_integrity.py`, `test_trusted_clock.py`, `test_remote_lock.py` |
| R - Chối bỏ | Phát lại mã TOTP 2FA vừa thu được; phủ nhận lịch sử thay đổi luật | Lưu `totp_last_step` chặn phát lại; mọi thao tác ghi tạo `AuditLog` từ cũ sang mới hiển thị cho cả hai bên | `test_totp.py`, `test_ws_audit_security.py`, `test_parent_quit_totp_audit.py` |
| I - Rò rỉ thông tin | Tấn công IDOR giữa các gia đình; XSS đánh cắp phiên; lộ token WebSocket vào nhật ký | Kiểm tra quyền sở hữu ngay trong truy vấn SQL (`permissions.py`); cookie `HttpOnly`; AES-256-GCM; WebSocket truyền token qua header | `test_f5_security.py`, `test_ws_audit_security.py` |
| D - Từ chối dịch vụ | Chiếm cổng loopback bằng `SO_REUSEADDR`; gửi ồ ạt yêu cầu API | `ExclusiveHTTPServer` bật `SO_EXCLUSIVEADDRUSE`; giới hạn tốc độ phân tầng theo `device_id` và IP (`429`) | `test_block_page.py`, `test_rate_limit_keys.py` |
| E - Leo thang và vượt rào | Dùng DoH/QUIC, giữ tab mở, tắt khay, ngắt mạng dài ngày hoặc dùng tài khoản Admin | Tắt DoH/QUIC và ngắt TCP (`SetTcpEntry`); watchdog mở lại khay $\le 3$ lần; ngoại tuyến quá 7 ngày chuyển `fail-closed`; cảnh báo `child_account_admin` và ACL | `test_block_takes_effect_now.py`, `test_tray_watchdog.py`, `test_offline_fail_closed.py` |

## Chương 8: Đóng gói sản phẩm, phân tích hiệu năng và triển khai {#sec-deployment}

### 8.1. Phân tích độ phức tạp thuật toán và chi phí tài nguyên {#sec-complexity-analysis}

*Bảng 8.1: Độ phức tạp và chi phí vận hành của các thành phần định kỳ.*

| Thành phần | Chu kỳ | Độ phức tạp | Tối ưu hóa và chi phí ước tính |
|---|---|---|---|
| Lịch $7 \times 48$ / DNS Proxy | $5\text{s}$ / Theo truy vấn | $O(1)$ / $O(L)$ với $L \le 5$ nhãn | Mảng bit $336\text{ byte}$; bảng băm hậu tố đạt độ trễ cục bộ $< 1\text{ ms}$ |
| Quét và băm tiến trình | $2\text{s}$ | $O(P)$ với $P$ là số tiến trình | Bộ đệm SHA-256 theo `(path, mtime, size)` đạt $O(1)$ khấu hao |
| Lưu lượng mạng LAN | $60\text{s}$ / $30\text{s}$ | Tuyến tính theo số sự kiện mới | Heartbeat $\approx 48\text{ KB/giờ}$; tổng lưu lượng $< 150\text{ KB/giờ/thiết bị}$ |

### 8.2. Đóng gói bộ đôi sản phẩm Windows và triển khai thực tế {#sec-packaging-deployment}

Quy trình `packaging/build_windows.ps1` kết hợp PyInstaller (`onedir`) và Inno Setup 6.3 (`lzma2/max`) tạo hai bộ cài độc lập không yêu cầu cài sẵn Python:

- Máy phụ huynh (`OGK-PhuHuynh-Setup-1.0.0.exe`, `parent_app/`): chạy OGK-Server trên một vòng lặp sự kiện với hai cổng gồm `https://0.0.0.0:8000` (TLS $\ge 1.2$ cho mạng LAN, chứng chỉ thời hạn 10 năm) và `http://127.0.0.1:8765` (chỉ loopback cho cửa sổ ứng dụng phụ huynh), bật `OGK_REGISTER_LOCAL_ONLY=true`. Khay hệ thống màu xanh lá thông báo thời gian thực khi trẻ gửi yêu cầu (`parent_notify.py`), tích hợp cửa sổ Ghép máy của con và khôi phục TOTP cục bộ. Trên Linux/Ubuntu, máy chủ chạy trực tiếp bằng Python qua lệnh `python scripts/gen_cert.py --host <IP_LAN>` rồi `OGK_ENV=production OGK_USE_HTTPS=true OGK_SERVER_HOST=0.0.0.0 python -m server.main`, sử dụng kho bí mật dự phòng cấp quyền `chmod 600`.
- Máy của trẻ (`OGK-Setup-1.0.0.exe`): gồm `OGK.exe` (`--service`, `--tray`, `--install`, `--cleanup`, `--selftest`) và `OGK-GhepDoi.exe`. Thành phần `installer.py` cấu hình ACL `icacls` trên `C:\ProgramData\OGK` và đăng ký dịch vụ `OGKAgent` tự phục hồi sau $5\text{s}/10\text{s}/30\text{s}$; `uninstaller.py` bảo đảm gỡ cài đặt sạch qua mục Settings đến Apps kèm hoàn trả DNS và chính sách Edge/Chrome. Hệ thống khuyến nghị cấp tài khoản Windows Standard cho trẻ.

## Chương 9: Thực nghiệm, đánh giá định lượng và sửa lỗi hồi quy {#sec-evaluation}

### 9.1. Phương pháp luận và đánh giá định lượng bộ lọc web {#sec-web-filter-evaluation}

Hệ thống được kiểm thử cô lập trên 4 tầng sử dụng cơ sở dữ liệu và khóa tạm:

1. Kiểm thử đơn vị và tích hợp tự động bằng `pytest` cho cả Agent, máy chủ và ứng dụng phụ huynh.
2. Kiểm thử E2E thực nghiệm với Uvicorn, WebSocket, HTTPS tự ký, tiến trình mồi trong sandbox và DNS cổng phụ.
3. Phân tích tĩnh và định chuẩn bộ lọc bằng `ruff check . && ruff format --check .`, `node --check` và `scripts/eval_f2.py`.
4. Kiểm thử bản dựng đóng gói (`OGK.exe --selftest`, `t_frozen.py`, `test_uninstall_always_possible.py`) cùng kịch bản cài đặt thủ công trên máy ảo Windows.

Thực thi `scripts/eval_f2.py` trên tập dữ liệu chuẩn gồm 70 tên miền (50 tên miền cần chặn và 20 tên miền giáo dục, không chứa tên miền người lớn thực) cho ma trận nhầm lẫn sau:

*Bảng 9.1: Ma trận nhầm lẫn của bộ lọc tên miền với $N = 70$.*

| Thực tế / Dự đoán của OGK | Chặn | Cho phép | Tổng |
|---|---:|---:|---:|
| Cần chặn | $TP = 48$ | $FN = 2$ (`mastodon.social`, `www.kik.com`) | 50 |
| Giáo dục | $FP = 0$ | $TN = 20$ | 20 |

Các chỉ số đánh giá định lượng thu được từ Bảng 9.1 là:

$$
\begin{aligned}
\text{Accuracy} &= \frac{48 + 20}{70} = 97{,}14\%, \\
\text{Precision} &= \frac{48}{48 + 0} = 100{,}00\%, \\
\text{Recall} &= \frac{48}{48 + 2} = 96{,}00\%,
\end{aligned}
\tag{9}
$$

$$
F_1\text{-Score} = \frac{2 \times 1{,}00 \times 0{,}96}{1{,}00 + 0{,}96} = 97{,}96\%, \qquad \text{FPR} = \frac{0}{20} = 0{,}00\%. \tag{10}
$$

Hai mẫu $FN$ là các mạng xã hội ít phổ biến được chủ đích đưa vào tập kiểm thử. Giá trị $\text{Precision} = 100{,}00\%$ và $\text{FPR} = 0{,}00\%$ xác nhận bộ lọc không chặn nhầm tên miền giáo dục, đồng thời $\text{Recall} = 96{,}00\%$ vượt ngưỡng yêu cầu ($\ge 95\%$).

### 9.2. Kết quả nghiệm thu E2E và các lỗi thực tế đã khắc phục {#sec-e2e-regressions}

*Bảng 9.2: Kết quả đo đạc nghiệm thu toàn hệ thống đối chiếu tiêu chuẩn đề bài.*

| Hạng mục | Yêu cầu chuẩn | Kết quả đo thực tế | Đánh giá |
|---|---|---|---|
| Thời gian, lịch và sai số | Khóa đúng hạn $+ 60\text{s}$; lịch $\le 5\text{s}$; sai số $\le \pm 30\text{s/giờ}$ | Hết hạn mức $178\text{s}$, khóa ở $239\text{s}$ ($+60\text{s}$); lịch $0{,}11\text{s}$; sai số $0$ đến $-30\text{s/giờ}$ | Đạt |
| Lệnh thời gian thực và bảo mật | Lệnh $< 5\text{s}$; $100\%$ CSRF; $0$ IDOR; đủ nhật ký kiểm toán | Cộng giờ $0{,}13\text{s}$, khóa/mở $< 1\text{s}$; CSRF 19/19 (`403`); IDOR $0$; Audit 10/10 | Đạt |
| Giao diện và đóng gói sản phẩm | Ghép đôi, `OGK.exe`, gỡ cài đặt, ứng dụng phụ huynh | `enroll_gui` 16/16, `OGK.exe` 12/12, vượt qua toàn bộ bộ kiểm thử tự động | Đạt |

*Bảng 9.3: Các nhóm lỗi thực tế trọng tâm phát hiện trong kiểm thử sản phẩm và giải pháp hồi quy.*

| Nhóm lỗi | Hiện tượng phát hiện | Giải pháp kỹ thuật và kiểm thử hồi quy |
|---|---|---|
| Sai số bộ đếm thời gian | Tạm tính 5 phút rảnh đầu gây sai số $+280\text{s/giờ}$ | Hoàn trả $S_{\text{prov}}$ theo Phương trình (7) đưa sai số về $0$ đến $-30\text{s/giờ}$ (`test_screentime_f1.py`) |
| Tối thiểu hóa dữ liệu | Báo chặn nhầm làm lộ URL (`?token=`) vào `context`/`subject`; còn dư cột `children.notes` | Chuẩn hóa hostname và `eTLD+1`, cắt `?`, `#`, `user@`; loại bỏ cột `notes` (`test_request_context_privacy.py`) |
| An toàn khóa máy và chặn web tức thì | Khóa máy đóng nhầm trình điều khiển, Unikey, WebView2, máy chủ thử nghiệm; tab YouTube đang mở giữ kết nối TCP/QUIC | Tách chặn mềm chỉ đóng ứng dụng có cửa sổ và bảo vệ `%SystemRoot%` cùng máy chủ cục bộ; bổ sung `conn_reset.py` (`SetTcpEntry`) và `browser_policy.py` tắt QUIC/DoH (`test_lock_soft_kill.py`, `test_block_takes_effect_now.py`) |
| Tái ghép đôi, logic khóa và giao diện khay | Ghép lại tạo trùng thiết bị thứ hai; mở khóa xóa hạn mức ngày; phát đồng thời 3 cảnh báo; `Alt+Tab` thoát màn khóa; tab khay bị che | Tái sử dụng thiết bị theo `fingerprint`; chỉ miễn hạn mức khi đang khóa vì `quota`/`schedule`; gộp ngưỡng cảnh báo; lấy tiêu điểm mỗi $0{,}7\text{s}$; tách tab Nhiệm vụ có thanh cuộn (`test_reenroll_same_machine.py`, `test_bugfix_regressions.py`, `test_tray_tasks_tab.py`) |

## Chương 10: Kết luận, hạn chế và hướng nghiên cứu tiếp theo {#sec-conclusion}

### 10.1. Tổng kết kết quả đạt được {#sec-summary}

Đồ án hoàn thiện OGK Parental Control phiên bản `1.0.0`, đáp ứng các yêu cầu về quản lý thời gian sử dụng, lọc ứng dụng và web, minh bạch hai chiều, bảo vệ quyền riêng tư, điều khiển từ xa và bảo mật nhiều lớp gồm ngân sách nhóm, nhiệm vụ thưởng giờ, Allowlist ghim SHA-256, chặn tức thì kết nối đang mở và xác thực hai yếu tố TOTP RFC 6238, cùng hai bộ cài độc lập `OGK-PhuHuynh-Setup-1.0.0.exe` và `OGK-Setup-1.0.0.exe`.

### 10.2. Hạn chế kỹ thuật còn tồn tại và hướng phát triển {#sec-limitations-future}

*Bảng 10.1: Các hạn chế đã nhận diện và hướng cải tiến tiếp theo.*

| Lĩnh vực | Hạn chế kỹ thuật | Hướng phát triển |
|---|---|---|
| Đặc quyền cục bộ | Tài khoản Windows `Administrator` vẫn tự đổi được DNS hoặc dừng dịch vụ | Khuyến nghị tài khoản `Standard` kết hợp cảnh báo `child_account_admin`; bổ sung luật Windows Firewall chặn cổng 53 ra ngoài trừ `127.0.0.1` |
| Lọc web và VPN | Lọc tầng DNS có thể bị vượt qua bằng VPN/proxy; trang chặn `127.0.0.2` chỉ hiển thị với HTTP | Chặn danh sách ứng dụng và tên miền VPN; giữ nguyên nguyên tắc không MITM HTTPS để bảo toàn quyền riêng tư |
| Ngân sách và mã hóa | Ngân sách nhóm mới tính theo ứng dụng; SQLite mã hóa mức cột; chứng chỉ tự ký chốt `--pin` thủ công | Bổ sung bộ đếm ngân sách theo nhóm tên miền; tích hợp `SQLCipher` và hạ tầng CA nội bộ hoặc Let's Encrypt |
| Đa nền tảng | OGK-Agent hiện hỗ trợ Windows 10 và Windows 11 | Mở rộng Agent sang Linux dùng `systemd` với `nftables` và macOS dùng `NetworkExtension` |

## Tài liệu tham khảo {#sec-references}

[1] P. Mockapetris, *"Domain Names - Implementation and Specification,"* IETF RFC 1035, Nov. 1987.

[2] H. Krawczyk, M. Bellare, and R. Canetti, *"HMAC: Keyed-Hashing for Message Authentication,"* IETF RFC 2104, Feb. 1997.

[3] D. Eastlake and A. Panitz, *"Reserved Top Level DNS Names,"* IETF RFC 2606, Jun. 1999.

[4] D. M'Raihi et al., *"HOTP: An HMAC-Based One-Time Password Algorithm,"* IETF RFC 4226, Dec. 2005.

[5] T. Dierks and E. Rescorla, *"The Transport Layer Security (TLS) Protocol Version 1.2,"* IETF RFC 5246, Aug. 2008.

[6] E. Rescorla, *"The Transport Layer Security (TLS) Protocol Version 1.3,"* IETF RFC 8446, Aug. 2018.

[7] D. M'Raihi et al., *"TOTP: Time-Based One-Time Password Algorithm,"* IETF RFC 6238, May 2011.

[8] I. Fette and A. Melnikov, *"The WebSocket Protocol,"* IETF RFC 6455, Dec. 2011.

[9] M. Jones, J. Bradley, and N. Sakimura, *"JSON Web Token (JWT),"* IETF RFC 7519, May 2015.

[10] C. Percival and S. Josefsson, *"The scrypt Password-Based Key Derivation Function,"* IETF RFC 7914, Aug. 2016.

[11] P. Hoffman and P. McManus, *"DNS Queries over HTTPS (DoH),"* IETF RFC 8484, Oct. 2018.

[12] F. Cristian, *"Probabilistic clock synchronization,"* *Distributed Computing*, vol. 3, no. 3, pp. 146-158, Sep. 1989.

[13] Chính phủ CHXHCN Việt Nam, *Nghị định 13/2023/NĐ-CP về Bảo vệ dữ liệu cá nhân*, 17/04/2023 (Điều 9, 20).

[14] Quốc hội CHXHCN Việt Nam, *Luật Trẻ em số 102/2016/QH13*, 05/04/2016 (Điều 21, 33).

[15] Quốc hội CHXHCN Việt Nam, *Luật An ninh mạng số 24/2018/QH14*, 12/06/2018.

[16] M. Dworkin, *"Recommendation for Block Cipher Modes of Operation: GCM and GMAC,"* NIST SP 800-38D, Nov. 2007.

## Phụ lục A: Tổng hợp biện luận các quyết định thiết kế {#sec-appendix-design}

*Bảng A.1: Các đánh đổi kiến trúc trọng tâm phục vụ vấn đáp đồ án.*

| Quyết định thiết kế | Phương án thay thế bị bác bỏ | Biện luận kỹ thuật |
|---|---|---|
| Fail-Closed sau 7 ngày | Fail-Open sau $N$ ngày | Fail-Open dễ bị vượt rào bằng cách ngắt mạng $N$ ngày; Fail-Closed vẫn giữ số khẩn cấp 111 và `.edu.vn`, tự mở khi trực tuyến |
| Phiên phía máy chủ và CSRF | Lưu JWT trong `localStorage` | Cookie `HttpOnly` tránh đánh cắp qua XSS; đăng xuất thu hồi phiên tức thì tại máy chủ |
| Không MITM HTTPS, bù bằng ngắt TCP | Cài đặt Root CA giải mã TLS | Tránh xâm phạm quyền riêng tư và rủi ro bảo mật Root CA; kết hợp `SetTcpEntry` và tắt QUIC chặn ngay tab đang mở kèm thông báo khay |
| Xác thực PID khay và đồng hồ Cristian | Chỉ dùng token cục bộ và giờ Windows | Ngăn kịch bản đọc `local_token.txt` giả mạo khay; đồng hồ máy chủ kết hợp múi giờ gia đình vô hiệu hóa đổi múi giờ trên tài khoản Standard |

## Phụ lục B: Kịch bản Demo thực nghiệm {#sec-appendix-demo}

1. Máy phụ huynh HTTPS và 2FA (2 phút): chạy OGK Phụ huynh (`OGK-PhuHuynh-Setup` hoặc máy chủ Ubuntu HTTPS), đăng ký tài khoản phụ huynh, bật TOTP 2FA và mở Dashboard trên điện thoại trong mạng LAN.
2. Ghép đôi qua giao diện đồ họa (2 phút): tạo hồ sơ trẻ 9 tuổi áp dụng luật nhóm 6-11, sinh mã 8 ký tự kèm sao chép URL và SHA-256 từ cửa sổ Ghép máy của con; trên Windows máy trẻ mở `OGK-GhepDoi.exe`, xác nhận đồng ý và bắt đầu bảo vệ để kiểm chứng biểu tượng khay cùng thông báo khởi động.
3. Lọc ứng dụng và web tức thì (3 phút): chạy ứng dụng cấm và bản sao đổi tên để kiểm chứng chặn SHA-256 kèm thông báo giải thích; thêm tên miền đang mở vào danh sách chặn để kiểm chứng ngắt kết nối tức thì (`conn_reset`), trang HTTP hiển thị `127.0.0.2`, tên miền `.edu.vn` và `111.vn` truy cập bình thường và bản ghi CNAME SafeSearch có hiệu lực.
4. Lệnh khẩn, nhiệm vụ và chống chỉnh giờ (3 phút): nhấn Khóa máy để đo độ trễ dưới $1\text{s}$ và kiểm tra danh sách số khẩn cấp 111/113/114/115; trẻ gửi yêu cầu xin thêm giờ hoặc báo xong nhiệm vụ để khay phụ huynh nhận thông báo tức thì và duyệt mở khóa; thay đổi múi giờ hoặc lùi đồng hồ để xác minh hạn mức không đặt lại và hệ thống ghi nhận `clock_tamper`.
5. Minh bạch hai chiều và xóa dữ liệu (2 phút): mở `/me` (`child_view`) và khay 6 tab để đối chiếu biểu đồ SVG cùng nhật ký sai khác từ cũ sang mới (ẩn địa chỉ IP); nhấn *"Xóa toàn bộ dữ liệu của con tôi"* để kiểm chứng xóa sạch lịch sử ở cả máy chủ và Agent.
