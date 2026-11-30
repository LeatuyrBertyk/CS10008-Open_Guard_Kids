"""Test F3: thời hạn lưu trữ 90 ngày + 'Xóa toàn bộ dữ liệu của con tôi'.

BẮT BUỘC theo spec F3:
- Thời hạn lưu trữ 90 ngày, có tác vụ tự động xóa
  (purge_expired_data: boundary test — cũ hơn cutoff bị xóa, mới hơn giữ).
- Nút 'Xóa toàn bộ dữ liệu của con tôi' xóa ĐỒNG THỜI trên server và
  buffer của agent (đây: phía server — events/requests/policies/devices/
  audit của 1 trẻ bị xóa, trẻ khác SÒNG) + push WS 'delete_local_data'
  (agent: test_purge_all.py).
- Quyền: owner-or-admin, check ở tầng truy vấn (chống IDOR, spec F5).
"""

from datetime import datetime, timedelta

import bcrypt
from sqlalchemy.orm import sessionmaker

from server.config import BCRYPT_ROUNDS
from server.db.models import (
    AuditLog,
    Child,
    Device,
    Event,
    Policy,
    Request,
    User,
)
from server.services.audit_service import log_action


def _dev_token(device):
    from server.auth import create_device_access_token

    return create_device_access_token(device)


def _mk_parent_and_device(engine, username, child_name, dev_hostname, token):
    """Tạo 1 phụ huynh + child + device + policy. Trả về dict các id."""
    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        parent = User(
            username=username,
            password_hash=bcrypt.hashpw(
                username.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
            role="parent",
        )
        db.add(parent)
        db.commit()
        db.refresh(parent)

        child = Child(parent_id=parent.id, name=child_name)
        db.add(child)
        db.commit()
        db.refresh(child)

        device = Device(
            child_id=child.id,
            hostname=dev_hostname,
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        _dev_token(device)

        policy = Policy(
            device_id=device.id,
            max_minutes_per_day=60,
            blocked_apps=[],
            blocked_domains=[],
            allowed_domains=[],
            schedule={},
        )
        db.add(policy)
        db.commit()
        return {
            "parent_id": parent.id,
            "child_id": child.id,
            "device_id": device.id,
            "policy_id": policy.id,
            "username": username,
        }
    finally:
        db.close()


def _login(client, username, password=None):
    resp = client.post(
        "/api/auth/login",
        data={"username": username, "password": password or username},
    )
    assert resp.status_code == 200, f"login {username} failed: {resp.status_code}"
    return resp.json()["access_token"]


def _mk_admin(TestingSession, username="boss", password=None):
    """Tạo 1 user admin cho test (mặc định password == username, khớp _login)."""
    db = TestingSession()
    try:
        pwd = (password or username).encode("utf-8")
        admin = User(
            username=username,
            password_hash=bcrypt.hashpw(pwd, bcrypt.gensalt(rounds=BCRYPT_ROUNDS)).decode("utf-8"),
            role="admin",
        )
        db.add(admin)
        db.commit()
    finally:
        db.close()


# ==========================================
# purge_expired_data: boundary 90 ngày
# ==========================================
def test_purge_expired_data_boundary(temp_db):
    """Events/AuditLog/Request CŨ hơn 90 ngày bị xóa, MỚI hơn giữ nguyên."""
    from server.services import retention_service

    TestingSession, engine = temp_db
    info = _mk_parent_and_device(engine, "pa", "An", "PC-A", "tokA")

    db = TestingSession()
    try:
        now = datetime.utcnow()
        old_ts = now - timedelta(days=91)  # > 90d → bị xóa
        keep_ts = now - timedelta(days=1)  # < 90d → giữ

        for ts in (old_ts, keep_ts):
            db.add(
                Event(
                    device_id=info["device_id"],
                    child_id=info["child_id"],
                    type="app_start",
                    subject="chrome",
                    duration_sec=60,
                    ts=ts,
                )
            )
            db.add(
                AuditLog(
                    username="pa",
                    action="update_policy",
                    target=f"device:{info['device_id']}",
                    timestamp=ts,
                )
            )
            db.add(
                Request(
                    device_id=info["device_id"],
                    request_type="extra_time",
                    reason="xin thêm giờ",
                    status="approved",
                    created_at=ts,
                )
            )
        db.commit()

        summary = retention_service.purge_expired_data(db, retention_days=90)

        assert summary["events_deleted"] == 1
        assert summary["audit_logs_deleted"] == 1
        assert summary["requests_deleted"] == 1

        # Mỗi bảng chỉ còn đúng 1 dòng mới
        remaining_events = db.query(Event).all()
        assert len(remaining_events) == 1
        assert remaining_events[0].ts == keep_ts
        assert db.query(AuditLog).count() == 1
        assert db.query(Request).count() == 1
    finally:
        db.close()


# ==========================================
# delete_child_data: cách ly trẻ anh/chị
# ==========================================
def test_delete_child_data_siblings_survive(temp_db):
    """Xóa toàn bộ dữ liệu của trẻ A → dữ liệu của trẻ B SÒNG, Child A bị xóa."""
    from server.services import retention_service

    TestingSession, engine = temp_db
    a = _mk_parent_and_device(engine, "parenta", "An", "PC-A", "tokA")
    b = _mk_parent_and_device(engine, "parentb", "Bi", "PC-B", "tokB")

    db = TestingSession()
    try:
        now = datetime.utcnow()
        for did, cid in ((a["device_id"], a["child_id"]), (b["device_id"], b["child_id"])):
            db.add(
                Event(
                    device_id=did,
                    child_id=cid,
                    type="domain_query",
                    subject="example.edu.vn",
                    duration_sec=30,
                    ts=now,
                )
            )
            db.add(
                Request(
                    device_id=did,
                    request_type="extra_time",
                    reason="xin thêm giờ",
                    status="pending",
                )
            )
        log_action(
            db,
            username="parenta",
            action="update_policy",
            target=f"device:{a['device_id']}",
            user_id=a["parent_id"],
        )
        log_action(
            db,
            username="parentb",
            action="update_policy",
            target=f"device:{b['device_id']}",
            user_id=b["parent_id"],
        )
        db.commit()

        child_a = db.query(Child).filter(Child.id == a["child_id"]).first()
        summary = retention_service.delete_child_data(db, child_a)
        db.expire_all()

        assert summary["events_deleted"] >= 1
        assert summary["requests_deleted"] >= 1
        assert summary["devices_deleted"] >= 1

        # Trẻ B: mọi thứ còn nguyên
        assert db.query(Event).filter(Event.device_id == b["device_id"]).count() == 1
        assert db.query(Request).filter(Request.device_id == b["device_id"]).count() == 1
        assert db.query(Device).filter(Device.id == b["device_id"]).first() is not None
        assert db.query(Child).filter(Child.id == b["child_id"]).first() is not None
        # Audit log của device B còn (của device A đã bị xóa theo target)
        assert db.query(AuditLog).filter(AuditLog.target == f"device:{b['device_id']}").count() == 1
        assert db.query(AuditLog).filter(AuditLog.target == f"device:{a['device_id']}").count() == 0

        # Trẻ A: hồ sơ + thiết bị hết
        assert db.query(Child).filter(Child.id == a["child_id"]).first() is None
        assert db.query(Device).filter(Device.id == a["device_id"]).first() is None
    finally:
        db.close()


# ==========================================
# Endpoint /api/children/{id}/delete-data
# ==========================================
def test_delete_data_endpoint_403_for_other_parent(client, temp_db):
    """Phụ huynh B KHÔNG được xóa dữ liệu trẻ của phụ huynh A (IDOR, spec F5)."""
    TestingSession, engine = temp_db
    a = _mk_parent_and_device(engine, "parenta", "An", "PC-A", "tokA")
    _mk_parent_and_device(engine, "parentb", "Bi", "PC-B", "tokB")

    token_b = _login(client, "parentb")
    resp = client.post(
        f"/api/children/{a['child_id']}/delete-data",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert resp.status_code == 403

    # Trẻ A vẫn còn
    db = TestingSession()
    try:
        assert db.query(Child).filter(Child.id == a["child_id"]).first() is not None
    finally:
        db.close()


def test_delete_data_endpoint_404_unknown_child(client, temp_db):
    """Trẻ không tồn tại → 404."""
    engine = temp_db[1]
    _mk_parent_and_device(engine, "pa", "An", "PC-A", "tokA")
    token = _login(client, "pa")

    resp = client.post(
        "/api/children/99999/delete-data",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 404


def test_delete_data_endpoint_owner_success(client, temp_db):
    """Owner xóa được: trả số dòng đã xóa + trẻ mất + audit 'delete_all_data' còn."""
    TestingSession, engine = temp_db
    a = _mk_parent_and_device(engine, "parenta", "An", "PC-A", "tokA")

    db = TestingSession()
    try:
        now = datetime.utcnow()
        for _ in range(2):
            db.add(
                Event(
                    device_id=a["device_id"],
                    child_id=a["child_id"],
                    type="app_start",
                    subject="chrome",
                    duration_sec=60,
                    ts=now,
                )
            )
        db.add(
            Request(
                device_id=a["device_id"],
                request_type="extra_time",
                reason="xin thêm giờ",
                status="approved",
            )
        )
        log_action(
            db,
            username="parenta",
            action="update_policy",
            target=f"device:{a['device_id']}",
            user_id=a["parent_id"],
        )
        db.commit()
    finally:
        db.close()

    token = _login(client, "parenta")
    resp = client.post(
        f"/api/children/{a['child_id']}/delete-data",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ok"] is True
    assert data["events_deleted"] == 2
    assert data["requests_deleted"] == 1
    assert data["devices_deleted"] == 1

    db = TestingSession()
    try:
        assert db.query(Child).filter(Child.id == a["child_id"]).first() is None
        # Dòng audit 'delete_all_data' còn (NT5 minh bạch, target child:N)
        rows = (
            db.query(AuditLog)
            .filter(
                AuditLog.action == "delete_all_data",
                AuditLog.target == f"child:{a['child_id']}",
            )
            .all()
        )
        assert len(rows) == 1
        assert rows[0].details["events_deleted"] == 2
    finally:
        db.close()


def test_delete_data_endpoint_admin_can_delete_others(client, temp_db):
    """Admin được xóa dữ liệu trẻ của người khác."""
    TestingSession, engine = temp_db
    a = _mk_parent_and_device(engine, "parenta", "An", "PC-A", "tokA")
    _mk_admin(TestingSession)

    token = _login(client, "boss")  # _mk_admin mặc định password == username
    resp = client.post(
        f"/api/children/{a['child_id']}/delete-data",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.json()["child_id"] == a["child_id"]


# ==========================================
# Endpoint /api/events/purge: chỉ admin
# ==========================================
def test_purge_endpoint_parent_forbidden(client, temp_db):
    """Phụ huynh thường gọi /api/events/purge → 403."""
    engine = temp_db[1]
    _mk_parent_and_device(engine, "pa", "An", "PC-A", "tokA")
    token = _login(client, "pa")

    resp = client.post(
        "/api/events/purge",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403


def test_purge_endpoint_admin_ok(client, temp_db):
    """Admin gọi /api/events/purge → 200 + event cũ bị xóa + audit ghi nhận."""
    TestingSession, engine = temp_db
    info = _mk_parent_and_device(engine, "pa", "An", "PC-A", "tokA")

    old_ts = datetime.utcnow() - timedelta(days=91)
    db = TestingSession()
    try:
        db.add(
            Event(
                device_id=info["device_id"],
                child_id=info["child_id"],
                type="app_start",
                subject="chrome",
                duration_sec=60,
                ts=old_ts,
            )
        )
        db.commit()
    finally:
        db.close()

    _mk_admin(TestingSession)

    token = _login(client, "boss")
    resp = client.post("/api/events/purge", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["events_deleted"] >= 1

    db = TestingSession()
    try:
        assert db.query(Event).count() == 0
        # Audit 'retention_purge' ghi nhận
        assert db.query(AuditLog).filter(AuditLog.action == "retention_purge").count() == 1
    finally:
        db.close()


# ==========================================
# Startup purge task: import app không crash
# ==========================================
def test_app_imports_with_retention_startup(monkeypatch, temp_db):
    """server.main khởi tạo được + startup handler chạy purge 1 lần,
    không crash (spec F3: 'tác vụ tự động xóa')."""
    from server import main as server_main

    ran = []
    monkeypatch.setattr(
        server_main,
        "_start_retention_purge",
        lambda: ran.append("boot_purge"),
        raising=False,
    )

    server_main._on_app_startup()
    assert "boot_purge" in ran
    # Module import sạch (router hồ sơ trẻ — chứa delete-data — được đăng ký)
    paths = server_main.app.openapi()["paths"]
    assert "/api/children/{child_id}/delete-data" in paths
