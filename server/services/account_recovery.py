"""Khôi phục khi mất điện thoại có ứng dụng xác thực (TOTP).

Trên web, tắt xác thực hai lớp cần CẢ mật khẩu và mã 6 số. Mất điện thoại thì
không có mã → chỉ tắt được ngay TRÊN MÁY CHẠY MÁY CHỦ, bởi người đăng nhập được
Windows của máy đó (người có quyền với tệp DB):
  - ứng dụng OGK Phụ huynh: menu khay → "Tắt xác thực hai lớp (mất điện thoại)";
  - server chạy bằng lệnh: python scripts/reset_totp.py <tên đăng nhập>.
Không có đường nào qua mạng. Việc tắt được ghi nhật ký (totp_reset_local).
"""

from typing import List

from sqlalchemy.orm import Session

from server.db.models import User
from server.services.audit_service import log_action


def users_with_totp(db: Session) -> List[str]:
    return [u.username for u in db.query(User).filter(User.totp_enabled.is_(True)).order_by(User.username)]


def reset_totp(db: Session, username: str, via: str = "local") -> bool:
    """Tắt TOTP của 1 tài khoản. False nếu không có / chưa bật."""
    user = db.query(User).filter(User.username == username).first()
    if user is None or not user.totp_enabled:
        return False
    user.totp_enabled = False
    user.totp_secret = None
    user.totp_last_step = None
    db.commit()
    log_action(
        db,
        username=user.username,
        action="totp_reset_local",
        target=f"user:{user.id}",
        details={"via": via},
        ip_address="127.0.0.1",
        user_id=user.id,
    )
    return True
