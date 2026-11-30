"""Đo hoạt động người dùng: thời gian rảnh tay, khóa phiên, ứng dụng tiền
cảnh (spec F1: đếm thời gian dùng THỰC, loại trừ rảnh tay > 5 phút và
khi khóa phiên).

CHỈ đọc tín hiệu tối thiểu (NT2): số giây từ lần nhập liệu cuối
(GetLastInputInfo — KHÔNG biết phím nào được gõ), trạng thái khóa phiên,
và PID tiến trình tiền cảnh để lấy TÊN tiến trình (không đọc tiêu đề cửa
sổ, không chụp màn hình).

Service chạy ở session 0 không thấy desktop của trẻ → Tray UI (chạy trong
phiên người dùng) gửi mẫu đo qua LocalServer (POST /activity); service
dùng mẫu đó nếu còn mới, nếu không thì tự đo (chế độ dev).
"""

import os
import sys
import threading
import time
from typing import Optional

TRAY_SAMPLE_MAX_AGE = 90  # giây


def idle_seconds() -> Optional[float]:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        class LASTINPUTINFO(ctypes.Structure):
            _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

        lii = LASTINPUTINFO()
        lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
            return None
        tick = ctypes.windll.kernel32.GetTickCount() & 0xFFFFFFFF
        return max(0.0, ((tick - lii.dwTime) & 0xFFFFFFFF) / 1000.0)
    except Exception:
        return None


def session_locked() -> Optional[bool]:
    """True khi màn hình đang khóa (Win+L) hoặc ở màn hình đăng nhập."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes

        user32 = ctypes.windll.user32
        DESKTOP_SWITCHDESKTOP = 0x0100
        h = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
        if not h:
            return True
        try:
            return not bool(user32.SwitchDesktop(h))
        finally:
            user32.CloseDesktop(h)
    except Exception:
        return None


def foreground_pid() -> Optional[int]:
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) or None
    except Exception:
        return None


def local_sample() -> dict:
    return {
        "idle_seconds": idle_seconds(),
        "session_locked": session_locked(),
        "foreground_pid": foreground_pid(),
        "username": current_username(),
        "source": "local",
        "at": time.time(),
    }


def current_username() -> str:
    try:
        return os.getlogin()
    except Exception:
        return os.environ.get("USERNAME", "")


def _num(v) -> Optional[float]:
    try:
        return float(v) if v is not None else None
    except (TypeError, ValueError):
        return None


class ActivityProbe:
    """Ưu tiên mẫu do Tray UI gửi (còn mới), nếu không thì tự đo."""

    def __init__(self):
        self._tray_sample: Optional[dict] = None
        self._lock = threading.Lock()

    def report_from_tray(self, sample: dict) -> None:
        sl = sample.get("session_locked")
        fp = sample.get("foreground_pid")
        clean = {
            "idle_seconds": _num(sample.get("idle_seconds")),
            "session_locked": bool(sl) if sl is not None else None,
            "foreground_pid": int(fp) if isinstance(fp, int) or str(fp or "").isdigit() else None,
            "username": str(sample.get("username") or "")[:64] or None,
            "source": "tray",
            "at": time.time(),
        }
        with self._lock:
            self._tray_sample = clean

    def tray_alive(self) -> bool:
        with self._lock:
            s = self._tray_sample
        return bool(s) and time.time() - s["at"] < TRAY_SAMPLE_MAX_AGE

    def last_tray_report_at(self) -> Optional[float]:
        with self._lock:
            return self._tray_sample["at"] if self._tray_sample else None

    def sample(self) -> dict:
        with self._lock:
            s = dict(self._tray_sample) if self._tray_sample else None
        if s and time.time() - s["at"] < TRAY_SAMPLE_MAX_AGE:
            return s
        return local_sample()
