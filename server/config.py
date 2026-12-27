"""Cấu hình cho Server.

Đọc các giá trị từ biến môi trường nếu có, ngược lại dùng giá trị mặc định.
Điều này giúp dễ dàng chuyển đổi giữa môi trường dev/prod.
"""

import os
from pathlib import Path


def _load_dotenv(path: Path) -> None:
    """Đọc tệp .env đơn giản (KEY=VALUE) vào os.environ nếu chưa đặt."""
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except FileNotFoundError:
        pass


_load_dotenv(Path(__file__).resolve().parent.parent / ".env")

from shared.constants import (
    DEFAULT_SERVER_HOST,
    DEFAULT_SERVER_PORT,
    SERVER_DB_FILE,
)

# ==========================================
# Đường dẫn
# ==========================================
# Thư mục gốc của project (nơi chứa folder server/, agent/, shared/)
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Đường dẫn file database
DB_PATH = Path(os.environ["OGK_DB_PATH"]) if os.environ.get("OGK_DB_PATH") else PROJECT_ROOT / SERVER_DB_FILE


# ==========================================
# Cấu hình Database
# ==========================================
# URL kết nối SQLite - dùng đường dẫn tuyệt đối để tránh lỗi
# 3 dấu gạch chéo (sqlite:///) cho đường dẫn tương đối,
# cần thêm / nữa cho tuyệt đối trên Unix.
# Trên Windows, đường dẫn là C:\..., cần dùng dấu /
DATABASE_URL = f"sqlite:///{DB_PATH.as_posix()}"


# ==========================================
# Bảo mật (spec F5)
# ==========================================
JWT_ALGORITHM = "HS256"


def get_jwt_secret() -> str:
    """Khóa ký token thiết bị: env OGK_JWT_SECRET hoặc kho bí mật (không hardcode)."""
    from shared.secrets_store import get_secret_str

    return get_secret_str("jwt", "OGK_JWT_SECRET", 48)


# Phiên đăng nhập phụ huynh: 12 giờ (spec F5)
SESSION_HOURS = 12
# Mật khẩu tối thiểu 10 ký tự; khóa tạm 15 phút sau 5 lần sai (spec F5)
PASSWORD_MIN_LENGTH = 10
LOGIN_LOCKOUT_THRESHOLD = 5
LOGIN_LOCKOUT_MINUTES = 15
# Access token thiết bị: 15 phút (spec F5)
DEVICE_ACCESS_TOKEN_MINUTES = 15
# Chỉ cho đăng ký tài khoản phụ huynh từ chính máy chạy server (app "OGK Phụ huynh")
REGISTER_LOCAL_ONLY = os.environ.get("OGK_REGISTER_LOCAL_ONLY", "false").lower() == "true"
# Chỉ tin X-Forwarded-For khi chạy sau reverse proxy tin cậy
TRUST_PROXY = os.environ.get("OGK_TRUST_PROXY", "false").lower() == "true"


# ==========================================
# Cấu hình Server
# ==========================================
SERVER_HOST = os.environ.get("OGK_SERVER_HOST", DEFAULT_SERVER_HOST)
SERVER_PORT = int(os.environ.get("OGK_SERVER_PORT", DEFAULT_SERVER_PORT))

# Có dùng HTTPS không (cho demo thì False, production thì True)
USE_HTTPS = os.environ.get("OGK_USE_HTTPS", "false").lower() == "true"

# Đường dẫn chứng chỉ TLS (chỉ dùng khi USE_HTTPS=True)
SSL_CERTFILE = os.environ.get("OGK_SSL_CERT", str(PROJECT_ROOT / "certs" / "cert.pem"))
SSL_KEYFILE = os.environ.get("OGK_SSL_KEY", str(PROJECT_ROOT / "certs" / "key.pem"))


# ==========================================
# Cấu hình mật khẩu
# ==========================================
# (Chỉ còn dùng để kiểm tra hash bcrypt cũ / dữ liệu test) — mật khẩu mới băm scrypt
BCRYPT_ROUNDS = 12


# ==========================================
# Cấu hình mặc định cho user admin đầu tiên
# ==========================================
# Khi init_db.py chạy lần đầu, nó sẽ tạo user này nếu chưa tồn tại
DEFAULT_ADMIN_USERNAME = os.environ.get("OGK_ADMIN_USERNAME", "admin")
# Mật khẩu admin lần đầu: lấy từ env, nếu không có thì init_db sinh ngẫu nhiên và in ra
DEFAULT_ADMIN_PASSWORD = os.environ.get("OGK_ADMIN_PASSWORD")
DEFAULT_ADMIN_FULLNAME = "Quản trị viên"


# ==========================================
# Hàm tiện ích
# ==========================================
def is_production() -> bool:
    """Kiểm tra có đang chạy ở chế độ production không."""
    return os.environ.get("OGK_ENV", "development") == "production"


def print_config() -> None:
    """In cấu hình hiện tại ra console (dùng khi debug)."""
    # Tắt encoding lỗi trên Windows console với ký tự Unicode
    import sys

    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    print("=" * 60)
    print(f"{'OGK Server Configuration':^60}")
    print("=" * 60)
    print(f"  Project root:  {PROJECT_ROOT}")
    print(f"  Database:      {DATABASE_URL}")
    print(f"  Server:        {SERVER_HOST}:{SERVER_PORT}")
    print(f"  HTTPS:         {USE_HTTPS}")
    print(f"  Environment:   {'production' if is_production() else 'development'}")
    print(f"  Admin user:    {DEFAULT_ADMIN_USERNAME}")
    print("=" * 60)
