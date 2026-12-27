"""Zalo khi máy khóa: nghe được cuộc gọi, không dùng được gì khác.

Đề bài (NT6) chỉ bắt buộc cuộc gọi khẩn cấp của hệ điều hành (Phone Link, xem
shared/allowlist.py). Nhưng nhiều gia đình gọi cho con qua Zalo, nên khóa máy cũng
không cắt cuộc gọi Zalo tới (máy ảo 25/12):

- agent/app_controller.py không đóng Zalo THẬT lúc khóa máy;
- agent/dns_proxy.py để các máy chủ báo cuộc gọi của Zalo hoạt động, còn trang chat
  trên web vẫn bị chặn;
- agent/tray_ui.py đặt cửa sổ cuộc gọi lên trên màn khóa. Cửa sổ chat vẫn bị che.

Bố mẹ chặn Zalo (theo tên, theo nhóm Mạng xã hội, hết giờ riêng...) thì vẫn chặn.

Zalo cài trong %LOCALAPPDATA% của con nên không tin theo đường dẫn: phải có chữ ký số
của VNG còn nguyên VÀ đúng là chương trình Zalo (VNG còn phát hành cả trò chơi).
"""

import logging
import os
import threading
from typing import Callable, Dict, Optional, Tuple

from shared.allowlist import CALL_WINDOW_APPS, call_app_owner

logger = logging.getLogger("ogk.agent.call_apps")

SIGNER_PREFIX = "VNG "  # "VNG GROUP JSC" (hiện nay), "VNG CORPORATION" (bản cũ)
# Chương trình gọi không ghi tên sản phẩm; nhận ra bằng tên tệp lúc biên dịch trong phần được ký
_BUILD_MARKS = {"zalocall": b"\\ZaloCall.pdb", "zavimeet": b"ZaviMeet.pdb"}


def _base(name: str) -> str:
    name = (name or "").lower().strip()
    return name[:-4] if name.endswith(".exe") else name


def verify(name: str, exe: str) -> bool:
    """Tệp này có đúng là chương trình Zalo do VNG ký không (đọc cả tệp, có thể mất vài giây)."""
    from agent import signature

    if not (signature.signer_organization(exe) or "").startswith(SIGNER_PREFIX):
        return False
    mark = _BUILD_MARKS.get(_base(name))
    if mark is not None:
        return mark in signature.signed_part(exe)
    return signature.product_name(exe) == "Zalo"


class CallApps:
    """Nhớ kết quả theo (tệp, giờ sửa, cỡ) và kiểm chữ ký ở luồng phụ: vòng quét ứng dụng
    và màn khóa không phải chờ."""

    def __init__(self, check: Callable[[str, str], bool] = verify, background: bool = True):
        self._check = check
        self._background = background
        self._known: Dict[Tuple, Optional[bool]] = {}  # None = đang kiểm
        self._lock = threading.Lock()

    def genuine(self, name: str, exe: Optional[str]) -> Optional[bool]:
        """True / False; None = đang kiểm, hỏi lại ở lần quét sau."""
        if not exe or call_app_owner(name) is None:
            return False
        try:
            st = os.stat(exe)
        except OSError:
            return False
        key = (_base(name), os.path.normcase(exe), st.st_mtime_ns, st.st_size)
        with self._lock:
            if key in self._known:
                return self._known[key]
            self._known[key] = None
        if self._background:
            threading.Thread(target=self._run, args=(key, name, exe), daemon=True, name="zalo-check").start()
        else:
            self._run(key, name, exe)
        with self._lock:
            return self._known[key]

    def _run(self, key: Tuple, name: str, exe: str) -> None:
        try:
            ok = bool(self._check(name, exe))
        except Exception as e:
            logger.warning(f"Không kiểm được chữ ký của {name}: {e}")
            ok = False
        with self._lock:
            self._known[key] = ok
        why = "đúng là Zalo: khóa máy vẫn nghe được cuộc gọi" if ok else "không phải Zalo thật"
        logger.info(f"{name}: {why}")

    def is_call_window(self, name: str, exe: Optional[str]) -> bool:
        """Cửa sổ cuộc gọi Zalo thật (được hiện trên màn khóa)."""
        return _base(name) in CALL_WINDOW_APPS and self.genuine(name, exe) is True
