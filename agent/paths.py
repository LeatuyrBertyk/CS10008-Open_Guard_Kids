"""Đường dẫn của agent ở hai dạng chạy.

- Dev (mã nguồn + Python): gốc dự án, dữ liệu trong thư mục ``agent/``.
- Bản cài (OGK-Setup.exe, đóng gói PyInstaller — ``sys.frozen``): chương trình
  nằm trong ``C:\\Program Files\\OGK`` (chỉ Administrators ghi được), dữ liệu
  trong ``%ProgramData%\\OGK`` (ACL chỉ SYSTEM/Administrators ghi — đặt bởi
  ``OGK.exe --setup-data`` khi cài).

Biến môi trường ``OGK_AGENT_DATA_DIR`` luôn được ưu tiên (test, cài đặt cũ
bằng scripts/install_service.bat).
"""

import os
import sys
from pathlib import Path

AGENT_EXE = "OGK.exe"
ENROLL_EXE = "OGK-GhepDoi.exe"
SERVICE_NAME = "OGKAgent"


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def project_root() -> Path:
    return Path(__file__).resolve().parent.parent


def app_dir() -> Path:
    """Thư mục chứa chương trình: thư mục của exe (bản cài) hoặc gốc dự án (dev)."""
    if is_frozen():
        return Path(sys.executable).resolve().parent
    return project_root()


def agent_exe() -> Path:
    return app_dir() / AGENT_EXE


def enroll_exe() -> Path:
    return app_dir() / ENROLL_EXE


def program_data_dir() -> Path:
    return Path(os.environ.get("ProgramData") or r"C:\ProgramData") / "OGK"


def default_data_dir() -> Path:
    env = os.environ.get("OGK_AGENT_DATA_DIR")
    if env:
        return Path(env)
    if is_frozen():
        return program_data_dir()
    return project_root() / "agent"


def apply_window_icon(root) -> None:
    """Bản cài: cửa sổ Tk dùng biểu tượng chiếc khiên nhúng trong exe (thay lông vũ của Tk)."""
    if not is_frozen():
        return
    try:
        root.iconbitmap(default=sys.executable)
    except Exception:
        pass


def user_log_dir() -> Path:
    """Nơi khay (chạy bằng tài khoản của trẻ — không ghi được ProgramData) ghi log."""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "OGK"
