"""Spec F5 (điểm cộng): TOTP hai yếu tố cho phụ huynh."""

import base64
import time

from server import totp
from tests.server.test_f2_app_hashes import _setup

# RFC 6238 phụ lục B (SHA-1, khóa "12345678901234567890"), lấy 6 chữ số cuối
RFC_SECRET = base64.b32encode(b"12345678901234567890").decode()


def test_rfc6238_vectors():
    for t, code8 in (
        (59, "94287082"),
        (1111111109, "07081804"),
        (1234567890, "89005924"),
        (2000000000, "69279037"),
    ):
        assert totp.totp(RFC_SECRET, t) == code8[-6:]


def test_verify_window_and_replay():
    s = totp.new_secret()
    now = 1_700_000_000
    code = totp.totp(s, now)
    step = totp.verify(s, code, None, now=now + 25)  # lệch đồng hồ ≤ 30 giây
    assert step == totp.current_step(now)
    assert totp.verify(s, code, step, now=now) is None  # dùng lại → từ chối
    assert totp.verify(s, code, None, now=now + 120) is None
    assert totp.verify(s, "12345", None, now=now) is None


def _login(client, otp=None):
    # Giới hạn 5 lần/phút/IP là lớp bảo vệ riêng (test khác); ở đây kiểm tra logic TOTP
    from server.rate_limiter import limiter

    limiter.reset()
    data = {"username": "admin", "password": "admin12345"}
    if otp is not None:
        data["otp"] = otp
    return client.post("/api/auth/login", data=data)


def test_enable_then_login_requires_otp(client, temp_db):
    _setup(temp_db[1])
    tok = _login(client).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    secret = client.post("/api/auth/totp/setup", headers=h).json()["secret"]
    # Chưa xác nhận mã → chưa bật, đăng nhập vẫn như cũ
    assert _login(client).status_code == 200
    assert client.post("/api/auth/totp/enable", headers=h, json={"code": "000000"}).status_code == 400
    # Bước thời gian kế tiếp: mã đã dùng để bật không dùng lại được khi đăng nhập
    assert (
        client.post(
            "/api/auth/totp/enable", headers=h, json={"code": totp.totp(secret, time.time() - 30)}
        ).status_code
        == 200
    )
    assert client.get("/api/auth/me", headers=h).json()["totp_enabled"] is True

    r = _login(client)
    assert r.status_code == 401 and r.headers.get("X-OGK-OTP-Required") == "1"
    r = _login(client, "123456" if totp.totp(secret) != "123456" else "654321")
    assert r.status_code == 401
    code = totp.totp(secret)
    r = _login(client, code)
    assert r.status_code == 200, r.text
    # Phát lại đúng mã đó → từ chối
    assert _login(client, code).status_code == 401


def test_wrong_otp_counts_toward_lockout(client, temp_db):
    _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    secret = client.post("/api/auth/totp/setup", headers=h).json()["secret"]
    client.post("/api/auth/totp/enable", headers=h, json={"code": totp.totp(secret, time.time() - 30)})
    bad = "111111" if totp.totp(secret) != "111111" else "222222"
    codes = [_login(client, bad).status_code for _ in range(5)]
    assert codes[-1] in (401, 423)
    assert _login(client, totp.totp(secret)).status_code == 423  # khóa 15 phút


def test_disable_requires_password_and_code(client, temp_db):
    _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    secret = client.post("/api/auth/totp/setup", headers=h).json()["secret"]
    client.post("/api/auth/totp/enable", headers=h, json={"code": totp.totp(secret, time.time() - 30)})
    assert (
        client.post(
            "/api/auth/totp/disable", headers=h, json={"password": "sai-mat-khau", "code": totp.totp(secret)}
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/auth/totp/disable", headers=h, json={"password": "admin12345", "code": totp.totp(secret)}
        ).status_code
        == 200
    )
    assert _login(client).status_code == 200
