"""Toàn vẹn chính sách (spec F4: "ký hiệu toàn vẹn - HMAC hoặc chữ ký").

Server KÝ policy bằng HMAC-SHA256 với khóa chia sẻ; agent KIỂM TRA chữ ký
mỗi khi nhận policy (heartbeat / WebSocket). Policy bị sửa đổi (tamper)
=> chữ ký sai => agent TỪ CHỐI (giữ policy cũ, ghi sự kiện).

Khóa: đọc từ biến môi trường OGK_POLICY_SIGNING_KEY (spec F5: "khóa lấy
từ biến môi trường hoặc DPAPI, không hardcode"). Có giá trị mặc định dev
để lab chạy không cần cấu hình; production PHẢI đặt env riêng.

Chữ ký được tính trên payload canonical (JSON sort_keys, bỏ chính trường
policy_signature) => bất kỳ thay đổi nào (kể cả thứ tự không, vì sort)
đều làm sai chữ ký.
"""

import hashlib
import hmac
import json
import os
from typing import Optional

# Giá trị mặc định CHỈ cho môi trường lab/dev (spec cho phép CA tự ký trong lab).
# Production: đặt OGK_POLICY_SIGNING_KEY trên cả server lẫn máy agent.
DEFAULT_POLICY_SIGNING_KEY = "ogk-dev-policy-signing-key"
ENV_POLICY_SIGNING_KEY = "OGK_POLICY_SIGNING_KEY"

# Các trường được tính vào chữ ký (bỏ signature + updated_at nếu muốn? Không -
# updated_at cũng là dữ liệu policy, giữ nguyên để mọi thay đổi đều bị bắt).
_SIGNED_FIELD = "policy_signature"
_VERSION_FIELD = "policy_version"


def get_signing_key() -> str:
    """Khóa ký hiện hành (env > default dev)."""
    return os.environ.get(ENV_POLICY_SIGNING_KEY, DEFAULT_POLICY_SIGNING_KEY)


def _canonical(policy: dict) -> str:
    """Chuỗi canonical để ký: JSON sort_keys, bỏ trường chữ ký."""
    payload = {k: v for k, v in policy.items() if k != _SIGNED_FIELD}
    return json.dumps(payload, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False)


def sign_policy(policy: dict, key: Optional[str] = None) -> dict:
    """Trả policy kèm `policy_signature` (HMAC-SHA256 hex).

    Trường `policy_version` (nếu có trong policy) cùng được ký - đổi
    phiên bản mà không đổi nội dung => vẫn hợp lệ, nhưng đổi nội dung
    => phải ký lại.
    """
    key = key if key is not None else get_signing_key()
    sig = hmac.new(
        key.encode("utf-8"),
        _canonical(policy).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    out = dict(policy)
    out[_SIGNED_FIELD] = sig
    return out


def verify_policy(policy: dict, key: Optional[str] = None) -> tuple[bool, str]:
    """Kiểm tra chữ ký của policy.

    Returns:
        (ok, reason): ok=False kèm lý do (rỗng khi ok=True).
    """
    key = key if key is not None else get_signing_key()
    if not isinstance(policy, dict) or not policy:
        return False, "policy rỗng"
    sig = policy.get(_SIGNED_FIELD)
    if not sig:
        return False, "thiếu policy_signature"
    expected = hmac.new(
        key.encode("utf-8"),
        _canonical(policy).encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(str(sig), expected):
        return False, "chữ ký không khớp (policy bị sửa đổi?)"
    return True, ""
