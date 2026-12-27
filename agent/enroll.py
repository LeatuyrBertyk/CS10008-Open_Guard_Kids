"""Ghép đôi máy của trẻ với tài khoản phụ huynh (spec §2.3).

1. Phụ huynh tạo mã 8 ký tự trên dashboard (hạn 10 phút) — đây là bước
   phụ huynh xác nhận đồng ý giám sát máy NÀY.
2. Trên máy của trẻ, phụ huynh dùng cửa sổ ghép đôi (python -m agent.enroll_gui)
   hoặc dòng lệnh: python -m agent.enroll --code <MÃ> [--server URL] [--pin SHA256]
3. Agent nhận device_id + access token 15 phút + refresh token + khóa ký
   policy riêng (lưu DPAPI trong credentials.bin).

Lõi `enroll_device()` không có giao diện; CLI (`run_enrollment`) và GUI
(`agent/enroll_gui.py`) chỉ là hai lớp vỏ quanh nó.
"""

import argparse
import re
import socket
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import config as agent_config  # noqa: E402
from agent.client import ServerClient, normalize_fingerprint  # noqa: E402

CONSENT_TEXT = """
Phần mềm sẽ, trên máy này:
  + đếm thời gian dùng máy, ghi TÊN ứng dụng và TÊN MIỀN (vd youtube.com);
  + khi phụ huynh đặt số phút cho một nhóm nội dung: xem trình duyệt đang mở
    trang nào để tính phút, chỉ giữ TÊN MIỀN, bỏ ngay phần còn lại của địa chỉ;
  + chặn ứng dụng/trang web theo luật của phụ huynh và luôn báo lý do;
  + LUÔN hiện biểu tượng 🛡️ ở khay hệ thống (tự dừng nếu không hiện được).
Phần mềm KHÔNG: đọc tin nhắn/email/tài liệu, ghi phím, chụp màn hình,
  lưu URL đầy đủ hay tiêu đề cửa sổ, gửi dữ liệu cho bên thứ ba.

Chỉ tiếp tục nếu bạn là phụ huynh/người giám hộ hợp pháp, đây là máy của
trẻ do bạn giám hộ, và trẻ đã được cho biết. Theo Nghị định 13/2023/NĐ-CP
(Điều 20), trẻ từ đủ 7 tuổi cũng cần được hỏi ý kiến."""

# = ENROLL_CODE_LENGTH của server (tests/server/test_enroll_core.py kiểm tra).
# Chỉ kiểm hình dạng (8 chữ/số); mã đúng hay sai do server quyết định.
CODE_LENGTH = 8

# Mã trả về của CLI / EnrollError.code
OK, CANCELLED, UNREACHABLE, ENROLL_FAILED, INSECURE_HTTP, NOT_WRITABLE = 0, 1, 2, 3, 4, 5


class EnrollError(Exception):
    """Lỗi ghép đôi kèm mã (giống mã trả về của CLI) và thông điệp tiếng Việt."""

    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def normalize_code(s: Optional[str]) -> str:
    """Bỏ khoảng trắng, gạch nối; viết hoa (phụ huynh hay gõ 'abcd-efgh')."""
    return re.sub(r"[\s\-_.]", "", s or "").upper()


def valid_code(s: Optional[str]) -> bool:
    code = normalize_code(s)
    return len(code) == CODE_LENGTH and code.isascii() and code.isalnum()


def valid_pin(s: Optional[str]) -> bool:
    """Ô dấu vân tay để trống là hợp lệ (không chốt); nếu có phải là SHA-256 (64 hex)."""
    fp = normalize_fingerprint(s)
    return fp is None or bool(re.fullmatch(r"[0-9a-f]{64}", fp))


def normalize_server(url: Optional[str]) -> str:
    return (url or "").strip().rstrip("/")


def _insecure_remote(url: str) -> bool:
    """http:// tới máy KHÁC (không phải 127.0.0.1/localhost) = không có TLS."""
    from urllib.parse import urlparse

    u = urlparse(url or "")
    return u.scheme == "http" and (u.hostname or "") not in ("127.0.0.1", "localhost", "::1")


def validate_server(url: str, allow_http: bool = False) -> str:
    """Kiểm tra URL (không gọi mạng, không ghi gì). Trả về URL đã chuẩn hóa."""
    url = normalize_server(url)
    if not url:
        raise EnrollError(UNREACHABLE, "Chưa nhập địa chỉ server.")
    if not re.match(r"^https?://[^/\s]+", url):
        raise EnrollError(
            UNREACHABLE, "Địa chỉ server phải có dạng https://<máy>:<cổng> hoặc http://127.0.0.1:8000"
        )
    if _insecure_remote(url) and not allow_http:
        raise EnrollError(
            INSECURE_HTTP,
            f"{url} là HTTP không mã hóa tới máy khác: token sẽ đi dạng rõ trong mạng LAN "
            "(spec F5 yêu cầu TLS 1.2+ và chốt chứng chỉ). Hãy dùng https:// kèm dấu vân tay "
            "chứng chỉ (chép từ OGK Phụ huynh → Ghép máy của con). Chỉ trong phòng lab mới cho phép http.",
        )
    return url


def _ensure_writable() -> None:
    """Ghi lại đúng cấu hình đang có: biết ngay thư mục có ghi được không, TRƯỚC khi dùng
    mất mã ghép đôi."""
    try:
        agent_config.update_config({})
    except PermissionError as e:
        raise _not_writable(e) from e


def _not_writable(e: Exception) -> EnrollError:
    return EnrollError(
        NOT_WRITABLE,
        f"Không ghi được dữ liệu agent vào {agent_config.data_dir()} ({e.__class__.__name__}). "
        "Nếu máy đã cài OGK dạng Windows Service, hãy chạy công cụ ghép đôi với quyền Administrator.",
    )


def check_server(
    server: Optional[str] = None, pin: Optional[str] = None, allow_http: bool = False
) -> ServerClient:
    """Kiểm tra URL rồi thử kết nối (/api/health). KHÔNG lưu địa chỉ: gõ nhầm hay ghép không
    thành thì máy đã ghép vẫn giữ server cũ (client.enroll() mới lưu).
    pin=None: dấu vân tay đang lưu; pin='': không chốt chứng chỉ."""
    url = validate_server(server or agent_config.load_config().get("server_url"), allow_http)
    if pin and not valid_pin(pin):
        raise EnrollError(UNREACHABLE, "Dấu vân tay chứng chỉ phải là SHA-256 (64 ký tự hex).")
    _ensure_writable()
    client = ServerClient(url, pin)
    if not client.ping():
        raise EnrollError(
            UNREACHABLE,
            f"Không kết nối được tới server tại {client.base_url}.\n"
            + _why_unreachable(client.base_url, bool(client.cert_pin)),
        )
    return client


def _why_unreachable(url: str, pinned: bool) -> str:
    """Nói đúng chỗ hỏng: máy này chưa có mạng, hai máy không thấy nhau, OGK chưa mở hay sai
    chứng chỉ. Câu chung chung làm bố mẹ tưởng nhập sai (Wi-Fi quán cà phê, 25/12)."""
    from agent.net_watch import ipv4_addresses

    u = urlparse(url)
    local = u.hostname in ("localhost", "127.0.0.1", "::1")
    if not local and not ipv4_addresses():
        return "Máy này chưa có mạng. Hãy nối Wi-Fi hoặc cắm dây mạng rồi thử lại."
    try:
        port = u.port or (443 if u.scheme == "https" else 80)
        with socket.create_connection((u.hostname, port), timeout=3):
            pass
    except ConnectionRefusedError:
        return (
            "Tới được máy đó, nhưng OGK Phụ huynh chưa mở hoặc cổng bị sai (thường là 8000). "
            "Hãy mở OGK Phụ huynh trên máy của bố mẹ rồi thử lại."
        )
    except OSError:
        return (
            "Hai máy chưa thấy nhau qua mạng. Xem lại địa chỉ trong OGK Phụ huynh → Ghép máy của con, "
            "thử cả “Địa chỉ khác”, và cho hai máy vào cùng một Wi-Fi. Wi-Fi ở quán, trường học thường "
            "chặn các máy thấy nhau: hãy phát Wi-Fi từ điện thoại cho cả hai máy."
        )
    what = "chứng chỉ không khớp dấu vân tay, hoặc đó không phải" if pinned else "đó không phải"
    return (
        f"Có máy trả lời ở địa chỉ này, nhưng {what} OGK của bố mẹ. "
        "Hãy chép lại địa chỉ và dấu vân tay từ OGK Phụ huynh → Ghép máy của con."
    )


def _server_detail(e: Exception) -> str:
    """'Ghép đôi thất bại (404): <detail>' → '<detail>'."""
    msg = str(e)
    m = re.match(r"^Ghép đôi thất bại \((\d+)\): (.*)$", msg, re.S)
    if not m:
        return msg
    status, detail = int(m.group(1)), m.group(2)
    if status == 429 and not detail.startswith("Thử quá nhiều lần"):  # server cũ
        return "Thử ghép đôi quá nhiều lần. Hãy đợi một lúc rồi thử lại."
    return detail


def enroll_device(
    code: str, server: Optional[str] = None, pin: Optional[str] = None, allow_http: bool = False
) -> dict:
    """Ghép đôi máy này. Trả về tóm tắt; lỗi → EnrollError (code 2/3/4/5)."""
    code = normalize_code(code)
    if not valid_code(code):
        raise EnrollError(
            ENROLL_FAILED,
            f"Mã ghép đôi gồm {CODE_LENGTH} ký tự chữ và số (xem trên dashboard).",
        )
    client = check_server(server, pin, allow_http)
    from agent import config as agent_config

    # Khóa ký luật là riêng cho từng (server, máy): khác khóa cũ = ghép sang nơi khác.
    # Đọc TRƯỚC khi ghép vì client.enroll() thay thông tin cũ.
    old_key = agent_config.load_credentials().get("policy_signing_key")
    try:
        data = client.enroll(code)
    except PermissionError as e:
        raise _not_writable(e) from e
    except Exception as e:
        import requests

        if isinstance(e, requests.Timeout):
            raise EnrollError(
                UNREACHABLE,
                "Máy của bố mẹ trả lời chậm. Hãy thử lại; nếu báo mã đã dùng thì tạo mã mới trên dashboard.",
            ) from e
        if isinstance(e, requests.RequestException):
            raise EnrollError(UNREACHABLE, f"Mất kết nối tới server khi ghép đôi: {e}") from e
        raise EnrollError(ENROLL_FAILED, _server_detail(e)) from e

    # Ghép đôi = lần liên lạc thành công đầu tiên (mốc cho chế độ fail-closed)
    from agent import clock
    from agent.local_cache import LocalCache

    try:
        cache = LocalCache()
        # Đồng hồ tin cậy: mốc giờ + múi giờ của gia đình do server cấp (spec F1)
        clock.configure(cache)
        clock.on_server_time(data.get("server_time"), data.get("tz_offset_minutes"))
        if agent_config.load_credentials().get("policy_signing_key") != old_key:
            # Bộ đếm đang ở ngày sai thì kéo về hôm nay TRƯỚC khi bỏ hàng chờ, nếu không mất số phút đã dùng
            cache.get_usage_today()
            cache.get_today_activity()
            cache.reset_for_new_pairing()  # gồm done_commands: mã lệnh của server mới đếm lại từ 1
        cache.set_state("current_policy", data.get("policy") or {})
        cache.set_state("last_heartbeat_success_at", clock.utc_now().isoformat())
    except PermissionError as e:
        raise _not_writable(e) from e

    policy = data.get("policy") or {}
    return {
        "device_id": data["device_id"],
        "reenrolled": bool(data.get("reenrolled")),
        "child_name": data.get("child_name"),
        "server_url": client.base_url,
        "pinned": bool(client.cert_pin),
        "access_minutes": int(data.get("expires_in", 900)) // 60,
        "weekday_max_minutes": policy.get("weekday_max_minutes"),
        "weekend_max_minutes": policy.get("weekend_max_minutes"),
        "bedtime_start": policy.get("bedtime_start"),
        "bedtime_end": policy.get("bedtime_end"),
        "blocked_categories": policy.get("blocked_categories") or [],
    }


def in_bedtime(start: Optional[str], end: Optional[str], now: Optional[datetime] = None) -> bool:
    """Giờ hiện tại có nằm trong khung giờ ngủ (có thể qua nửa đêm) không."""
    if not start or not end:
        return False
    try:
        sh, sm = (int(x) for x in start.split(":"))
        eh, em = (int(x) for x in end.split(":"))
    except ValueError:
        return False
    now = now or datetime.now()
    t, s, e = now.hour * 60 + now.minute, sh * 60 + sm, eh * 60 + em
    if s == e:
        return False
    return s <= t < e if s < e else (t >= s or t < e)


def run_enrollment(
    code: str, server: str = None, pin: str = None, assume_yes: bool = False, allow_http: bool = False
) -> int:
    print()
    print("=" * 60)
    print("OGK AGENT - GHÉP ĐÔI MÁY")
    print("=" * 60)

    try:
        url = validate_server(server or agent_config.load_config().get("server_url"), allow_http)
    except EnrollError as e:
        print(f"TỪ CHỐI: {e.message}" if e.code == INSECURE_HTTP else e.message)
        if e.code == INSECURE_HTTP:
            print("  Dùng https://... kèm --pin <SHA-256 chứng chỉ>; chỉ trong lab mới thêm --allow-http.")
        return e.code
    if _insecure_remote(url):
        print("[CẢNH BÁO] Ghép đôi qua HTTP không mã hóa (--allow-http) — chỉ dùng trong phòng lab!")

    if agent_config.is_enrolled() and not assume_yes:
        print(f"Máy này đã được ghép đôi (device_id={agent_config.get('device_id')}).")
        if input("Ghép đôi lại? (y/N): ").strip().lower() != "y":
            print("Hủy.")
            return CANCELLED

    # Luồng đồng ý (spec F5 / docs/LEGAL_USE.md): người cài phải xác nhận tại máy
    print(CONSENT_TEXT)
    if not assume_yes and input("Xác nhận (y/N): ").strip().lower() != "y":
        print("Hủy — chưa ghép đôi.")
        return CANCELLED

    print(f"Server : {url}" + ("  (đã chốt chứng chỉ)" if pin else ""))
    try:
        s = enroll_device(code, url, pin, allow_http)
    except EnrollError as e:
        prefix = "Ghép đôi thất bại: " if e.code == ENROLL_FAILED else ""
        print(prefix + e.message)
        return e.code

    print()
    print("GHÉP ĐÔI THÀNH CÔNG")
    print("-" * 60)
    print(
        f"  Device ID : {s['device_id']}"
        + ("  (ghép lại máy cũ — giữ luật và lịch sử)" if s["reenrolled"] else "")
    )
    print(f"  Hồ sơ trẻ : {s['child_name']}")
    print(f"  Token     : access {s['access_minutes']} phút + refresh (lưu DPAPI)")
    print(
        f"  Hạn mức   : {s['weekday_max_minutes']} phút ngày thường / {s['weekend_max_minutes']} phút cuối tuần"
    )
    print(f"  Giờ ngủ   : {s['bedtime_start']} - {s['bedtime_end']}")
    print(f"  Nhóm chặn : {s['blocked_categories']}")
    if in_bedtime(s["bedtime_start"], s["bedtime_end"]):
        print()
        print("  [LƯU Ý] Bây giờ đang trong giờ ngủ: agent chạy lên sẽ KHÓA MÁY ngay.")
        print("          Đổi giờ ngủ trên dashboard (Sửa luật) nếu đang thử nghiệm.")
    print()
    print("Bước tiếp theo: python -m agent.main --dev   (biểu tượng khay sẽ hiện cho trẻ)")
    return OK


def main():
    parser = argparse.ArgumentParser(description="Ghép đôi máy với OGK Server")
    parser.add_argument("--code", "-c", required=True, help="Mã 8 ký tự từ dashboard (hạn 10 phút)")
    parser.add_argument("--server", help="URL server, vd https://192.168.1.10:8443")
    parser.add_argument(
        "--pin",
        help="SHA-256 chứng chỉ server (OGK Phụ huynh → Ghép máy của con; server chạy từ mã nguồn: scripts/gen_cert.py in ra)",
    )
    parser.add_argument(
        "--yes", "-y", action="store_true", help="Đã đọc và đồng ý điều kiện sử dụng (không hỏi lại)"
    )
    parser.add_argument(
        "--allow-http", action="store_true", help="(CHỈ phòng lab) cho phép ghép đôi qua http:// không mã hóa"
    )
    args = parser.parse_args()
    sys.exit(run_enrollment(args.code, args.server, args.pin, args.yes, args.allow_http))


if __name__ == "__main__":
    main()
