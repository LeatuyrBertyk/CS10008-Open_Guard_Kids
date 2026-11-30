"""WebSocket client — nhận lệnh khẩn realtime (< 5 giây, spec §2.3).

Kết nối ws(s)://server/ws/agent/{device_id}, header Authorization: Bearer
<access token 15 phút> (không đặt token trong URL để khỏi lộ vào access log).
Lệnh: lock_now, unlock, add_time, policy_update, delete_local_data; thông
báo: {"type": "notify"}. wss:// + server_cert_sha256 → chốt chứng chỉ.

Lệnh nào không giao được qua WS sẽ nằm trong hàng lệnh chờ của server và
được trả về ở heartbeat kế tiếp — không mất lệnh khi máy offline.
"""

import hashlib
import json
import logging
import ssl
from typing import Callable, Optional

logger = logging.getLogger("ogk.agent.ws")


class AgentWebSocketClient:
    def __init__(
        self,
        on_lock_now=None,
        on_unlock=None,
        on_policy_update=None,
        on_notify=None,
        on_delete_local_data=None,
        on_add_time=None,
        on_command: Optional[Callable[[dict], None]] = None,
        token_provider: Optional[Callable[[], str]] = None,
    ):
        self.on_lock_now = on_lock_now
        self.on_unlock = on_unlock
        self.on_policy_update = on_policy_update
        self.on_notify = on_notify
        self.on_delete_local_data = on_delete_local_data
        self.on_add_time = on_add_time
        self.on_command = on_command
        self.token_provider = token_provider
        self._connected = False

    def _ssl_context(self, cert_pin: Optional[str], ca_file: Optional[str]):
        if cert_pin:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE  # xác minh bằng dấu vân tay ngay sau bắt tay
            return ctx
        if ca_file:
            return ssl.create_default_context(cafile=ca_file)
        return ssl.create_default_context()

    async def connect_and_listen(self, device_id: int):
        try:
            import websockets
        except ImportError:
            logger.error("websockets chưa cài: pip install websockets")
            return
        from agent.client import normalize_fingerprint
        from agent.config import load_config

        cfg = load_config()
        server_url = cfg.get("server_url", "http://127.0.0.1:8000").rstrip("/")
        ws_url = server_url.replace("https://", "wss://").replace("http://", "ws://")
        token = self.token_provider() if self.token_provider else ""
        url = f"{ws_url}/ws/agent/{device_id}"
        pin = normalize_fingerprint(cfg.get("server_cert_sha256"))
        kwargs = {"additional_headers": {"Authorization": f"Bearer {token}"}}
        if ws_url.startswith("wss://"):
            kwargs["ssl"] = self._ssl_context(pin, cfg.get("server_ca_file"))

        try:
            async with websockets.connect(url, open_timeout=10, ping_interval=30, **kwargs) as ws:
                if pin:
                    sslobj = ws.transport.get_extra_info("ssl_object")
                    der = sslobj.getpeercert(binary_form=True) if sslobj else b""
                    if hashlib.sha256(der).hexdigest() != pin:
                        logger.error("Chứng chỉ server KHÔNG khớp dấu vân tay đã chốt — ngắt kết nối")
                        await ws.close(code=1008)
                        return
                self._connected = True
                logger.info(f"WS đã kết nối (device_id={device_id})")
                async for message in ws:
                    try:
                        data = json.loads(message)
                    except (json.JSONDecodeError, TypeError):
                        continue
                    await self._handle_message(data)
        except Exception as e:
            logger.warning(f"WS lỗi: {e}")
        finally:
            self._connected = False

    @staticmethod
    def _call(cb, *args):
        if not cb:
            return
        try:
            cb(*args)
        except Exception as e:
            logger.warning(f"Lỗi callback WS: {e}")

    async def _handle_message(self, data: dict):
        msg_type = data.get("type", "command")
        action = data.get("action")
        if msg_type == "hello":
            return
        if msg_type == "notify":
            self._call(self.on_notify, data.get("title", "Thông báo"), data.get("message", ""))
            return
        if action in ("lock_now", "unlock", "add_time") and self.on_command:
            self._call(self.on_command, data)
            return
        if action == "lock_now":
            self._call(self.on_lock_now)
        elif action == "unlock":
            self._call(self.on_unlock)
        elif action == "add_time":
            self._call(self.on_add_time, int(data.get("minutes") or 0))
        elif action == "policy_update":
            if data.get("policy"):
                self._call(self.on_policy_update, data["policy"])
        elif action == "delete_local_data":
            self._call(self.on_delete_local_data, data.get("reason", ""))

    def is_connected(self) -> bool:
        return self._connected
