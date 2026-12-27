"""Báo NGAY cho ứng dụng "OGK Phụ huynh" khi con gửi yêu cầu / máy con gửi cảnh báo.

Server không biết gì về giao diện: ứng dụng (parent_app/tray.py) chạy server
trong cùng tiến trình và đăng ký một listener để hiện thông báo Windows. Chạy
server kiểu khác (python -m server.main, Docker) thì không có listener nào —
dashboard web vẫn tự làm mới như trước.

Listener chạy trong luồng của request nên phải nhanh; lỗi của listener không
bao giờ làm hỏng API (bị nuốt và ghi log).
"""

import logging
import threading
from typing import Callable, List, Optional

logger = logging.getLogger("ogk.server.notify")

Listener = Callable[[dict], None]
_listeners: List[Listener] = []
_lock = threading.Lock()

REQUEST_TITLES = {
    "extra_time": "{child} xin thêm {minutes} phút",
    "report_false_block": "{child} báo bị chặn nhầm",
    "unlock": "{child} xin mở khóa máy",
    "task_done": "{child} đã làm xong nhiệm vụ",
}
ALERT_TITLES = {
    "clock_tamper": "Máy của {child}: đồng hồ bị chỉnh",
    "policy_tampered": "Máy của {child}: luật trên máy bị sửa",
    "offline_fail_closed": "Máy của {child} mất kết nối quá lâu — đã khóa an toàn",
    "local_data_deleted": "Máy của {child}: dữ liệu trên máy đã bị xóa",
    "tray_unavailable": "Máy của {child}: không hiện được biểu tượng OGK",
    "tray_restarted": "Máy của {child}: biểu tượng OGK bị tắt và đã tự chạy lại",
    "child_account_admin": "Máy của {child}: tài khoản dùng máy có quyền quản trị",
    "agent_uninstalled": "Máy của {child}: phần mềm OGK vừa bị gỡ",
}


def add_listener(fn: Listener) -> None:
    with _lock:
        if fn not in _listeners:
            _listeners.append(fn)


def remove_listener(fn: Listener) -> None:
    with _lock:
        if fn in _listeners:
            _listeners.remove(fn)


def notify(kind: str, title: str, message: str = "", **extra) -> None:
    with _lock:
        targets = list(_listeners)
    if not targets:
        return
    event = {"kind": kind, "title": title[:120], "message": (message or "")[:250], **extra}
    for fn in targets:
        try:
            fn(event)
        except Exception:
            logger.exception("Listener thông báo phụ huynh bị lỗi")


def _child_name(device) -> str:
    try:
        return device.child.name or "Con"
    except Exception:
        return "Con"


def request_created(device, request_type: str, reason: str, minutes: int = 0, subject: Optional[str] = None):
    child = _child_name(device)
    title = REQUEST_TITLES.get(request_type, "{child} gửi yêu cầu").format(child=child, minutes=minutes)
    msg = f"{subject}: {reason}" if subject else reason
    notify("request", title, msg, request_type=request_type, device_id=device.id, child_id=device.child_id)


def alert_received(device, alert_type: str):
    child = _child_name(device)
    title = ALERT_TITLES.get(alert_type, "Cảnh báo từ máy của {child}").format(child=child)
    notify(
        "alert",
        title,
        f"Máy: {device.hostname}",
        alert_type=alert_type,
        device_id=device.id,
        child_id=device.child_id,
    )
