"""WebSocket client cho Agent (yêu cầu 2.1: "WebSocket lệnh gap").

Kết nối tới server tại ws://server/ws/agent/{device_id}, nhận lệnh realtime:
- {"action": "lock_now", "reason": "..."} → khóa máy ngay
- {"action": "unlock"} → mở khóa
- {"action": "policy_update", "policy": {...}} → cập nhật policy
- {"type": "notify", "title": "...", "message": "..."} → hiển thị thông báo
"""

import asyncio
import json
import logging

logger = logging.getLogger("ogk.agent.ws")


class AgentWebSocketClient:
    """Client WebSocket kết nối tới server, nhận lệnh realtime."""

    def __init__(
        self,
        on_lock_now=None,
        on_unlock=None,
        on_policy_update=None,
        on_notify=None,
    ):
        self.on_lock_now = on_lock_now
        self.on_unlock = on_unlock
        self.on_policy_update = on_policy_update
        self.on_notify = on_notify
        self._ws = None
        self._connected = False

    async def connect_and_listen(self, device_id: int):
        """Kết nối tới server và lắng nghe lệnh. Tự thoát khi mất kết nối."""
        try:
            import websockets
        except ImportError:
            logger.error("websockets chưa cài. Chạy: pip install websockets")
            return

        from agent.config import load_config
        config = load_config()
        server_url = config.get("server_url", "http://localhost:8000")
        # Đổi http → ws, https → wss
        ws_url = server_url.replace("https://", "wss://").replace("http://", "ws://")

        # Xác thực (audit #15, spec F5): server yêu cầu device token
        # (?token=...) khớp device_id. Không có token → server close 1008.
        device_token = config.get("device_token", "")
        token_qs = f"?token={device_token}" if device_token else ""
        url = f"{ws_url}/ws/agent/{device_id}{token_qs}"

        logger.info(f"WS client kết nối tới {ws_url}/ws/agent/{device_id} (token={'có' if device_token else 'thiếu'})")
        try:
            async with websockets.connect(url) as ws:
                self._ws = ws
                self._connected = True
                logger.info(f"WS connected (device_id={device_id})")
                # Gửi hello
                await ws.send(json.dumps({"action": "hello", "device_id": device_id}))
                # Lắng nghe
                async for message in ws:
                    try:
                        data = json.loads(message)
                        await self._handle_message(data)
                    except json.JSONDecodeError:
                        logger.warning(f"WS nhận message không phải JSON: {message}")
        except Exception as e:
            logger.warning(f"WS lỗi: {e}")
        finally:
            self._connected = False
            self._ws = None

    async def _handle_message(self, data: dict):
        """Xử lý message nhận được từ server."""
        msg_type = data.get("type", "command")
        action = data.get("action")

        logger.info(f"WS nhận: type={msg_type} action={action} data={data}")

        if msg_type == "notify":
            title = data.get("title", "Thông báo")
            message = data.get("message", "")
            if self.on_notify:
                try:
                    self.on_notify(title, message)
                except Exception as e:
                    logger.warning(f"Lỗi callback on_notify: {e}")

        elif action == "lock_now":
            if self.on_lock_now:
                try:
                    self.on_lock_now()
                except Exception as e:
                    logger.warning(f"Lỗi callback on_lock_now: {e}")

        elif action == "unlock":
            if self.on_unlock:
                try:
                    self.on_unlock()
                except Exception as e:
                    logger.warning(f"Lỗi callback on_unlock: {e}")

        elif action == "policy_update":
            policy = data.get("policy", {})
            if self.on_policy_update and policy:
                try:
                    self.on_policy_update(policy)
                except Exception as e:
                    logger.warning(f"Lỗi callback on_policy_update: {e}")

    def is_connected(self) -> bool:
        return self._connected
