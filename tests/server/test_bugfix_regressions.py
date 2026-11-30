"""Test hồi quy cho các lỗi phát hiện khi chạy thử end-to-end (30/11/2026).

1. "Xóa toàn bộ dữ liệu của con tôi" lỗi 500 khi con đã từng đăng nhập
   tài khoản xem (dòng audit 'login' giữ khóa ngoại tới user).
2. Server nhận sự kiện có duration_sec / thời điểm vô lý.
3. API sửa luật lặng lẽ bỏ qua dữ liệu sai (có thể gỡ mất bảo vệ).
4. Phút cộng thêm tính theo ngày UTC thay vì ngày địa phương.
5. DNS proxy: lỗi mở cổng bị báo nhầm là "thiếu quyền Administrator".
"""

from datetime import datetime, timedelta

from tests.server.test_f5_security import _mk_user
from tests.server.test_grant_one_time import _setup_with_device_and_policy

PW = "matkhau-dai-123"


def _login(client, username, password=PW):
    r = client.post("/api/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _setup_child_device(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={"device_code": code, "hostname": "PC-BIN", "os_version": "Windows 11", "fingerprint": "f" * 64},
    )
    assert r.status_code == 200, r.text
    return h, cid, r.json()["device_id"], {"Authorization": f"Bearer {r.json()['access_token']}"}


# ==========================================
# 1. Xóa dữ liệu khi tài khoản xem của con đã đăng nhập
# ==========================================
def test_delete_child_data_after_viewer_logged_in(client, temp_db):
    from server.db.models import AuditLog, Child, User, UserSession

    h, cid, did, _ = _setup_child_device(client, temp_db)
    r = client.post(
        f"/api/children/{cid}/viewer", json={"username": "con_bin", "password": "ConBin123456"}, headers=h
    )
    assert r.status_code == 200, r.text

    # Con đăng nhập (client riêng để không đè phiên của phụ huynh)
    from fastapi.testclient import TestClient

    child_client = TestClient(client.app)
    assert (
        child_client.post(
            "/api/auth/login", data={"username": "con_bin", "password": "ConBin123456"}
        ).status_code
        == 200
    )

    r = client.post(f"/api/children/{cid}/delete-data", json={}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["viewer_accounts_deleted"] == 1

    db = temp_db[0]()
    try:
        assert db.get(Child, cid) is None
        viewer = db.query(User).filter(User.username == "con_bin").first()
        assert viewer is None
        # Hoạt động của tài khoản con (đăng nhập, IP) cũng bị xóa
        assert db.query(AuditLog).filter(AuditLog.username == "con_bin").count() == 0
        assert db.query(UserSession).count() >= 1  # phiên của phụ huynh vẫn còn
        # Dòng audit 'delete_all_data' của phụ huynh vẫn được ghi
        assert db.query(AuditLog).filter(AuditLog.action == "delete_all_data").count() == 1
    finally:
        db.close()


# ==========================================
# 2. Sự kiện có số liệu vô lý
# ==========================================
def test_events_reject_absurd_duration_and_clamp_time(client, temp_db):
    from server.db.models import Event

    _h, _cid, did, dev = _setup_child_device(client, temp_db)
    now = datetime.utcnow()
    events = [
        {
            "ts": now.isoformat() + "Z",
            "type": "app_stop",
            "subject": "ok",
            "duration_sec": 600,
            "client_event_id": "ok",
        },
        {
            "ts": now.isoformat() + "Z",
            "type": "app_stop",
            "subject": "huge",
            "duration_sec": 10**9,
            "client_event_id": "huge",
        },
        {
            "ts": (now - timedelta(days=200)).isoformat() + "Z",
            "type": "app_stop",
            "subject": "old",
            "duration_sec": 5,
            "client_event_id": "old",
        },
        {
            "ts": "2099-01-01T00:00:00Z",
            "type": "app_stop",
            "subject": "future",
            "duration_sec": 5,
            "client_event_id": "future",
        },
        {
            "ts": now.isoformat() + "Z",
            "type": "app_stop",
            "subject": "neg",
            "duration_sec": -500,
            "client_event_id": "neg",
        },
    ]
    r = client.post("/api/events", json={"events": events}, headers=dev)
    assert r.status_code == 200, r.text
    assert r.json() == {"accepted": 3, "duplicates": 0, "rejected": 2}

    db = temp_db[0]()
    try:
        rows = {e.subject: e for e in db.query(Event).filter(Event.device_id == did).all()}
        assert "huge" not in rows and "old" not in rows
        assert rows["future"].ts <= datetime.utcnow() + timedelta(minutes=1)  # kéo về giờ server
        assert rows["neg"].duration_sec == 0
    finally:
        db.close()


def test_heartbeat_usage_minutes_clamped(client, temp_db):
    from server.db.models import Device

    _h, _cid, did, dev = _setup_child_device(client, temp_db)
    r = client.post("/api/devices/heartbeat", json={"usage_minutes_today": 99999}, headers=dev)
    assert r.status_code == 200, r.text
    db = temp_db[0]()
    try:
        assert db.get(Device, did).last_usage_minutes == 1440
    finally:
        db.close()


# ==========================================
# 3. Sửa luật với dữ liệu sai → 400, luật cũ giữ nguyên
# ==========================================
def test_policy_rejects_invalid_values_and_keeps_old(client, temp_db):
    h, _cid, did, _ = _setup_child_device(client, temp_db)
    before = client.get(f"/api/devices/{did}/policy", headers=h).json()
    assert "social" in before["blocked_categories"]  # trẻ 9 tuổi

    bad_payloads = [
        {"blocked_categories": ["bogus"]},  # trước đây: lưu [] → mất hết nhóm chặn
        {"blocked_categories": "social"},
        {"bedtime_start": "25:99", "bedtime_end": "06:00"},
        {"bedtime_start": "21h30", "bedtime_end": "06:00"},
        {"bedtime_start": "21:30", "bedtime_end": ""},  # chỉ một đầu
        {"bedtime_start": "21:30", "bedtime_end": "21:30"},
        {"schedule": {"mon": "1" * 10}},
        {"schedule": {"monday": "1" * 48}},
        {"blocked_app_hashes": {"game.exe": "khong-phai-hex"}},
        {"max_minutes_per_day": -5},
    ]
    for bad in bad_payloads:
        r = client.put(f"/api/policies/{did}", json=bad, headers=h)
        assert r.status_code == 400, (bad, r.status_code, r.text)

    after = client.get(f"/api/devices/{did}/policy", headers=h).json()
    for k in (
        "blocked_categories",
        "bedtime_start",
        "bedtime_end",
        "schedule",
        "blocked_app_hashes",
        "weekday_max_minutes",
        "policy_version",
    ):
        assert after[k] == before[k], k


def test_policy_bedtime_normalized_and_schedule_partial_merge(client, temp_db):
    h, _cid, did, _ = _setup_child_device(client, temp_db)
    tue = "0" * 16 + "1" * 32
    r = client.put(
        f"/api/policies/{did}",
        json={"bedtime_start": "21:30:00", "bedtime_end": "6:05", "schedule": {"mon": "1" * 48, "tue": tue}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["bedtime_start"], p["bedtime_end"]) == ("21:30", "06:05")

    # Chỉ gửi thứ Hai → thứ Ba giữ nguyên (trước đây: cả lịch bị thay bằng {})
    mon = "0" * 20 + "1" * 28
    p = client.put(f"/api/policies/{did}", json={"schedule": {"mon": mon}}, headers=h).json()
    assert p["schedule"]["mon"] == mon and p["schedule"]["tue"] == tue

    # Xóa giờ ngủ: để trống cả hai
    p = client.put(f"/api/policies/{did}", json={"bedtime_start": "", "bedtime_end": ""}, headers=h).json()
    assert p["bedtime_start"] is None and p["bedtime_end"] is None


# ==========================================
# 4. "Hôm nay" của phút cộng thêm = ngày địa phương
# ==========================================
def _grant_at(engine, info, responded_at, minutes=30):
    from sqlalchemy.orm import sessionmaker

    from server.db.models import Request as RequestModel

    db = sessionmaker(bind=engine)()
    try:
        db.add(
            RequestModel(
                device_id=info["device_id"],
                request_type="extra_time",
                reason="x",
                extra_minutes=minutes,
                status="approved",
                responded_at=responded_at,
                responded_by_user_id=info["admin_id"],
                parent_response="ok",
                grant_minutes=minutes,
            )
        )
        db.commit()
    finally:
        db.close()


def test_granted_minutes_use_local_day(client, temp_db, monkeypatch):
    from sqlalchemy.orm import sessionmaker

    from server.services import policy_service

    monkeypatch.setenv("OGK_TZ_OFFSET_MINUTES", "420")  # Việt Nam, UTC+7
    info = _setup_with_device_and_policy(temp_db[1])
    db = sessionmaker(bind=temp_db[1])()
    try:
        # Duyệt lúc 06:30 sáng 1/12 giờ VN (= 23:30 UTC 30/11); xem lúc 08:00 1/12 giờ VN
        _grant_at(temp_db[1], info, datetime(2026, 11, 30, 23, 30))
        assert (
            policy_service.today_granted_minutes(db, info["device_id"], now=datetime(2026, 12, 1, 1, 0)) == 30
        )
        # Sang 00:30 ngày 2/12 giờ VN (17:30 UTC 1/12) → hết hiệu lực đúng nửa đêm
        assert (
            policy_service.today_granted_minutes(db, info["device_id"], now=datetime(2026, 12, 1, 17, 30))
            == 0
        )
        # 23:50 ngày 1/12 giờ VN (16:50 UTC) → vẫn còn hiệu lực
        assert (
            policy_service.today_granted_minutes(db, info["device_id"], now=datetime(2026, 12, 1, 16, 50))
            == 30
        )
    finally:
        db.close()


# ==========================================
# 5. DNS proxy: báo đúng nguyên nhân + vẫn thử TCP khi UDP lỗi
# ==========================================
def test_dns_proxy_port_busy_message(monkeypatch, caplog):
    from agent import dns_proxy

    class FakeServer:
        def __init__(self, resolver, port, address, tcp):
            if not tcp:
                raise PermissionError(10013, "An attempt was made to access a socket")
            self.tcp = tcp

        def start_thread(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(dns_proxy, "DNSServer", FakeServer)
    proxy = dns_proxy.DNSProxy(event_queue=None)
    with caplog.at_level("ERROR"):
        proxy.start(port=53)
    assert len(proxy.servers) == 1 and proxy.servers[0].tcp  # TCP vẫn được thử
    msg = caplog.text
    assert "Administrator" not in msg and "chương trình khác" in msg
