"""Hồi quy: mất phản hồi khi làm mới token KHÔNG được làm agent tự gỡ.

Trước đây: server đã xoay vòng refresh token nhưng phản hồi không tới được
agent (rớt mạng, agent bị tắt đúng lúc) → lần sau agent gửi token cũ → 401 →
agent hiểu là "đã bị gỡ" → xóa thông tin xác thực, MỞ MỌI KHÓA, xóa dữ liệu
và dừng hẳn. Trẻ tự đọc được refresh token cũng gây ra đúng việc này.
"""

from datetime import datetime, timedelta

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user


def _enroll(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={"device_code": code, "hostname": "PC", "os_version": "Windows 11", "fingerprint": "f" * 64},
    )
    assert r.status_code == 200, r.text
    return h, r.json()["device_id"], r.json()["refresh_token"]


def _refresh(client, did, token):
    return client.post("/api/devices/token/refresh", json={"device_id": did, "refresh_token": token})


def test_retry_with_previous_token_after_lost_response(client, temp_db):
    _, did, r0 = _enroll(client, temp_db)
    lost = _refresh(client, did, r0)  # phản hồi này "bị mất"
    assert lost.status_code == 200
    retry = _refresh(client, did, r0)  # agent thử lại bằng token cũ
    assert retry.status_code == 200, retry.text
    r2 = retry.json()["refresh_token"]
    assert _refresh(client, did, r2).status_code == 200


def test_previous_token_expires_after_grace(client, temp_db):
    from server.db.models import Device

    _, did, r0 = _enroll(client, temp_db)
    assert _refresh(client, did, r0).status_code == 200
    db = temp_db[0]()
    try:
        dev = db.get(Device, did)
        dev.refresh_rotated_at = datetime.utcnow() - timedelta(days=2)
        db.commit()
    finally:
        db.close()
    r = _refresh(client, did, r0)
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "invalid_refresh_token"


def test_garbage_token_is_not_reported_as_revoked(client, temp_db):
    _, did, _ = _enroll(client, temp_db)
    r = _refresh(client, did, "token-gia-mao")
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "invalid_refresh_token"


def test_revoked_device_reported_as_revoked(client, temp_db):
    h, did, r0 = _enroll(client, temp_db)
    assert client.delete(f"/api/devices/{did}", headers=h).status_code == 200
    r = _refresh(client, did, r0)
    assert r.status_code == 401
    assert r.json()["detail"]["code"] == "device_revoked"


def test_agent_client_classifies_401(monkeypatch):
    import pytest

    from agent import client as ac

    class Resp:
        status_code = 401

        def __init__(self, body):
            self._b = body

        def json(self):
            return self._b

    monkeypatch.setattr(ac.agent_config, "load_credentials", lambda: {"refresh_token": "x"})
    c = ac.ServerClient.__new__(ac.ServerClient)
    import threading

    c._token_lock = threading.Lock()
    c.device_id = 1
    c.verify = True
    c.base_url = "http://127.0.0.1:1"
    for body, exc in (
        ({"detail": {"code": "device_revoked"}}, ac.DeviceRevokedError),
        ({"detail": {"code": "invalid_refresh_token"}}, ac.DeviceAuthRejectedError),
        ({"detail": "chuỗi lạ"}, ac.DeviceAuthRejectedError),
    ):
        c.session = type("S", (), {"post": lambda self, *a, **k: Resp(body)})()
        with pytest.raises(exc):
            c.refresh_tokens()
