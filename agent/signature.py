"""Đọc chữ ký số (Authenticode) của một tệp .exe bằng API có sẵn của Windows.

Dùng cho chương trình cài trong thư mục mà trẻ GHI được (Zalo cài ở %LOCALAPPDATA%):
ở đó tên tệp và đường dẫn không chứng minh được gì, chỉ chữ ký của nhà phát hành là
không tự tạo được. Sửa một byte trong tệp là chữ ký hỏng.
"""

import ctypes
import os
from ctypes import wintypes
from typing import Optional


class _GUID(ctypes.Structure):
    _fields_ = [
        ("d1", wintypes.DWORD),
        ("d2", wintypes.WORD),
        ("d3", wintypes.WORD),
        ("d4", ctypes.c_ubyte * 8),
    ]


class _FileInfo(ctypes.Structure):  # WINTRUST_FILE_INFO
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pcwszFilePath", wintypes.LPCWSTR),
        ("hFile", wintypes.HANDLE),
        ("pgKnownSubject", ctypes.c_void_p),
    ]


class _TrustData(ctypes.Structure):  # WINTRUST_DATA
    _fields_ = [
        ("cbStruct", wintypes.DWORD),
        ("pPolicyCallbackData", ctypes.c_void_p),
        ("pSIPClientData", ctypes.c_void_p),
        ("dwUIChoice", wintypes.DWORD),
        ("fdwRevocationChecks", wintypes.DWORD),
        ("dwUnionChoice", wintypes.DWORD),
        ("pFile", ctypes.POINTER(_FileInfo)),
        ("dwStateAction", wintypes.DWORD),
        ("hWVTStateData", wintypes.HANDLE),
        ("pwszURLReference", wintypes.LPCWSTR),
        ("dwProvFlags", wintypes.DWORD),
        ("dwUIContext", wintypes.DWORD),
        ("pSignatureSettings", ctypes.c_void_p),
    ]


class _ProviderCert(ctypes.Structure):  # phần đầu của CRYPT_PROVIDER_CERT
    _fields_ = [("cbStruct", wintypes.DWORD), ("pCert", ctypes.c_void_p)]


_VERIFY_V2 = _GUID(
    0xAAC56B, 0xCD44, 0x11D0, (ctypes.c_ubyte * 8)(0x8C, 0xC2, 0x00, 0xC0, 0x4F, 0xC2, 0x95, 0xEE)
)
_UI_NONE, _CHOICE_FILE, _STATE_VERIFY, _STATE_CLOSE = 2, 1, 1, 2
_REVOCATION_NONE = 0x10  # không hỏi máy chủ thu hồi: máy đang khóa / mất mạng vẫn kiểm được
_NAME_ATTR, _OID_ORGANIZATION = 3, ctypes.c_char_p(b"2.5.4.10")


def signer_organization(path: str) -> Optional[str]:
    """Tên tổ chức đã ký tệp; None nếu tệp không có chữ ký, chữ ký hỏng hoặc không được
    Windows tin. Đọc cả tệp nên tệp trăm MB mất vài giây: gọi ở luồng phụ."""
    if os.name != "nt":
        return None
    trust, crypt = ctypes.WinDLL("wintrust"), ctypes.WinDLL("crypt32")
    trust.WinVerifyTrust.argtypes = [wintypes.HWND, ctypes.POINTER(_GUID), ctypes.POINTER(_TrustData)]
    trust.WinVerifyTrust.restype = wintypes.LONG
    trust.WTHelperProvDataFromStateData.argtypes = [wintypes.HANDLE]
    trust.WTHelperProvDataFromStateData.restype = ctypes.c_void_p
    trust.WTHelperGetProvSignerFromChain.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    trust.WTHelperGetProvSignerFromChain.restype = ctypes.c_void_p
    trust.WTHelperGetProvCertFromChain.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    trust.WTHelperGetProvCertFromChain.restype = ctypes.POINTER(_ProviderCert)
    crypt.CertGetNameStringW.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_char_p,
        wintypes.LPWSTR,
        wintypes.DWORD,
    ]
    crypt.CertGetNameStringW.restype = wintypes.DWORD

    info = _FileInfo(ctypes.sizeof(_FileInfo), str(path), None, None)
    data = _TrustData(cbStruct=ctypes.sizeof(_TrustData), pFile=ctypes.pointer(info))
    data.dwUIChoice, data.dwUnionChoice = _UI_NONE, _CHOICE_FILE
    data.dwStateAction, data.dwProvFlags = _STATE_VERIFY, _REVOCATION_NONE
    no_window = wintypes.HWND(-1)
    try:
        if trust.WinVerifyTrust(no_window, ctypes.byref(_VERIFY_V2), ctypes.byref(data)) != 0:
            return None
        prov = trust.WTHelperProvDataFromStateData(data.hWVTStateData)
        signer = prov and trust.WTHelperGetProvSignerFromChain(prov, 0, False, 0)
        cert = signer and trust.WTHelperGetProvCertFromChain(signer, 0)
        if not cert:
            return None
        name = ctypes.create_unicode_buffer(256)
        crypt.CertGetNameStringW(cert.contents.pCert, _NAME_ATTR, 0, _OID_ORGANIZATION, name, len(name))
        return name.value or None
    finally:
        data.dwStateAction = _STATE_CLOSE
        trust.WinVerifyTrust(no_window, ctypes.byref(_VERIFY_V2), ctypes.byref(data))


def product_name(path: str) -> Optional[str]:
    """Tên sản phẩm ghi trong tệp (nằm trong phần được ký, nên tin được khi chữ ký đúng)."""
    if os.name != "nt":
        return None
    ver = ctypes.WinDLL("version")
    size = ver.GetFileVersionInfoSizeW(wintypes.LPCWSTR(path), None)
    if not size:
        return None
    buf = ctypes.create_string_buffer(size)
    if not ver.GetFileVersionInfoW(wintypes.LPCWSTR(path), 0, size, buf):
        return None
    ptr, length = ctypes.c_void_p(), wintypes.UINT()

    def query(block: str) -> bool:
        return bool(ver.VerQueryValueW(buf, block, ctypes.byref(ptr), ctypes.byref(length))) and bool(ptr)

    if not query(r"\VarFileInfo\Translation") or length.value < 4:
        return None
    lang, page = (ctypes.c_uint16 * 2).from_address(ptr.value)
    if not query(rf"\StringFileInfo\{lang:04x}{page:04x}\ProductName"):
        return None
    return ctypes.wstring_at(ptr.value).strip() or None


def signed_part(path: str) -> bytes:
    """Nội dung tệp .exe được chữ ký bảo vệ (bỏ phần chữ ký ở cuối: ai cũng nối thêm được
    chữ vào đó mà chữ ký vẫn "đúng")."""
    with open(path, "rb") as f:
        raw = f.read()
    pe = int.from_bytes(raw[0x3C:0x40], "little")
    if raw[:2] != b"MZ" or raw[pe : pe + 4] != b"PE\0\0":
        return b""
    opt = pe + 24
    pe32_plus = raw[opt : opt + 2] == b"\x0b\x02"
    entry = opt + (112 if pe32_plus else 96) + 4 * 8  # mục thứ 5: bảng chứng chỉ
    start = int.from_bytes(raw[entry : entry + 4], "little")
    return raw[:start] if start else raw
