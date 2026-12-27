"""Đo hoạt động người dùng: thời gian rảnh tay, khóa phiên, ứng dụng tiền
cảnh (spec F1: đếm thời gian dùng THỰC, loại trừ rảnh tay > 5 phút và
khi khóa phiên).

CHỈ đọc tín hiệu tối thiểu (NT2): số giây từ lần nhập liệu cuối
(GetLastInputInfo — KHÔNG biết phím nào được gõ), trạng thái khóa phiên,
và PID tiến trình tiền cảnh để lấy TÊN tiến trình (không đọc tiêu đề cửa
sổ, không chụp màn hình). Khi bố mẹ đặt số phút cho một nhóm, khay gửi kèm
tên miền của trang đang mở ở trình duyệt phía trước (agent/browser_site.py).

Service chạy ở session 0 không thấy desktop của trẻ → Tray UI (chạy trong
phiên người dùng) gửi mẫu đo qua LocalServer (POST /activity); service
dùng mẫu đó nếu còn mới, nếu không thì tự đo (chế độ dev).
"""

import os
import sys
import threading
import time
from typing import Dict, List, NamedTuple, Optional, Set

from shared.domains import clean_domain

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


FRAME_HOST = "applicationframehost.exe"


def pick_hosted_pid(frame_pid: int, child_pids) -> int:
    """Store app (UWP: Microsoft Store, Notepad/Máy tính/Ảnh của Windows 11...):
    cửa sổ ngoài cùng thuộc ApplicationFrameHost.exe (khung của Windows), ứng
    dụng thật là cửa sổ CON có PID khác. Không thấy (ứng dụng đang tạm dừng)
    thì giữ PID khung — tiến trình hệ thống, không được đếm (hàm thuần)."""
    for p in child_pids:
        if p and p != frame_pid:
            return int(p)
    return frame_pid


def _is_frame_host(pid: int) -> bool:
    try:
        import psutil

        return psutil.Process(pid).name().lower() == FRAME_HOST
    except Exception:
        return False


def foreground_pid() -> Optional[int]:
    """PID ứng dụng đang ở trước (chỉ PID → tên tiến trình; NT2: không đọc tiêu đề).

    Trước đây Store app luôn ra ApplicationFrameHost (nằm trong danh sách tiến
    trình hệ thống) nên không được đếm giờ, không vào ngân sách nhóm (16/12)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            return None

        def window_pid(h) -> int:
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
            return int(pid.value)

        top = window_pid(hwnd)
        if not top:
            return None
        if not _is_frame_host(top):
            return top
        children = []
        proc_type = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def collect(h, _):
            children.append(window_pid(h))
            return True

        user32.EnumChildWindows(hwnd, proc_type(collect), 0)
        return pick_hosted_pid(top, children)
    except Exception:
        return None


class Window(NamedTuple):
    hwnd: int
    pid: int
    width: int
    height: int


def visible_windows() -> Optional[List[Window]]:
    """Cửa sổ ngoài cùng đang hiển thị (không ẩn / cloaked / thu nhỏ), từ trên xuống dưới.

    Chỉ đọc PID và cỡ cửa sổ, KHÔNG đọc tiêu đề hay nội dung (NT2). None nếu không đọc được."""
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        found: List[Window] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
                cloaked = wintypes.DWORD(0)
                dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if not cloaked.value:  # 14 = DWMWA_CLOAKED
                    pid, r = wintypes.DWORD(), wintypes.RECT()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    user32.GetWindowRect(hwnd, ctypes.byref(r))
                    found.append(Window(int(hwnd), int(pid.value), r.right - r.left, r.bottom - r.top))
            return True

        user32.EnumWindows(_cb, 0)  # Windows liệt kê theo thứ tự chồng: trên cùng trước
        return found
    except Exception:
        return None


def visible_window_pids() -> Optional[Set[int]]:
    """PID sở hữu ít nhất một cửa sổ đang hiển thị (không bị ẩn/cloaked).

    Chỉ đọc PID của cửa sổ — KHÔNG đọc tiêu đề hay nội dung (NT2). Tiến trình
    console (cmd, game console) được Windows báo là chủ cửa sổ console của nó.
    Trả None nếu không xác định được (không phải Windows / lỗi API).

    Chỉ đúng khi gọi TRONG phiên của trẻ: service (session 0) chỉ thấy cửa sổ
    của session 0 → khay đo rồi gửi kèm mẫu /activity (lỗi máy ảo 17/12: khóa
    máy không đóng ứng dụng nào).
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        pids: Set[int] = set()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                cloaked = wintypes.DWORD(0)
                dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if not cloaked.value:  # 14 = DWMWA_CLOAKED (cửa sổ UWP chạy nền)
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    pids.add(int(pid.value))
            return True

        user32.EnumWindows(_cb, 0)
        return pids
    except Exception:
        return None


MAX_WINDOW_PIDS = 2048


def _pid_list(value) -> Optional[Set[int]]:
    """Danh sách PID khay gửi lên → set số nguyên dương (bỏ phần tử lạ)."""
    if not isinstance(value, (list, tuple)):
        return None
    out: Set[int] = set()
    for v in value[:MAX_WINDOW_PIDS]:
        if isinstance(v, bool):
            continue
        if isinstance(v, int) and v > 0:
            out.add(v)
        elif isinstance(v, str) and v.isdigit():
            out.add(int(v))
    return out


def local_sample() -> dict:
    windows = visible_window_pids()
    return {
        "idle_seconds": idle_seconds(),
        "session_locked": session_locked(),
        "foreground_pid": foreground_pid(),
        "window_pids": sorted(windows) if windows is not None else None,
        "username": current_username(),
        "source": "local",
        "at": time.monotonic(),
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
    """Ưu tiên mẫu do Tray UI gửi (còn mới), nếu không thì tự đo.

    Mỗi tài khoản Windows đang đăng nhập có một khay riêng, cùng gửi mẫu về đây.
    Giữ mẫu theo từng tài khoản: nếu chỉ giữ mẫu cuối, khay của tài khoản đang ẩn
    (phiên khóa, rảnh tay) ghi đè số đo của con → giờ dùng bị đếm thiếu."""

    def __init__(self):
        self._samples: Dict[str, dict] = {}  # tài khoản Windows → mẫu mới nhất
        self._lock = threading.Lock()

    def report_from_tray(self, sample: dict) -> None:
        sl = sample.get("session_locked")
        fp = sample.get("foreground_pid")
        clean = {
            "idle_seconds": _num(sample.get("idle_seconds")),
            "session_locked": bool(sl) if sl is not None else None,
            "foreground_pid": int(fp) if isinstance(fp, int) or str(fp or "").isdigit() else None,
            "foreground_site": clean_domain(str(sample.get("foreground_site") or "")[:253]) or None,
            "username": str(sample.get("username") or "")[:64] or None,
            "window_pids": _pid_list(sample.get("window_pids")),
            "source": "tray",
            "at": time.monotonic(),  # không dùng giờ Windows: đồng hồ lùi thì mẫu cũ thành "mới" mãi
        }
        with self._lock:
            self._samples = {u: s for u, s in self._samples.items() if self._is_fresh(s)}
            self._samples[clean["username"] or ""] = clean

    @staticmethod
    def _is_fresh(sample: dict) -> bool:
        return time.monotonic() - sample["at"] < TRAY_SAMPLE_MAX_AGE

    def _fresh(self) -> List[dict]:
        with self._lock:
            return [dict(s) for s in self._samples.values() if self._is_fresh(s)]

    def tray_alive(self) -> bool:
        return bool(self._fresh())

    def sample(self) -> dict:
        """Mẫu của tài khoản ĐANG được dùng: phiên không khóa, vừa thao tác gần nhất."""
        fresh = self._fresh()
        if fresh:
            return min(fresh, key=lambda s: (bool(s["session_locked"]), s["idle_seconds"] or 0.0, -s["at"]))
        return local_sample()

    def window_pids(self) -> Optional[Set[int]]:
        """PID có cửa sổ trong (các) phiên đang đăng nhập: lấy từ khay nếu mẫu còn mới
        (service ở session 0 không tự thấy được), nếu không thì tự đo (chế độ dev)."""
        wins = [s["window_pids"] for s in self._fresh() if s["window_pids"] is not None]
        if wins:
            return set().union(*wins)
        return visible_window_pids()
