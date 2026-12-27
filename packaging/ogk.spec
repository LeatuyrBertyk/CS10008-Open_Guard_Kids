# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller: đóng gói agent thành thư mục dist/OGK (onedir) gồm 2 chương trình
dùng chung thư viện:

  OGK.exe          service OGKAgent / biểu tượng khay / bộ cài gọi (--install, --cleanup)
  OGK-GhepDoi.exe  cửa sổ ghép đôi cho phụ huynh

Chọn onedir (không onefile): tiến trình khay chính là OGK.exe — điều kiện để
service nhận ra khay thật (agent/tray_identity.py) — và khởi động nhanh.

Chạy qua packaging/build_windows.ps1 (cần chạy packaging/prepare_build.py trước để có biểu tượng).
"""

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).resolve().parent  # noqa: F821 — SPECPATH do PyInstaller cung cấp
sys.path.insert(0, str(ROOT))

ICON = ROOT / "build" / "packaging" / "ogk.ico"
ICON = str(ICON) if ICON.exists() else None

HIDDEN = (
    collect_submodules("agent")
    + collect_submodules("shared", filter=lambda name: name != "shared.schemas")
    + [
        # pywin32: service + khởi chạy khay trong phiên người dùng
        "servicemanager",
        "win32service",
        "win32serviceutil",
        "win32event",
        "win32ts",
        "win32profile",
        "win32process",
        "win32con",
        "win32timezone",
        "pywintypes",
        # khay hệ thống, DNS proxy
        "pystray._win32",
        "PIL.ImageDraw",
        "dnslib.server",
    ]
)

# Phía server và công cụ phát triển không cần trên máy của trẻ
EXCLUDES = [
    "server",
    "shared.schemas",
    "fastapi",
    "uvicorn",
    "starlette",
    "sqlalchemy",
    "jinja2",
    "pydantic",
    "slowapi",
    "jose",
    "bcrypt",
    "pytest",
    "IPython",
    "matplotlib",
    "numpy",
]


def analysis(script):
    return Analysis(  # noqa: F821
        [str(ROOT / "packaging" / script)],
        pathex=[str(ROOT)],
        hiddenimports=HIDDEN,
        excludes=EXCLUDES,
        noarchive=False,
    )


a_agent = analysis("entry_agent.py")
a_enroll = analysis("entry_enroll.py")

exe_agent = EXE(  # noqa: F821
    PYZ(a_agent.pure),  # noqa: F821
    a_agent.scripts,
    [],
    exclude_binaries=True,
    name="OGK",
    console=False,  # khay/service không hiện cửa sổ console
    icon=ICON,
    upx=False,
)
exe_enroll = EXE(  # noqa: F821
    PYZ(a_enroll.pure),  # noqa: F821
    a_enroll.scripts,
    [],
    exclude_binaries=True,
    name="OGK-GhepDoi",
    console=False,
    icon=ICON,
    upx=False,
)

coll = COLLECT(  # noqa: F821
    exe_agent,
    a_agent.binaries,
    a_agent.datas,
    exe_enroll,
    a_enroll.binaries,
    a_enroll.datas,
    name="OGK",
    upx=False,
)
