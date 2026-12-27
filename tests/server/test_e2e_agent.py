"""Kiểm thử đầu-cuối: server THẬT (uvicorn trên cổng tạm) + agent client THẬT.

Luồng: ghép đôi → heartbeat → đồng bộ sự kiện (chống trùng) → cảnh báo hệ
thống vào audit → phụ huynh khóa từ xa (hàng lệnh chờ qua heartbeat) →
policy bị sửa bị từ chối → làm mới token → gỡ thiết bị thu hồi token.
"""

import threading
import time
from datetime import datetime, timedelta

import pytest
import requests


def _seed(TestingSession):
    from server.auth import hash_password
    from server.db.models import Child, EnrollCode, User

    db = TestingSession()
    try:
        parent = User(username="pa", password_hash=hash_password("matkhau-dai-123"), role="parent")
        db.add(parent)
        db.commit()
        child = Child(parent_id=parent.id, name="Bé", birth_year=datetime.utcnow().year - 9)
        db.add(child)
        db.commit()
        now = datetime.utcnow()
        db.add(
            EnrollCode(
                code="E2ETEST1",
                parent_id=parent.id,
                child_id=child.id,
                created_at=now,
                expires_at=now + timedelta(minutes=10),
            )
        )
        db.commit()
        return child.id
    finally:
        db.close()


def test_agent_server_end_to_end(live_server, tmp_path):
    base, (TestingSession, _) = live_server
    child_id = _seed(TestingSession)

    from agent import config as agent_config
    from agent.client import DeviceRevokedError, ServerClient
    from agent.events import EventQueue
    from agent.local_cache import LocalCache
    from shared.policy_integrity import verify_policy

    agent_config.update_config({"server_url": base})
    client = ServerClient()
    data = client.enroll("e2etest1")
    assert agent_config.is_enrolled()
    # Bí mật nằm trong credentials.bin (DPAPI/B64), KHÔNG trong config.json
    assert "refresh_token" not in agent_config.config_path().read_text(encoding="utf-8")
    key = agent_config.get_policy_key()
    assert verify_policy(data["policy"], key=key)[0]

    # Heartbeat: chưa có policy → server báo lệch phiên bản + gửi policy đã ký
    hb = client.heartbeat(usage_minutes_today=12, usage_date=datetime.now().strftime("%Y-%m-%d"))
    assert hb["ack"] and hb["policy_updated"] is True
    assert verify_policy(hb["new_policy"], key=key)[0]
    pol = hb["new_policy"]
    hb2 = client.heartbeat(
        usage_minutes_today=13, policy_version=pol["policy_version"], policy_signature=pol["policy_signature"]
    )
    assert hb2["policy_updated"] is False

    # Policy bị sửa trên đường truyền / trong cache → chữ ký sai
    tampered = dict(pol, max_minutes_per_day=999)
    assert verify_policy(tampered, key=key)[0] is False

    # Sự kiện: đồng bộ lô, gửi lại không nhân đôi
    cache = LocalCache(db_path=tmp_path / "e2e.db")
    q = EventQueue(cache, client)
    q.app_start("chrome")
    q.app_stop("chrome", 300)
    q.domain_query("https://www.vnexpress.net/abc?x=1")
    q.domain_query("m.vnexpress.net")  # trùng tên miền đăng ký trong 10 phút → bỏ
    q.blocked_app("game")
    assert cache.count_pending() == 4
    assert q._flush_once() == 4
    assert cache.count_pending() == 0

    from server.db.models import AuditLog, Event

    db = TestingSession()
    try:
        evs = db.query(Event).filter(Event.child_id == child_id).all()
        assert sorted(e.type for e in evs) == ["app_start", "app_stop", "blocked_app", "domain_query"]
        assert {e.subject for e in evs if e.type == "domain_query"} == {"vnexpress.net"}
    finally:
        db.close()

    # Cảnh báo hệ thống → nhật ký kiểm toán (phụ huynh + trẻ cùng thấy)
    client.push_alert("clock_tamper", {"rollback_seconds": 3600})
    audit = client.get_audit_log()
    assert any(i["action"] == "clock_tamper" for i in audit["items"])

    # Phụ huynh khóa từ xa khi agent không có WS → lệnh chờ trong heartbeat
    login = requests.post(f"{base}/api/auth/login", data={"username": "pa", "password": "matkhau-dai-123"})
    assert login.status_code == 200
    ph = {"Authorization": f"Bearer {login.json()['access_token']}"}
    r = requests.post(f"{base}/api/devices/{data['device_id']}/lock", headers=ph)
    assert r.status_code == 200 and r.json()["realtime_sent"] is False
    hb3 = client.heartbeat(
        usage_minutes_today=14, policy_version=pol["policy_version"], policy_signature=pol["policy_signature"]
    )
    assert [c["action"] for c in hb3["commands"]] == ["lock_now"]
    # Chưa xác nhận → server giao lại (phản hồi trước có thể đã rớt)
    again = client.heartbeat(usage_minutes_today=14)["commands"]
    assert [c["id"] for c in again] == [hb3["commands"][0]["id"]]
    # Xác nhận rồi thì thôi gửi
    acked = client.heartbeat(usage_minutes_today=14, ack_command_ids=[hb3["commands"][0]["id"]])
    assert acked["commands"] == []

    # Báo cáo trẻ xem (NT5) có số phút hôm nay
    stats = client.get_usage_stats()
    assert stats["top_apps"][0]["name"] == "chrome"

    # Access token hết hạn → tự làm mới bằng refresh token (xoay vòng)
    old_refresh = agent_config.load_credentials()["refresh_token"]
    client._access_exp = 0
    client.heartbeat(usage_minutes_today=15)
    assert agent_config.load_credentials()["refresh_token"] != old_refresh

    # Lệnh khẩn qua WebSocket THẬT (header Authorization, không token trong URL): < 5 giây
    import asyncio

    from agent.ws_client import AgentWebSocketClient

    got = []
    arrived = threading.Event()
    ws = AgentWebSocketClient(
        on_command=lambda c: (got.append(c), arrived.set()), token_provider=client.access_token
    )
    threading.Thread(
        target=lambda: asyncio.run(ws.connect_and_listen(data["device_id"])), daemon=True
    ).start()
    for _ in range(100):
        if ws.is_connected():
            break
        time.sleep(0.05)
    assert ws.is_connected()
    time.sleep(0.2)  # server đăng ký kết nối xong
    t0 = time.time()
    r = requests.post(f"{base}/api/devices/{data['device_id']}/unlock", headers=ph)
    assert r.status_code == 200 and r.json()["realtime_sent"] is True
    assert arrived.wait(5) and got[0]["action"] == "unlock"
    assert time.time() - t0 < 5

    # Gỡ thiết bị → token bị thu hồi ngay
    r = requests.delete(f"{base}/api/devices/{data['device_id']}", headers=ph)
    assert r.status_code == 200
    client._access_exp = 0
    with pytest.raises(DeviceRevokedError):
        client.heartbeat(usage_minutes_today=16)

    db = TestingSession()
    try:
        assert db.query(AuditLog).filter(AuditLog.action == "lock_device").count() == 1
    finally:
        db.close()


def test_unlock_request_while_locked_reaches_parent(live_server):
    """C2: máy bị 'Khóa tức thì' → con bấm 'Xin bố mẹ mở khóa' → phụ huynh thấy yêu cầu."""
    base, (TestingSession, _) = live_server
    _seed(TestingSession)

    from agent import config as agent_config
    from agent.client import ServerClient

    agent_config.update_config({"server_url": base})
    client = ServerClient()
    data = client.enroll("e2etest1")
    login = requests.post(f"{base}/api/auth/login", data={"username": "pa", "password": "matkhau-dai-123"})
    ph = {"Authorization": f"Bearer {login.json()['access_token']}"}
    r = requests.post(f"{base}/api/devices/{data['device_id']}/lock?grace_seconds=0", headers=ph)
    assert r.status_code == 200, r.text

    out = client.create_request(
        "unlock", "Con cần nộp bài", extra_minutes=0, context={"reason": "máy đang khóa"}
    )
    assert out["status"] == "pending"
    items = requests.get(f"{base}/api/requests?status=pending", headers=ph).json()["items"]
    assert [(i["request_type"], i["reason"]) for i in items] == [("unlock", "Con cần nộp bài")]
