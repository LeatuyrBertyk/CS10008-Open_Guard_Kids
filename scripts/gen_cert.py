"""Tạo chứng chỉ TLS tự ký cho OGK Server + in dấu vân tay SHA-256 để agent chốt.

    python scripts/gen_cert.py                       # localhost + 127.0.0.1 + IP LAN tự dò
    python scripts/gen_cert.py --host 192.168.1.10   # thêm IP/tên máy chủ (lặp lại được)

Agent ghép đôi với chứng chỉ đã chốt (spec F5 — chống MITM trong LAN):
    python -m agent.enroll --code <MÃ> --server https://192.168.1.10:8443 --pin <SHA256>

Ứng dụng "OGK Phụ huynh" tự tạo chứng chỉ (cùng hàm server/certs.py: generate)
nên không cần chạy tệp này khi dùng bộ cài.
"""

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.certs import generate, lan_ip  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", action="append", default=[], help="IP hoặc tên máy chủ thêm vào SAN")
    ap.add_argument("--out", default=str(ROOT / "certs"), help="Thư mục ghi cert.pem/key.pem")
    ap.add_argument("--days", type=int, default=365)
    a = ap.parse_args(argv)

    fp, names = generate(a.out, a.host, a.days)
    out = Path(a.out)
    lan = lan_ip()
    print(f"Đã tạo {out / 'cert.pem'} và {out / 'key.pem'} (hạn {a.days} ngày)")
    print("SAN:", ", ".join(names))
    print("\nDấu vân tay SHA-256 (dùng cho --pin khi ghép đôi agent):")
    print("  " + fp)
    print("\nChạy server HTTPS:  set OGK_USE_HTTPS=true  &&  python -m server.main")
    print(
        f"Ghép đôi agent:     python -m agent.enroll --code <MÃ> --server https://{lan or 'IP_SERVER'}:8000 --pin {fp}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
