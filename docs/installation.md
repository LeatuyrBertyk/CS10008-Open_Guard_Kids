# Hướng dẫn cài đặt

> Đọc trước [LEGAL_USE.md](LEGAL_USE.md). Chỉ cài trên máy của trẻ do bạn giám hộ, và **cho trẻ biết** trước khi cài.

## 1. Chuẩn bị

| Máy | Yêu cầu |
|---|---|
| Server (máy phụ huynh) | Windows, macOS hoặc Linux; Python 3.11+ |
| Máy của trẻ | Windows 10/11 64-bit; tệp **OGK-Setup.exe** (không cần cài Python); mật khẩu Administrator để cài |
| Mạng | Cùng LAN (mở cổng 8000 trên tường lửa của máy server) |

Khuyến nghị: cho trẻ dùng tài khoản Windows loại **Standard** (không phải Administrator). Nếu trẻ có quyền admin thì có thể gỡ phần mềm hoặc đổi DNS.

## 2. Môi trường Python (máy server, và máy của nhóm phát triển)

```bash
conda env create -f environment.yml
conda activate computer_network
python -c "import fastapi, sqlalchemy, jose, cryptography, dnslib, psutil, pystray, PIL, websockets; print('OK')"
```

Máy của trẻ **không** cần bước này khi cài bằng OGK-Setup.exe.

## 3. Server

### 3.1 Khởi tạo database (lần đầu)

```bash
python -m server.db.init_db            # tạo bảng + admin + phụ huynh demo
python -m server.db.init_db --no-demo  # không tạo dữ liệu demo
```

- Mật khẩu `admin` lấy từ `OGK_ADMIN_PASSWORD`. Nếu không đặt, script **sinh ngẫu nhiên và in ra một lần duy nhất**.
- Mật khẩu phụ huynh demo `phuhuynh` lấy từ `OGK_DEMO_PASSWORD`, hoặc cũng được sinh ngẫu nhiên.
- Không có mật khẩu viết cứng.
- Nếu `server/ogk.db` có lược đồ cũ không tương thích, server sẽ tự **sao lưu** nó thành `ogk.legacy-<thời gian>.db` rồi tạo DB mới khi khởi động. Khi đó cần đăng ký và ghép đôi lại.
- Đặt `OGK_DB_PATH` nếu muốn dùng file DB ở chỗ khác.

### 3.2 Chứng chỉ HTTPS (khuyến nghị)

```bash
python scripts\gen_cert.py --host 192.168.1.10     # hoặc scripts\gen_cert.bat
```

Lệnh tạo `certs/cert.pem` và `certs/key.pem`, với SAN gồm localhost, tên máy, IP LAN và các `--host`. Nó cũng **in dấu vân tay SHA-256**; hãy ghi lại để dùng ở bước 4.

### 3.3 Chạy server

```powershell
# Dev, chỉ máy này truy cập được:
python -m uvicorn server.main:app --reload            # hoặc scripts\run_server.bat

# Trong LAN, có HTTPS:
$env:OGK_USE_HTTPS = "true"; $env:OGK_SERVER_HOST = "0.0.0.0"
python -m server.main
```

**Production bắt buộc TLS (spec F5).** Khi `OGK_ENV=production` mà không bật `OGK_USE_HTTPS`, server **từ chối khởi động**. Hai ngoại lệ, phải đặt rõ ràng:

| Biến | Khi nào dùng |
|---|---|
| `OGK_TLS_EXTERNAL=true` | TLS được kết thúc ở reverse proxy (nginx/Caddy) đứng trước server |
| `OGK_ALLOW_INSECURE_HTTP=true` | Chỉ trong lab; server in cảnh báo mỗi lần khởi động |

Bí mật (khóa JWT, khóa mã hóa AES-GCM, khóa ký policy) lấy từ biến môi trường `OGK_JWT_SECRET`, `OGK_DATA_KEY`, `OGK_POLICY_SIGNING_KEY`. Nếu không có, server tự sinh vào thư mục `.secrets/` và bọc DPAPI. Cũng có thể đặt các biến này trong tệp `.env` ở thư mục gốc.

### 3.4 Lần đầu dùng dashboard

1. Mở `https://<server>:8000`, chọn **Đăng ký**, tích xác nhận là phụ huynh hoặc người giám hộ.
2. Ở **Trang chủ**, thêm hồ sơ trẻ (tên gọi, năm sinh). Luật mặc định được chọn theo tuổi (xem [CLASSIFICATION.md](CLASSIFICATION.md)).
3. Mở trang của trẻ, bấm **"+ Tạo mã ghép đôi máy mới"** để lấy mã 8 ký tự (dùng 1 lần, hạn 10 phút).
4. (Tùy chọn) Tạo **tài khoản xem cho con** để trẻ đăng nhập web và xem báo cáo của mình.

## 4. Máy của trẻ

### 4.1 Cài đặt bằng OGK-Setup.exe

1. Chép **OGK-Setup.exe** sang máy của trẻ và nháy đúp. Windows hỏi quyền Administrator (UAC): nhập mật khẩu admin.
   Tệp chưa ký số nên SmartScreen có thể hiện "Windows protected your PC": bấm **More info → Run anyway**.
2. Đọc **điều kiện sử dụng** (những gì phần mềm làm và không làm), chọn "Tôi đồng ý".
3. Bấm **Cài đặt**. Bộ cài sẽ:
   - chép chương trình vào `C:\Program Files\OGK` (chỉ Administrators ghi được);
   - tạo `C:\ProgramData\OGK` với ACL chỉ SYSTEM và Administrators ghi (người dùng thường chỉ đọc được `local_token.txt`);
   - cài service **OGKAgent** (LocalSystem, tự khởi động, tự chạy lại sau 5/10/30 giây nếu lỗi);
   - cho biểu tượng khay tự chạy khi bất kỳ ai đăng nhập (`HKLM\...\Run\OGKTray`);
   - tạo lối tắt **Ghép đôi OGK** trong Start menu.
4. Trang cuối có ô **Mở cửa sổ ghép đôi**: để tích rồi bấm **Hoàn tất**.

Cài đặt lại (bản mới) trên máy đã có OGK: bộ cài tự dừng service cũ, giữ nguyên dữ liệu ghép đôi.

### 4.2 Ghép đôi

Mở **Ghép đôi OGK** (Start menu, hoặc tự mở sau khi cài). Nếu đang ở tài khoản Standard, cửa sổ tự xin quyền Administrator.

1. Nhập **địa chỉ server** (vd `https://192.168.1.10:8000`) và **mã ghép đôi** 8 ký tự (gõ chữ thường hay có gạch nối đều được).
2. Server chạy HTTPS trên máy khác: mở **Nâng cao** và dán dấu vân tay SHA-256 của chứng chỉ (do `scripts/gen_cert.py` in ra). Nếu có kẻ giả mạo server trong LAN, agent từ chối kết nối.
3. Đọc **điều kiện sử dụng**, tích ô "Tôi là cha/mẹ/người giám hộ hợp pháp…". Nút **Ghép đôi** chỉ bật khi đã tích và mã đủ 8 ký tự. **Kiểm tra kết nối** thử server trước, không ghép.
4. Ghép xong, cửa sổ hiện hồ sơ trẻ, hạn mức, giờ ngủ. Nếu lúc đó đang trong giờ ngủ thì có cảnh báo, vì agent chạy lên sẽ khóa máy ngay.
5. Bấm **Bắt đầu bảo vệ**: service khởi động lại với thông tin ghép đôi mới và biểu tượng khay 🛡️ hiện lên.

Ghi chú:
- Agent **từ chối** ghép đôi qua `http://` tới máy khác (không phải 127.0.0.1/localhost) vì token sẽ đi dạng rõ trong LAN. Chỉ khi thử trong lab mới tích ô "Cho phép http://" ở mục Nâng cao.
- Token được lưu trong `credentials.bin` (DPAPI), không nằm trong `config.json`.
- Trước khi ghép đôi, service vẫn chạy nhưng chỉ chờ (kiểm tra mỗi 5 giây), không chặn gì và không đổi DNS.

### 4.3 Lọc web tự động

Không cần chạy script nào. Khi service chạy và DNS proxy mở được cổng 53:
- service lưu DNS gốc của từng card mạng vào `C:\ProgramData\OGK\dns_backup.json`;
- đặt DNS của mọi card đang bật thành `127.0.0.1` / `::1`; truy vấn hợp lệ được chuyển tới DNS gốc của mạng (tự theo khi trẻ đổi Wi-Fi);
- cứ 60 giây áp lại cho card mạng mới bật;
- khi service dừng (gỡ cài đặt, tắt service, hoặc tự dừng vì không có khay) thì **trả lại DNS gốc**, để trẻ không bị mất mạng.

### 4.4 Kiểm tra

- `services.msc`: **OGK Agent** ở trạng thái Running, Startup type Automatic.
- Biểu tượng 🛡️ có ở khay; khi khởi động hiện thông báo "Phần mềm quản lý của bố mẹ đang chạy". Đăng nhập bằng tài khoản Standard của trẻ cũng thấy.
- Bấm vào biểu tượng: cửa sổ có 5 tab (Bây giờ / Hôm nay em đã dùng gì / 7 ngày qua / Bố mẹ đã thay đổi gì / Phần mềm này làm gì?). Tab cuối ghi phiên bản.
- Trên dashboard, máy hiện "trực tuyến". Bấm "Khóa ngay" thì máy khóa trong vòng 5 giây.
- Kiểm tra chặn web: `nslookup <tên miền bị chặn>` phải trả về `127.0.0.2` (trang chặn đang chạy) hoặc `0.0.0.0` (server: `localhost`).
- Log: service ghi `C:\ProgramData\OGK\agent.log`; khay ghi `%LOCALAPPDATA%\OGK\tray.log` của từng tài khoản.

## 5. Gỡ cài đặt

**Settings → Apps → Installed apps → OGK → Uninstall** (hoặc Control Panel → Programs). Bộ gỡ:
- dừng và xóa service `OGKAgent`, tắt khay, xóa khóa tự chạy;
- **trả DNS về như trước khi cài**;
- hỏi có xóa dữ liệu trong `C:\ProgramData\OGK` không (chọn "Không" nếu định cài lại và giữ ghép đôi).

Sau đó gỡ thiết bị trên dashboard (nút **Gỡ**) để thu hồi token. Agent đang chạy sẽ tự dừng khi token bị thu hồi.

## 6. Dành cho nhóm phát triển

### 6.1 Chạy từ mã nguồn (không cài)

```bash
python -m agent.enroll_gui        # cửa sổ ghép đôi (hoặc scripts\enroll_gui.bat)
python -m agent.main --dev        # lõi + khay trong một tiến trình (hoặc nút "Chạy thử agent (dev)")
python -m agent.enroll --code <MÃ> --server https://192.168.1.10:8000 --pin <SHA256>   # ghép bằng dòng lệnh
```

Ở chế độ dev, dữ liệu được lưu trong thư mục `agent\`, DNS của máy **không** bị đổi. Nếu biểu tượng khay không hiện được, tiến trình thoát với mã 2.

Cách cài service cũ bằng script (`scripts\install_service.bat`, `scripts\set_dns.bat on|off`, `scripts\uninstall_service.bat`) vẫn giữ lại để đối chiếu, nhưng cần Miniconda trên máy của trẻ. Bản phát hành dùng OGK-Setup.exe.

### 6.2 Build OGK-Setup.exe

Cần env `computer_network` (đã có `pywin32`), và **Inno Setup 6.3+** (`winget install JRSoftware.InnoSetup`). PyInstaller được script tự cài nếu thiếu.

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1
```

| Kết quả | Nội dung |
|---|---|
| `dist\OGK\` | `OGK.exe` (service, khay, cài/gỡ) + `OGK-GhepDoi.exe` (cửa sổ ghép đôi), dùng chung thư viện |
| `dist\OGK-Setup-<phiên bản>.exe` | Bộ cài (chỉ có khi đã cài Inno Setup) |
| `build\selftest.txt` | Kết quả tự kiểm tra bản build (`OGK.exe --selftest`: nạp mọi module, Tcl/Tk) |

Phiên bản lấy từ `shared/version.py`. Script **không** cài OGK lên máy build. Thử bộ cài trên **máy ảo hoặc máy thử**, vì nó cài service và đổi DNS.

`OGK.exe` nhận các chế độ: `--service` (do Windows gọi), `--tray`, `--install` / `--cleanup` (do bộ cài gọi), `--selftest [TỆP]`. Nháy đúp `OGK.exe` không làm gì ngoài một thông báo hướng dẫn.

## 7. Kiểm thử

```bash
python -m pytest -q                 # toàn bộ test (server + agent, gồm e2e với uvicorn thật)
python scripts\eval_f2.py           # tiêu chí F2: ≥ 95% chặn, 0 chặn nhầm trang giáo dục
python -m shared.classification --markdown > docs\CLASSIFICATION.md
```

Kiểm thử bộ cài: xem mục "Bộ cài OGK-Setup.exe" trong [TEST_PLAN.md](TEST_PLAN.md).

## 8. Khắc phục sự cố

| Triệu chứng | Cách xử lý |
|---|---|
| `Không kết nối được tới server` khi ghép đôi | Kiểm tra `https://<server>:8000/api/health`, tường lửa cổng 8000, và dấu vân tay có đúng chứng chỉ hiện tại không (tạo lại cert thì dấu vân tay đổi) |
| Bộ cài báo "chưa khởi động được service OGKAgent (mã lỗi …)" | Khởi động lại máy. Nếu vẫn lỗi, xem `C:\ProgramData\OGK\agent.log` và Event Viewer → Application. Thường do phần mềm diệt virus chặn exe chưa ký: thêm ngoại lệ cho `C:\Program Files\OGK` rồi cài lại |
| DNS proxy không khởi động (`agent.log`: "Không mở được DNS proxy … cổng đang bị chương trình khác dùng") | Cổng 53 đang bị chương trình khác giữ. Tìm bằng `netstat -ano \| findstr :53`, tắt dịch vụ đó (vd Internet Connection Sharing: `net stop SharedAccess`). Khi đó service **không** đổi DNS, máy vẫn vào mạng bình thường nhưng không lọc web |
| Không vào được web nào | Service bị dừng đột ngột (vd tắt nguồn giữa chừng) nên chưa kịp trả DNS: khởi động lại service, hoặc gỡ cài đặt (bộ gỡ trả DNS theo `dns_backup.json`) |
| Khay không hiện, agent tự dừng | Đúng thiết kế (F5): không có chế độ ẩn. Đăng xuất rồi đăng nhập lại; kiểm tra khóa `HKLM\Software\Microsoft\Windows\CurrentVersion\Run\OGKTray` và `%LOCALAPPDATA%\OGK\tray.log` |
| Hiện thông báo "Phần mềm OGK chưa sẵn sàng trên máy này" | Máy chưa ghép đôi hoặc service chưa chạy: mở **Ghép đôi OGK** trong Start menu và ghép đôi |
| Máy bị khóa "fail-closed" | Máy offline quá 7 ngày hoặc luật lưu trên máy bị sửa. Kết nối lại server, hoặc phụ huynh bấm "Mở khóa"; vẫn gọi được số khẩn cấp |
| `429 Too Many Requests` | Vượt rate-limit, chờ 1 phút |
