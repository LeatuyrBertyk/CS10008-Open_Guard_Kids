"""Rate Limiting cho FastAPI (yêu cầu 2.2: giới hạn tần suất).

Sử dụng slowapi để chống:
- Brute-force đăng nhập
- Spam events/heartbeat
- DDoS nhỏ

Cấu hình:
- Login: tối đa 5 lần/phút/IP
- Heartbeat: tối đa 2 lần/phút/THIẾT BỊ (bình thường chỉ 1 lần/60s)
- Enroll: tối đa 3 lần/giờ/IP
- Events: tối đa 30 lần/phút/device
- API chung: 100 lần/phút/IP
"""

from fastapi import Request
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from slowapi.util import get_remote_address

from shared.constants import RATE_LIMIT_DEFAULT


def _device_id_from_bearer(request: Request):
    """device id trong access token thiết bị (chữ ký JWT hợp lệ), None nếu không có.

    Chỉ kiểm tra chữ ký + hạn (không truy vấn DB) — đủ để không ai giả được
    device id khác nhằm né giới hạn; token bị thu hồi vẫn bị endpoint từ chối.
    """
    auth = request.headers.get("Authorization") or ""
    if not auth.startswith("Bearer "):
        return None
    try:
        from jose import jwt

        from server.config import JWT_ALGORITHM, get_jwt_secret

        payload = jwt.decode(auth[7:], get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except Exception:
        return None
    if payload.get("typ") != "device" or payload.get("did") is None:
        return None
    return payload.get("did")


def get_remote_address_key(request: Request) -> str:
    """Khóa đếm của rate limit.

    - Request của agent (token thiết bị hợp lệ): đếm THEO THIẾT BỊ. Nhiều máy
      trong cùng một nhà/trường đi chung 1 IP công cộng (NAT) — đếm theo IP thì
      máy thứ 3 trở đi bị 429 liên tục, mất heartbeat/lệnh khóa/luật mới.
    - Còn lại: theo IP client. X-Forwarded-For CHỈ được tin khi bật
      OGK_TRUST_PROXY (nếu không, kẻ tấn công đổi header mỗi lần là né được
      giới hạn đăng nhập 5 lần/phút).
    """
    did = _device_id_from_bearer(request)
    if did is not None:
        return f"device:{did}"
    from server.auth import get_client_ip

    try:
        return get_client_ip(request)
    except Exception:
        return get_remote_address(request)


# Khởi tạo Limiter toàn cục
# key_func: lấy IP làm key (mỗi IP đếm riêng)
# default_limits: áp dụng cho mọi endpoint, có thể override
limiter = Limiter(
    key_func=get_remote_address_key,
    default_limits=[RATE_LIMIT_DEFAULT],  # "100/minute"
    storage_uri="memory://",  # dùng RAM, không cần Redis
    headers_enabled=True,  # trả header X-RateLimit-*
)


# Giới hạn cụ thể cho từng loại endpoint
RATE_LIMIT_LOGIN = "5/minute"  # chống brute-force
RATE_LIMIT_HEARTBEAT = "2/minute"  # chỉ cần 1/phút, 2/min cho buffer
RATE_LIMIT_ENROLL = "3/hour"  # enroll hiếm khi cần
RATE_LIMIT_EVENTS = "30/minute"  # batch nhỏ, mỗi batch 1 lần
RATE_LIMIT_REQUESTS = "10/minute"  # con tạo request
RATE_LIMIT_AUTH_ME = "30/minute"  # xem thông tin


# ==========================================
# Exception handler
# ==========================================
async def rate_limit_exceeded_handler(
    request: Request,
    exc: RateLimitExceeded,
) -> JSONResponse:
    """Xử lý khi vượt rate limit - trả 429."""
    return JSONResponse(
        status_code=429,
        content={
            "error": "rate_limit_exceeded",
            "message": f"Quá nhiều yêu cầu. Vui lòng thử lại sau. (giới hạn: {exc.detail})",
            "retry_after": 60,
        },
        headers={"Retry-After": "60"},
    )


def setup_rate_limiting(app):
    """Đăng ký rate limiter cho FastAPI app.

    Args:
        app: FastAPI application
    """
    # Gắn limiter vào state để các router dùng @limiter.limit
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, rate_limit_exceeded_handler)
    app.add_middleware(SlowAPIMiddleware)
