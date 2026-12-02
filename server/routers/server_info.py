"""Thông tin để ghép máy của con: địa chỉ server cho máy con + SHA-256 chứng chỉ.

Dashboard hiện sẵn hai giá trị này cạnh mã ghép đôi (phụ huynh chỉ việc chép),
thay cho việc tự chạy scripts/gen_cert.py rồi chép tay dấu vân tay — dễ nhầm
sang chứng chỉ cũ (đã gặp khi chạy thử). Trong ứng dụng "OGK Phụ huynh", trang
được mở qua http://127.0.0.1 nên `location.origin` của trình duyệt KHÔNG phải
địa chỉ máy con dùng được.

Chỉ phụ huynh/admin xem (dấu vân tay không bí mật, nhưng địa chỉ LAN thì không
cần lộ cho tài khoản xem của trẻ).
"""

import os

from fastapi import APIRouter, Depends

from server.auth import get_current_user
from server.certs import fingerprint_of, lan_ips
from server.config import SERVER_PORT, SSL_CERTFILE, USE_HTTPS
from server.db.models import User
from server.permissions import require_writer

router = APIRouter(prefix="/api", tags=["server-info"])


@router.get("/server-info")
def server_info(current_user: User = Depends(get_current_user)):
    require_writer(current_user)
    public = (os.environ.get("OGK_PUBLIC_URL") or "").strip().rstrip("/")
    scheme = "https" if USE_HTTPS else "http"
    urls = [public] if public else [f"{scheme}://{ip}:{SERVER_PORT}" for ip in lan_ips()]
    return {
        "server_urls": urls,
        "cert_fingerprint": fingerprint_of(SSL_CERTFILE) if USE_HTTPS else None,
        "https": USE_HTTPS or public.startswith("https://"),
    }
