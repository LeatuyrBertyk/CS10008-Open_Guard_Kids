"""Hồi quy: khóa đếm của rate limit (phát hiện khi chạy thử end-to-end).

1. Nhiều máy của trẻ đi chung 1 IP công cộng (NAT gia đình/trường học):
   trước đây heartbeat bị đếm THEO IP → máy thứ 3 bị 429 liên
   tục, không nhận được luật mới / lệnh khóa. Nay đếm theo thiết bị.
2. X-Forwarded-For giả mạo: trước đây luôn được tin → đổi header mỗi lần là
   né được giới hạn đăng nhập 5 lần/phút. Nay chỉ tin khi OGK_TRUST_PROXY.
"""

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user


def _enroll(client, h, cid, n):
    out = []
    for i in range(n):
        code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
        r = client.post(
            "/api/devices/enroll",
            json={
                "device_code": code,
                "hostname": f"PC-{i}",
                "os_version": "Windows 11",
                "fingerprint": f"{i}" * 64,
            },
        )
        assert r.status_code == 200, r.text
        out.append({"Authorization": f"Bearer {r.json()['access_token']}"})
    return out


def test_heartbeat_limit_is_per_device_not_per_ip(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    devices = _enroll(client, h, cid, 3)  # cả 3 máy cùng 1 IP (testclient)

    for dev in devices:
        r = client.post("/api/devices/heartbeat", json={"usage_minutes_today": 1}, headers=dev)
        assert r.status_code == 200, r.text

    # Mỗi máy vẫn bị giới hạn riêng (10/phút): lần thứ 11 của CÙNG một máy → 429
    dev = devices[0]
    for _ in range(9):
        assert client.post("/api/devices/heartbeat", json={}, headers=dev).status_code == 200
    assert client.post("/api/devices/heartbeat", json={}, headers=dev).status_code == 429
    # ... nhưng không ảnh hưởng máy khác
    assert client.post("/api/devices/heartbeat", json={}, headers=devices[1]).status_code == 200


def test_forged_device_token_falls_back_to_ip(client, temp_db):
    """Token giả (sai chữ ký) không được dùng để đổi khóa đếm."""
    from starlette.requests import Request

    from server.rate_limiter import get_remote_address_key

    scope = {
        "type": "http",
        "headers": [(b"authorization", b"Bearer abc.def.ghi")],
        "client": ("10.0.0.5", 1234),
        "method": "POST",
        "path": "/",
    }
    assert get_remote_address_key(Request(scope)) == "10.0.0.5"


def test_spoofed_x_forwarded_for_does_not_bypass_login_limit(client, temp_db):
    codes = []
    for i in range(7):
        r = client.post(
            "/api/auth/login",
            data={"username": f"khong_co_{i}", "password": "sai-mat-khau-123"},
            headers={"X-Forwarded-For": f"203.0.113.{i}"},
        )
        codes.append(r.status_code)
    assert 429 in codes, codes
    assert codes.index(429) == 5, codes  # đúng 5 lần/phút như cấu hình
