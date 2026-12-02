"""Chứng chỉ TLS tự ký của OGK Server + dấu vân tay SHA-256 để agent chốt (spec F5).

Dùng chung cho `scripts/gen_cert.py`, ứng dụng "OGK Phụ huynh" (parent_app) và
endpoint `/api/server-info` (dashboard hiện sẵn SHA-256 cho phụ huynh chép).

Dấu vân tay = SHA-256 của chứng chỉ dạng DER — đúng giá trị agent so bằng urllib3
`assert_fingerprint` (agent/client.py: PinnedAdapter). Vì agent chốt theo dấu vân
tay (không theo tên/IP trong SAN), đổi IP không cần tạo lại chứng chỉ; còn tạo
lại chứng chỉ thì MỌI máy con phải ghép lại.
"""

import datetime as dt
import hashlib
import ipaddress
import socket
import ssl
from pathlib import Path
from typing import Iterable, List, Optional, Tuple


def lan_ip() -> Optional[str]:
    """IP của card mạng dùng để ra ngoài (không gửi gói nào)."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return None


def lan_ips() -> List[str]:
    """Mọi IPv4 LAN của máy (bỏ loopback/link-local), IP ra ngoài đứng đầu."""
    out: List[str] = []
    first = lan_ip()
    if first:
        out.append(first)
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in out and not ip.startswith(("127.", "169.254.")):
                out.append(ip)
    except OSError:
        pass
    return out


def fingerprint_of_pem(pem: str) -> str:
    return hashlib.sha256(ssl.PEM_cert_to_DER_cert(pem)).hexdigest()


def fingerprint_of(cert_path) -> Optional[str]:
    try:
        return fingerprint_of_pem(Path(cert_path).read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def generate(out_dir, hosts: Iterable[str] = (), days: int = 365) -> Tuple[str, List[str]]:
    """Tạo cert.pem + key.pem (EC P-256, tự ký) trong out_dir. Trả (SHA-256, SAN)."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    names = ["localhost", "127.0.0.1", socket.gethostname()] + lan_ips() + list(hosts)
    san, seen = [], []
    for n in names:
        if not n or n in seen:
            continue
        seen.append(n)
        try:
            san.append(x509.IPAddress(ipaddress.ip_address(n)))
        except ValueError:
            san.append(x509.DNSName(n))

    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.COUNTRY_NAME, "VN"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OGK Parental Control"),
            x509.NameAttribute(NameOID.COMMON_NAME, seen[0]),
        ]
    )
    now = dt.datetime.now(dt.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=days))
        .add_extension(x509.SubjectAlternativeName(san), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    (out / "key.pem").write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    (out / "cert.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert.fingerprint(hashes.SHA256()).hex(), seen
