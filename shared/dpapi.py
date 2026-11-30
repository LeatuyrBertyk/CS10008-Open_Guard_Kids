"""DPAPI qua ctypes (spec F5: bảo vệ khóa bằng DPAPI, không cần pywin32).

CryptProtectData/CryptUnprotectData của crypt32.dll. Phạm vi mặc định
LocalMachine: service (LocalSystem) và tiến trình admin trên CÙNG máy giải
mã được; chép tệp sang máy khác thì không giải mã được. Bảo vệ khỏi tài
khoản chuẩn của trẻ nhờ ACL thư mục (scripts/install_service.bat).

Không phải Windows (CI/Linux) → trả None, nơi gọi tự dùng phương án dự phòng.
"""

import sys
from typing import Optional

CRYPTPROTECT_UI_FORBIDDEN = 0x1
CRYPTPROTECT_LOCAL_MACHINE = 0x4
_ENTROPY = b"ogk-parental-control"


def available() -> bool:
    return sys.platform == "win32"


def _api():
    import ctypes
    from ctypes import wintypes

    class DATA_BLOB(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        wintypes.LPCWSTR,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.POINTER(DATA_BLOB),
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(DATA_BLOB),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    return ctypes, DATA_BLOB, crypt32, kernel32


def _blob(ctypes, DATA_BLOB, data: bytes):
    buf = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def protect(data: bytes, machine_scope: bool = True) -> Optional[bytes]:
    if not available():
        return None
    try:
        ctypes, DATA_BLOB, crypt32, kernel32 = _api()
        inp, _b1 = _blob(ctypes, DATA_BLOB, data)
        ent, _b2 = _blob(ctypes, DATA_BLOB, _ENTROPY)
        out = DATA_BLOB()
        flags = CRYPTPROTECT_UI_FORBIDDEN | (CRYPTPROTECT_LOCAL_MACHINE if machine_scope else 0)
        if not crypt32.CryptProtectData(
            ctypes.byref(inp), "ogk", ctypes.byref(ent), None, None, flags, ctypes.byref(out)
        ):
            return None
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
    except Exception:
        return None


def unprotect(blob: bytes) -> Optional[bytes]:
    if not available():
        return None
    try:
        ctypes, DATA_BLOB, crypt32, kernel32 = _api()
        inp, _b1 = _blob(ctypes, DATA_BLOB, blob)
        ent, _b2 = _blob(ctypes, DATA_BLOB, _ENTROPY)
        out = DATA_BLOB()
        if not crypt32.CryptUnprotectData(
            ctypes.byref(inp),
            None,
            ctypes.byref(ent),
            None,
            None,
            CRYPTPROTECT_UI_FORBIDDEN,
            ctypes.byref(out),
        ):
            return None
        try:
            return ctypes.string_at(out.pbData, out.cbData)
        finally:
            kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))
    except Exception:
        return None
