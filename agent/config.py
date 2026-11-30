"""Cấu hình + thông tin xác thực của Agent.

- config.json (KHÔNG bí mật): server_url, device_id, hostname, chốt chứng
  chỉ (server_cert_sha256) hoặc CA riêng (server_ca_file).
- credentials.bin (BÍ MẬT, spec F5): access token 15 phút, refresh token,
  khóa ký policy riêng của thiết bị. Mã hóa DPAPI (shared/dpapi.py) —
  không viết cứng, không lưu dạng rõ.

Thư mục dữ liệu: biến môi trường OGK_AGENT_DATA_DIR (khi cài service:
C:\\ProgramData\\OGK, ACL chỉ SYSTEM/Administrators ghi — xem
scripts/install_service.bat). Mặc định khi chạy dev: thư mục agent/.
"""

import base64
import json
import os
import threading
from pathlib import Path
from typing import Optional

from shared.constants import DEFAULT_SERVER_URL, HEARTBEAT_INTERVAL_SECONDS

PROJECT_ROOT = Path(__file__).resolve().parent.parent

_lock = threading.RLock()


def data_dir() -> Path:
    env = os.environ.get("OGK_AGENT_DATA_DIR")
    d = Path(env) if env else PROJECT_ROOT / "agent"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.json"


def credentials_path() -> Path:
    return data_dir() / "credentials.bin"


# Giữ tên cũ cho mã/ tài liệu tham chiếu
CONFIG_PATH = config_path()

DEFAULT_CONFIG = {
    "server_url": DEFAULT_SERVER_URL,
    "device_id": None,
    "child_name": None,
    "hostname": os.environ.get("COMPUTERNAME", "unknown"),
    "heartbeat_interval": HEARTBEAT_INTERVAL_SECONDS,
    # Chốt chứng chỉ server (spec F5): SHA-256 của chứng chỉ DER (hex, có
    # hoặc không dấu ':'). In ra bởi scripts/gen_cert.py.
    "server_cert_sha256": None,
    # Hoặc: đường dẫn CA/chứng chỉ tự ký để xác minh TLS chuẩn
    "server_ca_file": None,
}


# ==========================================
# config.json
# ==========================================
def load_config() -> dict:
    with _lock:
        path = config_path()
        if not path.exists():
            save_config(DEFAULT_CONFIG)
            return DEFAULT_CONFIG.copy()
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"[CONFIG] Lỗi đọc config: {e}, dùng mặc định")
            return DEFAULT_CONFIG.copy()
        # Không bao giờ giữ token trong config.json (bản cũ lưu device_token)
        cfg.pop("device_token", None)
        merged = DEFAULT_CONFIG.copy()
        merged.update(cfg)
        return merged


def save_config(config: dict) -> None:
    with _lock:
        clean = {
            k: v
            for k, v in config.items()
            if k not in ("device_token", "access_token", "refresh_token", "policy_signing_key")
        }
        path = config_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(clean, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)


def update_config(updates: dict) -> dict:
    with _lock:
        cfg = load_config()
        cfg.update(updates)
        save_config(cfg)
        return cfg


def get(key: str, default=None):
    return load_config().get(key, default)


# ==========================================
# credentials.bin (DPAPI)
# ==========================================
def load_credentials() -> dict:
    with _lock:
        path = credentials_path()
        if not path.exists():
            return {}
        try:
            raw = path.read_bytes()
            if raw.startswith(b"DPAPI:"):
                from shared import dpapi

                plain = dpapi.unprotect(base64.b64decode(raw[6:]))
                if plain is None:
                    return {}
            elif raw.startswith(b"B64:"):
                plain = base64.b64decode(raw[4:])
            else:
                return {}
            return json.loads(plain.decode("utf-8"))
        except Exception:
            return {}


def save_credentials(updates: dict) -> dict:
    with _lock:
        creds = load_credentials()
        creds.update(updates)
        plain = json.dumps(creds).encode("utf-8")
        from shared import dpapi

        blob = dpapi.protect(plain, machine_scope=True)
        content = (b"DPAPI:" + base64.b64encode(blob)) if blob else (b"B64:" + base64.b64encode(plain))
        path = credentials_path()
        tmp = path.with_suffix(".tmp")
        tmp.write_bytes(content)
        os.replace(tmp, path)
        return creds


def clear_credentials() -> None:
    with _lock:
        try:
            credentials_path().unlink()
        except FileNotFoundError:
            pass


def get_policy_key() -> Optional[str]:
    return load_credentials().get("policy_signing_key")


def is_enrolled() -> bool:
    """Đã ghép đôi: có device_id + refresh token."""
    return bool(get("device_id")) and bool(load_credentials().get("refresh_token"))
