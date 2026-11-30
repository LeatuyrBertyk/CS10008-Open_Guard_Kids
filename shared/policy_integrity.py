"""Toàn vẹn chính sách (spec F4: "ký hiệu toàn vẹn - HMAC hoặc chữ ký").

Server KÝ policy bằng HMAC-SHA256; agent KIỂM TRA chữ ký mỗi khi nhận
policy (heartbeat / GET /policy / WebSocket). Policy bị sửa đổi => chữ ký
sai => agent TỪ CHỐI (giữ policy cũ, ghi cảnh báo).

Khóa (spec F5: không hardcode):
- Khóa chủ của server: biến môi trường OGK_POLICY_SIGNING_KEY, hoặc kho
  bí mật (shared/secrets_store.py — DPAPI/tệp ngoài mã nguồn).
- Mỗi thiết bị dùng KHÓA RIÊNG = HMAC(khóa_chủ, "ogk-policy-device:<id>"),
  được cấp cho agent đúng 1 lần lúc ghép đôi (kênh TLS) và lưu trong cấu
  hình agent (thư mục có ACL chỉ SYSTEM/Administrators). Lộ khóa của 1 máy
  không giả mạo được policy của máy khác.

Chữ ký tính trên JSON canonical (sort_keys, bỏ trường policy_signature).
"""

import hashlib
import hmac
import json
import os
from typing import Optional, Union

ENV_POLICY_SIGNING_KEY = "OGK_POLICY_SIGNING_KEY"

_SIGNED_FIELD = "policy_signature"
_VERSION_FIELD = "policy_version"


def master_key() -> bytes:
    """Khóa chủ phía server (env > kho bí mật). Không có giá trị viết cứng."""
    from shared.secrets_store import get_secret_bytes
    return get_secret_bytes("policy", ENV_POLICY_SIGNING_KEY, 32)


def device_key(device_id: int, master: Optional[bytes] = None) -> str:
    """Khóa ký riêng của 1 thiết bị (hex)."""
    master = master if master is not None else master_key()
    return hmac.new(master, f"ogk-policy-device:{int(device_id)}".encode(), hashlib.sha256).hexdigest()


def get_signing_key() -> Optional[str]:
    """(Tương thích) khóa từ biến môi trường, nếu có."""
    return os.environ.get(ENV_POLICY_SIGNING_KEY)


def _resolve_key(policy: dict, key: Optional[Union[str, bytes]]) -> bytes:
    if key is None:
        did = policy.get("device_id") if isinstance(policy, dict) else None
        key = device_key(did) if did is not None else master_key()
    return key if isinstance(key, bytes) else str(key).encode("utf-8")


def _canonical(policy: dict) -> str:
    """Chuỗi canonical để ký: JSON sort_keys, bỏ trường chữ ký."""
    payload = {k: v for k, v in policy.items() if k != _SIGNED_FIELD}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def sign_policy(policy: dict, key: Optional[Union[str, bytes]] = None) -> dict:
    """Trả policy kèm `policy_signature` (HMAC-SHA256 hex).

    key=None (phía server): dùng khóa riêng của policy['device_id'].
    """
    k = _resolve_key(policy, key)
    sig = hmac.new(k, _canonical(policy).encode("utf-8"), hashlib.sha256).hexdigest()
    out = dict(policy)
    out[_SIGNED_FIELD] = sig
    return out


def verify_policy(policy: dict, key: Optional[Union[str, bytes]] = None) -> tuple[bool, str]:
    """Kiểm tra chữ ký của policy.

    Agent LUÔN truyền key = khóa được cấp lúc enroll.

    Returns:
        (ok, reason): ok=False kèm lý do (rỗng khi ok=True).
    """
    if not isinstance(policy, dict) or not policy:
        return False, "policy rỗng"
    sig = policy.get(_SIGNED_FIELD)
    if not sig:
        return False, "thiếu policy_signature"
    try:
        k = _resolve_key(policy, key)
    except Exception as e:  # pragma: no cover
        return False, f"không có khóa kiểm tra: {e}"
    expected = hmac.new(k, _canonical(policy).encode("utf-8"), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(str(sig), expected):
        return False, "chữ ký không khớp (policy bị sửa đổi?)"
    return True, ""
