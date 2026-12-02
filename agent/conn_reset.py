"""Làm luật chặn web có hiệu lực NGAY với trang đang mở (spec F2).

Chặn bằng DNS chỉ ảnh hưởng lần phân giải MỚI: tab đã mở (vd YouTube) vẫn
giữ kết nối cũ và trình duyệt còn nhớ địa chỉ IP trong bộ đệm. Vì vậy khi
phụ huynh vừa chặn thêm tên miền, hoặc máy vừa bị khóa, agent:

1. xóa bộ đệm DNS của Windows (``ipconfig /flushdns``);
2. cắt các kết nối TCP (cổng 80/443) đang mở tới những IP vừa được phân giải
   cho tên miền nay đã bị chặn — trình duyệt phải kết nối lại, hỏi DNS lại
   và nhận trang chặn.

Cắt kết nối dùng ``SetTcpEntry(MIB_TCP_STATE_DELETE_TCB)`` của Windows
(chỉ IPv4; cần quyền quản trị — service chạy bằng SYSTEM). Kết nối QUIC (UDP)
không cắt được kiểu này nên QUIC của Edge/Chrome được tắt bằng chính sách
(agent/browser_policy.py). Chỉ cổng web 80/443: không bao giờ đụng kết nối
của agent tới server OGK (cổng 8000).
"""

import logging
import os
import socket
import struct
import threading
from typing import Iterable, List, Set

logger = logging.getLogger("ogk.agent.conn_reset")

WEB_PORTS = (80, 443)
MIB_TCP_STATE_DELETE_TCB = 12
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW


def flush_dns_cache_async() -> None:
    """Xóa bộ đệm DNS của Windows (luồng nền, không chặn luồng gọi)."""
    if os.name != "nt":
        return

    def run():
        try:
            import subprocess

            subprocess.run(
                ["ipconfig", "/flushdns"], capture_output=True, timeout=10, creationflags=_NO_WINDOW
            )
        except Exception:
            pass

    threading.Thread(target=run, daemon=True, name="flushdns").start()


def select_connections(conns: Iterable, ips: Set[str], ports=WEB_PORTS) -> List:
    """Kết nối TCP IPv4 đang mở tới một IP trong `ips` ở cổng web (hàm thuần).

    `conns`: phần tử kiểu psutil (family, laddr, raddr, status)."""
    out = []
    for c in conns:
        raddr = getattr(c, "raddr", None)
        if not raddr or getattr(c, "family", socket.AF_INET) != socket.AF_INET:
            continue
        ip, port = raddr[0], raddr[1]
        if ip in ips and port in ports and getattr(c, "status", "") not in ("LISTEN", "CLOSE", "TIME_WAIT"):
            out.append(c)
    return out


def tcp_row_values(laddr, raddr) -> tuple:
    """Giá trị trường MIB_TCPROW (địa chỉ/cổng theo thứ tự byte mạng)."""

    def addr(ip):
        return struct.unpack("<I", socket.inet_aton(ip))[0]

    return (
        MIB_TCP_STATE_DELETE_TCB,
        addr(laddr[0]),
        socket.htons(laddr[1]),
        addr(raddr[0]),
        socket.htons(raddr[1]),
    )


def _delete_tcb(laddr, raddr) -> bool:
    import ctypes
    from ctypes import wintypes

    class MIB_TCPROW(ctypes.Structure):
        _fields_ = [
            ("dwState", wintypes.DWORD),
            ("dwLocalAddr", wintypes.DWORD),
            ("dwLocalPort", wintypes.DWORD),
            ("dwRemoteAddr", wintypes.DWORD),
            ("dwRemotePort", wintypes.DWORD),
        ]

    row = MIB_TCPROW(*tcp_row_values(laddr, raddr))
    return ctypes.windll.iphlpapi.SetTcpEntry(ctypes.byref(row)) == 0


def drop_connections(ips: Set[str]) -> int:
    """Cắt kết nối web tới `ips`. Trả số kết nối đã cắt."""
    if os.name != "nt" or not ips:
        return 0
    try:
        import psutil

        conns = select_connections(psutil.net_connections(kind="tcp4"), set(ips))
    except Exception as e:
        logger.debug(f"Không liệt kê được kết nối: {e}")
        return 0
    n = 0
    for c in conns:
        try:
            n += bool(_delete_tcb(c.laddr, c.raddr))
        except Exception:
            pass
    return n


def enforce_async(domains: List[str], ips: Set[str]) -> None:
    """Gọi khi có tên miền vừa bị chặn mà máy đã từng phân giải (luồng nền)."""
    if os.name != "nt":
        return
    flush_dns_cache_async()

    def run():
        n = drop_connections(ips)
        logger.info(
            f"Áp luật chặn ngay: {', '.join(domains[:5])}{'…' if len(domains) > 5 else ''} — "
            f"đã cắt {n} kết nối đang mở"
        )

    threading.Thread(target=run, daemon=True, name="conn-reset").start()
