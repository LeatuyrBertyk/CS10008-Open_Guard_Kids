"""Hằng số dùng chung cho toàn project.

Tập trung tất cả magic numbers và chuỗi cố định ở đây,
giúp dễ bảo trì và thay đổi.
"""

from shared.version import VERSION

# ==========================================
# Phiên bản ứng dụng
# ==========================================
APP_NAME = "OGK Parental Control"
APP_VERSION = VERSION  # một nguồn duy nhất: shared/version.py

# ==========================================
# Cấu hình Server mặc định
# ==========================================
DEFAULT_SERVER_HOST = "127.0.0.1"
DEFAULT_SERVER_PORT = 8000
# URL gốc của server, dùng cho cả HTTP API và Dashboard
# Trong triển khai thật nên dùng HTTPS
DEFAULT_SERVER_URL = f"http://{DEFAULT_SERVER_HOST}:{DEFAULT_SERVER_PORT}"

# ==========================================
# Heartbeat
# ==========================================
# Khoảng thời gian Agent gửi heartbeat (giây)
# 60s là yêu cầu từ giáo viên trong file yêu cầu
HEARTBEAT_INTERVAL_SECONDS = 60

# Số lần retry khi gọi API thất bại
HEARTBEAT_RETRY_TIMES = 3

# Timeout cho mỗi request (giây)
REQUEST_TIMEOUT_SECONDS = 10

# ==========================================
# Rate Limiting (yêu cầu 2.2: giới hạn tần suất)
# ==========================================
RATE_LIMIT_DEFAULT = "100/minute"  # mặc định cho mọi endpoint
RATE_LIMIT_LOGIN = "5/minute"  # chống brute-force
# Đều đặn 1 lần/phút, thêm các nhịp gửi ngay khi khóa / mở / đổi luật / trả lời yêu cầu
RATE_LIMIT_HEARTBEAT = "10/minute"
RATE_LIMIT_ENROLL = "3/hour"  # enroll hiếm khi
RATE_LIMIT_EVENTS = "30/minute"  # batch events
RATE_LIMIT_REQUESTS = "10/minute"  # con tạo request

# ==========================================
# Pagination (yêu cầu 2.2: phân trang)
# ==========================================
DEFAULT_PAGE_SIZE = 20
MAX_PAGE_SIZE = 100

# ==========================================
# Local cache (khi mất mạng)
# ==========================================
# Số sự kiện tối đa lưu trong SQLite local
MAX_LOCAL_EVENTS = 10000

# Kích thước batch khi flush lên server
EVENT_FLUSH_BATCH_SIZE = 50

# Khoảng thời gian flush queue (giây)
EVENT_FLUSH_INTERVAL_SECONDS = 30

# ==========================================
# Screen time
# ==========================================
# Chu kỳ kiểm tra (giây): đếm giờ + cưỡng chế lịch. Spec F1: khóa theo
# lịch trong <= 5 giây kể từ thời điểm hết khung được dùng.
SCREENTIME_CHECK_INTERVAL = 5

# Spec F1: không thao tác > 5 phút (hoặc khóa phiên) thì KHÔNG tính giờ dùng
IDLE_THRESHOLD_SECONDS = 300

# Cảnh báo trước khi hết hạn mức (spec F1): cảnh báo tại 10, 5, 1 phút
QUOTA_WARNING_THRESHOLDS = [10, 5, 1]

# Khoảng ân hạn (giây) để trẻ lưu bài trước khi khóa máy (spec F1)
QUOTA_GRACE_SECONDS = 60
# Lệnh "Khóa máy" từ xa: báo trước cho trẻ N giây để lưu bài (0 = khóa tức thì)
REMOTE_LOCK_GRACE_SECONDS = 60
REMOTE_LOCK_GRACE_MAX_SECONDS = 300

# Dung sai đồng hồ ngược (giây) - lệch NTP bình thường không kích hoạt cảnh báo
CLOCK_BACKWARD_TOLERANCE_SECONDS = 30

# Làm mát (giây) giữa 2 sự kiện clock_tamper liên tiếp
CLOCK_TAMPER_COOLDOWN_SECONDS = 300

# ==========================================
# App Controller
# ==========================================
# Khoảng thời gian quét tiến trình (giây)
APP_SCAN_INTERVAL = 2

# Thời gian chờ trước khi kill process (giây) - cho phép user save
APP_KILL_GRACE_PERIOD = 3

# ==========================================
# DNS Proxy
# ==========================================
# Cổng DNS proxy lắng nghe (port 53 là cổng DNS chuẩn)
DNS_PROXY_PORT = 53

# DNS upstream (Google Public DNS)
DNS_UPSTREAM_HOST = "8.8.8.8"
DNS_UPSTREAM_PORT = 53

# ==========================================
# Local IPC (Service ↔ Tray UI)
# ==========================================
# HTTP localhost cho Tray UI gọi Service
LOCAL_IPC_HOST = "127.0.0.1"
LOCAL_IPC_PORT = 9999

# Đường dẫn file token cục bộ (cả 2 bên đọc để xác thực)
LOCAL_TOKEN_FILE = "local_token.txt"

# ==========================================
# Đường dẫn file
# ==========================================
AGENT_LOCAL_DB = "agent/local_cache.db"
SERVER_DB_FILE = "server/ogk.db"

# ==========================================
# Roles
# ==========================================
ROLE_PARENT = "parent"
ROLE_ADMIN = "admin"
ROLE_CHILD_VIEW = "child_view"  # spec F5: vai trò child-view (chỉ đọc)

# ==========================================
# Loại sự kiện (spec F3 - TẬP ĐÓNG, BẮT BUỘC)
# Lược đồ sự kiện chỉ gồm: ts, device_id, child_id, type, subject,
# duration_sec, policy_id. `type` thuộc đúng tập dưới đây.
# ==========================================
EVENT_APP_START = "app_start"
EVENT_APP_STOP = "app_stop"
EVENT_DOMAIN_QUERY = "domain_query"
EVENT_BLOCKED_APP = "blocked_app"
EVENT_BLOCKED_DOMAIN = "blocked_domain"
EVENT_QUOTA_WARNING = "quota_warning"
EVENT_LOCKED = "locked"
EVENT_UNLOCK_REQUEST = "unlock_request"
EVENT_OVERRIDE_GRANTED = "override_granted"

EVENT_TYPES = frozenset(
    {
        EVENT_APP_START,
        EVENT_APP_STOP,
        EVENT_DOMAIN_QUERY,
        EVENT_BLOCKED_APP,
        EVENT_BLOCKED_DOMAIN,
        EVENT_QUOTA_WARNING,
        EVENT_LOCKED,
        EVENT_UNLOCK_REQUEST,
        EVENT_OVERRIDE_GRANTED,
    }
)
EVENT_BLOCKED_TYPES = (EVENT_BLOCKED_APP, EVENT_BLOCKED_DOMAIN)

# Khử trùng domain_query: cùng 1 tên miền chỉ ghi 1 lần mỗi N giây
# (trình duyệt hỏi DNS rất nhiều lần cho cùng 1 trang)
DOMAIN_QUERY_DEDUP_SECONDS = 600

# ==========================================
# Cảnh báo hệ thống của agent (KHÔNG thuộc lược đồ sự kiện F3)
# Ghi vào nhật ký kiểm toán (AuditLog, target device:N) để phụ huynh
# và trẻ cùng thấy (NT5) - vd lùi đồng hồ phải "bị ghi nhận" (F1).
# ==========================================
ALERT_CLOCK_TAMPER = "clock_tamper"
ALERT_POLICY_TAMPERED = "policy_tampered"
ALERT_OFFLINE_FAIL_CLOSED = "offline_fail_closed"
ALERT_LOCAL_DATA_DELETED = "local_data_deleted"
ALERT_TRAY_UNAVAILABLE = "tray_unavailable"
ALERT_TRAY_RESTARTED = "tray_restarted"  # khay mất → service tự chạy lại
ALERT_CHILD_IS_ADMIN = "child_account_admin"  # spec F5: tài khoản của trẻ là Administrators
ALERT_AGENT_UNINSTALLED = "agent_uninstalled"  # bộ gỡ cài báo trước khi gỡ (máy ảo 17/12)
ALERT_TYPES = frozenset(
    {
        ALERT_CLOCK_TAMPER,
        ALERT_POLICY_TAMPERED,
        ALERT_OFFLINE_FAIL_CLOSED,
        ALERT_LOCAL_DATA_DELETED,
        ALERT_TRAY_UNAVAILABLE,
        ALERT_TRAY_RESTARTED,
        ALERT_CHILD_IS_ADMIN,
        ALERT_AGENT_UNINSTALLED,
    }
)

# ==========================================
# Trạng thái yêu cầu
# ==========================================
REQUEST_PENDING = "pending"
REQUEST_APPROVED = "approved"
REQUEST_REJECTED = "rejected"
# Bố mẹ chưa trả lời kịp (NT3: con vẫn nhận được phản hồi, không treo "đang chờ" mãi)
REQUEST_EXPIRED = "expired"
# xin thêm giờ / xin mở khóa: chỉ có nghĩa trong NGÀY gửi → hết hạn lúc nửa đêm
REQUEST_DAY_BOUND_TYPES = ("extra_time", "unlock")
# báo chặn nhầm / báo xong nhiệm vụ: còn ý nghĩa vài ngày → hết hạn sau 7 ngày
REQUEST_MAX_PENDING_DAYS = 7

# ==========================================
# Offline / fail-closed (spec §2.3 - quyết định của nhóm)
# ==========================================
# Khi agent mất kết nối >= N ngày rồi mới reconnect, chế độ EXTERNAL là
# fail-closed: máy được giữ/đặt CHẾ ĐỘ KHÓA (không cho chạy tự do).
# Lý do (dùng khi vấn đáp): đúng tinh thần NT6 "an toàn có ưu tiên tuyệt đối" -
# nếu fail-open, chỉ cần rút mạng N ngày là vô hiệu hóa toàn bộ kiểm soát.
OFFLINE_FAIL_CLOSED_DAYS = 7

# ==========================================
# Thời hạn lưu trữ dữ liệu (spec F3: 90 ngày, có tác vụ tự động xóa)
# ==========================================
DATA_RETENTION_DAYS = 90

# NT5: con xem được cùng các khoảng báo cáo như trang của bố mẹ (ngày)
CHILD_REPORT_DAYS = (7, 14, 30)

# Chu kỳ chạy tác vụ purge định kỳ (giây) - mặc định 1 lần/ngày
RETENTION_PURGE_INTERVAL_SECONDS = 24 * 60 * 60
