"""WebSocket Connection Manager.

Quản lý các kết nối WebSocket từ Agent, cho phép server
đẩy lệnh realtime (lock_now, policy_update, ...) xuống agent
mà không cần đợi heartbeat tiếp theo.

Sử dụng:
    from server.services.ws_manager import ws_manager
    await ws_manager.send_to_device(device_id, {"action": "lock_now"})
"""

import asyncio
from typing import Dict, Optional, Set

from fastapi import WebSocket


class ConnectionManager:
    """Quản lý các WebSocket connection theo device_id.

    Mỗi device có thể có nhiều kết nối (vd cả Agent service và Tray UI)
    - service dùng để nhận policy_update
    - tray UI dùng để nhận thông báo cho con
    """

    def __init__(self):
        # Map: device_id -> set of WebSocket connections
        self._connections: Dict[int, Set[WebSocket]] = {}
        self._lock = asyncio.Lock()

    async def connect(self, websocket: WebSocket, device_id: int):
        """Đăng ký một connection mới."""
        await websocket.accept()
        async with self._lock:
            if device_id not in self._connections:
                self._connections[device_id] = set()
            self._connections[device_id].add(websocket)
        print(f"[WS] Device {device_id} connected. Active: {self.active_count()}")

    def disconnect(self, websocket: WebSocket, device_id: int):
        """Hủy đăng ký một connection."""
        if device_id in self._connections:
            self._connections[device_id].discard(websocket)
            if not self._connections[device_id]:
                del self._connections[device_id]
        print(f"[WS] Device {device_id} disconnected. Active: {self.active_count()}")

    async def send_to_device(self, device_id: int, message: dict) -> int:
        """Gửi message tới tất cả connections của 1 device.

        Returns:
            Số connection đã gửi thành công
        """
        if device_id not in self._connections:
            return 0

        connections = self._connections[device_id].copy()
        sent = 0
        for ws in connections:
            try:
                await ws.send_json(message)
                sent += 1
            except Exception as e:
                print(f"[WS] Gửi lỗi tới device {device_id}: {e}")
                # Tự động dọn connection lỗi
                self.disconnect(ws, device_id)
        return sent

    async def close_device(self, device_id: int, code: int = 1008) -> None:
        """Đóng mọi kết nối của 1 thiết bị (vd khi bị gỡ/thu hồi token)."""
        for ws in list(self._connections.get(device_id, ())):
            try:
                await ws.close(code=code)
            except Exception:
                pass
            self.disconnect(ws, device_id)

    def is_online(self, device_id: int) -> bool:
        """Kiểm tra device có đang kết nối WS không."""
        return device_id in self._connections and len(self._connections[device_id]) > 0

    def online_devices(self) -> list[int]:
        """Danh sách device_id đang online (có WS)."""
        return [d for d, conns in self._connections.items() if conns]

    def active_count(self) -> int:
        """Tổng số connection đang active."""
        return sum(len(conns) for conns in self._connections.values())


# Singleton toàn cục
ws_manager = ConnectionManager()


# ==========================================
# Helper: gửi lệnh phổ biến
# ==========================================
async def send_command(device_id: int, action: str, **payload) -> int:
    """Gửi 1 lệnh khẩn (lock_now / unlock / add_time ...) tới agent."""
    return await ws_manager.send_to_device(
        device_id,
        {
            "type": "command",
            "action": action,
            **payload,
        },
    )


async def send_lock_now(device_id: int, reason: str = "Phụ huynh yêu cầu", by: str = "", command_id=None):
    """Lệnh: khóa máy ngay lập tức (NT4: kèm lý do + ai ra lệnh)."""
    return await send_command(device_id, "lock_now", reason=reason, by=by, command_id=command_id)


async def send_unlock(device_id: int, by: str = "", command_id=None):
    """Lệnh: mở khóa máy ngay."""
    return await send_command(device_id, "unlock", by=by, command_id=command_id)


async def send_policy_update(device_id: int, policy: dict):
    """Lệnh: cập nhật policy ngay lập tức (không đợi heartbeat 60s)."""
    return await ws_manager.send_to_device(
        device_id,
        {
            "type": "command",
            "action": "policy_update",
            "policy": policy,
        },
    )


async def send_notify(device_id: int, title: str, message: str, notice_id: Optional[int] = None):
    """Lệnh: hiển thị thông báo (NT1) cho con. notice_id: câu trả lời yêu cầu của con,
    heartbeat sẽ gửi lại tới khi agent xác nhận (notice_service)."""
    body = {"type": "notify", "title": title, "message": message}
    if notice_id is not None:
        body["notice_id"] = notice_id
    return await ws_manager.send_to_device(device_id, body)


async def send_tasks(device_id: int, tasks: list):
    """Danh sách nhiệm vụ mới nhất (cùng dạng heartbeat trả về): con thấy nhiệm vụ
    vừa giao / vừa duyệt ngay, không chờ nhịp heartbeat 60 giây. Agent cũ không biết
    kiểu tin "tasks" thì bỏ qua (vẫn nhận qua heartbeat như trước)."""
    return await ws_manager.send_to_device(device_id, {"type": "tasks", "tasks": tasks})


async def send_delete_local_data(device_id: int, reason: str = "Phụ huynh yêu cầu"):
    """Lệnh: xóa toàn bộ dữ liệu cục bộ trong bộ đệm của agent (spec F3).

    Agent nhận lệnh → purge cache SQLite (sự kiện chưa gửi + state),
    giữ lại định danh thiết bị (device_id, my_key) để còn reconnect được.
    """
    return await ws_manager.send_to_device(
        device_id,
        {
            "type": "command",
            "action": "delete_local_data",
            "reason": reason,
        },
    )
