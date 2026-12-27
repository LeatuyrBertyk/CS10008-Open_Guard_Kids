# Hướng dẫn cài đặt

> Đọc trước [LEGAL_USE.md](LEGAL_USE.md). Chỉ cài trên máy của trẻ do bạn giám hộ, và **cho trẻ biết** trước khi cài.

## 1. Chuẩn bị

| Máy | Yêu cầu |
|---|---|
| Máy phụ huynh (server) | Windows 10/11 64-bit: tệp **OGK-PhuHuynh-Setup-1.0.0.exe** (không cần Python, §3.0). Hoặc Windows/macOS/Linux có Python 3.11+ (chạy bằng lệnh, §3.1–3.4) |
| Máy của trẻ | Windows 10/11 64-bit; tệp **OGK-Setup-1.0.0.exe** (không cần cài Python); mật khẩu Administrator để cài |
| Mạng | Cùng LAN (mở cổng 8000 trên tường lửa của máy server; bộ cài OGK Phụ huynh tự mở) |

Khuyến nghị: cho trẻ dùng tài khoản Windows loại **Standard** (không phải Administrator). Nếu trẻ có quyền admin thì có thể gỡ phần mềm hoặc đổi DNS.

## 2. Môi trường Python (máy server, và máy của nhóm phát triển)

```bash
conda env create -f environment.yml
conda activate computer_network
python -c "import fastapi, sqlalchemy, jose, cryptography, dnslib, psutil, pystray, PIL, websockets; print('OK')"
```

Máy của trẻ **không** cần bước này khi cài bằng OGK-Setup.exe.

## 3. Server

### 3.0 Cách nhanh: bộ cài OGK Phụ huynh (khuyến nghị, Windows)

Máy Windows của bố mẹ chính là server. **OGK-PhuHuynh-Setup-1.0.0.exe** gói sẵn server, biểu tượng khay và cửa sổ bảng điều khiển: không cần Python, không phải tự tạo chứng chỉ hay chép tay dấu vân tay.

1. Nếu đang chạy server bằng lệnh (`python -m server.main`) trên máy này thì **tắt nó trước**, vì ứng dụng cần cổng 8000.
2. Nháy đúp **OGK-PhuHuynh-Setup-1.0.0.exe** và nhập quyền Administrator (để mở cổng 8000 trên tường lửa). Bộ cài sẽ:
   - chép chương trình vào `C:\Program Files\OGK Phu huynh`;
   - thêm luật tường lửa **"OGK Phu huynh"**: chỉ cho `OGK-PhuHuynh.exe`, TCP 8000, chỉ máy trong mạng nội bộ (`remoteip=localsubnet`);
   - cho ứng dụng tự chạy khi bố mẹ đăng nhập Windows (`HKCU\...\Run\OGKPhuHuynh`);
   - tạo lối tắt **OGK Phụ huynh** ở Start menu và Desktop, và lối tắt **Tắt OGK Phụ huynh** ở Start menu.
3. Ứng dụng mở lên (biểu tượng **chiếc khiên xanh lá** ở khay) kèm cửa sổ **Đăng ký**: tạo tài khoản phụ huynh, rồi thêm hồ sơ của con.
4. Menu khay → **Ghép máy của con** hiện **địa chỉ máy chủ** (`https://<IP máy này>:8000`) và **dấu vân tay SHA-256**, mỗi dòng có nút **Chép**. Trên trang của con, nút **+ Tạo mã ghép đôi máy mới** cũng hiện đủ ba giá trị (mã, địa chỉ, SHA-256) kèm nút chép.

Khi con bấm "Xin thêm giờ", "Con nghĩ bị chặn nhầm", "Xin mở khóa" hoặc "Con làm xong rồi", hay khi máy của con gửi cảnh báo, máy bố mẹ **hiện thông báo Windows ngay**. Duyệt trong cửa sổ bảng điều khiển (menu khay → **Yêu cầu của con**).

Cách ứng dụng chạy:

| Thành phần | Chi tiết |
|---|---|
| Cổng cho máy con, điện thoại | `https://0.0.0.0:8000`, TLS 1.2+. Chứng chỉ tự ký được tạo **một lần** khi chạy lần đầu (hạn 10 năm) |
| Cửa sổ bảng điều khiển | Edge `--app` trỏ tới `http://127.0.0.1:8765`. Cổng này **chỉ loopback**, không đi ra mạng nên không cần TLS và không có cảnh báo chứng chỉ. Không có Edge thì mở trình duyệt mặc định |
| Dữ liệu | `%LOCALAPPDATA%\OGK-PhuHuynh\` của tài khoản bố mẹ: `ogk.db`, `certs\`, `secrets\` (DPAPI), `logs\server.log`, `webview\` (phiên đăng nhập của cửa sổ app) |
| Đăng ký tài khoản | Chỉ làm được **ngay trên máy này** (`OGK_REGISTER_LOCAL_ONLY`). Máy khác trong LAN, kể cả máy của con, không tự tạo được tài khoản phụ huynh |
| Đóng cửa sổ | **Chỉ đóng cửa sổ**, máy chủ vẫn chạy (máy của con cần kết nối tới nó); ứng dụng hiện thông báo nhắc điều này. Mở lại: nháy đúp biểu tượng khiên xanh lá |
| Tắt hẳn | Chuột phải biểu tượng khiên → **Tắt OGK Phụ huynh (dừng máy chủ)** (có hỏi lại), hoặc Start menu → **Tắt OGK Phụ huynh**. Máy chủ dừng, cổng 8000 và 8765 đóng, trang web không vào được nữa. Máy con vẫn giữ luật đã lưu nhưng không nhận lệnh mới cho tới khi mở lại ứng dụng. Lần đăng nhập Windows sau ứng dụng tự chạy lại |
| Không thấy biểu tượng khiên | Windows 11 hay giấu biểu tượng mới vào mục **^** ở thanh tác vụ; ứng dụng tự ghim nó ra ngoài sau ít giây. Vẫn không thấy thì bấm **^** |

Lưu ý:
- **Đổi IP thì máy con mất kết nối**, vì máy con lưu `https://<IP>:8000`. Nên đặt IP cố định (DHCP reservation) cho máy bố mẹ trên router. Ứng dụng kiểm tra IP mỗi 60 giây và báo nếu IP đổi.
- **Không tạo lại chứng chỉ.** Máy con chốt SHA-256 của chứng chỉ; tạo lại thì mọi máy con phải ghép lại. Gỡ rồi cài lại ứng dụng vẫn giữ chứng chỉ cũ.
- Ứng dụng dùng DB và chứng chỉ **riêng**, không dùng `server/ogk.db` của bản chạy bằng lệnh. Khi chuyển từ server chạy bằng lệnh sang ứng dụng, phải đăng ký và ghép đôi lại máy của con.

**Xác thực hai lớp (không bắt buộc, nên bật):** Trang chủ → *Bảo mật tài khoản* → **Bật xác thực hai lớp** → trên điện thoại mở Google Authenticator / Microsoft Authenticator, bấm **+** → **Quét mã QR** → nhập mã 6 số để xác nhận. Mã QR được tạo ngay trên máy chủ (không gửi khóa bí mật cho dịch vụ nào). **Mất điện thoại:** trên máy cài OGK Phụ huynh, chuột phải biểu tượng khiên → **Tắt xác thực hai lớp (mất điện thoại)**; server chạy bằng lệnh thì dùng `python scripts/reset_totp.py <tên đăng nhập>`. Việc này chỉ làm được ngay trên máy chủ và được ghi nhật ký.

Các mục 3.1–3.4 dưới đây là cách chạy server bằng lệnh (cho máy không phải Windows, hoặc cho nhóm phát triển).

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

1. Chép **OGK-Setup-1.0.0.exe** sang máy của trẻ và nháy đúp. Windows hỏi quyền Administrator (UAC): nhập mật khẩu admin.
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
2. Ô **Dấu vân tay SHA-256 của máy chủ** (hiện sẵn ngay dưới ô mã): dán dấu vân tay của chứng chỉ server. Chỉ để trống khi server chạy ngay trên máy này. Lấy giá trị này ở ứng dụng OGK Phụ huynh (menu khay → **Ghép máy của con**), hoặc ngay cạnh mã ghép đôi trên bảng điều khiển, hoặc từ `scripts/gen_cert.py` nếu chạy server bằng lệnh. Nếu có kẻ giả mạo server trong LAN, agent từ chối kết nối.
3. Đọc **điều kiện sử dụng**, tích ô "Tôi là cha/mẹ/người giám hộ hợp pháp…". Nút **Ghép đôi** chỉ bật khi đã tích và mã đủ 8 ký tự. **Kiểm tra kết nối** thử server trước, không ghép.
4. Ghép xong, cửa sổ hiện hồ sơ trẻ, hạn mức, giờ ngủ. Nếu lúc đó đang trong giờ ngủ thì có cảnh báo, vì agent chạy lên sẽ khóa máy ngay.
5. Bấm **Bắt đầu bảo vệ**: service khởi động lại với thông tin ghép đôi mới và biểu tượng khay 🛡️ hiện lên.

Ghi chú:
- Agent **từ chối** ghép đôi qua `http://` tới máy khác (không phải 127.0.0.1/localhost) vì token sẽ đi dạng rõ trong LAN. Chỉ khi thử trong lab mới tích ô "Cho phép http://" ở mục **Nâng cao** (mục này chỉ hiện khi nhập địa chỉ `http://` tới máy khác).
- Token được lưu trong `credentials.bin` (DPAPI), không nằm trong `config.json`.
- Trước khi ghép đôi, service vẫn chạy nhưng chỉ chờ (kiểm tra mỗi 5 giây), không chặn gì và không đổi DNS.

### 4.3 Lọc web tự động

Không cần chạy script nào. Khi service chạy và DNS proxy mở được cổng 53:
- service lưu DNS gốc của từng card mạng vào `C:\ProgramData\OGK\dns_backup.json`;
- đặt DNS của mọi card đang bật thành `127.0.0.1` / `::1`; truy vấn hợp lệ được chuyển tới DNS gốc của mạng (tự theo khi trẻ đổi Wi-Fi);
- cứ 60 giây áp lại cho card mạng mới bật;
- đặt 3 chính sách máy cho Edge và Chrome (`HKLM\SOFTWARE\Policies\Microsoft\Edge`, `...\Google\Chrome`): `QuicAllowed = 0`, `DnsOverHttpsMode = off` và `BuiltInDnsClientEnabled = 1`, để trình duyệt không đi vòng qua bộ lọc và nhận luật mới sau tối đa 15 giây. Giá trị cũ được lưu trong `C:\ProgramData\OGK\browser_policy.json`. Vì vậy trình duyệt hiện dòng "do tổ chức của bạn quản lý"; trẻ cũng được báo điều này ở tab "Phần mềm này làm gì?" trên khay;
- khi service dừng (gỡ cài đặt, tắt service, hoặc tự dừng vì không có khay) thì **trả lại DNS gốc** và **trả lại 3 chính sách trình duyệt** như trước khi cài, để trẻ không bị mất mạng.

### 4.4 Kiểm tra

- `services.msc`: **OGK Agent** ở trạng thái Running, Startup type Automatic.
- Biểu tượng 🛡️ có ở khay; khi khởi động hiện thông báo "Phần mềm quản lý của bố mẹ đang chạy". Đăng nhập bằng tài khoản Standard của trẻ cũng thấy.
- Bấm vào biểu tượng: cửa sổ có 6 tab (Bây giờ / Nhiệm vụ / Hôm nay em đã dùng gì / Những ngày qua / Bố mẹ đã thay đổi gì / Phần mềm này làm gì?). Tab cuối ghi phiên bản.
- Trên dashboard, máy hiện "trực tuyến". Bấm "Khóa ngay" thì máy khóa trong vòng 5 giây.
- Kiểm tra chặn web: `nslookup <tên miền bị chặn>` phải trả về `127.0.0.2` (trang chặn đang chạy) hoặc `0.0.0.0` (server: `localhost`).
- Log: service ghi `C:\ProgramData\OGK\agent.log`; khay ghi `%LOCALAPPDATA%\OGK\tray.log` của từng tài khoản.

## 5. Gỡ cài đặt

**Settings → Apps → Installed apps → OGK → Uninstall** (hoặc Control Panel → Programs). Bộ gỡ:
- dừng và xóa service `OGKAgent`, tắt khay, xóa khóa tự chạy;
- **trả DNS về như trước khi cài**;
- **trả 3 chính sách Edge/Chrome (`QuicAllowed`, `DnsOverHttpsMode`, `BuiltInDnsClientEnabled`) về như trước khi cài** (kiểm tra: `edge://policy` không còn 3 dòng này);
- hỏi có xóa dữ liệu trong `C:\ProgramData\OGK` không (chọn "Không" nếu định cài lại và giữ ghép đôi).

**Gỡ khi máy đang khóa** (giờ ngủ, hết giờ, bố mẹ khóa từ xa): bấm **"Gỡ cài đặt OGK (cần mật khẩu quản trị của bố mẹ)"** ở cuối màn khóa. Windows hỏi mật khẩu Administrator; nhập đúng thì màn khóa thu nhỏ và bộ gỡ chạy như bình thường. Trẻ dùng tài khoản Standard không gỡ được vì không có mật khẩu này.

Sau đó gỡ thiết bị trên dashboard (nút **Gỡ**) để thu hồi token. Agent đang chạy sẽ tự dừng khi token bị thu hồi.

**Máy phụ huynh:** Settings → Apps → **OGK Phụ huynh** → Uninstall. Bộ gỡ dừng ứng dụng, xóa luật tường lửa "OGK Phu huynh" và mục tự chạy. Dữ liệu trong `%LOCALAPPDATA%\OGK-PhuHuynh` được **giữ lại**: cài lại thì dùng tiếp, máy con không phải ghép lại. Muốn xóa hẳn thì xóa thư mục đó.

## 6. Dành cho nhóm phát triển

### 6.1 Chạy từ mã nguồn (không cài)

```bash
python -m agent.enroll_gui        # cửa sổ ghép đôi (hoặc scripts\enroll_gui.bat)
python -m agent.main --dev        # lõi + khay trong một tiến trình (hoặc nút "Chạy thử agent (dev)")
python -m agent.enroll --code <MÃ> --server https://192.168.1.10:8000 --pin <SHA256>   # ghép bằng dòng lệnh
```

Ở chế độ dev, dữ liệu được lưu trong thư mục `agent\`, DNS của máy **không** bị đổi. Nếu biểu tượng khay không hiện được, tiến trình thoát với mã 2.

Cách cài service cũ bằng script (`scripts\install_service.bat`, `scripts\set_dns.bat on|off`, `scripts\uninstall_service.bat`) vẫn giữ lại để đối chiếu, nhưng cần Miniconda trên máy của trẻ. Bản phát hành dùng OGK-Setup.exe.

### 6.2 Build OGK-Setup.exe và OGK-PhuHuynh-Setup.exe

Cần env `computer_network` (đã có `pywin32`), và **Inno Setup 6.3+** (`winget install JRSoftware.InnoSetup`). PyInstaller được script tự cài nếu thiếu.

```powershell
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1                  # cả hai bộ cài
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target child    # chỉ máy của trẻ
powershell -ExecutionPolicy Bypass -File packaging\build_windows.ps1 -Target parent   # chỉ máy bố mẹ
# đang bật conda base thì chỉ rõ env: -Python $env:USERPROFILE\miniconda3\envs\computer_network\python.exe
```

| Kết quả | Nội dung |
|---|---|
| `dist\OGK\` | `OGK.exe` (service, khay, cài/gỡ) + `OGK-GhepDoi.exe` (cửa sổ ghép đôi), dùng chung thư viện |
| `dist\OGK-Setup-<phiên bản>.exe` | Bộ cài (chỉ có khi đã cài Inno Setup) |
| `build\selftest.txt` | Kết quả tự kiểm tra bản build (`OGK.exe --selftest`: nạp mọi module, Tcl/Tk) |
| `dist\OGK-PhuHuynh\` | `OGK-PhuHuynh.exe`: server + khay + cửa sổ app của bố mẹ (`packaging\ogk_parent.spec`) |
| `dist\OGK-PhuHuynh-Setup-<phiên bản>.exe` | Bộ cài máy bố mẹ (`packaging\ogk_parent.iss`) |
| `build\selftest-parent.txt` | `OGK-PhuHuynh.exe --selftest`: thư viện server, template/static, tạo chứng chỉ, TLS 1.2+, DB (thư mục tạm, không mở cổng) |

Phiên bản lấy từ `shared/version.py`. Script **không** cài OGK lên máy build. Thử bộ cài trên **máy ảo hoặc máy thử**, vì nó cài service và đổi DNS.

`OGK-PhuHuynh.exe` nhận các chế độ:
- không tham số: server + khay + mở cửa sổ;
- `--headless [--run-seconds N]`: chỉ chạy server (để thử nghiệm). Đổi cổng bằng `OGK_SERVER_PORT` / `OGK_PARENT_LOCAL_PORT`, đổi thư mục dữ liệu bằng `OGK_PARENT_DATA_DIR`;
- `--selftest [TỆP]`;
- `--quit [--silent]`: tắt bản đang chạy (dừng máy chủ), dùng cho lối tắt Start menu **Tắt OGK Phụ huynh**. `--silent` không hiện hộp thoại (bộ cài dùng khi cài đè/gỡ).

Nếu mở lần hai khi ứng dụng đang chạy, nó chỉ mở cửa sổ bảng điều khiển.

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
| Khay không hiện, agent tự dừng | Đúng thiết kế (F5): không có chế độ ẩn. Khởi động lại máy, vì service đã tự dừng chỉ chạy lại khi máy khởi động; kiểm tra khóa `HKLM\Software\Microsoft\Windows\CurrentVersion\Run\OGKTray` và `%LOCALAPPDATA%\OGK\tray.log` |
| Hiện thông báo "Phần mềm OGK chưa sẵn sàng trên máy này" | Máy chưa ghép đôi hoặc service chưa chạy: mở **Ghép đôi OGK** trong Start menu và ghép đôi |
| Máy bị khóa "fail-closed" | Máy offline quá 7 ngày hoặc luật lưu trên máy bị sửa. Kết nối lại server, hoặc phụ huynh bấm "Mở khóa"; vẫn gọi được số khẩn cấp |
| `429 Too Many Requests` | Vượt rate-limit. Chờ đúng thời gian ghi trong thông báo: thường dưới 1 phút, riêng ghép máy sai 3 lần thì có thể tới 1 giờ |
| OGK Phụ huynh báo "Cổng 8000 … đang bị chương trình khác dùng" | Đang chạy server bằng lệnh (`python -m server.main`) hoặc có chương trình khác giữ cổng. Tìm bằng `netstat -ano \| findstr :8000`, tắt nó rồi mở lại ứng dụng |
| Máy con không kết nối được tới máy bố mẹ (OGK Phụ huynh) | Trên máy con, mở `https://<IP>:8000/api/health` bằng trình duyệt. Nếu không mở được: kiểm tra hai máy cùng mạng (Wi-Fi ở quán, trường học thường chặn các máy thấy nhau: phát Wi-Fi từ điện thoại cho cả hai máy, hoặc thử dòng **Địa chỉ khác**), IP máy bố mẹ có đổi không (menu khay → Ghép máy của con), luật tường lửa "OGK Phu huynh" còn không. Mạng bị Windows xếp là *Public* vẫn dùng được (luật áp cho mọi profile nhưng chỉ nhận máy cùng mạng con) |
| Đã đóng cửa sổ OGK Phụ huynh nhưng trang web vẫn vào được | Đúng thiết kế: đóng cửa sổ không tắt máy chủ. Tắt hẳn: chuột phải biểu tượng khiên → **Tắt OGK Phụ huynh (dừng máy chủ)**, hoặc Start menu → **Tắt OGK Phụ huynh** |
| Mất điện thoại có ứng dụng xác thực, không đăng nhập được | Trên máy bố mẹ: chuột phải biểu tượng khiên → **Tắt xác thực hai lớp (mất điện thoại)**, đăng nhập bằng mật khẩu rồi bật lại với điện thoại mới |
| Đăng ký từ điện thoại báo "Chỉ tạo được tài khoản phụ huynh ngay trên máy cài OGK Phụ huynh" | Đúng thiết kế: đăng ký trên máy bố mẹ, rồi đăng nhập trên điện thoại |
