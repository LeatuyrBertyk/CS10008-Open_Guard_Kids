"""Xác thực phụ huynh và thiết bị (spec F5).

Phụ huynh:
- Mật khẩu băm bằng **scrypt** (hashlib, N=2^14, r=8, p=1, salt 16 byte);
  tối thiểu 10 ký tự; KHÓA TẠM 15 phút sau 5 lần sai; rate-limit theo IP
  (server/rate_limiter.py). Hash bcrypt cũ vẫn kiểm tra được và tự nâng
  cấp lên scrypt ở lần đăng nhập đúng kế tiếp.
- Phiên phía máy chủ (bảng user_sessions): cookie HttpOnly + Secure (khi
  HTTPS) + SameSite=Lax, hạn 12 giờ; đăng xuất = thu hồi phiên ở server.
- CSRF: double-submit token — mọi thao tác GHI dùng cookie phiên phải gửi
  header X-CSRF-Token khớp token của phiên.
- API client (test, script) có thể gửi `Authorization: Bearer <mã phiên>`
  (không phải credential "tự động" của trình duyệt nên không cần CSRF).

Thiết bị:
- Access token 15 phút (JWT HS256, gắn device_id + token_version) +
  refresh token dài hạn (chỉ lưu SHA-256). Thu hồi thiết bị => tăng
  token_version + xóa refresh hash => mọi token cũ mất hiệu lực.
"""

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta
from typing import Optional, Tuple

import bcrypt
from fastapi import Depends, HTTPException, Request, status
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from server.config import (
    DEVICE_ACCESS_TOKEN_MINUTES,
    JWT_ALGORITHM,
    LOGIN_LOCKOUT_MINUTES,
    LOGIN_LOCKOUT_THRESHOLD,
    PASSWORD_MIN_LENGTH,
    SESSION_HOURS,
    USE_HTTPS,
    get_jwt_secret,
)
from server.db.models import Device, User, UserSession
from server.db.session import get_db

SESSION_COOKIE = "ogk_session"
CSRF_COOKIE = "ogk_csrf"
CSRF_HEADER = "X-CSRF-Token"
_SAFE_METHODS = ("GET", "HEAD", "OPTIONS")

# scrypt: ~16 MiB RAM / lần băm — đủ chậm chống brute-force, đủ nhanh cho lab
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2**14, 8, 1


# ==========================================
# Mật khẩu
# ==========================================
def validate_password_strength(pw: str) -> None:
    if not isinstance(pw, str) or len(pw) < PASSWORD_MIN_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Mật khẩu phải có tối thiểu {PASSWORD_MIN_LENGTH} ký tự",
        )


def hash_password(plain_password: str) -> str:
    """Băm mật khẩu bằng scrypt. Định dạng: scrypt$N$r$p$salt$hash (base64)."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        plain_password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    b64 = lambda b: base64.b64encode(b).decode("ascii")  # noqa: E731
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${b64(salt)}${b64(dk)}"


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Kiểm tra mật khẩu (scrypt; tương thích bcrypt cũ)."""
    try:
        if hashed_password.startswith("scrypt$"):
            _, n, r, p, salt_b64, dk_b64 = hashed_password.split("$")
            dk = hashlib.scrypt(
                plain_password.encode("utf-8"),
                salt=base64.b64decode(salt_b64),
                n=int(n),
                r=int(r),
                p=int(p),
                dklen=32,
            )
            return hmac.compare_digest(dk, base64.b64decode(dk_b64))
        if hashed_password.startswith("$2"):
            return bcrypt.checkpw(plain_password.encode("utf-8"), hashed_password.encode("utf-8"))
    except Exception:
        return False
    return False


def needs_rehash(hashed_password: str) -> bool:
    return not hashed_password.startswith(f"scrypt${_SCRYPT_N}$")


# ==========================================
# Khóa tạm sau nhiều lần sai (spec F5)
# ==========================================
def is_locked_out(user: User, now: Optional[datetime] = None) -> bool:
    now = now or datetime.utcnow()
    return bool(user.locked_until and user.locked_until > now)


def register_failed_login(db: Session, user: User) -> bool:
    """Tăng bộ đếm sai; đủ ngưỡng => khóa 15 phút. Trả True nếu vừa khóa."""
    user.failed_login_count = int(user.failed_login_count or 0) + 1
    locked_now = False
    if user.failed_login_count >= LOGIN_LOCKOUT_THRESHOLD:
        user.locked_until = datetime.utcnow() + timedelta(minutes=LOGIN_LOCKOUT_MINUTES)
        user.failed_login_count = 0
        locked_now = True
    db.commit()
    return locked_now


def register_successful_login(db: Session, user: User, plain_password: str) -> None:
    user.failed_login_count = 0
    user.locked_until = None
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(plain_password)
    db.commit()


# ==========================================
# Phiên phía máy chủ
# ==========================================
def _sha256(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def create_session(db: Session, user: User, ip: Optional[str] = None) -> Tuple[str, UserSession]:
    raw = secrets.token_urlsafe(32)
    sess = UserSession(
        user_id=user.id,
        token_hash=_sha256(raw),
        csrf_token=secrets.token_urlsafe(24),
        created_at=datetime.utcnow(),
        expires_at=datetime.utcnow() + timedelta(hours=SESSION_HOURS),
        ip_address=ip,
    )
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return raw, sess


def lookup_session(db: Session, raw_token: Optional[str]) -> Optional[UserSession]:
    if not raw_token:
        return None
    sess = db.query(UserSession).filter(UserSession.token_hash == _sha256(raw_token)).first()
    if not sess or sess.revoked_at is not None or sess.expires_at <= datetime.utcnow():
        return None
    return sess


def revoke_session(db: Session, sess: UserSession) -> None:
    sess.revoked_at = datetime.utcnow()
    db.commit()


def cookie_secure_for(request) -> bool:
    """Cookie phiên có cờ Secure không (spec F5, S1).

    - HTTPS (điện thoại/máy khác trong LAN) → Secure.
    - HTTP tới loopback (127.0.0.1 / localhost / ::1 — cửa sổ app "OGK Phụ
      huynh") → VẪN Secure: trình duyệt coi loopback là ngữ cảnh an toàn nên
      nhận và gửi lại cookie Secure ở đó (đã kiểm với Edge).
    - HTTP thường qua mạng (chỉ chế độ dev) → không Secure, nếu không trình
      duyệt bỏ cookie và không đăng nhập được.
    """
    import ipaddress

    if request.url.scheme == "https":
        return True
    host = (request.url.hostname or "").strip("[]").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def set_session_cookies(response, raw_token: str, csrf_token: str, secure: Optional[bool] = None) -> None:
    """secure=None → theo USE_HTTPS. Router truyền `cookie_secure_for(request)`."""
    if secure is None:
        secure = USE_HTTPS
    max_age = SESSION_HOURS * 3600
    response.set_cookie(
        SESSION_COOKIE, raw_token, max_age=max_age, httponly=True, secure=secure, samesite="lax", path="/"
    )
    # CSRF cookie KHÔNG HttpOnly: JS đọc để gửi lại qua header (double-submit)
    response.set_cookie(
        CSRF_COOKIE, csrf_token, max_age=max_age, httponly=False, secure=secure, samesite="lax", path="/"
    )


def is_loopback_request(request) -> bool:
    """Yêu cầu đến thẳng từ chính máy chạy server (không qua proxy)."""
    import ipaddress

    host = request.client.host if request.client else ""
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host in ("localhost", "testclient")


def clear_session_cookies(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/")
    response.delete_cookie(CSRF_COOKIE, path="/")


def _extract_token(request: Request) -> Tuple[Optional[str], bool]:
    """(token, from_cookie)."""
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip(), False
    cookie = request.cookies.get(SESSION_COOKIE)
    if cookie:
        return cookie, True
    return None, False


def _unauthorized():
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Phiên đăng nhập không hợp lệ hoặc đã hết hạn",
        headers={"WWW-Authenticate": "Bearer"},
    )


def resolve_user(db: Session, request: Request) -> Optional[Tuple[User, UserSession, bool]]:
    token, from_cookie = _extract_token(request)
    sess = lookup_session(db, token)
    if not sess:
        return None
    user = db.query(User).filter(User.id == sess.user_id).first()
    if not user or not user.is_active:
        return None
    return user, sess, from_cookie


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    """Dependency: user hiện tại (cookie phiên HOẶC Bearer).

    Thao tác ghi bằng cookie phải có header X-CSRF-Token đúng (spec F5).
    """
    res = resolve_user(db, request)
    if res is None:
        raise _unauthorized()
    user, sess, from_cookie = res
    if from_cookie and request.method.upper() not in _SAFE_METHODS:
        sent = request.headers.get(CSRF_HEADER, "")
        if not sent or not hmac.compare_digest(sent, sess.csrf_token):
            raise HTTPException(status_code=403, detail="Thiếu hoặc sai CSRF token")
    request.state.session = sess
    return user


def get_client_ip(request: Request) -> str:
    """IP của client. Chỉ tin X-Forwarded-For khi bật OGK_TRUST_PROXY."""
    from server.config import TRUST_PROXY

    if TRUST_PROXY:
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ==========================================
# Token thiết bị (access 15 phút + refresh)
# ==========================================
def create_device_access_token(device: Device, minutes: Optional[int] = None) -> str:
    exp = datetime.utcnow() + timedelta(minutes=minutes or DEVICE_ACCESS_TOKEN_MINUTES)
    payload = {
        "typ": "device",
        "did": int(device.id),
        "ver": int(device.token_version or 1),
        "jti": secrets.token_hex(8),
        "exp": exp,
    }
    return jwt.encode(payload, get_jwt_secret(), algorithm=JWT_ALGORITHM)


def issue_device_tokens(db: Session, device: Device) -> Tuple[str, str]:
    """Cấp cặp (access, refresh) mới; refresh cũ (nếu có) bị thay thế."""
    refresh = secrets.token_urlsafe(32)
    device.prev_refresh_token_hash = device.refresh_token_hash
    device.refresh_rotated_at = datetime.utcnow()
    device.refresh_token_hash = _sha256(refresh)
    db.commit()
    db.refresh(device)
    return create_device_access_token(device), refresh


def verify_device_access_token(db: Session, token: Optional[str]) -> Optional[Device]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, get_jwt_secret(), algorithms=[JWT_ALGORITHM])
    except JWTError:
        return None
    if payload.get("typ") != "device":
        return None
    device = db.query(Device).filter(Device.id == payload.get("did")).first()
    if not device or not device.is_active or device.revoked_at is not None:
        return None
    if int(payload.get("ver", -1)) != int(device.token_version or 1):
        return None
    return device


# Đủ dài để agent mất mạng ngay sau khi phản hồi làm mới bị mất vẫn tự hồi phục.
# Rủi ro thêm không đáng kể: kẻ có token cũ thì trước đó cũng đã có token hiện tại.
REFRESH_REUSE_GRACE = timedelta(hours=24)


class RefreshError(Exception):
    """code: 'device_revoked' (phụ huynh đã gỡ máy) | 'invalid_refresh_token'."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def refresh_device_tokens(db: Session, device_id: int, refresh_token: str) -> Tuple[str, str]:
    """Xoay vòng refresh token. Raise RefreshError nếu không đổi được.

    Phân biệt rõ 'device_revoked' với 'invalid_refresh_token': agent chỉ
    tự gỡ (mở khóa, xóa dữ liệu, dừng) khi máy THẬT SỰ bị phụ huynh gỡ —
    token sai/cũ (vd phản hồi làm mới bị mất, hoặc trẻ lấy token dùng trước)
    không được phép làm agent tự tắt.
    """
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device or not device.is_active or device.revoked_at is not None:
        raise RefreshError("device_revoked")
    if not device.refresh_token_hash or not refresh_token:
        raise RefreshError("invalid_refresh_token")
    presented = _sha256(refresh_token)
    if hmac.compare_digest(device.refresh_token_hash, presented):
        return issue_device_tokens(db, device)
    # Token ngay trước, trong thời gian ân hạn: phản hồi lần trước bị mất
    rotated = device.refresh_token_hash and device.prev_refresh_token_hash and device.refresh_rotated_at
    if (
        rotated
        and hmac.compare_digest(device.prev_refresh_token_hash, presented)
        and datetime.utcnow() - device.refresh_rotated_at <= REFRESH_REUSE_GRACE
    ):
        return issue_device_tokens(db, device)
    raise RefreshError("invalid_refresh_token")


def revoke_device_tokens(db: Session, device: Device) -> None:
    device.token_version = int(device.token_version or 1) + 1
    device.refresh_token_hash = None
    device.prev_refresh_token_hash = None
    device.revoked_at = datetime.utcnow()
    device.is_active = False
    db.commit()
