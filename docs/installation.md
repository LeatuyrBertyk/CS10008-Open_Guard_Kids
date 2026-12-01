# Hướng dẫn cài đặt

> Đọc trước [LEGAL_USE.md](LEGAL_USE.md). Chỉ cài trên máy của trẻ do bạn giám hộ, và **cho trẻ biết** trước khi cài.

## 1. Chuẩn bị

| Máy | Yêu cầu |
|---|---|
| Server (máy phụ huynh) | Windows, macOS hoặc Linux; Python 3.11+ |
| Agent (máy của trẻ) | Windows 10/11; Python 3.11+ (Miniconda); quyền Administrator để cài service và đổi DNS |
| Mạng | Cùng LAN (mở cổng 8000 trên tường lửa của máy server) |

Khuyến nghị: cho trẻ dùng tài khoản Windows loại **Standard** (không phải Administrator). Nếu trẻ có quyền admin thì có thể gỡ service hoặc đổi DNS.

## 2. Môi trường Python (cả hai máy)

```bash
conda env create -f environment.yml
conda activate computer_network
python -c "import fastapi, sqlalchemy, jose, cryptography, dnslib, psutil, pystray, PIL, websockets; print('OK')"
```

Muốn chạy agent dạng service thì cần thêm `pip install pywin32` (đã có trong `environment.yml`).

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

## 4. Agent (máy của trẻ)

### 4.1 Ghép đôi

**Cách dễ nhất (cho phụ huynh): cửa sổ ghép đôi.** Trên máy của trẻ, nháy đúp `scripts\enroll_gui.bat` hoặc chạy:

```bash
python -m agent.enroll_gui
```

1. Nhập **địa chỉ server** (vd `https://192.168.1.10:8000`) và **mã ghép đôi** 8 ký tự (gõ chữ thường hay có gạch nối đều được).
2. Server chạy HTTPS trên máy khác: mở **Nâng cao** và dán dấu vân tay SHA-256 của chứng chỉ (do `scripts/gen_cert.py` in ra).
3. Đọc **điều kiện sử dụng**, tích ô "Tôi là cha/mẹ/người giám hộ hợp pháp…". Nút **Ghép đôi** chỉ bật khi đã tích và mã đủ 8 ký tự. **Kiểm tra kết nối** thử server trước, không ghép.
4. Ghép xong, cửa sổ hiện hồ sơ trẻ, hạn mức, giờ ngủ. Nếu lúc đó đang trong giờ ngủ thì có cảnh báo, vì agent chạy lên sẽ khóa máy ngay. Nút **Chạy thử agent (dev)** mở `python -m agent.main --dev` trong một cửa sổ console mới.

Máy đã cài service (dữ liệu ở `C:\ProgramData\OGK`, chỉ Administrators ghi được): chạy cửa sổ này **với quyền Administrator**, ghép xong thì khởi động lại service `OGKAgent`.

**Dòng lệnh (tương đương):**

```bash
python -m agent.enroll --code <MÃ> --server https://192.168.1.10:8000 --pin <SHA256>
```

- Cả hai cách đều hiện những gì phần mềm sẽ làm và không làm, và chỉ ghép khi phụ huynh xác nhận (tích ô hoặc gõ `y`).
- `--pin` chốt chứng chỉ server: nếu có kẻ giả mạo server trong LAN, agent từ chối kết nối. Khi chạy server HTTP trên cùng máy thì bỏ `--pin`.
- Agent **từ chối** ghép đôi qua `http://` tới máy khác (không phải 127.0.0.1/localhost) vì token sẽ đi dạng rõ trong LAN. Chỉ khi thử trong lab mới thêm `--allow-http` (trong cửa sổ: ô "Cho phép http://" hiện ra ở mục Nâng cao).
- Token được lưu trong `credentials.bin` (DPAPI), không nằm trong `config.json`.

### 4.2a Chạy thử (dev): lõi và khay trong một tiến trình

```bash
python -m agent.main --dev        # hoặc scripts\run_agent_dev.bat
```

Dữ liệu được lưu trong thư mục `agent\`. Nếu biểu tượng khay không hiện được, tiến trình thoát với mã 2.

### 4.2b Cài đặt thật: Windows Service

Chạy với quyền Administrator: **ghép đôi trước** (bước 4.1, dữ liệu sẽ được chuyển sang) rồi chạy:

```bash
scripts\install_service.bat
scripts\set_dns.bat on            # bật lọc web (DNS = 127.0.0.1)
```

`install_service.bat` làm các việc sau:
- tạo `C:\ProgramData\OGK` với ACL chỉ cho SYSTEM và Administrators (người dùng thường chỉ đọc được `local_token.txt`);
- đặt `OGK_AGENT_DATA_DIR`;
- cài service `OGKAgent` (LocalSystem, tự khởi động, tự restart khi lỗi);
- cho biểu tượng khay tự chạy khi đăng nhập (`HKLM\...\Run\OGKTray`).

Sau khi cài:
- Service hiện trong `services.msc`.
- Nếu khay không báo về trong 3 phút sau khi người dùng đăng nhập, service gửi cảnh báo cho phụ huynh, mở khóa máy rồi **tự dừng**. Không có chế độ ẩn.
- `set_dns.bat on` lưu DNS gốc của mạng vào `OGK_DNS_UPSTREAM` (agent chuyển truy vấn tới đó), rồi đặt DNS của mọi card mạng đang bật thành 127.0.0.1. Muốn trả lại thì chạy `scripts\set_dns.bat off`.

### 4.3 Kiểm tra

- Biểu tượng 🛡️ có ở khay; khi khởi động hiện thông báo "Phần mềm quản lý của bố mẹ đang chạy".
- Bấm vào biểu tượng: cửa sổ có 5 tab (Bây giờ / Hôm nay em đã dùng gì / 7 ngày qua / Bố mẹ đã thay đổi gì / Phần mềm này làm gì?).
- Trên dashboard, máy hiện "trực tuyến". Bấm "Khóa ngay" thì máy khóa trong vòng 5 giây.
- Kiểm tra chặn web: `nslookup <tên miền bị chặn> 127.0.0.1` phải trả về `0.0.0.0`.

## 5. Gỡ cài đặt

```bash
scripts\uninstall_service.bat     # trả DNS về DHCP, gỡ service + khay, tùy chọn xóa dữ liệu
```

Sau đó gỡ thiết bị trên dashboard (nút **Gỡ**) để thu hồi token. Agent đang chạy sẽ tự dừng khi token bị thu hồi.

## 6. Kiểm thử

```bash
python -m pytest -q                 # toàn bộ test (server + agent, gồm e2e với uvicorn thật)
python scripts\eval_f2.py           # tiêu chí F2: ≥ 95% chặn, 0 chặn nhầm trang giáo dục
python -m shared.classification --markdown > docs\CLASSIFICATION.md
```

## 7. Khắc phục sự cố

| Triệu chứng | Cách xử lý |
|---|---|
| `Không kết nối được tới server` khi ghép đôi | Kiểm tra `https://<server>:8000/api/health`, tường lửa cổng 8000, và `--pin` có đúng dấu vân tay của chứng chỉ hiện tại không (tạo lại cert thì dấu vân tay đổi) |
| DNS proxy không khởi động (`agent.log`: "Không mở được DNS proxy … cổng đang bị chương trình khác dùng") | Windows **không** cần quyền Administrator để mở cổng 53; lỗi này nghĩa là cổng đang bị chương trình khác giữ. Tìm bằng `netstat -ano \| findstr :53`, tắt dịch vụ DNS đó (vd Internet Connection Sharing: `net stop SharedAccess`). Quyền Administrator chỉ cần cho `set_dns.bat` và cài service |
| Không vào được web nào sau `set_dns on` | Agent chưa chạy hoặc upstream sai: `scripts\set_dns.bat off`, kiểm tra `agent.log`, đặt `dns_upstream` trong `config.json` |
| Khay không hiện, agent tự dừng | Đúng thiết kế (F5). Cài `pystray pillow`; khi chạy service, khay chạy bằng `pythonw agent\main.py --tray` |
| Máy bị khóa "fail-closed" | Máy offline quá 7 ngày hoặc luật lưu trên máy bị sửa. Kết nối lại server, hoặc phụ huynh bấm "Mở khóa"; vẫn gọi được số khẩn cấp |
| `429 Too Many Requests` | Vượt rate-limit, chờ 1 phút |
| Service cài được nhưng không start (lỗi 1053) | Với conda, chạy một lần với quyền admin: `python -m pywin32_postinstall -install` (hoặc `python Scripts\pywin32_postinstall.py -install`), rồi `sc start OGKAgent`. Xem Event Viewer → Application |
