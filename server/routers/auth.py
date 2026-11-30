"""Router xác thực: đăng ký, đăng nhập, đăng xuất, thông tin user (spec F5)."""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status, Request, Response
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session

from server.db.session import get_db
from server.db.models import User
from server.auth import (
    verify_password, hash_password, validate_password_strength,
    get_current_user, get_client_ip, is_locked_out,
    register_failed_login, register_successful_login,
    create_session, revoke_session, set_session_cookies, clear_session_cookies,
)
from server.services.audit_service import log_action
from server.config import SESSION_HOURS
from server.rate_limiter import limiter, RATE_LIMIT_AUTH_ME
from shared.constants import RATE_LIMIT_LOGIN, ROLE_PARENT

router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/register")
@limiter.limit("5/hour")
def register(request: Request, response: Response, payload: dict, db: Session = Depends(get_db)):
    """Phụ huynh tự đăng ký tài khoản (vai trò parent)."""
    username = (payload.get("username") or "").strip()
    password = payload.get("password") or ""
    full_name = (payload.get("full_name") or "").strip() or None
    if not (3 <= len(username) <= 64) or not username.replace("_", "").replace(".", "").isalnum():
        raise HTTPException(status_code=400, detail="Tên đăng nhập 3–64 ký tự (chữ, số, . _)")
    validate_password_strength(password)
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(status_code=409, detail="Tên đăng nhập đã tồn tại")
    user = User(username=username, password_hash=hash_password(password),
                full_name=full_name, role=ROLE_PARENT, is_active=True)
    db.add(user)
    db.commit()
    db.refresh(user)
    log_action(db, username=user.username, action="register", target=f"user:{user.id}",
               ip_address=get_client_ip(request), user_id=user.id)
    return {"id": user.id, "username": user.username, "role": user.role}


@router.post("/login")
@limiter.limit(RATE_LIMIT_LOGIN)
def login(
    request: Request,
    response: Response,
    form_data: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    """Đăng nhập (form username/password).

    Thành công: tạo phiên phía server (12 giờ), đặt cookie HttpOnly +
    SameSite=Lax (+Secure khi HTTPS) và cookie CSRF; trả kèm mã phiên để
    API client dùng Bearer.
    """
    ip = get_client_ip(request)
    user = db.query(User).filter(User.username == form_data.username).first()

    if user and is_locked_out(user):
        log_action(db, username=user.username, action="login_blocked_locked",
                   target=f"user:{user.id}", ip_address=ip, user_id=user.id)
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=("Tài khoản tạm khóa do nhập sai nhiều lần. Thử lại sau "
                    f"{user.locked_until.strftime('%H:%M')} (UTC)."),
        )

    if not user or not verify_password(form_data.password, user.password_hash):
        if user:
            locked_now = register_failed_login(db, user)
            log_action(db, username=user.username,
                       action="login_locked" if locked_now else "login_failed",
                       target=f"user:{user.id}", ip_address=ip, user_id=user.id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sai tên đăng nhập hoặc mật khẩu",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN,
                            detail="Tài khoản đã bị vô hiệu hóa")

    register_successful_login(db, user, form_data.password)
    raw, sess = create_session(db, user, ip=ip)
    set_session_cookies(response, raw, sess.csrf_token)

    log_action(db, username=user.username, action="login_success",
               target=f"user:{user.id}", ip_address=ip, user_id=user.id)

    return {
        "access_token": raw,
        "token_type": "bearer",
        "expires_in": SESSION_HOURS * 3600,
        "csrf_token": sess.csrf_token,
        "role": user.role,
    }


@router.post("/logout")
def logout(request: Request, response: Response,
           db: Session = Depends(get_db),
           current_user: User = Depends(get_current_user)):
    """Đăng xuất: HỦY PHIÊN PHÍA MÁY CHỦ (spec F5) + xóa cookie."""
    sess = getattr(request.state, "session", None)
    if sess is not None:
        revoke_session(db, sess)
    clear_session_cookies(response)
    log_action(db, username=current_user.username, action="logout",
               target=f"user:{current_user.id}", ip_address=get_client_ip(request),
               user_id=current_user.id)
    return {"ok": True}


@router.post("/change-password")
def change_password(request: Request, payload: dict, db: Session = Depends(get_db),
                    current_user: User = Depends(get_current_user)):
    if not verify_password(payload.get("old_password") or "", current_user.password_hash):
        raise HTTPException(status_code=400, detail="Mật khẩu cũ không đúng")
    new = payload.get("new_password") or ""
    validate_password_strength(new)
    current_user.password_hash = hash_password(new)
    # Đổi mật khẩu => thu hồi mọi phiên khác
    from server.db.models import UserSession
    cur = getattr(request.state, "session", None)
    for s in db.query(UserSession).filter(UserSession.user_id == current_user.id,
                                          UserSession.revoked_at.is_(None)).all():
        if cur is None or s.id != cur.id:
            s.revoked_at = datetime.utcnow()
    db.commit()
    log_action(db, username=current_user.username, action="change_password",
               target=f"user:{current_user.id}", ip_address=get_client_ip(request),
               user_id=current_user.id)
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
    }
