"""Băm SHA-256 tệp thực thi (spec F2: nhận diện app dù bị đổi tên).

Chính sách chặn app theo CẢ tên tiến trình CẢ mã băm SHA-256 của tệp
thực thi. Ví dụ: đổi tên notepad.exe thành game.exe vẫn bị nhận diện
vì SHA-256 của nội dung tệp không đổi theo tên.

Cachê: băm theo (path, mtime, size) — tránh băm lại từng lần quét
(2s/quét). Tệp thay đổi nội dung thì băm lại.
"""

import hashlib
import logging
import os
from typing import Dict, Optional, Tuple

logger = logging.getLogger("ogk.agent.app_hashes")

# Đọc từng chunk để không giữ toàn bộ exe trong RAM
_CHUNK = 1 << 20  # 1 MiB


def sha256_file(path: str, chunk_size: int = _CHUNK) -> Optional[str]:
    """Tính SHA-256 của tệp, trả hex lowercase (None nếu đọc lỗi)."""
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(chunk_size), b""):
                h.update(chunk)
    except (OSError, PermissionError):
        return None
    return h.hexdigest().lower()


def process_executable_path(name: str, pid: Optional[int] = None) -> Optional[str]:
    """Đường dẫn tệp thực thi của process (best-effort, Windows/psutil)."""
    if pid is not None:
        try:
            import psutil

            p = psutil.Process(pid)
            return p.exe()
        except Exception:
            return None
    try:
        import psutil

        for proc in psutil.process_iter(["name", "pid", "exe"]):
            if proc.info["name"] and proc.info["name"].lower() == name.lower():
                if proc.info.get("exe"):
                    return proc.info["exe"]
    except Exception:
        pass
    return None


class ExecutableHashCache:
    """Cachê SHA-256 theo (path, mtime, size)."""

    def __init__(self, max_entries: int = 256):
        self._cache: Dict[str, Tuple[str, float, int]] = {}
        self._max_entries = max_entries

    def get_or_compute(self, exe_path: str) -> Optional[str]:
        """Trả hash của exe_path, băm lại nếu tệp đã đổi (mtime/size)."""
        if not exe_path:
            return None
        try:
            st = os.stat(exe_path)
        except OSError:
            return None
        key = (st.st_mtime_ns, st.st_size)
        cached = self._cache.get(exe_path)
        if cached is not None and cached[1:] == key:
            return cached[0]

        digest = sha256_file(exe_path)
        if digest is not None:
            if len(self._cache) >= self._max_entries and exe_path not in self._cache:
                self._cache.pop(next(iter(self._cache)))
            self._cache[exe_path] = (digest, st.st_mtime_ns, st.st_size)
        return digest
