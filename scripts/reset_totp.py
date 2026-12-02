"""Tắt xác thực hai lớp (TOTP) của một tài khoản khi mất điện thoại.

Chạy TRÊN MÁY CHỦ, cùng cấu hình DB với server (OGK_DB_PATH...):
    python scripts/reset_totp.py                # liệt kê tài khoản đang bật
    python scripts/reset_totp.py <tên đăng nhập>

Ứng dụng OGK Phụ huynh: dùng menu khay → "Tắt xác thực hai lớp (mất điện thoại)".
Không có cách làm việc này qua mạng; mỗi lần tắt được ghi nhật ký.
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from server.db.session import SessionLocal  # noqa: E402
from server.services.account_recovery import reset_totp, users_with_totp  # noqa: E402


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    db = SessionLocal()
    try:
        if not argv:
            names = users_with_totp(db)
            print("Tài khoản đang bật xác thực hai lớp:", ", ".join(names) if names else "(không có)")
            return 0
        if reset_totp(db, argv[0], via="script"):
            print(f"Đã tắt xác thực hai lớp cho '{argv[0]}'. Đăng nhập bằng mật khẩu rồi bật lại.")
            return 0
        print(f"Không có tài khoản '{argv[0]}' đang bật xác thực hai lớp.")
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
