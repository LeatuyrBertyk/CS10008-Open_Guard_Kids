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
import logging
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Optional

logger = logging.getLogger("ogk.secrets")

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


READ_ATTEMPTS = 3
READ_RETRY_SECONDS = 0.3


def _load_existing(path: Path) -> Optional[bytes]:
    """Đọc khóa đã có. Đọc không được (hỏng, hoặc giải mã DPAPI thất bại vì đổi máy /
    đổi tài khoản Windows) thì ĐỔI TÊN giữ lại tệp cũ rồi mới cho tạo khóa mới: ghi đè
    là mất hẳn mọi dữ liệu đã mã hóa bằng khóa đó, dù sau này đọc lại được."""
    error: Optional[Exception] = None
    for attempt in range(READ_ATTEMPTS):  # tệp có thể đang bị trình diệt virus / sao lưu giữ
        if attempt:
            time.sleep(READ_RETRY_SECONDS)
        try:
            value = _read_file(path)
            if value:
                return value
            error = None
        except Exception as e:
            error = e
    kept = path.with_name(f"{path.name}.khong-doc-duoc-{time.strftime('%Y%m%d-%H%M%S')}")
    logger.error(
        f"Không đọc được khóa {path.name} ({error or 'nội dung không hợp lệ'}). Giữ tệp cũ tại {kept} "
        "và tạo khóa mới: dữ liệu mã hóa bằng khóa cũ chỉ đọc lại được khi khôi phục tệp này."
    )
    os.replace(path, kept)  # không đổi tên được thì dừng ở đây, không ghi đè
    return None


def get_secret_bytes(name: str, env_var: str, nbytes: int = 32, directory: Optional[Path] = None) -> bytes:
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
        value = _load_existing(path) if path.exists() else None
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
