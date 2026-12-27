"""Router xác thực: đăng ký, đăng nhập, đăng xuất, thông tin user (spec F5)."""

from datetime import datetime

from fastapi import APIRouter, Depends, Form, HTTPException, Request, Response, status
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from server import totp
from server.auth import (
    clear_session_cookies,
    cookie_secure_for,
    create_session,
    get_client_ip,
    get_current_user,
    hash_password,
    is_locked_out,
    is_loopback_request,
    register_failed_login,
    register_successful_login,
    revoke_session,
    set_session_cookies,
    validate_password_strength,
    verify_password,
)
from server.config import REGISTER_LOCAL_ONLY, SESSION_HOURS
from server.db.models import User
from server.db.session import get_db
from server.rate_limiter import RATE_LIMIT_AUTH_ME, limiter
from server.services.audit_service import log_action
from server.validation import text_field
from shared.constants import RATE_LIMIT_LOGIN, ROLE_PARENT

router = APIRouter(prefix="/api/auth", tags=["auth"])


def registration_form(payload: dict) -> dict:
    """Kiểm tra tên và mật khẩu TRƯỚC giới hạn 5 lần/giờ (dependency chạy trước limiter):
    gõ mật khẩu ngắn vài lần không làm phụ huynh bị khóa đăng ký cả giờ."""
    username = text_field(payload, "username").strip()
    password = text_field(payload, "password")
    if not (3 <= len(username) <= 64) or not username.replace("_", "").replace(".", "").isalnum():
        raise HTTPException(status_code=400, detail="Tên đăng nhập 3–64 ký tự (chữ, số, . _)")
    validate_password_strength(password)
    return {
        "username": username,
        "password": password,
        "full_name": text_field(payload, "full_name").strip() or None,
    }


@router.post("/register")
@limiter.limit("5/hour")
def register(
    request: Request,
    response: Response,
    form: dict = Depends(registration_form),
    db: Session = Depends(get_db),
):
    """Phụ huynh tự đăng ký tài khoản (vai trò parent).

    Ứng dụng "OGK Phụ huynh" bật OGK_REGISTER_LOCAL_ONLY: chỉ đăng ký được ngay
    trên máy của bố mẹ — máy khác trong LAN (kể cả máy của con) không tự tạo
    được tài khoản phụ huynh trên server của gia đình."""
    if REGISTER_LOCAL_ONLY and not is_loopback_request(request):
        raise HTTPException(
            status_code=403, detail="Chỉ tạo được tài khoản phụ huynh ngay trên máy cài OGK Phụ huynh"
        )
    username = form["username"]
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    user = User(
        username=username,
        password_hash=hash_password(form["password"]),
        full_name=form["full_name"],
        role=ROLE_PARENT,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    log_action(
        db,
        username=user.username,
        action="register",
        target=f"user:{user.id}",
        ip_address=get_client_ip(request),
        user_id=user.id,
    )
    return {"id": user.id, "username": user.username, "role": user.role}


@router.post("/login")
@limiter.limit(RATE_LIMIT_LOGIN)
def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    otp: str = Form(default=""),
    db: Session = Depends(get_db),
):
    """Đăng nhập (form username/password [+ otp khi đã bật TOTP]).

    TOTP: thiếu mã → 401 kèm header X-OGK-OTP-Required (giao diện hiện ô
    nhập mã); mã sai/đã dùng → tính là 1 lần đăng nhập sai (khóa sau 5 lần).

    Thành công: tạo phiên phía server (12 giờ), đặt cookie HttpOnly +
    SameSite=Lax (+Secure khi HTTPS) và cookie CSRF; trả kèm mã phiên để
    API client dùng Bearer.
    """
    ip = get_client_ip(request)
    # Bàn phím điện thoại hay tự thêm dấu cách sau tên. Thử đúng chữ đã gõ trước, vì tài
    # khoản tạo từ bản cũ có thể có dấu cách thật.
    user = (
        db.query(User).filter(User.username == form_data.username).first()
        or db.query(User).filter(User.username == form_data.username.strip()).first()
    )

    if user and is_locked_out(user):
        log_action(
            db,
            username=user.username,
            action="login_blocked_locked",
            target=f"user:{user.id}",
            ip_address=ip,
            user_id=user.id,
        )
        # Số phút còn lại (không in giờ UTC: phụ huynh ở VN sẽ đọc nhầm lệch 7 tiếng)
        left = max(1, -(-int((user.locked_until - datetime.utcnow()).total_seconds()) // 60))
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Tài khoản tạm khóa do nhập sai nhiều lần. Thử lại sau khoảng {left} phút.",
        )

    if not user or not verify_password(form_data.password, user.password_hash):
        if user:
            locked_now = register_failed_login(db, user)
            log_action(
                db,
                username=user.username,
                action="login_locked" if locked_now else "login_failed",
                target=f"user:{user.id}",
                ip_address=ip,
                user_id=user.id,
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Tài khoản đã bị vô hiệu hóa")

    if user.totp_enabled:
        if not totp.readable(user.totp_secret):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Không đọc được khóa xác thực hai lớp của tài khoản này (khóa mã hóa trên máy chủ "
                "đã đổi). Trên máy cài OGK Phụ huynh, bấm chuột phải vào biểu tượng khiên → “Tắt xác thực "
                "hai lớp (mất điện thoại)”, rồi đăng nhập lại.",
            )
        if not (otp or "").strip():
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Nhập mã 6 số từ ứng dụng xác thực (xác thực hai lớp)",
                headers={"WWW-Authenticate": "Bearer", "X-OGK-OTP-Required": "1"},
            )
        step = totp.verify(user.totp_secret, otp, user.totp_last_step)
        if step is None:
            locked_now = register_failed_login(db, user)
            log_action(
                db,
                username=user.username,
                action="login_locked" if locked_now else "login_failed_otp",
                target=f"user:{user.id}",
                ip_address=ip,
                user_id=user.id,
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Mã xác thực hai lớp không đúng hoặc đã dùng",
                headers={"WWW-Authenticate": "Bearer", "X-OGK-OTP-Required": "1"},
            )
        user.totp_last_step = step

    register_successful_login(db, user, form_data.password)
    raw, sess = create_session(db, user, ip=ip)
    set_session_cookies(response, raw, sess.csrf_token, secure=cookie_secure_for(request))

    log_action(
        db,
        username=user.username,
        action="login_success",
        target=f"user:{user.id}",
        ip_address=ip,
        user_id=user.id,
    )

    return {
        "access_token": raw,
        "token_type": "bearer",
        "expires_in": SESSION_HOURS * 3600,
        "csrf_token": sess.csrf_token,
        "role": user.role,
    }


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Đăng xuất: HỦY PHIÊN PHÍA MÁY CHỦ (spec F5) + xóa cookie."""
    sess = getattr(request.state, "session", None)
    if sess is not None:
        revoke_session(db, sess)
    clear_session_cookies(response)
    log_action(
        db,
        username=current_user.username,
        action="logout",
        target=f"user:{current_user.id}",
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"ok": True}


@router.post("/change-password")
def change_password(
    request: Request,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    if not verify_password(text_field(payload, "old_password"), current_user.password_hash):
        raise HTTPException(status_code=400, detail="Mật khẩu cũ không đúng")
    new = text_field(payload, "new_password")
    validate_password_strength(new)
    current_user.password_hash = hash_password(new)
    # Đổi mật khẩu => thu hồi mọi phiên khác
    from server.db.models import UserSession

    cur = getattr(request.state, "session", None)
    for s in (
        db.query(UserSession)
        .filter(UserSession.user_id == current_user.id, UserSession.revoked_at.is_(None))
        .all()
    ):
        if cur is None or s.id != cur.id:
            s.revoked_at = datetime.utcnow()
    db.commit()
    log_action(
        db,
        username=current_user.username,
        action="change_password",
        target=f"user:{current_user.id}",
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"ok": True}


@router.get("/me")
@limiter.limit(RATE_LIMIT_AUTH_ME)
def get_me(
    request: Request,
    response: Response,
    current_user: User = Depends(get_current_user),
):
    """Thông tin user hiện tại."""
    sess = getattr(request.state, "session", None)
    return {
        "id": current_user.id,
        "username": current_user.username,
        "full_name": current_user.full_name,
        "role": current_user.role,
        "child_id": current_user.child_id,
        "csrf_token": sess.csrf_token if sess else None,
        "totp_enabled": bool(current_user.totp_enabled),
    }


# ==========================================
# TOTP hai yếu tố (spec F5 — điểm cộng)
# ==========================================
@router.post("/totp/setup")
@limiter.limit("10/hour")
def totp_setup(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tạo bí mật mới (CHƯA bật) — người dùng quét/nhập vào ứng dụng xác thực."""
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Xác thực hai lớp đang bật")
    secret = totp.new_secret()
    current_user.totp_secret = secret
    current_user.totp_last_step = None
    db.commit()
    uri = totp.provisioning_uri(secret, current_user.username)
    return {"secret": secret, "otpauth_uri": uri, "qr_svg": totp.qr_svg_data_uri(uri)}


@router.post("/totp/enable")
@limiter.limit("10/hour")
def totp_enable(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Bật sau khi nhập đúng 1 mã (chứng minh đã lưu bí mật vào ứng dụng)."""
    if current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Xác thực hai lớp đang bật")
    if not current_user.totp_secret:
        raise HTTPException(status_code=400, detail="Hãy tạo mã bí mật trước")
    step = totp.verify(current_user.totp_secret, payload.get("code"), None)
    if step is None:
        raise HTTPException(status_code=400, detail="Mã không đúng — kiểm tra giờ trên điện thoại")
    current_user.totp_enabled = True
    current_user.totp_last_step = step
    db.commit()
    log_action(
        db,
        username=current_user.username,
        action="totp_enabled",
        target=f"user:{current_user.id}",
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"ok": True, "totp_enabled": True}


@router.post("/totp/disable")
@limiter.limit("10/hour")
def totp_disable(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Tắt: cần CẢ mật khẩu và mã hiện tại (phiên bị lộ không đủ để tắt)."""
    if not current_user.totp_enabled:
        raise HTTPException(status_code=400, detail="Xác thực hai lớp chưa bật")
    if not verify_password(text_field(payload, "password"), current_user.password_hash):
        raise HTTPException(status_code=400, detail="Mật khẩu không đúng")
    step = totp.verify(current_user.totp_secret, payload.get("code"), current_user.totp_last_step)
    if step is None:
        raise HTTPException(status_code=400, detail="Mã xác thực không đúng hoặc đã dùng")
    current_user.totp_enabled = False
    current_user.totp_secret = None
    current_user.totp_last_step = None
    db.commit()
    log_action(
        db,
        username=current_user.username,
        action="totp_disabled",
        target=f"user:{current_user.id}",
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )
    return {"ok": True, "totp_enabled": False}
