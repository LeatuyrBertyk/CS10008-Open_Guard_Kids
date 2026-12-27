"""Trang web con đang mở ở cửa sổ trình duyệt phía trước (spec F1: ngân sách theo nhóm
tính cả trang web, không chỉ ứng dụng).

Khay hỏi trình duyệt qua UI Automation, bộ giao tiếp có sẵn của Windows mà trình đọc màn
hình dùng: vùng trang của Chrome, Edge, Cốc Cốc, Firefox... tự cho biết địa chỉ của nó.
Không đọc chữ trên thanh địa chỉ: con gõ dở tên trang khác rồi quay lại xem tiếp thì thanh
địa chỉ vẫn giữ chữ gõ dở.

NT2: chỉ giữ TÊN MIỀN, phần còn lại của địa chỉ bỏ ngay tại hàm `site_of`; không đọc nội
dung hay tiêu đề trang; tên miền chỉ gửi cho service trên cùng máy, service chỉ lưu tổng số
giây của từng nhóm (danh sách trang gửi cho bố mẹ vẫn chỉ lấy từ bộ lọc DNS như trước).
Chỉ đọc khi bố mẹ có đặt số phút cho một nhóm (khay bật/tắt bằng `watch`).
"""

import ctypes
import logging
import sys
import threading
import time
import uuid
from typing import Iterable, Optional, Tuple

from shared.classification import is_browser
from shared.domains import clean_domain

logger = logging.getLogger("ogk.agent.browser_site")

READ_SECONDS = 2
STALE_SECONDS = 10  # trình duyệt bị treo, luồng đọc đang chờ: coi như không biết trang nào
MAX_NODES = 150  # phần khung của cửa sổ trình duyệt có vài chục phần tử
PAGE_WINDOW = "Chrome_RenderWidgetHostHWND"  # cửa sổ con chứa trang (Chrome, Edge, Cốc Cốc...)
KEEP_MISSES = 3  # vùng trang vắng mặt vài giây (đang chuyển trang): vẫn là trang vừa rồi

# UIAutomationClient.h
_CLSID_UIA = "ff48dba4-60ef-4201-aa87-54103eef594e"
_IID_UIA = "30cbe57d-d9d0-452a-ab13-7ac5ac4825ee"
_RELEASE, _ELEMENT_FROM_HANDLE, _CONTROL_WALKER = 2, 6, 14
_FIRST_CHILD, _NEXT_SIBLING = 4, 6
_PROPERTY, _CONTROL_TYPE, _BOUNDS = 10, 21, 43
_VALUE = 30045
_DOCUMENT = 50030
# Chỉ đi qua các loại khung chứa: thanh công cụ, dải tab, nút... không chứa vùng trang
_CONTAINERS = {50032, 50033, 50026, 50025}  # Window, Pane, Group, Custom
_VT_BSTR = 8


def site_of(url: str) -> str:
    """Địa chỉ trang → tên miền; '' nếu không phải trang web (tab mới, cài đặt, tệp trên máy).

    >>> site_of("https://www.youtube.com/watch?v=abc")
    'youtube.com'
    """
    scheme, sep, _ = (url or "").strip().partition("://")
    if not sep or scheme.lower().removeprefix("view-source:") not in ("http", "https"):
        return ""
    return clean_domain(url)


def main_site(documents: Iterable[Tuple[str, int]]) -> str:
    """[(địa chỉ, diện tích)] của các vùng trang trong một cửa sổ → trang chính: trang web
    chiếm chỗ lớn nhất (thanh bên của Edge, công cụ lập trình cũng là vùng trang)."""
    sites = [(area, site) for site, area in ((site_of(u), a) for u, a in documents) if site and area > 0]
    return max(sites, key=lambda x: x[0])[1] if sites else ""


class _Guid(ctypes.Structure):
    _fields_ = [("raw", ctypes.c_byte * 16)]

    def __init__(self, text: str):
        super().__init__()
        ctypes.memmove(self.raw, uuid.UUID(text).bytes_le, 16)


class _Variant(ctypes.Structure):
    _fields_ = [
        ("vt", ctypes.c_ushort),
        ("reserved", ctypes.c_ushort * 3),
        ("ptr", ctypes.c_void_p),
        ("extra", ctypes.c_void_p),
    ]


def _method(obj, index: int, *types, restype=None):
    table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(restype or ctypes.HRESULT, ctypes.c_void_p, *types)(table[index])


class _Automation:
    """Phần UI Automation cần dùng, gọi thẳng qua ctypes (không thêm thư viện). Tạo và dùng
    trong cùng một luồng."""

    def __init__(self):
        ctypes.windll.ole32.CoInitializeEx(None, 0)
        self._root = ctypes.c_void_p()
        ctypes.OleDLL("ole32").CoCreateInstance(
            ctypes.byref(_Guid(_CLSID_UIA)), None, 1, ctypes.byref(_Guid(_IID_UIA)), ctypes.byref(self._root)
        )
        self._walker = ctypes.c_void_p()
        _method(self._root, _CONTROL_WALKER, ctypes.c_void_p)(self._root, ctypes.byref(self._walker))

    @staticmethod
    def _release(element) -> None:
        if element:
            _method(element, _RELEASE, restype=ctypes.c_ulong)(element)

    def _step(self, index: int, element):
        found = ctypes.c_void_p()
        _method(self._walker, index, ctypes.c_void_p, ctypes.c_void_p)(
            self._walker, element, ctypes.byref(found)
        )
        return found if found.value else None

    @staticmethod
    def _control_type(element) -> int:
        kind = ctypes.c_int()
        _method(element, _CONTROL_TYPE, ctypes.c_void_p)(element, ctypes.byref(kind))
        return kind.value

    @staticmethod
    def _address(element) -> str:
        v = _Variant()
        _method(element, _PROPERTY, ctypes.c_int, ctypes.c_void_p)(element, _VALUE, ctypes.byref(v))
        try:
            return ctypes.wstring_at(v.ptr) if v.vt == _VT_BSTR and v.ptr else ""
        finally:
            ctypes.windll.oleaut32.VariantClear(ctypes.byref(v))

    @staticmethod
    def _area(element) -> int:
        from ctypes import wintypes

        r = wintypes.RECT()
        _method(element, _BOUNDS, ctypes.c_void_p)(element, ctypes.byref(r))
        return max(0, r.right - r.left) * max(0, r.bottom - r.top)

    def _element(self, hwnd: int):
        found = ctypes.c_void_p()
        _method(self._root, _ELEMENT_FROM_HANDLE, ctypes.c_void_p, ctypes.c_void_p)(
            self._root, ctypes.c_void_p(hwnd), ctypes.byref(found)
        )
        return found

    def documents(self, hwnd: int) -> list:
        """[(địa chỉ, diện tích)] của các vùng trang trong cửa sổ; không đi vào bên trong trang.

        Trình duyệt họ Chrome: hỏi thẳng cửa sổ con chứa trang (vài mili giây). Loại khác
        (Firefox): duyệt phần khung của cửa sổ."""
        queue = [self._element(h) for h in _page_windows(hwnd) or [hwnd]]
        out, seen = [], 0
        try:
            while queue and seen < MAX_NODES:
                element = queue.pop(0)
                seen += 1
                try:
                    kind = self._control_type(element)
                    if kind == _DOCUMENT:
                        out.append((self._address(element), self._area(element)))
                    elif kind in _CONTAINERS:
                        child = self._step(_FIRST_CHILD, element)
                        while child:
                            queue.append(child)
                            child = self._step(_NEXT_SIBLING, child)
                except OSError:
                    pass  # phần tử vừa biến mất (con chuyển trang, đóng tab)
                finally:
                    self._release(element)
        finally:
            for element in queue:
                self._release(element)
        return out


def _page_windows(hwnd: int) -> list:
    """Cửa sổ con chứa trang đang hiển thị (tab ở nền thì bị ẩn)."""
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    found, name = [], ctypes.create_unicode_buffer(64)

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def collect(child, _):
        user32.GetClassNameW(child, name, len(name))
        if name.value == PAGE_WINDOW and user32.IsWindowVisible(child):
            found.append(int(child))
        return True

    user32.EnumChildWindows(hwnd, collect, 0)
    return found


def _browser_in_front() -> Optional[Tuple[int, int]]:
    """(cửa sổ, PID) của trình duyệt đang ở trước; None nếu là ứng dụng khác."""
    from ctypes import wintypes

    import psutil

    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return (int(hwnd), int(pid.value)) if is_browser(psutil.Process(pid.value).name()) else None
    except psutil.Error:
        return None


class BrowserSiteReader:
    """Đọc ở luồng riêng: trình duyệt treo thì chỉ luồng này chờ, màn khóa và cửa sổ báo của
    khay vẫn chạy."""

    def __init__(self):
        self._wanted = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._last: Tuple[Optional[int], str, float] = (None, "", 0.0)  # (PID, tên miền, lúc đọc)
        self._window = 0
        self._misses = 0

    def watch(self, wanted: bool) -> None:
        """Bật khi bố mẹ có đặt số phút cho nhóm, tắt khi không: không cần thì không đọc."""
        if not wanted:
            self._wanted.clear()
            self._last = (None, "", 0.0)
            return
        self._wanted.set()
        if self._thread is None and sys.platform == "win32":
            self._thread = threading.Thread(target=self._loop, daemon=True, name="browser-site")
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._wanted.set()

    def current(self, pid: Optional[int]) -> str:
        """Tên miền trang đang mở của trình duyệt `pid`; '' nếu không biết."""
        seen_pid, site, at = self._last
        return site if pid and seen_pid == pid and time.monotonic() - at < STALE_SECONDS else ""

    def _loop(self) -> None:
        automation, reported = None, False
        while not self._stop.is_set():
            self._wanted.wait()
            try:
                automation = automation or _Automation()
                self._read_once(automation)
            except Exception as e:  # không đọc được: trang web không tính vào nhóm, khay vẫn chạy
                if not reported:
                    logger.warning(f"Không đọc được trang đang mở của trình duyệt: {e}")
                reported = True
            self._stop.wait(READ_SECONDS)

    def _read_once(self, automation) -> None:
        front = _browser_in_front()
        if front is None:
            self._last = (None, "", 0.0)
            return
        hwnd, pid = front
        documents = automation.documents(hwnd)
        site = main_site(documents)
        if documents or hwnd != self._window:
            self._misses = 0
        else:
            self._misses += 1
            if self._misses <= KEEP_MISSES and self._last[0] == pid:
                site = self._last[1]
        self._window = hwnd
        if self._wanted.is_set():
            self._last = (pid, site, time.monotonic())
