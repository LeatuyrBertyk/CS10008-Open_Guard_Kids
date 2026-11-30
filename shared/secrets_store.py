"""Kho bí mật (spec F5: "khóa lấy từ biến môi trường hoặc DPAPI, không hardcode").

Thứ tự lấy một khóa:
1. Biến môi trường (vd OGK_JWT_SECRET) — cách khuyến nghị khi triển khai.
2. Tệp khóa trong thư mục bí mật (ngoài mã nguồn, đã .gitignore).
   Trên Windows, nội dung tệp được bảo vệ bằng DPAPI (CryptProtectData,
   phạm vi LocalMachine, qua ctypes — shared/dpapi.py); ngoài Windows thì
   lưu base64 và dựa vào ACL thư mục (chỉ SYSTEM/Administrators — scripts/install_*.bat).
3. Lần đầu chạy: sinh khóa ngẫu nhiên (secrets.token_bytes) rồi lưu như (2).

KHÔNG có giá trị mặc định nào được viết cứng trong mã nguồn.
"""

import base64
import os
import secrets
import threading
from pathlib import Path
from typing import Optional

_lock = threading.Lock()
_cache: dict = {}


def _default_dir() -> Path:
    env = os.environ.get("OGK_SECRETS_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parent.parent / ".secrets"


def _dpapi_protect(data: bytes) -> Optional[bytes]:
    from shared import dpapi
    return dpapi.protect(data, machine_scope=True)


def _dpapi_unprotect(blob: bytes) -> Optional[bytes]:
    from shared import dpapi
    return dpapi.unprotect(blob)


def _read_file(path: Path) -> Optional[bytes]:
    raw = path.read_bytes()
    if raw.startswith(b"DPAPI:"):
        return _dpapi_unprotect(base64.b64decode(raw[6:]))
    if raw.startswith(b"B64:"):
        return base64.b64decode(raw[4:])
    return None


def _write_file(path: Path, value: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    protected = _dpapi_protect(value)
    if protected is not None:
        content = b"DPAPI:" + base64.b64encode(protected)
    else:
        content = b"B64:" + base64.b64encode(value)
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(content)
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def get_secret_bytes(name: str, env_var: str, nbytes: int = 32,
                     directory: Optional[Path] = None) -> bytes:
    """Lấy (hoặc sinh lần đầu) một khóa bí mật dạng bytes."""
    env_val = os.environ.get(env_var)
    if env_val:
        try:
            decoded = base64.urlsafe_b64decode(env_val + "=" * (-len(env_val) % 4))
            if len(decoded) >= 16:
                return decoded
        except Exception:
            pass
        return env_val.encode("utf-8")

    directory = directory or _default_dir()
    key = (str(directory), name)
    with _lock:
        if key in _cache:
            return _cache[key]
        path = directory / f"{name}.key"
        value = None
        if path.exists():
            try:
                value = _read_file(path)
            except Exception:
                value = None
        if not value:
            value = secrets.token_bytes(nbytes)
            _write_file(path, value)
        _cache[key] = value
        return value


def get_secret_str(name: str, env_var: str, nbytes: int = 32) -> str:
    return base64.urlsafe_b64encode(get_secret_bytes(name, env_var, nbytes)).decode().rstrip("=")


def clear_cache() -> None:
    with _lock:
        _cache.clear()
