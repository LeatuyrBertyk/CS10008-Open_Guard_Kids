"""Bộ gỡ cài đặt của OGK luôn chạy được — kể cả khi máy đang khóa (danh mục cấm #2:
không "chống gỡ theo kiểu mã độc").

Ai được gỡ là việc của Windows, không phải của OGK: bộ gỡ cần quyền
Administrator (UAC). Trẻ dùng tài khoản Standard không gỡ được ở bất kỳ lúc nào;
người có mật khẩu quản trị thì gỡ được ở MỌI lúc — trước đây khi máy khóa, màn
khóa che Settings và agent đóng luôn cửa sổ bộ gỡ (như mọi ứng dụng có cửa sổ).

Nhận diện bộ gỡ thật bằng NỘI DUNG tệp, không bằng tên:
- pha 1: ``unins000.exe`` trong thư mục cài (C:\\Program Files\\OGK — chỉ
  Administrators ghi được);
- pha 2: Inno Setup chép chính nó sang ``%TEMP%\\is-XXXX-uninstall.tmp\\_unins.tmp``
  (đã kiểm chứng: giống hệt từng byte) rồi chạy bản sao đó.
Đổi tên một game thành ``_unins.tmp`` không qua được (khác SHA-256). Chạy một
bản sao của bộ gỡ thật cũng vô hại: không có quyền admin thì nó không gỡ được gì.
"""

import hashlib
import os
import re
from pathlib import Path
from typing import Dict, Optional, Tuple

from agent import paths

_UNINS_RE = re.compile(r"^unins\d{3}\.exe$", re.IGNORECASE)
# Tên tiến trình của bộ gỡ (pha 1, pha 2) — chỉ dùng khi KHÔNG đọc được đường dẫn exe
# (tiến trình đã nâng quyền admin, xem LockOverlay._foreground_kind)
UNINSTALLER_NAMES_RE = re.compile(r"^(unins\d{3}\.exe|_unins\.tmp)$", re.IGNORECASE)


def find_uninstaller(app_dir=None) -> Optional[Path]:
    """unins000.exe của bản cài (None khi chạy từ mã nguồn / chưa có)."""
    if app_dir is None:
        if not paths.is_frozen():
            return None
        app_dir = paths.app_dir()
    d = Path(app_dir)
    try:
        found = sorted(p for p in d.iterdir() if _UNINS_RE.match(p.name) and p.is_file())
    except OSError:
        return None
    return found[0] if found else None


def _sha256(path: str) -> Optional[str]:
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    except OSError:
        return None
    return h.hexdigest()


def _norm(path) -> str:
    return os.path.normcase(os.path.abspath(str(path)))


class UninstallerMatcher:
    """Tiến trình này có phải bộ gỡ cài đặt của chính OGK không (theo SHA-256)."""

    def __init__(self, app_dir=None):
        self._app_dir = app_dir
        self._ref: Optional[Tuple[str, int, int, str]] = None  # (đường dẫn, cỡ, mtime, sha256)
        self._cache: Dict[Tuple[str, int, int], bool] = {}

    def _reference(self) -> Optional[Tuple[str, int, int, str]]:
        u = find_uninstaller(self._app_dir)
        if u is None:
            self._ref = None
            return None
        try:
            st = u.stat()
        except OSError:
            return None
        key = (_norm(u), st.st_size, st.st_mtime_ns)
        if self._ref is None or self._ref[:3] != key:
            digest = _sha256(str(u))
            if digest is None:
                return None
            self._ref = (*key, digest)
            self._cache.clear()
        return self._ref

    def available(self) -> bool:
        return self._reference() is not None

    def matches(self, exe: Optional[str]) -> bool:
        if not exe:
            return False
        ref = self._reference()
        if ref is None:
            return False
        path, size, _mtime, digest = ref
        norm = _norm(exe)
        if norm == path:
            return True
        try:
            st = os.stat(exe)
        except OSError:
            return False
        if st.st_size != size:  # rẻ: hầu hết tiến trình dừng ở đây, không phải băm
            return False
        key = (norm, st.st_size, st.st_mtime_ns)
        if key not in self._cache:
            if len(self._cache) > 64:
                self._cache.clear()
            self._cache[key] = _sha256(exe) == digest
        return self._cache[key]
