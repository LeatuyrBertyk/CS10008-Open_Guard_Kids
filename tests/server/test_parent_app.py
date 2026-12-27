"""Ứng dụng "OGK Phụ huynh" (parent_app/): server chạy trong app của bố mẹ.

- Hai cổng nghe trong CÙNG một event loop: HTTPS cho LAN (máy con chốt SHA-256)
  + HTTP chỉ loopback cho cửa sổ app (cookie phiên luôn Secure: HTTPS và loopback).
- /api/server-info: địa chỉ + SHA-256 để ghép máy con (chỉ phụ huynh xem).
- Đăng ký tài khoản phụ huynh chỉ ngay trên máy bố mẹ.
- Thông báo tức thì khi con gửi yêu cầu; listener lỗi không làm hỏng API.
- Chứng chỉ tạo một lần (tạo lại = máy con lệch pin).
"""

import os
import socket

import pytest
import requests

from tests.server.test_f2_app_hashes import _admin_token, _setup
from tests.server.test_f5_security import _mk_user

ENV_KEYS = (
    "OGK_PARENT_DATA_DIR",
    "OGK_DB_PATH",
    "OGK_SECRETS_DIR",
    "OGK_SSL_CERT",
    "OGK_SSL_KEY",
    "OGK_SERVER_HOST",
    "OGK_SERVER_PORT",
    "OGK_PARENT_LOCAL_PORT",
    "OGK_USE_HTTPS",
    "OGK_ENV",
    "OGK_REGISTER_LOCAL_ONLY",
)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def clean_env(monkeypatch, tmp_path):
    for k in ENV_KEYS:
        # setenv trước để monkeypatch GHI NHỚ trạng thái gốc: configure() đặt
        # OGK_ENV=production... trực tiếp vào os.environ, phải gỡ sau test
        monkeypatch.setenv(k, "")
        monkeypatch.delenv(k)
    monkeypatch.setenv("OGK_PARENT_DATA_DIR", str(tmp_path / "parent-data"))  # control.token
    return monkeypatch


def _pinned(fp: str) -> requests.Session:
    from agent.client import PinnedAdapter

    s = requests.Session()
    s.mount("https://", PinnedAdapter(fp))
    return s


# ---------- cấu hình + chứng chỉ ----------
def test_configure_forces_secure_settings(clean_env, tmp_path):
    from parent_app import runner

    clean_env.setenv("OGK_PARENT_DATA_DIR", str(tmp_path / "data"))
    clean_env.setenv("OGK_USE_HTTPS", "false")  # biến lạ không được hạ cấp
    clean_env.setenv("OGK_ENV", "development")
    data = runner.configure()
    assert data == tmp_path / "data"
    assert os.environ["OGK_USE_HTTPS"] == "true"
    assert os.environ["OGK_ENV"] == "production"
    assert os.environ["OGK_REGISTER_LOCAL_ONLY"] == "true"
    assert os.environ["OGK_DB_PATH"] == str(data / "ogk.db")
    assert os.environ["OGK_SSL_CERT"] == str(data / "certs" / "cert.pem")
    for d in ("certs", "secrets", "logs"):
        assert (data / d).is_dir()


def test_cert_generated_once_fingerprint_stable(clean_env, tmp_path):
    from parent_app import runner
    from server.certs import fingerprint_of

    clean_env.setenv("OGK_SSL_CERT", str(tmp_path / "c" / "cert.pem"))
    clean_env.setenv("OGK_SSL_KEY", str(tmp_path / "c" / "key.pem"))
    fp1 = runner.ensure_cert()
    mtime = (tmp_path / "c" / "cert.pem").stat().st_mtime_ns
    fp2 = runner.ensure_cert()
    assert fp1 == fp2 == fingerprint_of(tmp_path / "c" / "cert.pem")
    assert len(fp1) == 64
    assert (tmp_path / "c" / "cert.pem").stat().st_mtime_ns == mtime  # không tạo lại


def test_ip_change_warning():
    from parent_app.tray import check_ip_change

    st = {}
    assert check_ip_change(["192.168.1.5"], st) is None  # lần đầu: chỉ ghi nhớ
    assert check_ip_change(["192.168.1.5", "10.0.0.2"], st) is None  # còn IP cũ
    assert check_ip_change(["10.0.0.2", "192.168.1.5"], st) is None  # cắm thêm dây mạng
    assert check_ip_change([], st) is None  # mất mạng tạm thời: không báo, vẫn nhớ IP cũ
    warn = check_ip_change(["172.20.10.3", "192.168.56.1"], st)
    assert warn and "192.168.1.5 sang 172.20.10.3" in warn and "ghép lại" in warn
    assert check_ip_change(["172.20.10.3", "192.168.56.1"], st) is None  # chỉ báo một lần
    # Card ảo 192.168.56.1 còn nguyên không có nghĩa là máy con còn vào được
    assert check_ip_change(["192.168.1.9", "192.168.56.1"], st)


# ---------- hai cổng nghe ----------
def test_dual_listener_tls_pin_and_cookies(temp_db, clean_env, tmp_path):
    from parent_app import runner
    from server.certs import generate
    from server.rate_limiter import limiter

    fp, _ = generate(tmp_path / "certs", days=30)
    lan, loc = _free_port(), _free_port()
    clean_env.setenv("OGK_SSL_CERT", str(tmp_path / "certs" / "cert.pem"))
    clean_env.setenv("OGK_SSL_KEY", str(tmp_path / "certs" / "key.pem"))
    clean_env.setenv("OGK_SERVER_PORT", str(lan))
    clean_env.setenv("OGK_PARENT_LOCAL_PORT", str(loc))
    clean_env.setattr(limiter, "enabled", False)
    _mk_user(temp_db[0], "pa")

    th = runner.start_server(wait=30)
    try:
        assert th.error is None, th.error
        assert runner.already_running()  # lần mở thứ hai chỉ mở cửa sổ

        # HTTPS: máy con chốt đúng SHA-256 → OK; sai → từ chối (chống MITM)
        assert _pinned(fp).get(f"https://127.0.0.1:{lan}/api/health", timeout=5).status_code == 200
        with pytest.raises(requests.exceptions.SSLError):
            _pinned("00" * 32).get(f"https://127.0.0.1:{lan}/api/health", timeout=5)

        form = {"username": "pa", "password": "matkhau-dai-123"}
        # Loopback HTTP (cửa sổ app): cookie phiên VẪN Secure (S1, spec F5) — trình
        # duyệt coi 127.0.0.1 là ngữ cảnh an toàn nên vẫn nhận/gửi lại cookie này
        r = requests.post(f"http://127.0.0.1:{loc}/api/auth/login", data=form, timeout=5)
        assert r.status_code == 200, r.text
        cookies = r.headers.get("set-cookie", "")
        assert "ogk_session" in cookies.lower() or "session" in cookies.lower()
        assert "secure" in cookies.lower()
        # Qua HTTPS (điện thoại trong LAN): cookie Secure
        r = _pinned(fp).post(f"https://127.0.0.1:{lan}/api/auth/login", data=form, timeout=5)
        assert r.status_code == 200 and "secure" in r.headers.get("set-cookie", "").lower()

        # Cổng loopback không nghe trên địa chỉ LAN
        from server.certs import lan_ip

        ip = lan_ip()
        if ip and not ip.startswith("127."):
            with pytest.raises(requests.exceptions.ConnectionError):
                requests.get(f"http://{ip}:{loc}/api/health", timeout=2)
    finally:
        th.stop()
    assert not th.is_alive()


def test_lock_from_app_window_reaches_agent_over_https_ws(temp_db, clean_env, tmp_path):
    """Lý do 2 cổng phải chung MỘT event loop: bố mẹ bấm "Khóa máy" trong cửa sổ
    app (cổng loopback) → lệnh đi qua WebSocket agent đang giữ trên cổng HTTPS."""
    import json
    import ssl

    from websockets.sync.client import connect

    from parent_app import runner
    from server.certs import generate
    from server.rate_limiter import limiter

    generate(tmp_path / "certs", days=30)
    lan, loc = _free_port(), _free_port()
    clean_env.setenv("OGK_SSL_CERT", str(tmp_path / "certs" / "cert.pem"))
    clean_env.setenv("OGK_SSL_KEY", str(tmp_path / "certs" / "key.pem"))
    clean_env.setenv("OGK_SECRETS_DIR", str(tmp_path / "secrets"))  # không đụng .secrets của dự án
    clean_env.setenv("OGK_SERVER_PORT", str(lan))
    clean_env.setenv("OGK_PARENT_LOCAL_PORT", str(loc))
    clean_env.setattr(limiter, "enabled", False)
    info = _setup(temp_db[1])

    th = runner.start_server(wait=30)
    try:
        assert th.error is None, th.error
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        with connect(
            f"wss://127.0.0.1:{lan}/ws/agent/{info['device_id']}",
            ssl=ctx,
            additional_headers={"Authorization": f"Bearer {info['token']}"},
        ) as ws:
            assert json.loads(ws.recv(timeout=5))["type"] == "hello"
            tok = requests.post(
                f"http://127.0.0.1:{loc}/api/auth/login",
                data={"username": "admin", "password": "admin12345"},
                timeout=5,
            ).json()["access_token"]
            r = requests.post(
                f"http://127.0.0.1:{loc}/api/devices/{info['device_id']}/lock?grace_seconds=0",
                headers={"Authorization": f"Bearer {tok}"},
                timeout=5,
            )
            assert r.status_code == 200, r.text
            assert r.json()["realtime_sent"] is True
            msg = json.loads(ws.recv(timeout=5))
            assert msg["type"] == "command" and msg["action"] == "lock_now"
    finally:
        th.stop()
    assert not th.is_alive()


def test_port_busy_reports_clear_error(clean_env):
    from parent_app import runner

    with socket.socket() as s:
        s.bind(("0.0.0.0", 0))
        s.listen(1)
        clean_env.setenv("OGK_SERVER_PORT", str(s.getsockname()[1]))
        clean_env.setenv("OGK_PARENT_LOCAL_PORT", str(_free_port()))
        th = runner.start_server(wait=10)
    assert th.error and "đang bị chương trình khác dùng" in th.error


# ---------- /api/server-info ----------
def test_server_info_for_parent_only(client, temp_db, monkeypatch, tmp_path):
    from server.certs import generate

    fp, _ = generate(tmp_path, days=30)
    monkeypatch.setattr("server.routers.server_info.USE_HTTPS", True)
    monkeypatch.setattr("server.routers.server_info.SSL_CERTFILE", str(tmp_path / "cert.pem"))
    monkeypatch.setattr("server.routers.server_info.lan_ips", lambda: ["192.168.1.20"])
    monkeypatch.delenv("OGK_PUBLIC_URL", raising=False)

    assert client.get("/api/server-info").status_code == 401
    info = _setup(temp_db[1])
    h = {"Authorization": f"Bearer {_admin_token(client)}"}
    r = client.get("/api/server-info", headers=h)
    assert r.status_code == 200, r.text
    port = r.json()["server_urls"][0].rsplit(":", 1)[1]
    assert r.json()["server_urls"] == [f"https://192.168.1.20:{port}"]
    assert r.json()["cert_fingerprint"] == fp and r.json()["https"] is True

    monkeypatch.setenv("OGK_PUBLIC_URL", "https://ogk.example.lan:8443/")
    assert client.get("/api/server-info", headers=h).json()["server_urls"] == ["https://ogk.example.lan:8443"]

    _mk_user(temp_db[0], "be-an", role="child_view", child_id=info["child_id"])
    r = client.post("/api/auth/login", data={"username": "be-an", "password": "matkhau-dai-123"})
    child_h = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/api/server-info", headers=child_h).status_code == 403


# ---------- đăng ký chỉ trên máy bố mẹ ----------
def test_register_local_only(client, temp_db, monkeypatch):
    from fastapi.testclient import TestClient

    from server.main import app

    monkeypatch.setattr("server.routers.auth.REGISTER_LOCAL_ONLY", True)
    body = {"username": "bo_me", "password": "matkhau-dai-123", "full_name": "Bố mẹ"}
    with TestClient(app, client=("192.168.1.50", 50000)) as remote:
        r = remote.post("/api/auth/register", json=body)
    assert r.status_code == 403 and "máy cài OGK Phụ huynh" in r.json()["detail"]
    r = client.post("/api/auth/register", json=body)  # TestClient mặc định = loopback
    assert r.status_code == 200, r.text

    monkeypatch.setattr("server.routers.auth.REGISTER_LOCAL_ONLY", False)  # server thường: như cũ
    with TestClient(app, client=("192.168.1.50", 50000)) as remote:
        body["username"] = "bo_me_2"
        assert remote.post("/api/auth/register", json=body).status_code == 200


# ---------- thông báo cho bố mẹ ----------
def test_request_notifies_parent_app(client, temp_db):
    from server.services import parent_notify

    info = _setup(temp_db[1])
    got = []

    def listener(ev):
        got.append(ev)

    def broken(ev):
        raise RuntimeError("khay lỗi")

    parent_notify.add_listener(broken)
    parent_notify.add_listener(listener)
    try:
        r = client.post(
            "/api/requests",
            headers={"Authorization": f"Bearer {info['token']}"},
            json={"request_type": "extra_time", "reason": "Con làm bài nhóm", "extra_minutes": 15},
        )
        assert r.status_code == 200, r.text  # listener lỗi không làm hỏng API
    finally:
        parent_notify.remove_listener(broken)
        parent_notify.remove_listener(listener)
    assert len(got) == 1
    ev = got[0]
    assert ev["kind"] == "request" and ev["request_type"] == "extra_time"
    assert ev["title"] == "K xin thêm 15 phút"
    assert "Con làm bài nhóm" in ev["message"]
    assert ev["device_id"] == info["device_id"]


def test_alert_title_mapping():
    from types import SimpleNamespace

    from server.services import parent_notify

    got = []
    parent_notify.add_listener(got.append)
    try:
        dev = SimpleNamespace(id=3, child_id=1, hostname="PC-AN", child=SimpleNamespace(name="An"))
        parent_notify.alert_received(dev, "clock_tamper")
        parent_notify.alert_received(dev, "loai_moi")
    finally:
        parent_notify.remove_listener(got.append)
    assert got[0]["title"] == "Máy của An: đồng hồ bị chỉnh" and got[0]["message"] == "Máy: PC-AN"
    assert got[1]["title"] == "Cảnh báo từ máy của An"


# ---------- sửa theo báo cáo kiểm thử (Antigravity, 2026-12-02) ----------
def test_configure_ignores_stale_db_and_cert_env(clean_env, tmp_path):
    """Biến OGK_DB_PATH/OGK_SSL_* cũ (từ lúc chạy server bằng lệnh) không được thắng."""
    from parent_app import runner

    clean_env.setenv("OGK_PARENT_DATA_DIR", str(tmp_path / "data"))
    clean_env.setenv("OGK_DB_PATH", str(tmp_path / "cu" / "ogk.db"))
    clean_env.setenv("OGK_SSL_CERT", str(tmp_path / "cu" / "cert.pem"))
    data = runner.configure()
    assert os.environ["OGK_DB_PATH"] == str(data / "ogk.db")
    assert os.environ["OGK_SSL_CERT"] == str(data / "certs" / "cert.pem")


def test_info_window_urls_follow_public_url(monkeypatch):
    from parent_app import info_window

    monkeypatch.setattr("server.certs.lan_ips", lambda: ["192.168.1.20"])
    monkeypatch.delenv("OGK_PUBLIC_URL", raising=False)
    assert info_window.server_urls()[0].startswith("https://192.168.1.20:")
    monkeypatch.setenv("OGK_PUBLIC_URL", "https://ogk.example.lan:8443/")
    assert info_window.server_urls() == ["https://ogk.example.lan:8443"]


def test_tray_counts_skip_revoked_and_use_last_seen(temp_db):
    from datetime import datetime, timedelta

    from parent_app.tray import device_count, online_count
    from server.db.models import Device

    info = _setup(temp_db[1])
    db = temp_db[0]()
    try:
        d1 = db.get(Device, info["device_id"])
        d1.last_seen = datetime.utcnow()  # đang trực tuyến
        db.add(Device(child_id=d1.child_id, hostname="CU", is_active=False, last_seen=datetime.utcnow()))
        db.add(Device(child_id=d1.child_id, hostname="TAT", last_seen=datetime.utcnow() - timedelta(hours=1)))
        db.commit()
    finally:
        db.close()
    assert device_count() == 2  # bỏ máy đã gỡ
    assert online_count() == 1  # chỉ máy có last_seen gần đây, cùng tiêu chí dashboard


def test_health_reports_product_version(client):
    from shared.constants import APP_VERSION
    from shared.version import VERSION

    assert client.get("/api/health").json()["version"] == VERSION == APP_VERSION


def test_quit_silent_shows_no_dialog(clean_env, monkeypatch):
    from parent_app import main

    monkeypatch.setattr(main.runner, "request_quit", lambda timeout=3: False)
    monkeypatch.setattr(main.runner, "already_running", lambda timeout=1.5: False)
    monkeypatch.setattr(main.sys, "stdout", None)
    shown = []
    monkeypatch.setattr(main, "_info_box", lambda *a, **k: shown.append(a))
    assert main.main(["--quit", "--silent"]) == 0
    assert shown == []
    main.quit_running()
    assert len(shown) == 1
