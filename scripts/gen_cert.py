"""Tạo chứng chỉ TLS tự ký cho OGK Server + in dấu vân tay SHA-256 để agent chốt.

    python scripts/gen_cert.py                       # localhost + 127.0.0.1 + IP LAN tự dò
    python scripts/gen_cert.py --host 192.168.1.10   # thêm IP/tên máy chủ (lặp lại được)

Agent ghép đôi với chứng chỉ đã chốt (spec F5 — chống MITM trong LAN):
    python -m agent.enroll --code <MÃ> --server https://192.168.1.10:8443 --pin <SHA256>
"""

import argparse
import datetime as dt
import ipaddress
import socket
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parent.parent


def _lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))  # không gửi gói nào, chỉ chọn card mạng
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", action="append", default=[], help="IP hoặc tên máy chủ thêm vào SAN")
    ap.add_argument("--out", default=str(ROOT / "certs"), help="Thư mục ghi cert.pem/key.pem")
    ap.add_argument("--days", type=int, default=365)
    a = ap.parse_args(argv)

    names = ["localhost", "127.0.0.1", socket.gethostname()]
    lan = _lan_ip()
    if lan:
        names.append(lan)
    names += a.host
    san, seen = [], set()
    for n in names:
        if not n or n in seen:
            continue
        seen.add(n)
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            san.append(x509.DNSName(n))

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
                         x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OGK Parental Control"),
                         x509.NameAttribute(NameOID.COMMON_NAME, names[0])])
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - dt.timedelta(minutes=5)).not_valid_after(now + dt.timedelta(days=a.days))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))

    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "key.pem").write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                                    serialization.PrivateFormat.PKCS8,
                                                    serialization.NoEncryption()))
    (out / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    fp = cert.fingerprint(hashes.SHA256()).hex()

    print(f"Đã tạo {out / 'cert.pem'} và {out / 'key.pem'} (hạn {a.days} ngày)")
    print("SAN:", ", ".join(n for n in seen))
    print("\nDấu vân tay SHA-256 (dùng cho --pin khi ghép đôi agent):")
    print("  " + fp)
    print("\nChạy server HTTPS:  set OGK_USE_HTTPS=true  &&  python -m server.main")
    print(f"Ghép đôi agent:     python -m agent.enroll --code <MÃ> --server https://{lan or 'IP_SERVER'}:8000 --pin {fp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
