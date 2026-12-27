"""Nhận ra lúc máy vừa có mạng lại hoặc vừa đổi mạng (Wi-Fi khác, cắm lại dây).

Lệnh khóa bấm lúc máy con mất mạng nằm chờ ở server. Có mạng lại mà đợi tới nhịp báo
cáo kế tiếp thì gần một phút sau máy mới khóa (máy ảo 25/12). Lớp này báo ngay khi danh
sách địa chỉ IPv4 của máy đổi, để agent liên lạc với server liền.

Chỉ đọc địa chỉ các card mạng của chính máy này, không gửi gì ra ngoài.
"""

import logging
import socket
import threading
from typing import Callable, FrozenSet, Optional, Tuple

logger = logging.getLogger("ogk.agent.net")

CHECK_SECONDS = 2
# 127.x: chính máy này; 169.254.x: Windows tự đặt khi chưa xin được địa chỉ → chưa có mạng
_NOT_ONLINE = ("127.", "169.254.")


def ipv4_addresses() -> FrozenSet[Tuple[str, str]]:
    """{(card mạng, địa chỉ IPv4)} của các card đang bật."""
    import psutil

    stats = psutil.net_if_stats()
    return frozenset(
        (name, a.address)
        for name, addrs in psutil.net_if_addrs().items()
        if name in stats and stats[name].isup
        for a in addrs
        if a.family == socket.AF_INET and not a.address.startswith(_NOT_ONLINE)
    )


class NetworkWatch:
    def __init__(self, on_change: Callable[[], None], read: Callable[[], frozenset] = ipv4_addresses):
        self.on_change = on_change
        self._read = read
        self._last: Optional[frozenset] = None
        self._stop_event = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True, name="net-watch").start()

    def stop(self) -> None:
        self._stop_event.set()

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.check()
            except Exception as e:
                logger.debug(f"Không đọc được địa chỉ mạng: {e}")
            self._stop_event.wait(CHECK_SECONDS)

    def check(self) -> bool:
        """True nếu vừa có mạng / đổi mạng (đã gọi on_change)."""
        now = self._read()
        last, self._last = self._last, now
        if last is None or now == last or not now - last:
            return False  # lần đầu, không đổi, hoặc chỉ mất bớt địa chỉ
        logger.info("Máy vừa có mạng hoặc đổi mạng → liên lạc với máy chủ ngay")
        self.on_change()
        return True
