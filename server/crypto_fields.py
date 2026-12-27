"""Mã hóa trường nhạy cảm bằng AES-256-GCM (spec F5 "Dữ liệu lưu trữ").

Khóa: OGK_DATA_KEY (base64, 32 byte) hoặc kho bí mật (shared.secrets_store)
— không hardcode. Mỗi giá trị có nonce 96-bit ngẫu nhiên riêng; định dạng
lưu: "enc:v1:" + base64(nonce || ciphertext||tag).

Dùng như kiểu cột SQLAlchemy: `Column(EncryptedString(255))`. Giá trị cũ
dạng rõ (DB trước khi bật mã hóa) vẫn đọc được — sẽ được mã hóa khi ghi lại.
"""

import base64
import json
import os

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.types import Text, TypeDecorator

from shared.secrets_store import get_secret_bytes

_PREFIX = "enc:v1:"
_aes = None


def _cipher() -> AESGCM:
    global _aes
    if _aes is None:
        key = get_secret_bytes("data", "OGK_DATA_KEY", 32)
        if len(key) not in (16, 24, 32):
            import hashlib

            key = hashlib.sha256(key).digest()
        _aes = AESGCM(key)
    return _aes


def reset_cipher() -> None:
    """Dùng trong test khi đổi khóa."""
    global _aes
    _aes = None


def encrypt_str(plain: str, aad: bytes = b"ogk") -> str:
    nonce = os.urandom(12)
    ct = _cipher().encrypt(nonce, plain.encode("utf-8"), aad)
    return _PREFIX + base64.b64encode(nonce + ct).decode("ascii")


def decrypt_str(value: str, aad: bytes = b"ogk") -> str:
    if not isinstance(value, str) or not value.startswith(_PREFIX):
        return value  # dữ liệu cũ chưa mã hóa
    raw = base64.b64decode(value[len(_PREFIX) :])
    return _cipher().decrypt(raw[:12], raw[12:], aad).decode("utf-8")


def is_encrypted(value) -> bool:
    return isinstance(value, str) and value.startswith(_PREFIX)


class EncryptedString(TypeDecorator):
    """Cột chuỗi được mã hóa AES-GCM trong DB, rõ trong Python."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_str(str(value))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        try:
            return decrypt_str(value)
        except Exception:
            return "[không giải mã được]"


class EncryptedJSON(TypeDecorator):
    """JSON được mã hóa AES-GCM."""

    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        return encrypt_str(json.dumps(value, ensure_ascii=False))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        try:
            plain = decrypt_str(value)
            return json.loads(plain) if isinstance(plain, str) else plain
        except Exception:
            return None
