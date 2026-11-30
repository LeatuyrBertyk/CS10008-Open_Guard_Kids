"""Ghép đôi máy của trẻ với tài khoản phụ huynh (spec §2.3).

1. Phụ huynh tạo mã 8 ký tự trên dashboard (hạn 10 phút) — đây là bước
   phụ huynh xác nhận đồng ý giám sát máy NÀY.
2. Trên máy của trẻ: python -m agent.enroll --code <MÃ> [--server URL] [--pin SHA256]
3. Agent nhận device_id + access token 15 phút + refresh token + khóa ký
   policy riêng (lưu DPAPI trong credentials.bin).
"""

import argparse
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent import config as agent_config  # noqa: E402
from agent.client import ServerClient, normalize_fingerprint  # noqa: E402

CONSENT_TEXT = """
Phần mềm sẽ, trên máy này:
  + đếm thời gian dùng máy, ghi TÊN ứng dụng và TÊN MIỀN (vd youtube.com);
  + chặn ứng dụng/trang web theo luật của phụ huynh và luôn báo lý do;
  + LUÔN hiện biểu tượng 🛡️ ở khay hệ thống (tự dừng nếu không hiện được).
Phần mềm KHÔNG: đọc tin nhắn/email/tài liệu, ghi phím, chụp màn hình,
  lưu URL đầy đủ hay tiêu đề cửa sổ, gửi dữ liệu cho bên thứ ba.

Chỉ tiếp tục nếu bạn là phụ huynh/người giám hộ hợp pháp, đây là máy của
trẻ do bạn giám hộ, và trẻ đã được cho biết. Theo Nghị định 13/2023/NĐ-CP
(Điều 20), trẻ từ đủ 7 tuổi cũng cần được hỏi ý kiến (xem docs/LEGAL_USE.md)."""


def _insecure_remote(url: str) -> bool:
    """http:// tới máy KHÁC (không phải 127.0.0.1/localhost) = không có TLS."""
    from urllib.parse import urlparse

    u = urlparse(url or "")
    return u.scheme == "http" and (u.hostname or "") not in ("127.0.0.1", "localhost", "::1")


def run_enrollment(
    code: str, server: str = None, pin: str = None, assume_yes: bool = False, allow_http: bool = False
) -> int:
    print()
    print("=" * 60)
    print("OGK AGENT - GHÉP ĐÔI MÁY")
    print("=" * 60)

    updates = {}
    if server:
        updates["server_url"] = server.rstrip("/")
    if pin:
        updates["server_cert_sha256"] = normalize_fingerprint(pin)
    if updates:
        agent_config.update_config(updates)

    url = (server or agent_config.load_config().get("server_url") or "").rstrip("/")
    if _insecure_remote(url):
        if not allow_http:
            print(f"TỪ CHỐI: {url} là HTTP không mã hóa (spec F5 yêu cầu TLS 1.2+ và chốt chứng chỉ).")
            print("  Dùng https://... kèm --pin <SHA-256 chứng chỉ> (python scripts/gen_cert.py).")
            print("  Chỉ trong phòng lab mới thêm --allow-http.")
            return 4
        print("[CẢNH BÁO] Ghép đôi qua HTTP không mã hóa (--allow-http) — chỉ dùng trong phòng lab!")

    if agent_config.is_enrolled() and not assume_yes:
        print(f"Máy này đã được ghép đôi (device_id={agent_config.get('device_id')}).")
        if input("Ghép đôi lại? (y/N): ").strip().lower() != "y":
            print("Hủy.")
            return 1

    # Luồng đồng ý (spec F5 / docs/LEGAL_USE.md): người cài phải xác nhận tại máy
    print(CONSENT_TEXT)
    if not assume_yes and input("Xác nhận (y/N): ").strip().lower() != "y":
        print("Hủy — chưa ghép đôi.")
        return 1

    client = ServerClient()
    print(f"Server : {client.base_url}" + ("  (đã chốt chứng chỉ)" if client.cert_pin else ""))
    if not client.ping():
        print(f"Không kết nối được tới server tại {client.base_url}")
        print("  - Server đã chạy chưa?  - URL / dấu vân tay chứng chỉ đúng chưa?")
        return 2

    try:
        data = client.enroll(code)
    except Exception as e:
        print(f"Ghép đôi thất bại: {e}")
        return 3

    # Ghép đôi = lần liên lạc thành công đầu tiên (mốc cho chế độ fail-closed)
    from agent.local_cache import LocalCache

    cache = LocalCache()
    cache.set_state("last_heartbeat_success_at", datetime.utcnow().isoformat())
    cache.set_state("current_policy", data.get("policy") or {})
    # Đồng hồ tin cậy: mốc giờ + múi giờ của gia đình do server cấp (spec F1)
    from agent import clock

    clock.configure(cache)
    clock.on_server_time(data.get("server_time"), data.get("tz_offset_minutes"))

    policy = data.get("policy", {})
    print()
    print("GHÉP ĐÔI THÀNH CÔNG")
    print("-" * 60)
    print(f"  Device ID : {data['device_id']}")
    print(f"  Hồ sơ trẻ : {data['child_name']}")
    print(f"  Token     : access {data.get('expires_in', 900) // 60} phút + refresh (lưu DPAPI)")
    print(
        f"  Hạn mức   : {policy.get('weekday_max_minutes')} phút ngày thường / "
        f"{policy.get('weekend_max_minutes')} phút cuối tuần"
    )
    print(f"  Giờ ngủ   : {policy.get('bedtime_start')} - {policy.get('bedtime_end')}")
    print(f"  Nhóm chặn : {policy.get('blocked_categories')}")
    print()
    print("Bước tiếp theo: python -m agent.main --dev   (biểu tượng khay sẽ hiện cho trẻ)")
    return 0


def main():
    parser = argparse.ArgumentParser(description="Ghép đôi máy với OGK Server")
    parser.add_argument("--code", "-c", required=True, help="Mã 8 ký tự từ dashboard (hạn 10 phút)")
    parser.add_argument("--server", help="URL server, vd https://192.168.1.10:8443")
    parser.add_argument("--pin", help="SHA-256 chứng chỉ server (in ra bởi scripts/gen_cert.py)")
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
