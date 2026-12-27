"""Định nghĩa các bảng (models) trong database.

Quan hệ chính:
    User (phụ huynh) 1 ── ∞ Child (trẻ)
    Child 1 ── ∞ Device (máy)
    Device 1 ── 1 Policy (luật)
    Device 1 ── ∞ Event (sự kiện)
    Device 1 ── ∞ Request (yêu cầu)
    User 1 ── ∞ AuditLog
"""

from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Column,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from server.crypto_fields import EncryptedJSON, EncryptedString
from server.db.session import Base


# ==========================================
# Bảng User - Tài khoản phụ huynh
# ==========================================
class User(Base):
    """Tài khoản phụ huynh / quản trị viên.

    Mỗi user có thể quản lý nhiều con (Child).
    """

    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(64), unique=True, nullable=False, index=True)
    # password_hash: băm scrypt (hash bcrypt cũ vẫn kiểm được), KHÔNG BAO GIỜ lưu mật khẩu gốc
    password_hash = Column(String(255), nullable=False)
    full_name = Column(EncryptedString(), nullable=True)  # AES-GCM (F5)
    # 'parent' | 'admin' | 'child_view' (spec F5: ba vai trò)
    role = Column(String(16), default="parent", nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # child_view: tài khoản CHỈ XEM gắn với đúng 1 trẻ (NT5 - trẻ xem cùng báo cáo)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=True)

    # spec F5: khóa tạm 15 phút sau 5 lần sai
    failed_login_count = Column(Integer, default=0, nullable=False)
    locked_until = Column(DateTime, nullable=True)

    # spec F5 (điểm cộng): TOTP hai yếu tố. Bí mật mã hóa AES-GCM; bật chỉ sau
    # khi nhập đúng 1 mã. totp_last_step: chống dùng lại mã (server/totp.py).
    totp_secret = Column(EncryptedString(), nullable=True)
    totp_enabled = Column(Boolean, nullable=True, default=False)
    totp_last_step = Column(Integer, nullable=True)

    # Quan hệ
    children = relationship(
        "Child", back_populates="parent", cascade="all, delete-orphan", foreign_keys="Child.parent_id"
    )
    audit_logs = relationship("AuditLog", back_populates="user")
    sessions = relationship("UserSession", back_populates="user", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<User id={self.id} username={self.username}>"


# ==========================================
# Bảng UserSession - phiên đăng nhập phía máy chủ (spec F5)
# ==========================================
class UserSession(Base):
    """Phiên làm việc phía server: hạn 12 giờ, đăng xuất = thu hồi.

    Chỉ lưu SHA-256 của mã phiên (mã gốc nằm trong cookie HttpOnly).
    """

    __tablename__ = "user_sessions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    token_hash = Column(String(64), unique=True, nullable=False, index=True)
    csrf_token = Column(String(64), nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    revoked_at = Column(DateTime, nullable=True)
    ip_address = Column(String(45), nullable=True)

    user = relationship("User", back_populates="sessions")


# ==========================================
# Bảng Child - Hồ sơ trẻ
# ==========================================
class Child(Base):
    """Hồ sơ của 1 đứa trẻ được quản lý.

    1 child thuộc về 1 parent (User).
    1 child có thể có nhiều máy (Device) - laptop, desktop, ...
    """

    __tablename__ = "children"

    id = Column(Integer, primary_key=True, autoincrement=True)
    parent_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(EncryptedString(), nullable=False)  # AES-GCM (F5)
    birth_year = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Quan hệ
    parent = relationship("User", back_populates="children", foreign_keys=[parent_id])
    devices = relationship("Device", back_populates="child", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Child id={self.id} name={self.name}>"


# ==========================================
# Bảng Device - Máy tính đã đăng ký
# ==========================================
class Device(Base):
    """Một máy tính (Windows) đã đăng ký với hệ thống.

    Mỗi device có 1 token duy nhất - Agent dùng token này để gọi API.
    """

    __tablename__ = "devices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=False)
    hostname = Column(EncryptedString(), nullable=False)  # tên máy (AES-GCM, F5)
    os_version = Column(String(128), nullable=True)
    # Dấu vân tay thiết bị (spec §2.3) = SHA-256(MachineGuid|MAC|hostname)
    # do agent tính — chỉ lưu bản băm, không lưu MAC thô.
    fingerprint = Column(String(64), nullable=True)

    # spec F5 "Định danh thiết bị": access token 15 phút (ký HMAC, gắn
    # device_id) + refresh token dài hạn. Chỉ lưu SHA-256 của refresh token
    # (băm bí mật thiết bị). token_version tăng khi thu hồi => mọi access
    # token cũ mất hiệu lực (danh sách thu hồi khi gỡ thiết bị).
    refresh_token_hash = Column(String(64), nullable=True, unique=True, index=True)
    # Refresh token NGAY TRƯỚC (+ lúc xoay vòng): nếu phản hồi làm mới bị mất
    # giữa đường, agent thử lại bằng token cũ (trong 24 giờ) vẫn được chấp
    # nhận — không thì agent mất xác thực vĩnh viễn (auth.REFRESH_REUSE_GRACE).
    prev_refresh_token_hash = Column(String(64), nullable=True)
    refresh_rotated_at = Column(DateTime, nullable=True)
    token_version = Column(Integer, default=1, nullable=False)
    revoked_at = Column(DateTime, nullable=True)

    # Trạng thái
    is_active = Column(Boolean, default=True, nullable=False)
    last_seen = Column(DateTime, nullable=True)  # lần cuối Agent gửi heartbeat
    last_usage_minutes = Column(Integer, default=0, nullable=False)  # số phút dùng hôm nay
    is_locked = Column(Boolean, default=False, nullable=False)  # máy đang bị khóa

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Quan hệ
    child = relationship("Child", back_populates="devices")
    policy = relationship("Policy", back_populates="device", uselist=False, cascade="all, delete-orphan")
    events = relationship("Event", back_populates="device", cascade="all, delete-orphan")
    requests = relationship("Request", back_populates="device", cascade="all, delete-orphan")
    daily_usage = relationship("DailyUsage", back_populates="device", cascade="all, delete-orphan")
    commands = relationship("DeviceCommand", back_populates="device", cascade="all, delete-orphan")

    def __repr__(self):
        return f"<Device id={self.id} hostname={self.hostname}>"


# ==========================================
# Bảng EnrollCode - Mã ghép đôi (enrollment)
# ==========================================
class EnrollCode(Base):
    """Mã ghép đôi thiết bị do phụ huynh tạo trên dashboard (spec §2.3).

    - 8 ký tự, do server sinh ngẫu nhiên (secrets)
    - Có hạn 10 phút (expires_at)
    - Dùng 1 lần: khi agent enroll thành công thì code bị tiêu (used_at)

    Đây là điểm ghi nhận sự đồng ý của cha mẹ (Nghị định 13/2023):
    chỉ phụ huynh tạo mã được phép ghép thêm máy cho con mình.
    """

    __tablename__ = "enroll_codes"

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(8), unique=True, nullable=False, index=True)
    parent_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=False)

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    expires_at = Column(DateTime, nullable=False)  # created_at + 10 phút
    used_at = Column(DateTime, nullable=True)  # không null = đã tiêu

    # Quan hệ
    child = relationship("Child", foreign_keys=[child_id])
    parent = relationship("User", foreign_keys=[parent_id])

    @property
    def is_consumed(self) -> bool:
        return self.used_at is not None

    @property
    def is_expired(self) -> bool:
        return datetime.utcnow() > self.expires_at

    def __repr__(self):
        return f"<EnrollCode child={self.child_id} exp={self.expires_at}>"


# ==========================================
# Bảng Policy - Bộ luật áp dụng cho Device
# ==========================================
class Policy(Base):
    """Bộ luật chi tiết áp dụng cho 1 thiết bị.

    Mỗi Device có đúng 1 Policy (one-to-one).
    Policy chứa: giờ dùng tối đa, danh sách app chặn, danh sách web chặn, lịch.
    """

    __tablename__ = "policies"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, unique=True)

    # Hạn mức theo ngày (phút) - spec F1: cấu hình RIÊNG ngày thường / cuối tuần
    # max_minutes_per_day = ngày thường (T2-T6)
    max_minutes_per_day = Column(Integer, default=120, nullable=False)
    # Cuối tuần (T7, CN). NULL = giống ngày thường (DB cũ chưa có cột).
    weekend_max_minutes_per_day = Column(Integer, nullable=True)

    # Danh sách process bị chặn (tên không có .exe)
    # Lưu dạng JSON array: ["chrome", "steam", "discord"]
    blocked_apps = Column(JSON, default=list, nullable=False)

    # Mã băm SHA-256 của tệp thực thi (spec F2: "đổi tên notepad.exe thành
    # game.exe vẫn bị nhận diện đúng"). Cặp name -> sha256 (hex, lower):
    #   {"steam": "a1b2...", "notepad": "c3d4..."}
    # Nullable để ALTER TABLE trên DB cũ không cần default; code đọc qua `or {}`.
    blocked_app_hashes = Column(JSON, nullable=True, default=dict)

    # Danh sách domain bị chặn
    # Lưu dạng JSON array: ["facebook.com", "youtube.com"]
    blocked_domains = Column(JSON, default=list, nullable=False)

    # Domain miễn chặn (kèm allowlist mặc định)
    allowed_domains = Column(JSON, default=list, nullable=False)

    # Nhóm do bố mẹ tự xếp cho từng trang: {"slither.io": "games"}, thắng bảng phân loại
    # có sẵn (shared/classification.py). Nullable: DB cũ được ALTER TABLE thêm cột.
    domain_categories = Column(JSON, nullable=True, default=dict)

    # Trang web của trường (NT6): nút "Mở trang web của trường" trên màn khóa;
    # tên miền này được phân giải cả khi máy khóa. AES-GCM vì cho biết con học
    # trường nào (F5). Nullable: DB cũ được ALTER TABLE thêm cột.
    school_url = Column(EncryptedString(), nullable=True)

    # Lịch tuần CHO PHÉP / KHÓA, độ phân giải 30 phút (spec F1: ma trận 7×48)
    # Format: {"mon": "111...1", ..., "sun": "..."} — mỗi ngày 48 ký tự,
    # ký tự i ứng với khung [i*30 phút, (i+1)*30 phút): '1' = được dùng,
    # '0' = khóa. Thiếu ngày = cả ngày được dùng. (xem shared/schedule.py)
    schedule = Column(JSON, default=dict, nullable=False)

    # spec F2: nhóm nội dung bị chặn (6 nhóm, xem shared/classification.py)
    blocked_categories = Column(JSON, nullable=True)
    # spec F2: cưỡng chế SafeSearch qua bản ghi DNS
    safesearch_enabled = Column(Boolean, nullable=True, default=True)

    # spec F2: chế độ DANH SÁCH CHO PHÉP — chỉ ứng dụng trong allowed_apps (tên,
    # hoặc mã băm SHA-256 trong allowed_app_hashes) được chạy; còn lại bị dừng
    # (trừ thành phần Windows / trợ năng, shared/allowlist.py). Nullable cho DB cũ.
    app_allowlist_mode = Column(Boolean, nullable=True, default=False)
    allowed_apps = Column(JSON, nullable=True, default=list)
    allowed_app_hashes = Column(JSON, nullable=True, default=dict)

    # spec F1 (NÊN CÓ): ngân sách theo nhóm ứng dụng, phút/ngày, độc lập với
    # hạn mức tổng: {"games": 45}. quota_exempt_categories: nhóm KHÔNG trừ vào
    # hạn mức tổng (vd ["education"] = học tập không giới hạn).
    category_budgets = Column(JSON, nullable=True, default=dict)
    quota_exempt_categories = Column(JSON, nullable=True, default=list)
    # 2.2: ngân sách RIÊNG từng ứng dụng {"roblox": 60} (phút/ngày), bộ đếm độc lập
    # với ngân sách nhóm và hạn mức tổng (mẫu Nghị định 147/2024: 60 phút/1 game)
    app_budgets = Column(JSON, nullable=True, default=dict)

    # Giờ đi ngủ (khóa máy hoàn toàn, trừ khẩn cấp)
    bedtime_start = Column(String(5), nullable=True)  # "22:00"
    bedtime_end = Column(String(5), nullable=True)  # "06:00"

    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    updated_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)

    # Đánh số phiên bản (spec F4): tăng 1 mỗi lần policy đổi nội dung.
    # Agent so policy_version để biết có cần GET /policy khi lệch.
    version = Column(Integer, default=1, nullable=False)

    # Quan hệ
    device = relationship("Device", back_populates="policy")

    def __repr__(self):
        return f"<Policy device_id={self.device_id} max={self.max_minutes_per_day}min>"


# ==========================================
# Bảng Event - Nhật ký sự kiện (spec F3 - lược đồ đóng)
# ==========================================
class Event(Base):
    """Mỗi sự kiện ghi 1 dòng. Lược đồ ĐÚNG theo spec F3:

        ts, device_id, child_id, type, subject, duration_sec, policy_id

    - type    ∈ shared.constants.EVENT_TYPES (tập đóng)
    - subject = tên ứng dụng HOẶC tên miền cấp hai (KHÔNG URL, NT2)

    Thêm đúng 1 cột kỹ thuật `client_event_id` = khóa chống trùng
    (idempotency key) khi agent đồng bộ theo lô sau ngoại tuyến
    (spec §2.3 bắt buộc) — giải thích trong docs/PRIVACY.md.
    """

    __tablename__ = "events"

    id = Column(Integer, primary_key=True, autoincrement=True)
    ts = Column(DateTime, nullable=False, index=True)  # thời điểm xảy ra (UTC)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(32), nullable=False)
    subject = Column(String(255), nullable=True)
    duration_sec = Column(Integer, default=0, nullable=False)
    policy_id = Column(Integer, nullable=True)  # policy đang hiệu lực khi xảy ra

    # Khóa chống trùng (spec §2.3) - duy nhất theo thiết bị
    client_event_id = Column(String(64), nullable=True)

    device = relationship("Device", back_populates="events")

    __table_args__ = (
        Index("ix_events_device_time", "device_id", "ts"),
        Index("ix_events_child_time", "child_id", "ts"),
        UniqueConstraint("device_id", "client_event_id", name="uq_events_device_client_id"),
    )

    def __repr__(self):
        return f"<Event id={self.id} type={self.type} device={self.device_id}>"


# ==========================================
# Bảng DailyUsage - tổng thời gian dùng máy theo ngày (biểu đồ F3)
# ==========================================
class DailyUsage(Base):
    """Số phút sử dụng THỰC (đã trừ thời gian máy khóa / không thao tác)
    theo ngày, do agent báo qua heartbeat. Dùng cho biểu đồ ngày/tuần
    trên dashboard và màn hình 'Hôm nay em đã dùng gì' (spec F3).
    """

    __tablename__ = "daily_usage"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=False, index=True)
    date = Column(String(10), nullable=False)  # 'YYYY-MM-DD' theo giờ máy trẻ
    minutes = Column(Integer, default=0, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    device = relationship("Device", back_populates="daily_usage")

    __table_args__ = (UniqueConstraint("device_id", "date", name="uq_daily_usage_device_date"),)


# ==========================================
# Bảng DeviceCommand - lệnh chờ gửi tới agent (spec §2.3)
# ==========================================
class DeviceCommand(Base):
    """Lệnh khẩn (khóa ngay / mở khóa / cộng thêm giờ).

    Đẩy ngay qua WebSocket (< 5 giây). Nếu agent không online, lệnh nằm
    trong hàng chờ và được trả về trong phản hồi heartbeat kế tiếp
    ("server trả policy_version mới nhất và danh sách lệnh chờ").
    """

    __tablename__ = "device_commands"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    action = Column(String(32), nullable=False)  # lock_now | unlock | add_time
    payload = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    delivered_at = Column(DateTime, nullable=True)

    device = relationship("Device", back_populates="commands")


# ==========================================
# Bảng Request - Yêu cầu từ con
# ==========================================
class Task(Base):
    """Nhiệm vụ phụ huynh giao (spec F1 — CÓ THÌ TỐT: thưởng giờ khi hoàn thành).

    Vòng đời: open (đang giao) → submitted (con bấm "Con làm xong rồi", tạo
    Request 'task_done') → done (bố mẹ duyệt, cộng reward_minutes cho HÔM ĐÓ)
    hoặc quay lại open (bố mẹ chưa đồng ý). cancelled = bố mẹ hủy.
    """

    __tablename__ = "tasks"

    id = Column(Integer, primary_key=True, autoincrement=True)
    child_id = Column(Integer, ForeignKey("children.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(EncryptedString(), nullable=False)  # vd "Làm xong bài tập Toán" (AES-GCM)
    reward_minutes = Column(Integer, default=15, nullable=False)
    status = Column(String(16), default="open", nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    submitted_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    request_id = Column(Integer, nullable=True)  # Request 'task_done' gần nhất

    def __repr__(self):
        return f"<Task id={self.id} child={self.child_id} status={self.status}>"


class Request(Base):
    """Yêu cầu 'xin thêm giờ' hoặc 'bị chặn nhầm' từ con.

    Theo nguyên tắc NT3: mọi yêu cầu phải được ghi nhận và phản hồi.
    """

    __tablename__ = "requests"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(Integer, ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    # 'extra_time' | 'report_false_block' | 'unlock' | 'task_done' (con làm xong nhiệm vụ)
    request_type = Column(String(32), nullable=False)
    reason = Column(EncryptedString(), nullable=False)  # lý do con gửi (AES-GCM)
    extra_minutes = Column(Integer, default=15, nullable=False)  # số phút xin thêm

    context = Column(EncryptedJSON(), nullable=True)  # thông tin kèm theo (AES-GCM)
    # Mã do agent đặt cho mỗi lần con bấm gửi: gửi lại vì mạng chậm không tạo bản trùng
    client_request_id = Column(String(64), nullable=True)

    # Trạng thái: pending / approved / rejected
    status = Column(String(16), default="pending", nullable=False, index=True)

    # Phản hồi của phụ huynh
    responded_at = Column(DateTime, nullable=True)
    responded_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    parent_response = Column(EncryptedString(), nullable=True)
    # Thông báo {title, message} chưa được máy con xác nhận (notice_service); đã nhận → NULL
    child_notice = Column(EncryptedJSON(), nullable=True)
    grant_minutes = Column(Integer, default=0, nullable=False)  # số phút thực sự cộng thêm

    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Quan hệ
    device = relationship("Device", back_populates="requests")
    responded_by = relationship("User", foreign_keys=[responded_by_user_id])

    def __repr__(self):
        return f"<Request id={self.id} type={self.request_type} status={self.status}>"


# ==========================================
# Bảng AuditLog - Nhật ký kiểm toán
# ==========================================
class AuditLog(Base):
    """Ghi lại mọi hành động quan trọng của phụ huynh (và cả admin).

    Dùng để:
    - Trẻ xem "ai đổi luật, khi nào" (nguyên tắc NT5 - minh bạch 2 chiều)
    - Giáo viên / phụ huynh kiểm tra lịch sử thay đổi
    - Phát hiện truy cập bất thường
    """

    __tablename__ = "audit_log"

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)  # null nếu là hệ thống
    username = Column(String(64), nullable=False)  # lưu cả khi user bị xóa
    action = Column(String(64), nullable=False)  # 'login', 'update_policy', ...
    target = Column(String(255), nullable=True)  # mô tả đối tượng (vd "device:5")
    # Chi tiết (giá trị cũ → mới, tên máy, tên nhiệm vụ...): AES-GCM như cột gốc (F5).
    # Dòng cũ dạng JSON rõ vẫn đọc được; init_db.encrypt_legacy_audit_details() mã hóa lại.
    details = Column(EncryptedJSON(), nullable=True)
    ip_address = Column(String(45), nullable=True)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    # Quan hệ
    user = relationship("User", back_populates="audit_logs")

    def __repr__(self):
        return f"<AuditLog id={self.id} action={self.action} user={self.username}>"


# ==========================================
# Không bao giờ cấp lại id đã xóa
# ==========================================
# SQLite mặc định (không có AUTOINCREMENT) dùng lại id lớn nhất vừa bị xóa: xóa
# hồ sơ trẻ id 2 rồi tạo trẻ mới → trẻ mới cũng là id 2, thấy cả nhật ký
# "xóa toàn bộ dữ liệu" (target child:2) của hồ sơ cũ — kể cả khi hồ sơ cũ thuộc
# phụ huynh KHÁC. AUTOINCREMENT bảo đảm id chỉ tăng. DB cũ được chuyển đổi bởi
# server/db/init_db.py: ensure_autoincrement().
for _table in Base.metadata.tables.values():
    _table.dialect_options["sqlite"]["autoincrement"] = True
