# Hướng dẫn cài đặt và triển khai {#sec-installation-guide}

> Trước khi triển khai, cần đọc [LEGAL_USE.md](LEGAL_USE.md). Phần mềm chỉ được cài đặt trên máy tính của trẻ thuộc quyền giám hộ hợp pháp và phải thông báo công khai cho trẻ về sự hiện diện cũng như phạm vi hoạt động.

## 1. Yêu cầu hệ thống {#sec-system-requirements}

| Vai trò thiết bị | Yêu cầu tối thiểu |
|---|---|
| Máy phụ huynh | Windows 10 hoặc 11 bản 64-bit khi dùng bộ cài `OGK-PhuHuynh-Setup-1.0.0.exe` (không cần Python); hoặc Windows, macOS, Linux có Python 3.11 trở lên khi chạy từ mã nguồn |
| Máy của trẻ | Windows 10 hoặc 11 bản 64-bit; bộ cài `OGK-Setup-1.0.0.exe` (không cần Python); quyền quản trị Windows lúc cài đặt |
| Hạ tầng mạng | Hai thiết bị nằm trong cùng mạng nội bộ và cho phép lưu lượng TCP cổng 8000 tới máy chủ (bộ cài OGK Phụ huynh tự cấu hình tường lửa) |

Yêu cầu phân quyền: tạo tài khoản Windows loại Standard cho trẻ thay vì tài khoản Administrator. Nếu trẻ nắm quyền quản trị hệ điều hành, trẻ có thể trực tiếp dừng dịch vụ hoặc thay đổi cấu hình DNS.

## 2. Triển khai máy chủ trên máy phụ huynh {#sec-parent-server-setup}

### 2.1 Triển khai bằng bộ cài OGK Phụ huynh trên Windows {#sec-parent-installer}

Bộ cài `OGK-PhuHuynh-Setup-1.0.0.exe` đóng gói trọn bộ máy chủ FastAPI, chứng chỉ TLS tự sinh, biểu tượng khay và cửa sổ bảng điều khiển.

1. Nếu máy đang chạy máy chủ phát triển ở cổng 8000, hãy dừng tiến trình đó trước.
2. Chạy `OGK-PhuHuynh-Setup-1.0.0.exe` với quyền quản trị. Trình cài đặt sẽ sao chép ứng dụng vào `C:\Program Files\OGK Phu huynh`, tạo luật tường lửa cho `OGK-PhuHuynh.exe` trên TCP cổng 8000 giới hạn trong mạng con cục bộ (`remoteip=localsubnet`), thiết lập tự khởi động theo tài khoản phụ huynh và tạo lối tắt mở cùng lối tắt tắt hẳn trong Start Menu.
3. Khi ứng dụng khởi chạy lần đầu, biểu tượng chiếc khiên xanh lá xuất hiện trên khay hệ thống kèm cửa sổ Đăng ký. Phụ huynh tạo tài khoản, xác nhận điều kiện giám hộ và thêm hồ sơ của trẻ.
4. Chọn mục Ghép máy của con từ menu khay hoặc bấm Tạo mã ghép đôi máy mới trên trang hồ sơ trẻ để sao chép ba thông tin: địa chỉ máy chủ dạng `https://<IP_LAN>:8000`, mã ghép đôi 8 ký tự và dấu vân tay chứng chỉ SHA-256.

Cơ chế vận hành của ứng dụng OGK Phụ huynh:

| Thành phần | Mô tả vận hành |
|---|---|
| Cổng mạng nội bộ | Lắng nghe `https://0.0.0.0:8000` với TLS 1.2 trở lên; chứng chỉ tự ký được sinh một lần có thời hạn 10 năm |
| Cửa sổ cục bộ | Mở Edge ở chế độ ứng dụng trỏ tới `http://127.0.0.1:8765` (chỉ loopback nên không đi qua mạng và không hiện cảnh báo chứng chỉ) |
| Thư mục dữ liệu | Lưu tại `%LOCALAPPDATA%\OGK-PhuHuynh\` gồm cơ sở dữ liệu `ogk.db`, thư mục `certs\`, kho khóa `secrets\` bọc DPAPI và nhật ký `logs\server.log` |
| Giới hạn đăng ký | Chỉ chấp nhận đăng ký tài khoản phụ huynh từ chính máy chủ (`OGK_REGISTER_LOCAL_ONLY=true`) |
| Đóng cửa sổ và tắt hẳn | Đóng cửa sổ chỉ ẩn giao diện, máy chủ vẫn tiếp tục phục vụ máy con. Muốn dừng hẳn máy chủ, chọn Tắt OGK Phụ huynh từ menu khay hoặc Start Menu |

Lưu ý vận hành:

- Nên cấu hình cấp phát IP cố định trên router cho máy phụ huynh. Ứng dụng tự kiểm tra địa chỉ IP mỗi 60 giây và phát thông báo nếu IP thay đổi.
- Không tạo lại chứng chỉ TLS sau khi đã ghép máy vì máy con chốt theo dấu vân tay SHA-256. Khi gỡ và cài lại ứng dụng, thư mục dữ liệu và chứng chỉ cũ vẫn được giữ nguyên.
- Khuyến nghị bật xác thực hai lớp TOTP trong mục Bảo mật tài khoản trên trang chủ. Nếu mất điện thoại chứa ứng dụng xác thực, phụ huynh chỉ có thể tắt hai lớp ngay trên máy cài OGK Phụ huynh thông qua menu khay hoặc kịch bản `python scripts/reset_totp.py <ten_dang_nhap>`; thao tác này được ghi nhận vào nhật ký kiểm toán.

### 2.2 Chạy máy chủ từ mã nguồn {#sec-server-from-source}

Phương thức này áp dụng cho môi trường phát triển hoặc máy chủ Linux, macOS.

1. Tạo môi trường ảo Python 3.11 trở lên và cài đặt gói từ [pyproject.toml](../pyproject.toml):

   ```bash
   python -m venv .venv
   # Linux/macOS: source .venv/bin/activate
   # Windows:     .venv\Scripts\activate
   pip install -e ".[dev]"
   ```

2. Khởi tạo cơ sở dữ liệu lần đầu (tùy chọn tạo kèm tài khoản mẫu với mật khẩu sinh ngẫu nhiên một lần):

   ```bash
   python -m server.db.init_db
   # hoặc bỏ qua dữ liệu mẫu:
   python -m server.db.init_db --no-demo
   ```

3. Tạo chứng chỉ TLS tự ký kèm danh sách tên thay thế SAN và ghi lại dấu vân tay SHA-256 in ra màn hình:

   ```bash
   python scripts/gen_cert.py --host 192.168.1.10
   ```

4. Khởi chạy máy chủ:

   ```powershell
   # Chế độ phát triển cục bộ
   python -m uvicorn server.main:app --reload

   # Chế độ phục vụ mạng nội bộ có HTTPS
   $env:OGK_ENV = "production"
   $env:OGK_USE_HTTPS = "true"
   $env:OGK_SERVER_HOST = "0.0.0.0"
   python -m server.main
   ```

Ở chế độ `OGK_ENV=production`, máy chủ từ chối khởi động nếu không bật `OGK_USE_HTTPS=true`, ngoại trừ hai trường hợp khai báo tường minh: `OGK_TLS_EXTERNAL=true` khi TLS kết thúc tại proxy ngược đứng trước, hoặc `OGK_ALLOW_INSECURE_HTTP=true` chỉ dùng trong phòng thí nghiệm. Các khóa bí mật `OGK_JWT_SECRET`, `OGK_DATA_KEY` và `OGK_POLICY_SIGNING_KEY` được đọc từ biến môi trường hoặc tệp `.env`; nếu chưa đặt, máy chủ tự sinh và lưu bọc DPAPI trong `.secrets/`.

## 3. Cài đặt và ghép đôi trên máy của trẻ {#sec-child-installation}

### 3.1 Cài đặt bộ cài OGK-Setup {#sec-child-installer}

1. Chạy tệp `OGK-Setup-1.0.0.exe` trên máy tính của trẻ và cấp quyền quản trị qua UAC.
2. Đọc kỹ màn hình điều kiện sử dụng nêu rõ phạm vi hoạt động của phần mềm và xác nhận đồng ý.
3. Hoàn tất cài đặt. Trình cài đặt sao chép chương trình vào `C:\Program Files\OGK`, tạo thư mục dữ liệu `C:\ProgramData\OGK` với ACL chỉ cho phép `SYSTEM` và `Administrators` ghi (người dùng tiêu chuẩn chỉ đọc tệp `local_token.txt`), đăng ký dịch vụ Windows `OGKAgent` chạy tự động kèm cơ chế khôi phục sau 5, 10 và 30 giây, cấu hình tự chạy biểu tượng khay cho mọi tài khoản đăng nhập và tạo lối tắt Ghép đôi OGK.

Khi cài đè phiên bản mới lên máy đã ghép đôi, trình cài đặt tự động dừng dịch vụ cũ và giữ nguyên thông tin ghép đôi hiện có.

### 3.2 Ghép đôi thiết bị {#sec-device-enrollment}

1. Mở ứng dụng Ghép đôi OGK từ Start Menu (nếu đang ở tài khoản Standard, Windows yêu cầu mật khẩu quản trị).
2. Nhập địa chỉ máy chủ, mã ghép đôi 8 ký tự và dấu vân tay chứng chỉ SHA-256 lấy từ máy phụ huynh. Dấu vân tay chỉ được phép để trống khi máy chủ chạy trên chính cùng một máy.
3. Chọn Kiểm tra kết nối để xác minh thông suốt, đọc điều kiện sử dụng và tích xác nhận vai trò giám hộ.
4. Chọn Ghép đôi rồi chọn Bắt đầu bảo vệ để khởi động dịch vụ cùng biểu tượng khay.

Agent từ chối ghép đôi qua giao thức `http://` tới địa chỉ khác loopback nhằm ngăn lộ token dạng rõ trên mạng nội bộ, trừ khi người thử nghiệm kích hoạt tùy chọn cho phép HTTP trong mục Nâng cao phục vụ phòng thí nghiệm.

### 3.3 Lọc web tự động và kiểm tra sau cài đặt {#sec-auto-dns-and-verify}

Khi dịch vụ `OGKAgent` chạy và chiếm được cổng 53, hệ thống tự động thực hiện các cấu hình sau:

- Lưu cấu hình DNS gốc của từng card mạng vào `C:\ProgramData\OGK\dns_backup.json` và chuyển DNS của mọi card mạng đang hoạt động về `127.0.0.1` và `::1`, lặp lại mỗi 60 giây cho card mạng mới kích hoạt.
- Áp dụng ba chính sách hệ thống cho Edge và Chrome (`QuicAllowed=0`, `DnsOverHttpsMode="off"`, `BuiltInDnsClientEnabled=1`) và sao lưu giá trị cũ vào `C:\ProgramData\OGK\browser_policy.json`.
- Khôi phục toàn bộ DNS gốc và chính sách trình duyệt khi dịch vụ dừng hoặc khi gỡ cài đặt.

Danh mục kiểm tra nhanh sau khi triển khai:

1. Mở `services.msc`, xác nhận dịch vụ `OGKAgent` ở trạng thái Running và kiểu khởi động Automatic.
2. Đăng nhập bằng tài khoản Standard của trẻ, xác nhận biểu tượng khay xuất hiện cùng thông báo khởi động và cửa sổ thông tin hiển thị đủ 6 tab.
3. Kiểm tra bảng điều khiển phụ huynh hiển thị thiết bị trực tuyến và thử lệnh khóa máy từ xa để xác nhận phản hồi trong vòng 5 giây.
4. Chạy `nslookup <ten_mien_bi_chan>` để xác nhận kết quả phân giải về `127.0.0.2` hoặc `0.0.0.0`.
5. Kiểm tra tệp nhật ký tại `C:\ProgramData\OGK\agent.log` và `%LOCALAPPDATA%\OGK\tray.log`.

## 4. Gỡ cài đặt {#sec-uninstallation}

### 4.1 Gỡ cài đặt trên máy của trẻ {#sec-uninstall-child}

Mở Settings, chọn Apps rồi chọn gỡ OGK. Trình gỡ sẽ dừng và xóa dịch vụ `OGKAgent`, tắt biểu tượng khay, khôi phục máy chủ DNS gốc theo `dns_backup.json`, khôi phục ba chính sách Edge và Chrome về trạng thái trước khi cài, đồng thời hỏi có xóa thư mục `C:\ProgramData\OGK` hay không. Sau khi gỡ trên máy trẻ, phụ huynh chọn nút Gỡ thiết bị trên bảng điều khiển để thu hồi hoàn toàn token.

Nếu cần gỡ cài đặt khi máy đang bị khóa do giờ ngủ hoặc hết hạn mức, phụ huynh bấm nút Gỡ cài đặt OGK ở cuối màn hình khóa và nhập mật khẩu quản trị Windows. Màn hình khóa tự thu nhỏ để trình gỡ thực thi bình thường.

### 4.2 Gỡ cài đặt trên máy phụ huynh {#sec-uninstall-parent}

Mở Settings, chọn Apps rồi gỡ OGK Phụ huynh. Trình gỡ sẽ dừng máy chủ, xóa luật tường lửa và xóa khóa tự khởi động trên mọi hồ sơ người dùng trỏ tới bản cài đặt này. Thư mục `%LOCALAPPDATA%\OGK-PhuHuynh` được giữ nguyên để không làm gián đoạn ghép đôi nếu cài lại; nếu muốn xóa vĩnh viễn, phụ huynh xóa thủ công thư mục đó.

## 5. Môi trường phát triển và biên dịch bộ cài {#sec-dev-and-build}

### 5.1 Chạy agent từ mã nguồn {#sec-agent-from-source}

```bash
python -m agent.enroll_gui
python -m agent.main --dev
# Hoặc ghép đôi qua dòng lệnh:
python -m agent.enroll --code <MA_GHEP_DOI> --server https://192.168.1.10:8000 --pin <SHA256>
```

Ở chế độ `--dev`, dữ liệu được lưu trong thư mục `agent/` và DNS hệ thống không bị thay đổi. Nếu không thể hiển thị biểu tượng khay, tiến trình kết thúc với mã thoát 2.

Các tệp kịch bản `.bat` cũ trong thư mục `scripts/` vẫn được giữ nguyên để tương thích nội bộ và tham chiếu tới tên môi trường `computer_network`; phương thức cài đặt chuẩn của dự án sử dụng `pyproject.toml`.

### 5.2 Biên dịch bộ cài Windows {#sec-build-installers}

Yêu cầu môi trường Python đã cài gói từ `pyproject.toml` kèm nhóm `packaging` và công cụ Inno Setup 6.3 trở lên.

```powershell
pip install -e ".[packaging]"
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target all
# Hoặc biên dịch riêng từng bộ cài:
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target child
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target parent
```

Kịch bản tạo ra thư mục ứng dụng và tệp cài đặt trong `dist\`, đồng thời chạy tự kiểm tra `--selftest` trên thư mục tạm để xác minh thư viện, mẫu giao diện, TLS và Tcl/Tk mà không can thiệp dữ liệu thật của máy biên dịch. Thử nghiệm bộ cài nên thực hiện trên máy ảo hoặc máy thử nghiệm riêng.

## 6. Khắc phục sự cố thường gặp {#sec-troubleshooting}

| Hiện tượng | Nguyên nhân và hướng xử lý |
|---|---|
| Không kết nối được tới máy chủ khi ghép đôi | Mở `https://<IP>:8000/api/health` từ trình duyệt máy con để kiểm tra thông mạng, kiểm tra luật tường lửa TCP 8000, kiểm tra chế độ cách ly thiết bị trên Wi-Fi công cộng và đối chiếu lại dấu vân tay SHA-256 |
| Trình cài đặt báo không khởi động được dịch vụ `OGKAgent` | Khởi động lại Windows; nếu lỗi tiếp diễn, kiểm tra `C:\ProgramData\OGK\agent.log` và Event Viewer. Phần mềm diệt virus có thể chặn tệp thực thi chưa ký số, cần thêm ngoại lệ cho `C:\Program Files\OGK` |
| DNS Proxy không mở được cổng 53 | Có tiến trình khác đang chiếm cổng 53. Xác định bằng `netstat -ano \| findstr :53` và dừng dịch vụ xung đột như Internet Connection Sharing (`net stop SharedAccess`) |
| Mất truy cập Internet sau khi máy tắt đột ngột | Dịch vụ chưa kịp hoàn trả DNS gốc. Khởi động lại dịch vụ `OGKAgent` hoặc chạy trình gỡ để khôi phục theo `dns_backup.json` |
| Agent tự dừng do không hiển thị được khay | Hành vi đúng thiết kế theo NT1. Khởi động lại máy và kiểm tra khóa `HKLM\Software\Microsoft\Windows\CurrentVersion\Run\OGKTray` cùng tệp `%LOCALAPPDATA%\OGK\tray.log` |
| Máy bị khóa ở trạng thái khóa an toàn | Thiết bị ngoại tuyến quá 7 ngày hoặc tệp chính sách cục bộ bị sửa đổi. Khôi phục kết nối mạng tới máy chủ hoặc bấm Mở khóa từ bảng điều khiển phụ huynh |
| Nhận mã lỗi HTTP `429 Too Many Requests` | Vượt ngưỡng giới hạn tần suất. Chờ đúng số giây hiển thị trong thông báo và tiêu đề `Retry-After` |
| OGK Phụ huynh báo cổng 8000 đang được sử dụng | Tắt máy chủ chạy bằng dòng lệnh hoặc tiến trình chiếm cổng 8000 xác định qua `netstat -ano \| findstr :8000`, sau đó mở lại ứng dụng |
| Mất điện thoại xác thực hai lớp TOTP | Trên máy cài OGK Phụ huynh, chuột phải biểu tượng khiên chọn Tắt xác thực hai lớp, đăng nhập lại bằng mật khẩu rồi thiết lập lại trên điện thoại mới |
