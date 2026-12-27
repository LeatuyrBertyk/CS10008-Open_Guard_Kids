"""Khuôn dữ liệu trả về của server: phân trang (spec 2.2) và dòng nhật ký.

Dữ liệu GỬI LÊN được kiểm trong từng router/service, vì thông báo lỗi phải là
tiếng Việt dễ hiểu; lược đồ sự kiện đóng (spec F3) ở
`server/services/event_service.py::normalize_event`.
"""

from datetime import datetime
from typing import Generic, List, Optional, TypeVar

from pydantic import BaseModel, ConfigDict


# ==========================================
# Cấu hình chung cho tất cả schema
# ==========================================
class _Base(BaseModel):
    """Base class cho mọi schema.

    - from_attributes=True: cho phép tạo schema từ SQLAlchemy ORM object
    - str_strip_whitespace=True: tự động strip whitespace
    """

    model_config = ConfigDict(
        from_attributes=True,
        str_strip_whitespace=True,
    )


# ==========================================
# Pagination (yêu cầu 2.2: phân trang)
# ==========================================
T = TypeVar("T")


class PageInfo(_Base):
    """Thông tin về 1 trang."""

    page: int
    page_size: int
    total: int
    total_pages: int
    has_next: bool
    has_prev: bool


class PageResponse(_Base, Generic[T]):
    """Response có phân trang.

    Sử dụng:
        PageResponse[AuditLogEntry](items=logs, page_info=info)
    """

    items: List[T]
    page_info: PageInfo


# ==========================================
# Audit Log
# ==========================================
class AuditLogEntry(_Base):
    """1 dòng nhật ký kiểm toán."""

    id: int
    username: str  # maps from AuditLog.username
    action: str  # "login", "update_policy", "respond_request", ...
    target: Optional[str]  # mô tả đối tượng bị tác động
    target_label: Optional[str] = None  # tên dễ đọc: "Máy PC-AN của Bé An" (trang nhật ký)
    details: Optional[dict]
    ip_address: Optional[str]
    timestamp: datetime
