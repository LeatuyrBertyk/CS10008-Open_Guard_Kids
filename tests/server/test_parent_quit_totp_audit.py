"""Các sửa lỗi sau khi người dùng thử ứng dụng OGK Phụ huynh:

1. Tắt được hẳn máy chủ: lệnh --quit (lối tắt Start menu "Tắt OGK Phụ huynh")
   gửi tới cổng loopback kèm bí mật trong %LOCALAPPDATA% của bố mẹ.
2. Xác thực hai lớp: trả mã QR (tạo tại máy chủ) để quét bằng ứng dụng xác
   thực; mất điện thoại → tắt được ngay trên máy chủ (không qua mạng).
3. Trang nhật ký: đích "child:3"/"device:5" hiện thành tên dễ đọc.
"""

import socket
import time

import pytest
import requests

from server import totp
from tests.server.test_f2_app_hashes import _setup
from tests.server.test_parent_app import ENV_KEYS


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def parent_env(monkeypatch, tmp_path):
    for k in ENV_KEYS:
        # setenv trước để monkeypatch GHI NHỚ trạng thái gốc: configure() đặt
        # OGK_ENV=production... trực tiếp vào os.environ, phải gỡ sau test
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)
    monkeypatch.setenv("OGK_PARENT_DATA_DIR", str(tmp_path / "data"))  # không đụng LOCALAPPDATA thật
    from server.certs import generate

    generate(tmp_path / "certs", days=30)
    monkeypatch.setenv("OGK_SSL_CERT", str(tmp_path / "certs" / "cert.pem"))
    monkeypatch.setenv("OGK_SSL_KEY", str(tmp_path / "certs" / "key.pem"))
    monkeypatch.setenv("OGK_SERVER_PORT", str(_free_port()))
    monkeypatch.setenv("OGK_PARENT_LOCAL_PORT", str(_free_port()))
    return monkeypatch


# ---------- 1. tắt hẳn máy chủ ----------
def test_quit_command_requires_loopback_port_and_token(temp_db, parent_env, tmp_path):
    from parent_app import runner

    called = []
    th = runner.start_server(wait=30, on_quit=lambda: called.append(1))
    try:
        assert th.error is None, th.error
        tok_file = runner.control_token_path()
        assert tok_file.is_file() and str(tok_file).startswith(str(tmp_path))
        url = runner.local_url(runner.QUIT_PATH)

        # Không có / sai bí mật → 404 (không để trang web hay chương trình lạ tắt máy chủ)
        assert requests.post(url, timeout=5).status_code == 404
        assert requests.post(url, headers={runner.CONTROL_HEADER: "sai"}, timeout=5).status_code == 404
        # Đúng bí mật nhưng qua cổng LAN (HTTPS) → 404
        tok = tok_file.read_text(encoding="utf-8")
        r = requests.post(
            f"https://127.0.0.1:{runner.lan_port()}{runner.QUIT_PATH}",
            headers={runner.CONTROL_HEADER: tok},
            verify=False,
            timeout=5,
        )
        assert r.status_code == 404
        assert called == [] and th.is_alive()

        assert runner.request_quit() is True  # = OGK-PhuHuynh.exe --quit
        assert called == [1]
    finally:
        th.stop()
    assert not th.is_alive()


def test_quit_without_tray_stops_server(temp_db, parent_env):
    from parent_app import runner

    th = runner.start_server(wait=30)  # headless: lệnh tắt dừng ngay
    assert th.error is None, th.error
    try:
        assert runner.request_quit() is True
        th.join(15)
        assert not th.is_alive()
        assert not runner.already_running(timeout=0.5)  # cổng loopback đã đóng
    finally:
        th.stop()


def test_quit_when_not_running(parent_env):
    from parent_app import main, runner

    assert runner.request_quit(timeout=0.5) is False
    assert main.quit_running() == 0  # "không chạy" không phải lỗi


# ---------- 2. xác thực hai lớp ----------
def _login(client, otp=None):
    from server.rate_limiter import limiter

    limiter.reset()
    data = {"username": "admin", "password": "admin12345"}
    if otp is not None:
        data["otp"] = otp
    return client.post("/api/auth/login", data=data)


def test_totp_setup_returns_local_qr(client, temp_db):
    import base64
    from urllib.parse import unquote

    _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    r = client.post("/api/auth/totp/setup", headers=h).json()
    assert r["otpauth_uri"].startswith("otpauth://totp/")
    assert r["qr_svg"].startswith("data:image/svg+xml")
    payload = r["qr_svg"].split(",", 1)[1]
    svg = base64.b64decode(payload).decode() if ";base64" in r["qr_svg"] else unquote(payload)
    assert "<svg" in svg and "<path" in svg
    assert "http" not in svg.replace("http://www.w3.org/2000/svg", "")  # không ảnh ngoài


def test_qr_encodes_otpauth_uri():
    import segno

    uri = totp.provisioning_uri(totp.new_secret(), "bo_me")
    qr = segno.make(uri, error="m", micro=False)
    assert qr.designator  # mã hóa được (version hợp lệ)
    assert totp.qr_svg_data_uri(uri).startswith("data:image/svg+xml")


def test_lost_phone_reset_on_server_machine(client, temp_db):
    from server.db.models import AuditLog
    from server.services.account_recovery import reset_totp, users_with_totp

    _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    secret = client.post("/api/auth/totp/setup", headers=h).json()["secret"]
    client.post("/api/auth/totp/enable", headers=h, json={"code": totp.totp(secret, time.time() - 30)})
    assert _login(client).status_code == 401  # cần mã 6 số

    db = temp_db[0]()
    try:
        assert users_with_totp(db) == ["admin"]
        assert reset_totp(db, "admin", via="parent_app_tray") is True
        assert reset_totp(db, "admin") is False  # đã tắt
        assert reset_totp(db, "khong_co") is False
        assert users_with_totp(db) == []
        log = db.query(AuditLog).filter(AuditLog.action == "totp_reset_local").one()
        assert log.details == {"via": "parent_app_tray"}
    finally:
        db.close()
    assert _login(client).status_code == 200  # đăng nhập lại bằng mật khẩu
    assert client.get("/api/auth/me", headers=h).json()["totp_enabled"] is False


def test_reset_totp_script(temp_db, capsys):
    import importlib.util
    from pathlib import Path

    from server.db.models import User

    _setup(temp_db[1])
    db = temp_db[0]()
    db.query(User).filter(User.username == "admin").update(
        {"totp_enabled": True, "totp_secret": totp.new_secret()}
    )
    db.commit()
    db.close()
    path = Path(__file__).resolve().parents[2] / "scripts" / "reset_totp.py"
    spec = importlib.util.spec_from_file_location("reset_totp_script", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    mod.SessionLocal = temp_db[0]
    assert mod.main([]) == 0 and "admin" in capsys.readouterr().out
    assert mod.main(["admin"]) == 0
    assert mod.main(["admin"]) == 1


# ---------- 3. trang nhật ký dễ đọc ----------
def test_audit_target_labels(client, temp_db):
    from server.db.models import Device
    from server.services.audit_service import log_action

    info = _setup(temp_db[1])
    db = temp_db[0]()
    try:
        for target, action in (
            (f"child:{info['child_id']}", "create_enroll_code"),
            (f"device:{info['device_id']}", "lock_device"),
            (f"user:{info['admin_id']}", "totp_enabled"),
            ("retention:90d", "retention_purge"),
        ):
            log_action(db, "admin", action, target=target, details={}, user_id=info["admin_id"])
    finally:
        db.close()
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    items = client.get("/api/audit", headers=h).json()["items"]
    labels = {i["target"]: i["target_label"] for i in items}
    assert labels[f"child:{info['child_id']}"] == "Hồ sơ K"
    assert labels[f"device:{info['device_id']}"] == "Máy KID của K"
    assert labels[f"user:{info['admin_id']}"] == "Tài khoản admin"

    # Máy bị gỡ: vẫn hiện được, không lỗi
    from server.routers.audit import target_labels

    db = temp_db[0]()
    try:
        db.query(Device).filter(Device.id == info["device_id"]).delete()
        db.commit()
        logs = [
            type("L", (), {"target": f"device:{info['device_id']}"})(),
            type("L", (), {"target": "retention:90d"})(),
        ]
        got = target_labels(db, logs)
    finally:
        db.close()
    assert got[f"device:{info['device_id']}"] == "Máy đã gỡ"
    assert got["retention:90d"] == "Dữ liệu cũ hơn 90 ngày"


def test_child_history_time_is_local():
    from datetime import datetime, timezone

    from agent.tray_ui import _local_time

    utc = datetime(2026, 12, 1, 16, 54, tzinfo=timezone.utc)
    assert _local_time("2026-12-01T16:54:12.837093") == utc.astimezone().strftime("%d/%m %H:%M")
    assert _local_time(None) == "?"


def test_parent_add_time_not_shown_as_child_request(client, temp_db):
    """Bố mẹ bấm "+15 phút" → danh sách yêu cầu ghi rõ là bố mẹ cộng, không phải con xin."""
    info = _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_login(client).json()['access_token']}"}
    assert client.post(f"/api/devices/{info['device_id']}/add-time", headers=h).status_code == 200
    client.post(
        "/api/requests",
        headers={"Authorization": f"Bearer {info['token']}"},
        json={"request_type": "extra_time", "reason": "Con làm bài", "extra_minutes": 15},
    )
    items = client.get("/api/requests?status=all&page=1&page_size=50", headers=h).json()["items"]
    by = {i["reason"]: i["by_parent"] for i in items}
    assert by == {"Phụ huynh cộng thêm 15 phút": True, "Con làm bài": False}
