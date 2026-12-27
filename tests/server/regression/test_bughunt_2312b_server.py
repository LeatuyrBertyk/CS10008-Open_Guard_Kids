"""Đợt dò lỗi lần 2 ngày 23/12 (mã E… trong PLAN_DoLoi_SuaLoi_2312b.md), phía server, trang web
và ứng dụng Phụ huynh. Các test này KHÔNG ĐẠT trên bản build 23/12 08:14 (trừ
test_e11_old_wrong_line…, giữ hành vi vốn đúng)."""

import re
import shutil
import subprocess
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.server.regression.test_bughunt_2312_server import _ask, _beat, _enroll, home  # noqa: F401

TEMPLATES = Path(__file__).resolve().parents[3] / "server" / "templates"


# ---------- E5: cảnh báo đổi địa chỉ máy chủ ----------
def test_e5_ip_change_is_reported_after_being_offline():
    from parent_app.tray import check_ip_change

    st = {}
    check_ip_change(["192.168.1.10"], st)
    assert check_ip_change([], st) is None  # tắt Wi-Fi: chưa báo, vẫn nhớ địa chỉ cũ
    assert "192.168.1.77" in (check_ip_change(["192.168.1.77"], st) or "")


def test_e5_virtual_adapter_does_not_hide_the_change():
    from parent_app.tray import check_ip_change

    st = {}
    check_ip_change(["192.168.1.10", "192.168.56.1"], st)  # .56.1: card ảo VirtualBox
    assert check_ip_change(["10.0.0.4", "192.168.56.1"], st)


# ---------- E7: lệnh nằm chờ lúc máy con tắt ----------
def test_e7_unlock_cancels_a_lock_the_machine_never_received(client, home):  # noqa: F811
    h, cid = home
    did, dh = _enroll(client, h, cid)
    client.post(f"/api/devices/{did}/lock?grace_seconds=0", headers=h)
    assert client.post(f"/api/devices/{did}/unlock", headers=h).status_code == 200
    assert [c["action"] for c in _beat(client, dh)["commands"]] == ["unlock"]


def test_e7_waiting_commands_say_how_old_they_are(client, home, temp_db):  # noqa: F811
    from server.db.models import DeviceCommand

    h, cid = home
    did, dh = _enroll(client, h, cid)
    client.post(f"/api/devices/{did}/add-time", headers=h)
    db = temp_db[0]()
    db.query(DeviceCommand).update({DeviceCommand.created_at: datetime.utcnow() - timedelta(hours=20)})
    db.commit()
    db.close()
    (cmd,) = _beat(client, dh)["commands"]
    assert abs(cmd["age_seconds"] - 20 * 3600) < 60


# ---------- E8: khóa, mở, đổi luật liền nhau thì các nhịp báo vẫn được nhận ----------
def test_e8_a_burst_of_heartbeats_is_accepted(client, home):  # noqa: F811
    h, cid = home
    _, dh = _enroll(client, h, cid)
    for _ in range(6):
        _beat(client, dh)


# ---------- E10: gõ mật khẩu ngắn khi đăng ký ----------
def test_e10_invalid_tries_do_not_use_up_the_register_limit(client, temp_db):
    def reg(name, pw):
        return client.post("/api/auth/register", json={"username": name, "password": pw}).status_code

    assert [reg("bo_me", "123") for _ in range(7)] == [400] * 7
    assert reg("bo_me", "MatKhau-Dai-2026") == 200
    # Đăng ký hợp lệ vẫn bị giới hạn 5 lần/giờ
    assert [reg(f"nguoi_{i}", "MatKhau-Dai-2026") for i in range(5)] == [200] * 4 + [429]


def test_e10_register_page_checks_before_sending():
    page = (TEMPLATES / "register.html").read_text("utf-8")
    before_send = page[: page.index("/api/auth/register")]
    assert "pw.length < 10" in before_send and "{3,64}" in before_send


# ---------- E11: tên miền không chặn được gì ----------
def test_e11_words_that_are_not_domains_are_refused(client, home):  # noqa: F811
    h, cid = home
    did, _ = _enroll(client, h, cid)
    for wrong in ("youtube", "you tube.com", "game,vui.com", "192.168.1.1"):
        for field in ("blocked_domains", "allowed_domains"):
            r = client.put(f"/api/policies/{did}", json={field: ["tiktok.com", wrong]}, headers=h)
            assert r.status_code == 400 and wrong in r.json()["detail"], wrong


def test_e11_pasted_links_still_work(client, home):  # noqa: F811
    h, cid = home
    did, _ = _enroll(client, h, cid)
    idn = "trường.vn".encode("idna").decode()  # dạng mà câu hỏi DNS mang
    typed = ["https://www.tiktok.com/@abc", "roblox.com/", "*.youtube.com", "Trường.vn", "tiktok.com"]
    r = client.put(f"/api/policies/{did}", json={"blocked_domains": typed}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["blocked_domains"] == ["tiktok.com", "roblox.com", "youtube.com", idn]


def test_e11_old_wrong_line_does_not_break_answering_a_request(client, home, temp_db):  # noqa: F811
    from server.db.models import Policy

    h, cid = home
    did, dh = _enroll(client, h, cid)
    db = temp_db[0]()
    db.query(Policy).filter(Policy.device_id == did).update({Policy.blocked_domains: ["youtube", "abc.com"]})
    db.commit()
    db.close()
    rid = _ask(client, dh, "report_false_block", context={"domain": "abc.com"}).json()["id"]
    body = {"approved": True, "response_message": "Ừ"}
    assert client.post(f"/api/requests/{rid}/respond", json=body, headers=h).status_code == 200
    assert client.get(f"/api/devices/{did}/policy", headers=h).json()["blocked_domains"] == ["youtube"]


@pytest.mark.skipif(not shutil.which("node"), reason="cần Node.js")
def test_e11_policy_page_reports_wrong_and_repeated_lines(tmp_path):
    """Chạy đúng hai hàm kiểm tra của trang Sửa luật."""
    page = (TEMPLATES / "policy_edit.html").read_text("utf-8")

    def js(name):
        return re.search(rf"^function {name}\(.*?^}}", page, re.S | re.M).group(0)

    script = tmp_path / "t.js"
    script.write_text(
        """
        const lines = s => s.split(/\\r?\\n/).map(x => x.trim()).filter(Boolean);
        let text = ""; const document = { getElementById: () => ({ value: text }) };
        """
        + js("badDomainLines")
        + js("duplicateNames")
        + """
        text = "youtube\\nyoutube.com\\nhttps://www.tiktok.com/@abc\\n*.roblox.com\\nyou tube.com\\n1.2.3.4\\nTrường.vn";
        const bad = badDomainLines("x");
        text = "Steam=60\\nroblox=30\\nsteam.exe=90\\n" + "a".repeat(64);
        console.log(JSON.stringify([bad, duplicateNames("x")]));
        """,
        encoding="utf-8",
    )
    r = subprocess.run(["node", str(script)], capture_output=True, encoding="utf-8", timeout=30)
    assert r.stdout.strip() == '[["youtube","you tube.com","1.2.3.4"],["steam"]]', r.stderr
    save = page[page.index('getElementById("policy-form").addEventListener') :]
    save = save[: save.index("const body = payload()")]
    assert "badDomainLines(id)" in save and "duplicateNames(id)" in save


# ---------- E14: đồng ý thêm giờ với 0 phút ----------
def test_e14_approving_extra_time_needs_minutes(client, home):  # noqa: F811
    h, cid = home
    _, dh = _enroll(client, h, cid)
    url = f"/api/requests/{_ask(client, dh, extra_minutes=30).json()['id']}/respond"
    body = {"approved": True, "response_message": "Ừ, con dùng thêm đi", "grant_minutes": 0}
    r = client.post(url, json=body, headers=h)
    assert r.status_code == 400 and "số phút" in r.json()["detail"]
    r = client.post(url, json={**body, "approved": False}, headers=h)  # từ chối thì không cần
    assert r.status_code == 200


# ---------- E17: hai máy dùng cùng một mã ghép đôi ----------
def test_e17_one_code_pairs_only_one_machine(client, home, temp_db, monkeypatch):  # noqa: F811
    from server.db.models import Device
    from server.routers import devices as dv

    h, cid = home
    code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
    real, codes = dv._same_machine_devices, []

    def slow(*a, **k):
        time.sleep(0.3)  # nới khoảng hở giữa lúc đọc mã và lúc ghi "đã dùng"
        return real(*a, **k)

    def go(fp):
        body = {"device_code": code, "hostname": "PC" + fp, "os_version": "W", "fingerprint": fp * 64}
        codes.append(client.post("/api/devices/enroll", json=body).status_code)

    monkeypatch.setattr(dv, "_same_machine_devices", slow)
    ts = [threading.Thread(target=go, args=(x,)) for x in "ab"]
    [t.start() for t in ts]
    [t.join() for t in ts]
    db = temp_db[0]()
    n = db.query(Device).count()
    db.close()
    assert sorted(codes) == [200, 404] and n == 1


# ---------- E18: không đọc được khóa xác thực hai lớp ----------
def test_e18_unreadable_totp_secret_gives_a_way_out(client, home, temp_db):  # noqa: F811
    from sqlalchemy import text

    from server import totp
    from server.db.models import User

    db = temp_db[0]()
    u = db.query(User).filter(User.username == "pa").one()
    u.totp_secret, u.totp_enabled = totp.new_secret(), True
    db.commit()
    # khóa dữ liệu của máy chủ đã đổi: bản mã cũ không giải được nữa
    db.execute(text("UPDATE users SET totp_secret = 'enc:v1:' || 'AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA'"))
    db.commit()
    db.close()
    from tests.server.regression.test_bugfix_regressions import PW

    r = client.post("/api/auth/login", data={"username": "pa", "password": PW, "otp": "123456"})
    assert r.status_code == 403 and "Tắt xác thực hai lớp" in r.json()["detail"]
