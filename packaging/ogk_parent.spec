# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller: ứng dụng "OGK Phụ huynh" → dist/OGK-PhuHuynh (onedir).

  OGK-PhuHuynh.exe   máy chủ OGK (FastAPI/uvicorn) + biểu tượng khay + mở cửa sổ app

Gói server/ nguyên vẹn kèm template/static (server/config.PROJECT_ROOT = thư mục
_internal khi chạy bản build). Không gói agent/ — máy của bố mẹ không bị quản lý.

Chạy qua packaging/build_windows.ps1 -Target parent.
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 — SPECPATH do PyInstaller cung cấp
sys.path.insert(0, str(ROOT))

ICON = ROOT / "build" / "packaging" / "ogk_parent.ico"
ICON = str(ICON) if ICON.exists() else None

HIDDEN = (
    collect_submodules("server")
    + collect_submodules("parent_app")
    + collect_submodules("shared")
    # uvicorn chọn loop/giao thức HTTP/WebSocket bằng import động
    + collect_submodules("uvicorn")
    + collect_submodules("websockets")
    + collect_submodules("slowapi")
    + collect_submodules("limits")
    + collect_submodules("jose")
    + collect_submodules("multipart")
    + collect_submodules("python_multipart")
    + collect_submodules("sqlalchemy.dialects.sqlite")
    + collect_submodules("segno")  # mã QR cho xác thực hai lớp (tạo tại máy, không gọi dịch vụ ngoài)
    + [
        "pystray._win32",
        "PIL.ImageDraw",
        "bcrypt",
        "jinja2",
        "h11",
        "httptools",
    ]
)

EXCLUDES = [
    "agent",
    "pytest",
    "IPython",
    "matplotlib",
    "numpy",
    "pandas",
    "dnslib",
    "psutil",
]

DATAS = [
    (str(ROOT / "server" / "templates"), "server/templates"),
    (str(ROOT / "server" / "static"), "server/static"),
]

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "entry_parent.py")],
    pathex=[str(ROOT)],
    hiddenimports=HIDDEN,
    excludes=EXCLUDES,
    datas=DATAS,
    noarchive=False,
)

exe = EXE(  # noqa: F821
    PYZ(a.pure),  # noqa: F821
    a.scripts,
    [],
    exclude_binaries=True,
    name="OGK-PhuHuynh",
    console=False,  # ứng dụng khay: không hiện cửa sổ console
    icon=ICON,
    upx=False,
)

coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="OGK-PhuHuynh",
    upx=False,
)
