"""Thư mục dữ liệu của ứng dụng OGK Phụ huynh.

Server chạy bằng tài khoản Windows của bố mẹ (không phải service SYSTEM), nên dữ
liệu nằm trong %LOCALAPPDATA%\\OGK-PhuHuynh của chính tài khoản đó: DB, chứng
chỉ + khóa riêng TLS, khóa bí mật (DPAPI theo người dùng), nhật ký. Tài khoản
khác trên máy (kể cả của con nếu dùng chung máy) không đọc được.
"""

import os
import sys
from pathlib import Path

APP_NAME = "OGK-PhuHuynh"
EXE_NAME = "OGK-PhuHuynh.exe"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def data_dir() -> Path:
    env = os.environ.get("OGK_PARENT_DATA_DIR")
    if env:
        return Path(env)
    base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
    return Path(base) / APP_NAME


def db_path() -> Path:
    return data_dir() / "ogk.db"


def certs_dir() -> Path:
    return data_dir() / "certs"


def secrets_dir() -> Path:
    return data_dir() / "secrets"


def logs_dir() -> Path:
    return data_dir() / "logs"


def webview_dir() -> Path:
    """Hồ sơ riêng của cửa sổ app (Edge --app): lưu phiên đăng nhập dashboard."""
    return data_dir() / "webview"


def state_file() -> Path:
    return data_dir() / "state.json"
