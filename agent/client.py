"""HTTP client giao tiếp với Server (chỉ server của phụ huynh — không gửi
dữ liệu tới bên thứ ba).

Xác thực thiết bị (spec F5):
- access token JWT 15 phút + refresh token xoay vòng (POST /api/devices/token/refresh)
- tự làm mới khi sắp hết hạn hoặc khi server trả 401
- token lưu trong credentials.bin (DPAPI), không trong config.json

TLS (spec F5): nếu server_url là https:
- server_cert_sha256 đặt → CHỐT CHỨNG CHỈ (so SHA-256 chứng chỉ DER)
- server_ca_file đặt → xác minh theo CA/chứng chỉ tự ký đó
- không đặt gì → xác minh theo kho CA hệ thống
"""

import hashlib
import json
import logging
import platform
import socket
import threading
import time
import uuid
import warnings
from datetime import datetime, timezone
from typing import Optional

import requests
from requests.adapters import HTTPAdapter
from urllib3.exceptions import ProtocolError
from urllib3.util.retry import Retry

from agent import config as agent_config
from shared.constants import HEARTBEAT_RETRY_TIMES, REQUEST_TIMEOUT_SECONDS

logger = logging.getLogger("ogk.agent.client")


def _clock_today() -> str:
    from agent import clock

    return clock.today_str()


class NotEnrolledError(Exception):
    pass


class DeviceRevokedError(Exception):
    """Server xác nhận thiết bị đã bị phụ huynh gỡ / thu hồi."""


class DeviceAuthRejectedError(Exception):
    """Refresh token bị từ chối nhưng máy KHÔNG bị gỡ (token cũ/sai, vd phản
    hồi làm mới bị mất). Agent KHÔNG được tự gỡ: giữ nguyên luật đang có và
    coi như mất kết nối (fail-closed sau OFFLINE_FAIL_CLOSED_DAYS)."""


def _refresh_error_code(resp) -> Optional[str]:
    try:
        detail = resp.json().get("detail")
    except Exception:
        return None
    return detail.get("code") if isinstance(detail, dict) else None


def normalize_fingerprint(fp: Optional[str]) -> Optional[str]:
    if not fp:
        return None
    return fp.replace(":", "").replace(" ", "").strip().lower() or None


class PinnedAdapter(HTTPAdapter):
    """HTTPAdapter chốt chứng chỉ server bằng SHA-256 (urllib3 assert_fingerprint)."""

    def __init__(self, fingerprint: str, *args, **kwargs):
        self._fingerprint = fingerprint
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, *args, **kwargs):
        kwargs["assert_fingerprint"] = self._fingerprint
        return super().init_poolmanager(*args, **kwargs)

    def cert_verify(self, conn, url, verify, cert):
        super().cert_verify(conn, url, verify, cert)
        # Chứng chỉ tự ký: tin vào dấu vân tay thay cho chuỗi CA
        conn.cert_reqs = "CERT_NONE"
        conn.assert_fingerprint = self._fingerprint


def device_fingerprint() -> str:
    """Dấu vân tay máy (SHA-256 của MachineGuid/MAC + hostname).

    Chỉ dùng để nhận diện thiết bị khi ghép đôi; không chứa dữ liệu cá nhân.
    """
    parts = [socket.gethostname()]
    try:
        import winreg

        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Cryptography") as k:
            parts.append(str(winreg.QueryValueEx(k, "MachineGuid")[0]))
    except Exception:
        parts.append(f"{uuid.getnode():012x}")
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()


def local_tz_offset_minutes() -> int:
    off = datetime.now(timezone.utc).astimezone().utcoffset()
    return int(off.total_seconds() // 60) if off else 0


# Việc gửi 2 lần là thành 2 bản (yêu cầu của con) hoặc hỏng (mã ghép đôi dùng 1 lần):
# chỉ thử lại khi CHƯA kết nối được. Server trả lời chậm hay báo lỗi thì không tự gửi lại.
SEND_ONCE_PATHS = ("/api/requests", "/api/devices/enroll")
# Con bấm lại đúng yêu cầu vừa gửi mà chưa rõ kết quả: dùng lại mã cũ trong khoảng này
REQUEST_ID_REUSE_SECONDS = 600


class ServerClient:
    """Client gọi API Server cho 1 thiết bị."""

    def __init__(self, base_url: Optional[str] = None, pin: Optional[str] = None):
        """pin=None: dấu vân tay chứng chỉ đang lưu; '' = không chốt; khác = dùng giá trị này."""
        cfg = agent_config.load_config()
        self.base_url = (base_url or cfg.get("server_url") or "http://127.0.0.1:8000").rstrip("/")
        self.device_id = cfg.get("device_id")
        self._token_lock = threading.Lock()
        creds = agent_config.load_credentials()
        self._access = creds.get("access_token")
        self._access_exp = float(creds.get("access_expires_at") or 0)

        self.session = requests.Session()
        retry = Retry(
            total=HEARTBEAT_RETRY_TIMES,
            backoff_factor=1,
            status_forcelist=[500, 502, 503, 504],
            allowed_methods=None,
        )
        self.verify = True
        pin = normalize_fingerprint(cfg.get("server_cert_sha256") if pin is None else pin)
        pinned = self.base_url.startswith("https://") and pin
        if pinned:
            self.session.mount("https://", PinnedAdapter(pin, max_retries=retry))
            self.verify = False  # xác minh bằng dấu vân tay (đã chốt) thay cho CA
            warnings.filterwarnings("ignore", message="Unverified HTTPS request")
        else:
            self.session.mount("https://", HTTPAdapter(max_retries=retry))
            if cfg.get("server_ca_file"):
                self.verify = cfg["server_ca_file"]
        self.session.mount("http://", HTTPAdapter(max_retries=retry))
        self.cert_pin = pin
        once = Retry(total=2, connect=2, read=False, status=0, other=0, backoff_factor=1)
        for path in SEND_ONCE_PATHS:  # requests chọn adapter có tiền tố dài nhất
            self.session.mount(
                self.base_url + path,
                PinnedAdapter(pin, max_retries=once) if pinned else HTTPAdapter(max_retries=once),
            )
        self._request_ids: dict = {}  # nội dung yêu cầu -> (mã, lúc gửi) khi chưa rõ kết quả
        self._request_ids_lock = threading.Lock()

    # ==========================================
    # Helpers
    # ==========================================
    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    @property
    def device_token(self) -> Optional[str]:
        """Access token hiện tại (tương thích tên cũ)."""
        return self._access

    def _store_tokens(self, data: dict) -> None:
        self._access = data["access_token"]
        self._access_exp = time.time() + int(data.get("expires_in", 900))
        updates = {"access_token": self._access, "access_expires_at": self._access_exp}
        if data.get("refresh_token"):
            updates["refresh_token"] = data["refresh_token"]
        agent_config.save_credentials(updates)

    def refresh_tokens(self) -> str:
        """Đổi refresh token lấy cặp token mới (xoay vòng)."""
        with self._token_lock:
            creds = agent_config.load_credentials()
            refresh = creds.get("refresh_token")
            device_id = self.device_id or agent_config.get("device_id")
            if not refresh or not device_id:
                raise NotEnrolledError("Chưa ghép đôi")
            resp = self.session.post(
                self._url("/api/devices/token/refresh"),
                json={"device_id": device_id, "refresh_token": refresh},
                timeout=REQUEST_TIMEOUT_SECONDS,
                verify=self.verify,
            )
            if resp.status_code == 401:
                if _refresh_error_code(resp) == "device_revoked":
                    raise DeviceRevokedError("Thiết bị đã bị phụ huynh gỡ")
                raise DeviceAuthRejectedError("Refresh token bị từ chối — cần ghép đôi lại máy")
            resp.raise_for_status()
            self._store_tokens(resp.json())
            return self._access

    def access_token(self) -> str:
        if not self._access or time.time() > self._access_exp - 60:
            return self.refresh_tokens()
        return self._access

    def _auth_request(self, method: str, path: str, **kwargs) -> requests.Response:
        """Request có access token; 401 → làm mới token rồi thử lại 1 lần."""
        kwargs.setdefault("timeout", REQUEST_TIMEOUT_SECONDS)
        kwargs.setdefault("verify", self.verify)
        for attempt in range(2):
            token = self.access_token() if attempt == 0 else self.refresh_tokens()
            headers = {"Authorization": f"Bearer {token}"}
            resp = self.session.request(method, self._url(path), headers=headers, **kwargs)
            if resp.status_code != 401:
                return resp
        return resp

    # ==========================================
    # Ghép đôi
    # ==========================================
    def enroll(self, enrollment_code: str) -> dict:
        payload = {
            "device_code": enrollment_code.strip().upper(),
            "hostname": socket.gethostname(),
            "os_version": f"Windows {platform.release()} {platform.version()}",
            "fingerprint": device_fingerprint(),
        }
        resp = self.session.post(
            self._url("/api/devices/enroll"),
            json=payload,
            timeout=REQUEST_TIMEOUT_SECONDS,
            verify=self.verify,
        )
        if resp.status_code != 200:
            try:
                detail = resp.json().get("detail", resp.text)
            except Exception:
                detail = resp.text
            raise Exception(f"Ghép đôi thất bại ({resp.status_code}): {detail}")
        data = resp.json()
        agent_config.clear_credentials()
        # Ghi địa chỉ + dấu vân tay CÙNG LÚC với mã máy, chỉ khi server đã nhận ghép
        agent_config.update_config(
            {
                "server_url": self.base_url,
                "server_cert_sha256": self.cert_pin,
                "device_id": data["device_id"],
                "child_name": data.get("child_name"),
            }
        )
        agent_config.save_credentials({"policy_signing_key": data["policy_signing_key"]})
        self.device_id = data["device_id"]
        self._store_tokens(data)
        return data

    # ==========================================
    # API thiết bị
    # ==========================================
    def heartbeat(
        self,
        usage_minutes_today: int,
        is_locked: bool = False,
        pending_events_count: int = 0,
        usage_date: Optional[str] = None,
        policy_version: Optional[int] = None,
        policy_signature: Optional[str] = None,
        ack_command_ids: Optional[list] = None,
        usage_history: Optional[list] = None,
        ack_notice_ids: Optional[list] = None,
    ) -> dict:
        payload = {
            "usage_minutes_today": int(usage_minutes_today),
            "usage_date": usage_date or _clock_today(),
            "is_locked": bool(is_locked),
            "pending_events_count": int(pending_events_count),
            "policy_version": policy_version,
            "policy_signature": policy_signature,
            # Xác nhận đã nhận lệnh (server mới thôi gửi lại)
            "ack_command_ids": list(ack_command_ids or []),
        }
        if usage_history:
            # Số phút cuối của các ngày đã qua chưa gửi được (L18)
            payload["usage_history"] = list(usage_history)
        if ack_notice_ids:
            # Câu trả lời của bố mẹ đã hiện cho con (server mới thôi gửi lại)
            payload["ack_notice_ids"] = list(ack_notice_ids)
        resp = self._auth_request("POST", "/api/devices/heartbeat", json=payload)
        resp.raise_for_status()
        data = resp.json()
        try:
            data["_rtt"] = resp.elapsed.total_seconds()
        except Exception:
            pass
        return data

    def get_policy(self) -> dict:
        resp = self._auth_request("GET", "/api/devices/me/policy")
        resp.raise_for_status()
        return resp.json()

    def push_events(self, events: list) -> dict:
        if not events:
            return {"accepted": 0, "duplicates": 0, "rejected": 0}
        resp = self._auth_request("POST", "/api/events", json={"events": events})
        resp.raise_for_status()
        return resp.json()

    def push_alert(self, alert_type: str, details: Optional[dict] = None, ts: Optional[str] = None) -> dict:
        resp = self._auth_request(
            "POST", "/api/events/alerts", json={"type": alert_type, "details": details or {}, "ts": ts}
        )
        resp.raise_for_status()
        return resp.json()

    def create_request(
        self, request_type: str, reason: str, extra_minutes: int = 15, context: Optional[dict] = None
    ) -> dict:
        """Gửi yêu cầu của con: MỘT lần bấm = MỘT yêu cầu.

        Hết giờ chờ thì không biết server đã nhận chưa → báo lỗi cho con, và nếu
        con bấm lại đúng yêu cầu đó thì gửi cùng `client_request_id` để server
        nhận ra bản trùng."""
        payload = {
            "request_type": request_type,
            "reason": reason,
            "extra_minutes": extra_minutes,
            "context": context,
        }
        key = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        payload["client_request_id"] = self._request_id_for(key)
        try:
            resp = self._auth_request("POST", "/api/requests", json=payload)
        except requests.ConnectionError as e:
            if not (e.args and isinstance(e.args[0], ProtocolError)):
                raise
            # Server vừa đóng kết nối rảnh đúng lúc gửi: thử lại 1 lần, cùng mã
            resp = self._auth_request("POST", "/api/requests", json=payload)
        if resp.status_code < 500:  # đã biết chắc kết quả → lần sau là yêu cầu mới
            with self._request_ids_lock:
                self._request_ids.pop(key, None)
        resp.raise_for_status()
        return resp.json()

    def _request_id_for(self, key: str) -> str:
        now = time.monotonic()
        with self._request_ids_lock:
            self._request_ids = {
                k: v for k, v in self._request_ids.items() if now - v[1] < REQUEST_ID_REUSE_SECONDS
            }
            rid = self._request_ids.setdefault(key, (uuid.uuid4().hex, now))[0]
        return rid

    def ping(self) -> bool:
        """Kiểm tra nhanh /api/health: KHÔNG thử lại (cửa sổ ghép đôi không phải chờ ~15 giây)."""
        probe = requests.Session()
        if self.cert_pin and self.base_url.startswith("https://"):
            probe.mount("https://", PinnedAdapter(self.cert_pin, max_retries=0))
        try:
            resp = probe.get(self._url("/api/health"), timeout=3, verify=self.verify)
            return resp.status_code == 200
        except Exception:
            return False
        finally:
            probe.close()

    def get_usage_stats(self, days: int = 7) -> dict:
        """NT5: báo cáo cho trẻ xem (cùng dữ liệu phụ huynh thấy)."""
        try:
            resp = self._auth_request(
                "GET", f"/api/agent/usage-stats?days={days}&tz_offset_minutes={local_tz_offset_minutes()}"
            )
            return resp.json() if resp.status_code == 200 else {"error": f"status_{resp.status_code}"}
        except Exception as e:
            return {"error": str(e)}

    def get_audit_log(self, page: int = 1, page_size: int = 20) -> dict:
        """NT5: nhật ký thay đổi luật cho trẻ xem."""
        try:
            resp = self._auth_request("GET", f"/api/agent/audit-log?page={page}&page_size={page_size}")
            return resp.json() if resp.status_code == 200 else {"error": f"status_{resp.status_code}"}
        except Exception as e:
            return {"error": str(e)}
