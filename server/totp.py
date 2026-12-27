"""TOTP hai yếu tố cho phụ huynh (spec F5 — điểm cộng). RFC 6238 / RFC 4226.

Tự cài đặt (HMAC-SHA1, 6 chữ số, bước 30 giây) — tương thích Google
Authenticator, Microsoft Authenticator, Aegis... Bí mật lưu mã hóa AES-GCM
trong DB (cột EncryptedString). Chống phát lại: mỗi bước thời gian chỉ dùng
được một lần (users.totp_last_step).
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from typing import Optional
from urllib.parse import quote

DIGITS = 6
STEP_SECONDS = 30
WINDOW = 1  # chấp nhận lệch ±1 bước (±30 giây) do đồng hồ điện thoại
ISSUER = "OGK Parental Control"


def new_secret() -> str:
    """Bí mật 160 bit, base32 (không '=' — dạng ứng dụng xác thực mong đợi)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _key(secret: str) -> bytes:
    s = (secret or "").strip().replace(" ", "").upper()
    return base64.b32decode(s + "=" * (-len(s) % 8))


def readable(secret: Optional[str]) -> bool:
    """False nếu bí mật trong DB không giải mã được (khóa dữ liệu của máy chủ đã đổi)."""
    try:
        return bool(_key(secret))
    except ValueError:
        return False


def hotp(secret: str, counter: int) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", counter), hashlib.sha1).digest()
    off = digest[-1] & 0x0F
    code = (struct.unpack(">I", digest[off : off + 4])[0] & 0x7FFFFFFF) % (10**DIGITS)
    return str(code).zfill(DIGITS)


def current_step(now: Optional[float] = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def totp(secret: str, now: Optional[float] = None) -> str:
    return hotp(secret, current_step(now))


def verify(
    secret: str, code: str, last_step: Optional[int] = None, now: Optional[float] = None
) -> Optional[int]:
    """Trả bước thời gian khớp (để lưu chống phát lại) hoặc None nếu sai/đã dùng."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    if len(code) != DIGITS or not readable(secret):
        return None
    step = current_step(now)
    for s in range(step - WINDOW, step + WINDOW + 1):
        if last_step is not None and s <= int(last_step):
            continue
        if hmac.compare_digest(hotp(secret, s), code):
            return s
    return None


def provisioning_uri(secret: str, username: str) -> str:
    label = quote(f"{ISSUER}:{username}")
    return (
        f"otpauth://totp/{label}?secret={secret}&issuer={quote(ISSUER)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP_SECONDS}"
    )


def qr_svg_data_uri(uri: str) -> Optional[str]:
    """Mã QR (SVG, data URI) của otpauth:// để quét bằng ứng dụng xác thực.

    Tạo NGAY trên server (thư viện segno, thuần Python) — không gửi bí mật TOTP
    cho dịch vụ tạo QR bên ngoài. Thiếu segno → None (trang vẫn cho nhập khóa tay)."""
    try:
        import segno
    except ImportError:
        return None
    return segno.make(uri, error="m", micro=False).svg_data_uri(scale=5, border=3, dark="#111827")
