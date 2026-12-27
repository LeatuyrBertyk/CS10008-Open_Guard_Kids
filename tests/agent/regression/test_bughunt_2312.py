"""Đợt dò lỗi 23/12 (mã B… trong PLAN_DoLoi_SuaLoi_2312.md), phía agent và ứng dụng
Phụ huynh. Mỗi test đã chạy KHÔNG ĐẠT trên bản 17/12 trước khi sửa.

Chỉ dùng thư mục tạm và cổng ngẫu nhiên trên 127.0.0.1: không đụng dữ liệu, DNS,
registry hay tiến trình thật.
"""

import queue
import threading
import time
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

POLICY = {"weekday_max_minutes": 30, "weekend_max_minutes": 30, "max_minutes_per_day": 30, "schedule": {}}
NOON = datetime(2026, 12, 23, 12, 0)  # thứ Tư


@pytest.fixture(autouse=True)
def _agent_data(monkeypatch, tmp_path):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path / "agent-data"))
    from agent import clock, notifications

    clock.reset()
    notifications._last.clear()
    yield
    clock.reset()


@pytest.fixture
def cache(tmp_path):
    from agent.local_cache import LocalCache

    return LocalCache(tmp_path / "cache.db")


# ---------- B1: một lỗi giao diện không được làm khay đứng hẳn ----------
class _Root:
    """Thay cho Tk: ghi lại lần hẹn của vòng lặp, không cần màn hình."""

    def __init__(self):
        self.after_calls = []
        self.quit_called = False

    def after(self, ms, fn):
        self.after_calls.append((ms, fn))

    def quit(self):
        self.quit_called = True


def _loop_only(cls):
    t = cls.__new__(cls)
    t.root, t.q, t._stop = _Root(), queue.Queue(), threading.Event()
    return t


def _handler(seen):
    def handle(msg):
        if msg[0] == "bad":
            raise RuntimeError("lỗi bất kỳ trong một cửa sổ")
        seen.append(msg)

    return handle


def test_b1_tray_loop_survives_one_bad_message():
    from agent.tray_ui import TrayUI

    t, seen = _loop_only(TrayUI), []
    t._handle = _handler(seen)
    t.q.put(("bad",))
    t.q.put(("state", {}))
    t._drain()
    assert seen == [("state", {})]
    assert [fn for _, fn in t.root.after_calls] == [t._drain]


def test_b1_parent_tray_loop_survives_one_bad_message():
    from parent_app.tray import ParentTray

    t, seen = _loop_only(ParentTray), []
    t.server = SimpleNamespace(is_alive=lambda: True)
    t._handle = _handler(seen)
    t.q.put(("bad",))
    t.q.put(("toast", "a", "b"))
    t._drain()
    assert seen == [("toast", "a", "b")]
    assert [fn for _, fn in t.root.after_calls] == [t._drain]


def test_b1_lock_screen_still_shown_when_another_window_fails():
    """Màn khóa vẽ sau cửa sổ đếm ngược: cửa sổ kia hỏng thì màn khóa vẫn phải hiện."""
    from agent.tray_ui import TrayUI

    t = TrayUI(client=MagicMock())
    t.icon = MagicMock()
    shown = []
    t._update_countdown = MagicMock(side_effect=RuntimeError("hỏng"))
    t._show_warning = MagicMock(side_effect=RuntimeError("hỏng"))
    t._update_overlay = lambda locked, st: shown.append(locked)
    now = int(time.time() * 1000)
    t._on_state({"is_locked": True, "remaining_minutes": 0, "quota_warning": {"id": now}})
    assert shown == [True]


# ---------- B2: server chậm, con bấm 1 lần thì chỉ gửi 1 yêu cầu ----------
@pytest.fixture
def slow_server():
    hits = []
    state = {"delay": 0.0, "code": 200, "headers": {}}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            import json

            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            hits.append((self.path, json.loads(raw or b"{}")))
            time.sleep(state["delay"])
            body = b'{"id": 1}'
            try:
                self.send_response(state["code"])
                for k, v in state["headers"].items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass

        def log_message(self, *a):
            pass

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    from agent.client import ServerClient

    c = ServerClient(f"http://127.0.0.1:{srv.server_port}")
    c._access, c._access_exp = "t", time.time() + 900
    yield SimpleNamespace(client=c, hits=hits, state=state)
    srv.shutdown()
    srv.server_close()


def test_b2_slow_server_gets_one_request_per_click(slow_server, monkeypatch):
    import requests

    from agent import client as client_mod

    monkeypatch.setattr(client_mod, "REQUEST_TIMEOUT_SECONDS", 0.4)
    slow_server.state["delay"] = 0.9
    with pytest.raises(requests.RequestException):
        slow_server.client.create_request("extra_time", "x")
    time.sleep(0.2)
    assert len(slow_server.hits) == 1


def test_b2_second_click_after_timeout_reuses_request_id(slow_server, monkeypatch):
    """Lần đầu hết giờ chờ (server có thể đã nhận): bấm lại đúng nội dung đó thì gửi
    cùng mã để server bỏ bản trùng; gửi xong rồi thì lần sau là yêu cầu mới."""
    import requests

    from agent import client as client_mod

    monkeypatch.setattr(client_mod, "REQUEST_TIMEOUT_SECONDS", 0.4)
    slow_server.state["delay"] = 0.9
    with pytest.raises(requests.RequestException):
        slow_server.client.create_request("extra_time", "x")
    slow_server.state["delay"] = 0.0
    slow_server.client.create_request("extra_time", "x")
    slow_server.client.create_request("extra_time", "x")
    ids = [body.get("client_request_id") for _, body in slow_server.hits]
    assert ids[0] and ids[0] == ids[1] and ids[2] not in (None, ids[0])


def test_b2_child_is_told_the_request_may_have_arrived():
    import requests

    from agent.service import AgentCore

    core = SimpleNamespace(client=MagicMock(), logger=MagicMock())
    core.client.create_request.side_effect = requests.ReadTimeout("chậm")
    r = AgentCore._handle_extra_time_request(core, {"reason": "x"})
    assert r["ok"] is False and "chậm" in r["error"] and "chưa kết nối" not in r["error"]


# ---------- B3: thông báo Windows quá dài vẫn phải hiện ----------
def test_b3_clip_notification_limits():
    from shared.win_tray import clip_notification

    assert clip_notification("Ngắn", "Nội dung") == ("Ngắn", "Nội dung")
    t, m = clip_notification("x" * 63, "y" * 255)
    assert (len(t), len(m)) == (63, 255)
    t, m = clip_notification("x" * 64, "y" * 256)
    assert (len(t), len(m)) == (63, 255) and t.endswith("…") and m.endswith("…")
    # Windows đếm theo UTF-16: biểu tượng cảm xúc chiếm 2
    t, m = clip_notification("😀" * 40, "😀" * 200)
    assert len(t.encode("utf-16-le")) // 2 <= 63 and len(m.encode("utf-16-le")) // 2 <= 255
    assert clip_notification(None, None) == ("OGK", " ")  # Windows không hiện thông báo rỗng


def _strict_icon(shown):
    """pystray thật báo ValueError khi chuỗi dài quá NOTIFYICONDATAW."""

    def notify(message, title=None):
        if len(title.encode("utf-16-le")) // 2 > 64 or len(message.encode("utf-16-le")) // 2 > 256:
            raise ValueError("string too long")
        shown.append((title, message))

    return SimpleNamespace(notify=notify, title="", icon=None)


def test_b3_long_parent_reply_is_shown_on_child_tray():
    from agent.tray_ui import TrayUI

    t, shown = TrayUI(client=MagicMock()), []
    t.icon = _strict_icon(shown)
    t._last_color = "x"
    note = {
        "id": int(time.time() * 1000),
        "title": "Phụ huynh từ chối",
        "message": "con làm bài đi nhé " * 30,
    }
    t._on_state({"remaining_minutes": 60, "recent_notices": [note]})
    assert len(shown) == 1 and shown[0][1].endswith("…")


def test_b3_long_child_name_is_shown_on_parent_tray():
    from parent_app.tray import ParentTray

    t, shown = ParentTray.__new__(ParentTray), []
    t.icon = _strict_icon(shown)
    t.toast("Máy của Nguyễn Hoàng Bảo Ngọc: biểu tượng OGK bị tắt và đã tự chạy lại", "Máy: PC")
    assert len(shown) == 1 and shown[0][0].endswith("…")


# ---------- B4: phút cộng "chỉ hôm nay" hết hiệu lực khi sang ngày, kể cả offline ----------
def test_b4_granted_minutes_expire_next_day_offline():
    from shared.schedule import quota_for_day

    p = {**POLICY, "granted_minutes_today": 60, "granted_date": "2026-12-23"}
    assert quota_for_day(p, NOON) == 90
    assert quota_for_day(p, NOON + timedelta(days=1)) == 30
    # Luật từ server cũ không có ngày: giữ như trước
    assert quota_for_day({**POLICY, "granted_minutes_today": 60}, NOON + timedelta(days=1)) == 90


def test_b4_app_extra_minutes_expire_next_day_offline(cache, monkeypatch):
    from agent import app_controller as mod

    day = ["2026-12-23"]
    monkeypatch.setattr(mod.clock, "today_str", lambda: day[0])
    monkeypatch.setattr(mod.psutil, "process_iter", lambda *a, **k: [])
    ac = mod.AppController(MagicMock(), cache=cache)
    ac.update_policy([], app_budgets={"game": 30}, app_extra_minutes={"game": 15}, extra_date=day[0])
    assert ac.app_status()[0]["budget_minutes"] == 45
    day[0] = "2026-12-24"
    ac._scan_once()  # máy chạy qua nửa đêm, chưa có mạng
    assert ac.app_status()[0]["budget_minutes"] == 30 and "extra_minutes" not in ac.app_status()[0]
    # khởi động lại máy hôm sau, áp lại luật đã lưu của hôm trước
    ac.update_policy([], app_budgets={"game": 30}, app_extra_minutes={"game": 15}, extra_date="2026-12-23")
    assert ac.app_status()[0]["budget_minutes"] == 30


def test_b4_tray_does_not_show_yesterdays_grant():
    from agent.tray_ui import quota_breakdown

    st = {"usage_minutes_today": 5, "limit_today": 30, "granted_today": 0}
    st["current_policy"] = {"granted_minutes_today": 15, "granted_date": "2026-12-22"}
    assert "cho thêm" not in quota_breakdown(st)


# ---------- B5: ghép sang server mới ----------
def _fake_enroll(monkeypatch, key, device_id=1):
    from agent import config as agent_config
    from agent import enroll

    class FakeClient:
        base_url, cert_pin = "https://10.0.0.2:8000", "x"

        def enroll(self, code):
            agent_config.clear_credentials()
            agent_config.update_config({"device_id": device_id})
            agent_config.save_credentials({"policy_signing_key": key, "refresh_token": "r"})
            return {"device_id": device_id, "policy": {"policy_version": 1}, "child_name": "Bin"}

    monkeypatch.setattr(enroll, "check_server", lambda *a, **k: FakeClient())
    enroll.enroll_device("ABCD2345", "https://10.0.0.2:8000")


def _old_pairing_state():
    from agent import config as agent_config
    from agent.local_cache import LocalCache

    agent_config.update_config({"device_id": 1})
    agent_config.save_credentials({"policy_signing_key": "khoa-cu", "refresh_token": "r"})
    c = LocalCache()
    c.set_state("done_commands", list(range(1, 41)))
    c.set_state("notified_policy_version", 12)
    c.add_usage_minutes(25)
    c.add_app_seconds("game", 600)
    c.save_event("app_start", datetime.utcnow(), "game", 0, "cid-1")
    return c


def test_b5_pairing_with_new_server_forgets_old_command_ids(monkeypatch):
    from agent.service import AgentCore

    c = _old_pairing_state()
    _fake_enroll(monkeypatch, "khoa-moi")  # cùng mã máy 1 nhưng server khác → khóa ký khác
    assert c.get_state("done_commands") is None and c.get_state("notified_policy_version") is None
    assert c.count_pending() == 0
    # số phút đã dùng hôm nay giữ nguyên: ghép lại không phải cách để có thêm giờ
    assert c.get_usage_today() == 25 and c.get_today_activity()["apps"] == {"game": 600}
    assert c.get_state("current_policy") == {"policy_version": 1}
    got = []
    core = SimpleNamespace(
        cache=c, remote_lock=SimpleNamespace(request=lambda *a: got.append(a)), _sync_lock=lambda: None
    )
    core.logger = MagicMock()
    AgentCore.handle_command(core, {"id": 5, "action": "lock_now", "by": "bo", "grace_seconds": 0})
    assert len(got) == 1


def test_b5_pairing_same_device_again_keeps_cache(monkeypatch):
    c = _old_pairing_state()
    _fake_enroll(monkeypatch, "khoa-cu")  # cùng server, cùng máy
    assert c.get_state("done_commands") == list(range(1, 41)) and c.count_pending() == 1


# ---------- B6: được cộng giờ thì vẫn báo trước 10/5/1 phút ----------
def test_b6_warns_again_after_extra_time(cache):
    from agent.screentime import ScreenTimeCounter

    warns = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: warns.append(th))
    st.set_policy(dict(POLICY))
    for used in (20, 25, 29):
        st.check_quota(used, NOON)
    assert warns == [10, 5, 1]
    st.set_policy({**POLICY, "granted_minutes_today": 30, "granted_date": "2026-12-23"})
    for used in (30, 50, 50, 55, 59, 59):
        st.check_quota(used, NOON)
    assert warns == [10, 5, 1, 10, 5, 1]


def test_b6_only_passed_thresholds_are_rearmed(cache):
    """Được cộng ít (còn 7 phút): chỉ báo lại ngưỡng 5 và 1, không bắn ngay ngưỡng 10."""
    from agent.screentime import ScreenTimeCounter

    warns = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: warns.append(th))
    st.set_policy(dict(POLICY))
    st.check_quota(20, NOON)
    st.check_quota(28, NOON)
    st.set_policy({**POLICY, "granted_minutes_today": 5, "granted_date": "2026-12-23"})
    st.check_quota(28, NOON)
    assert warns == [10, 5]
    st.check_quota(30, NOON)
    assert warns == [10, 5, 5]


def test_b6_idle_refund_does_not_repeat_warning(cache):
    """Trừ lại phút không thao tác làm số phút còn lại tăng nhẹ: không báo lặp."""
    from agent.screentime import ScreenTimeCounter

    warns = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: warns.append(th))
    st.set_policy(dict(POLICY))
    for used in (20, 17, 20, 18, 20):
        st.check_quota(used, NOON)
    assert warns == [10]


def test_b6_app_budget_warns_again_after_extra_time(cache):
    from agent.app_controller import AppController

    msgs = []
    ac = AppController(MagicMock(), cache=cache)
    ac.on_budget_warning = lambda t, m: msgs.append(m)
    ac.update_policy([], app_budgets={"game": 30})
    cache.add_app_seconds("game", 26 * 60)
    ac._refresh_category_used()
    assert len(msgs) == 1
    ac.update_policy([], app_budgets={"game": 30}, app_extra_minutes={"game": 30})
    cache.add_app_seconds("game", 30 * 60)
    ac._refresh_category_used()
    ac._refresh_category_used()
    assert len(msgs) == 2


# ---------- B10: ứng dụng bị OGK đóng vẫn được tính giờ ----------
def test_b10_blocked_app_reports_time_used():
    from agent.app_controller import AppController

    ev = MagicMock()
    ac = AppController(ev)
    ac._tracked[4242] = {"name": "game", "fg_seconds": 240.0, "since": time.monotonic()}
    assert ac._block_process(MagicMock(pid=4242), "game", "hết giờ riêng") is True
    ev.app_stop.assert_called_once()
    assert ev.app_stop.call_args.args[:2] == ("game", 240)
    assert 4242 not in ac._tracked


# ---------- B13: hai tài khoản Windows cùng đăng nhập ----------
def _tray(user, idle, locked, pid, windows):
    return {
        "username": user,
        "idle_seconds": idle,
        "session_locked": locked,
        "foreground_pid": pid,
        "window_pids": windows,
    }


def test_b13_background_account_does_not_hide_active_child():
    from agent.activity import ActivityProbe

    p = ActivityProbe()
    p.report_from_tray(_tray("con", 1, False, 111, [111, 112]))
    p.report_from_tray(_tray("bo", 9000, True, 5, [5]))  # phiên đang ẩn, gửi sau
    s = p.sample()
    assert (s["username"], s["session_locked"], s["foreground_pid"]) == ("con", False, 111)
    assert p.window_pids() == {5, 111, 112}  # khóa máy đóng ứng dụng của mọi phiên


def test_b13_switching_account_follows_the_one_in_use():
    from agent.activity import ActivityProbe

    p = ActivityProbe()
    p.report_from_tray(_tray("con", 1, False, 111, [111]))
    p.report_from_tray(_tray("con", 40, True, None, []))  # con vừa bị chuyển ra nền
    p.report_from_tray(_tray("bo", 0, False, 5, [5]))
    assert p.sample()["username"] == "bo"


def test_b13_old_sample_of_logged_off_account_is_dropped():
    from agent import activity

    p = activity.ActivityProbe()
    p.report_from_tray(_tray("bo", 0, False, 5, [5]))
    for s in p._samples.values():
        s["at"] -= activity.TRAY_SAMPLE_MAX_AGE + 1
    assert not p.tray_alive()
    p.report_from_tray(_tray("con", 3, False, 111, [111]))
    assert p.tray_alive() and p.window_pids() == {111} and list(p._samples) == ["con"]


# ---------- B14: máy vừa thức dậy không sinh khay thứ hai ----------
def _watchdog(monkeypatch, alive):
    """Chạy vòng canh khay với chuỗi kết quả tray_alive() cho sẵn, không chờ thật."""
    from agent import service, tray_identity

    launches = []
    monkeypatch.setattr(tray_identity, "launch_tray", lambda *a, **k: launches.append(1) or True)
    seq = list(alive)

    class Stopped:
        def is_set(self):
            return not seq

        def wait(self, _t):
            return False

    core = SimpleNamespace(
        stopped=Stopped(),
        probe=SimpleNamespace(tray_alive=lambda: seq.pop(0)),
        events=MagicMock(),
        logger=MagicMock(),
        _user_logged_on=lambda: True,
        _stop_no_tray=MagicMock(),
    )
    service.AgentCore._tray_watchdog(core)
    return launches, core


def test_b14_one_missed_report_after_sleep_is_not_an_alarm(monkeypatch):
    launches, core = _watchdog(monkeypatch, [True, False, True, True, False, True])
    assert launches == [] and core.events.alert.call_count == 0


def test_b14_tray_really_gone_is_relaunched_then_agent_stops(monkeypatch):
    from agent import service

    launches, core = _watchdog(monkeypatch, [False] * 10 + [True])
    assert len(launches) >= service.TRAY_RELAUNCH_ATTEMPTS
    assert core._stop_no_tray.called


def test_b14_second_tray_in_same_session_quits(monkeypatch):
    from agent import main as agent_main
    from agent import tray_identity

    monkeypatch.setattr(tray_identity, "_create_tray_mutex", lambda: False)  # đã có khay khác
    monkeypatch.setattr(tray_identity, "other_tray_pids", lambda: [4321])
    from agent import local_server, tray_ui

    monkeypatch.setattr(local_server, "token_path", lambda: SimpleNamespace(read_text=lambda: "tok"))
    ran = []
    monkeypatch.setattr(tray_ui, "TrayUI", lambda *a, **k: SimpleNamespace(run=lambda: ran.append(1) or 0))
    assert agent_main.run_tray_only() == 0 and ran == []
    # Có kẻ giữ tên mutex nhưng không có khay thật nào: vẫn phải chạy (NT1)
    monkeypatch.setattr(tray_identity, "other_tray_pids", lambda: [])
    assert agent_main.run_tray_only() == 0 and ran == [1]


def test_b14_mutex_is_exclusive_per_session(monkeypatch):
    import os

    if os.name != "nt":
        pytest.skip("chỉ Windows")
    from agent import tray_identity

    monkeypatch.setattr(tray_identity, "TRAY_MUTEX", f"Local\\OGK-Test-{os.getpid()}")
    monkeypatch.setattr(tray_identity, "_mutex_handle", None)
    assert tray_identity._create_tray_mutex() is True
    assert tray_identity._create_tray_mutex() is False


# ---------- B15: tệp khóa mã hóa đọc không được thì không ghi đè ----------
def test_b15_unreadable_key_file_is_kept(tmp_path, monkeypatch):
    from shared import secrets_store

    monkeypatch.delenv("OGK_TEST_KEY", raising=False)
    monkeypatch.setattr(secrets_store, "READ_RETRY_SECONDS", 0)
    secrets_store.clear_cache()
    bad = b"DPAPI:khong-giai-ma-duoc"
    (tmp_path / "data.key").write_bytes(bad)
    key = secrets_store.get_secret_bytes("data", "OGK_TEST_KEY", directory=tmp_path)
    kept = [p for p in tmp_path.iterdir() if p.name != "data.key"]
    assert len(key) == 32 and [p.read_bytes() for p in kept] == [bad]
    secrets_store.clear_cache()
    assert secrets_store.get_secret_bytes("data", "OGK_TEST_KEY", directory=tmp_path) == key
    secrets_store.clear_cache()


def test_b15_temporary_read_error_does_not_replace_key(tmp_path, monkeypatch):
    from shared import secrets_store

    monkeypatch.delenv("OGK_TEST_KEY", raising=False)
    monkeypatch.setattr(secrets_store, "READ_RETRY_SECONDS", 0)
    secrets_store.clear_cache()
    key = secrets_store.get_secret_bytes("data", "OGK_TEST_KEY", directory=tmp_path)
    secrets_store.clear_cache()
    real, fails = secrets_store._read_file, [1]

    def flaky(path):
        if fails:
            fails.pop()
            raise PermissionError("tệp đang bị chương trình khác giữ")
        return real(path)

    monkeypatch.setattr(secrets_store, "_read_file", flaky)
    assert secrets_store.get_secret_bytes("data", "OGK_TEST_KEY", directory=tmp_path) == key
    assert [p.name for p in tmp_path.iterdir()] == ["data.key"]
    secrets_store.clear_cache()


# ---------- B16: câu trả lời của bố mẹ tới được con dù kênh tức thời bị rớt ----------
def _notice_core(cache):
    from agent.service import AgentCore

    shown = []
    core = SimpleNamespace(cache=cache, _on_notify_received=lambda t, m: shown.append((t, m)))
    return shown, lambda notices: AgentCore._on_notices(core, notices)


def test_b16_reply_shown_once_whichever_channel_comes_first(cache):
    shown, on_notices = _notice_core(cache)
    n = {"id": 7, "title": "Phụ huynh đã phản hồi", "message": "Ừ (+15 phút)"}
    on_notices([n])  # WebSocket
    on_notices([n])  # heartbeat gửi lại vì chưa được xác nhận
    assert shown == [("Phụ huynh đã phản hồi", "Ừ (+15 phút)")]
    on_notices([{"id": 8, "title": "A", "message": "a"}, {"id": 9, "title": "B", "message": "b"}, n, "rác"])
    assert len(shown) == 2 and "2" in shown[1][0] and "a" in shown[1][1] and "b" in shown[1][1]


def test_b16_heartbeat_delivers_and_acknowledges_replies(cache):
    from agent.heartbeat import HeartbeatThread

    sent, got = [], []

    class Client:
        def heartbeat(self, **kw):
            sent.append(kw)
            return {"notices": [{"id": 7, "title": "t", "message": "m"}]}

        def get_usage_stats(self, **kw):
            return {}

        def get_audit_log(self, **kw):
            return {}

    def on_notices(items):
        got.extend(items)
        cache.add_once("seen_notices", 7)

    hb = HeartbeatThread(Client(), cache, on_notices=on_notices)
    hb.send_once_sync()
    hb.send_once_sync()
    assert got and "ack_notice_ids" not in sent[0] and sent[1]["ack_notice_ids"] == [7]


def test_b16_websocket_reply_goes_to_notice_handler():
    import asyncio

    from agent.ws_client import AgentWebSocketClient

    plain, notices = [], []
    ws = AgentWebSocketClient(on_notify=lambda t, m: plain.append(t), on_notices=notices.extend)
    asyncio.run(ws._handle_message({"type": "notify", "title": "x", "message": "y", "notice_id": 7}))
    asyncio.run(ws._handle_message({"type": "notify", "title": "z", "message": "y"}))
    assert notices == [{"id": 7, "title": "x", "message": "y"}] and plain == ["z"]


# ---------- B17: "Xóa toàn bộ dữ liệu" không cho dùng lại giới hạn riêng từ đầu ----------
def test_b17_delete_data_keeps_only_what_limits_need(cache):
    from agent.service import AgentCore

    cache.set_state("current_policy", {"app_budgets": {"game": 30}, "category_budgets": {"social": 60}})
    cache.set_state("trusted_clock", {"skew": 5})
    cache.add_usage_minutes(50)
    for app in ("game", "discord", "winword"):
        cache.add_app_seconds(app, 1800)
    cache.add_domain("a.com")
    core = SimpleNamespace(cache=cache, logger=MagicMock(), events=MagicMock())
    AgentCore._on_delete_local_data(core, "t")
    act = cache.get_today_activity()
    assert act["apps"].get("game") == 1800 and "winword" not in act["apps"] and act["domains"] == {}
    assert cache.get_usage_today() == 50 and cache.get_state("trusted_clock") == {"skew": 5}


# ---------- B18: trả DNS gốc không được thì không bỏ bản lưu ----------
class _PS:
    """PowerShell giả: `ignore` lần đặt DNS đầu tiên không có tác dụng."""

    def __init__(self, ignore):
        self.ignore, self.static, self.sets = ignore, "127.0.0.1,::1", []

    def __call__(self, script):
        import json

        if script.startswith("[Console]"):
            a = {"index": 7, "name": "Wi-Fi", "servers": self.static.split(","), "static": self.static}
            return json.dumps([{**a, "dhcp": "192.168.1.1"}])
        if "-contains '127.0.0.1'" in script:
            return "[7]" if self.static.startswith("127.") else "[]"
        self.sets.append(script)
        if self.ignore > 0:
            self.ignore -= 1
        else:
            self.static = "8.8.8.8" if "'8.8.8.8'" in script else ""
        return ""


def _dns_manager(tmp_path, ps):
    import json

    from agent.dns_setup import DnsManager

    b = tmp_path / "dns_backup.json"
    b.write_text(json.dumps({"Wi-Fi": {"index": 7, "static": ["8.8.8.8"]}}), encoding="utf-8")
    m = DnsManager(b, runner=ps)
    m.sleep = lambda s: None
    return m, b


def test_b18_restore_retries_until_dns_is_back(tmp_path):
    ps = _PS(ignore=1)
    m, backup = _dns_manager(tmp_path, ps)
    m.restore()
    assert ps.static == "8.8.8.8" and len(ps.sets) == 2 and not backup.exists()


def test_b18_backup_kept_when_dns_cannot_be_restored(tmp_path):
    ps = _PS(ignore=99)
    m, backup = _dns_manager(tmp_path, ps)
    m.restore()
    assert ps.static.startswith("127.") and backup.exists() and len(ps.sets) >= 2
    ps.ignore = 0  # lần sau (vd bộ gỡ cài) vẫn trả được đúng DNS cũ
    assert m.restore_if_needed() and ps.static == "8.8.8.8" and not backup.exists()


# ---------- B19: nhật ký xoay vòng, có ngày, xóa cùng dữ liệu ----------
def test_b19_log_rotates_has_date_and_can_be_cleared(tmp_path):
    import logging

    from agent import logs

    h = logs.file_handler(tmp_path / "agent.log")
    try:
        assert h.maxBytes == 2_000_000 and h.backupCount == 3
        h.setFormatter(logging.Formatter(logs.LOG_FORMAT, logs.DATE_FORMAT))
        h.emit(logging.LogRecord("x", logging.INFO, "f", 1, "CHẶN: youtube.com", None, None))
        text = (tmp_path / "agent.log").read_text("utf-8")
        assert "youtube.com" in text and text.startswith(datetime.now().strftime("%Y-%m-%d "))
        (tmp_path / "agent.log.1").write_text("youtube.com", "utf-8")
        logger = logging.Logger("rieng")
        logger.addHandler(h)
        logs.clear_log_files(logger)
        assert (tmp_path / "agent.log").read_text("utf-8") == "" and not (tmp_path / "agent.log.1").exists()
        h.emit(logging.LogRecord("x", logging.INFO, "f", 1, "sau", None, None))  # vẫn ghi tiếp được
        assert "sau" in (tmp_path / "agent.log").read_text("utf-8")
    finally:
        h.close()


def test_b19_delete_data_clears_log(cache, monkeypatch):
    from agent import logs
    from agent.service import AgentCore

    called = []
    monkeypatch.setattr(logs, "clear_log_files", lambda *a: called.append(1))
    core = SimpleNamespace(cache=cache, logger=MagicMock(), events=MagicMock())
    AgentCore._on_delete_local_data(core, "t")
    assert called == [1]


# ---------- B20: hai luồng ghi cùng lúc ----------
def _together(*fns):
    bar = threading.Barrier(len(fns))

    def run(fn):
        bar.wait()
        fn()

    ts = [threading.Thread(target=run, args=(f,)) for f in fns]
    [t.start() for t in ts]
    [t.join() for t in ts]


def test_b20_counters_survive_parallel_writes(cache):
    def apps():
        for _ in range(60):
            cache.add_app_seconds("game", 1)

    def domains():
        for _ in range(60):
            cache.add_domain("a.com")

    _together(apps, domains)
    st = cache.get_today_activity()
    assert (st["apps"]["game"], st["domains"]["a.com"]) == (60, 60)


def test_b20_command_runs_once_when_both_channels_deliver_it(tmp_path):
    from agent.local_cache import LocalCache
    from agent.service import AgentCore

    for i in range(15):
        got = []
        core = SimpleNamespace(
            cache=LocalCache(tmp_path / f"c{i}.db"),
            remote_lock=SimpleNamespace(request=lambda *a, got=got: got.append(1)),
            _sync_lock=lambda: None,
        )
        cmd = {"id": 1, "action": "lock_now"}
        _together(*[lambda core=core: AgentCore.handle_command(core, dict(cmd))] * 2)
        assert got == [1]


def test_b20_alert_added_while_sending_full_queue_is_not_lost(cache):
    from agent.events import MAX_PENDING_ALERTS, EventQueue

    sent, q = [], None

    class Client:
        def push_alert(self, kind, details, ts):
            sent.append(details["i"])
            if len(sent) == 1:
                q.alert("clock_tamper", {"i": 999})  # hàng chờ đang đầy

    q = EventQueue(cache, Client())
    cache.set_state(
        "pending_alerts",
        [{"type": "clock_tamper", "details": {"i": i}, "ts": "t"} for i in range(MAX_PENDING_ALERTS)],
    )
    q._flush_alerts()
    q._flush_alerts()
    assert 999 in sent and cache.get_state("pending_alerts") == []


# ---------- B21: con gõ tên ứng dụng vào mẫu "chặn nhầm" ----------
@pytest.mark.parametrize(
    ("typed", "field"),
    [("roblox.exe", "app"), ("Roblox", "app"), ("roblox.com", "domain"), ("https://a.vn/x", "domain")],
)
def test_b21_typed_subject_is_sorted_into_app_or_site(typed, field):
    from agent.service import AgentCore

    core = SimpleNamespace(client=MagicMock(), logger=MagicMock())
    core.client.create_request.return_value = {"id": 1}
    AgentCore._handle_false_block_report(core, {"subject": typed, "reason": "con cần"})
    ctx = core.client.create_request.call_args.kwargs["context"]
    assert ctx.get(field) == typed and len({"app", "domain"} & set(ctx)) == 1


# ---------- B22: bố mẹ mở khóa hết giờ thì khay không ghi "Còn 0 phút" ----------
def test_b22_tray_says_allowed_until_end_of_day():
    from agent import tray_ui

    t = tray_ui.TrayUI(client=MagicMock())
    t.icon = SimpleNamespace(title="", icon=None, notify=lambda *a: None)
    t._on_state(
        {"remaining_minutes": 0, "limit_today": 30, "usage_minutes_today": 30, "quota_override": True}
    )
    assert "tới hết hôm nay" in t.icon.title and "0 phút" not in t.icon.title
    assert t._last_color == tray_ui.BLUE


def test_b22_state_reports_quota_override(monkeypatch):
    from agent import local_server, lock_state
    from agent.service import AgentCore

    monkeypatch.setattr(local_server, "LocalServer", MagicMock())  # không mở cổng thật
    core = AgentCore()
    assert core._get_status()["quota_override"] is False
    lock_state.set_override_today(core.cache)
    assert core._get_status()["quota_override"] is True


# ---------- B23: service dừng thì khay nói rõ, không tự gỡ màn khóa ----------
def test_b23_removed_machine_is_unlocked_before_agent_stops(cache):
    """Gỡ máy đang khóa theo giờ ngủ: trong lúc chờ khay nhận tin, bộ đếm giờ không được khóa lại."""
    from agent import lock_state
    from agent.screentime import ScreenTimeCounter
    from agent.service import AgentCore

    st = ScreenTimeCounter(cache)
    st.set_policy(
        {**POLICY, "schedule": {d: "0" * 48 for d in ("mon", "tue", "wed", "thu", "fri", "sat", "sun")}}
    )
    st.check_quota(0)
    assert lock_state.is_locked(cache)
    st.start()
    seen = []
    core = AgentCore.__new__(AgentCore)
    core.cache, core.screentime, core.require_tray = cache, st, True
    core.remote_lock, core.agent_config = MagicMock(), MagicMock()
    core._notify = core._sync_lock = lambda *a: None
    core.stop = lambda: seen.append("dừng")

    def wait(_):
        if st._thread.is_alive():
            st._tick()
        seen.append(lock_state.is_locked(cache))

    core.stopped = SimpleNamespace(wait=wait)
    core._on_revoked()
    until = time.monotonic() + 8
    while "dừng" not in seen and time.monotonic() < until:
        time.sleep(0.05)
    st.stop()
    assert seen == [False, "dừng"]


def test_b1_polling_thread_survives_an_error(monkeypatch):
    from agent import activity, tray_ui

    t = tray_ui.TrayUI(client=MagicMock())
    samples = iter([OSError("không đo được cửa sổ"), {"idle_seconds": 1}])

    def sample():
        s = next(samples)
        if isinstance(s, Exception):
            raise s
        return s

    monkeypatch.setattr(activity, "local_sample", sample)
    monkeypatch.setattr(tray_ui, "ACTIVITY_SECONDS", 0)
    t.client.get = lambda path, default=None: {"remaining_minutes": 5} if path == "/state" else default
    rounds = []
    t._stop = SimpleNamespace(is_set=lambda: len(rounds) >= 2, wait=rounds.append)
    t._poll_loop()
    assert t.q.get_nowait() == ("state", {"remaining_minutes": 5})


def test_b23_tray_shows_lost_contact_and_keeps_lock_screen():
    from agent import tray_ui

    t = tray_ui.TrayUI(client=MagicMock())
    t.icon = SimpleNamespace(title="Còn 30 phút hôm nay — OGK", icon=None, notify=lambda *a: None)
    t._overlay = overlay = MagicMock()
    ok = {"remaining_minutes": 30}
    t._track_service(ok, now=100.0)
    t._track_service({}, now=110.0)
    t._track_service({}, now=125.0)
    assert [m[0] for m in list(t.q.queue)] == ["state"]  # mới mất 25 giây: chưa báo
    t._track_service({}, now=131.0)
    t._track_service({}, now=140.0)
    assert [m[0] for m in list(t.q.queue)] == ["state", "offline"]  # báo một lần
    t._handle(("offline",))
    assert "liên lạc" in t.icon.title and t._last_color == tray_ui.GREY
    assert t._overlay is overlay and not overlay.close.called
    t._track_service(ok, now=150.0)
    t._handle(("state", {"remaining_minutes": 30, "is_locked": True}))
    assert "liên lạc" not in t.icon.title and t._last_color == tray_ui.RED


# ---------- B27: ghép sai quá nhiều lần → nói đúng phải chờ bao lâu ----------
def test_b27_enroll_shows_server_wait_time():
    from agent.enroll import _server_detail

    text = _server_detail(Exception("Ghép đôi thất bại (429): Thử quá nhiều lần. Hãy thử lại sau 58 phút."))
    assert "58 phút" in text
    # server cũ không gửi `detail`: thân JSON thô không được hiện cho người dùng
    assert "{" not in _server_detail(Exception('Ghép đôi thất bại (429): {"error":"rate_limit_exceeded"}'))


# ---------- B28: các lỗi hiển thị / tính giờ nhỏ ----------
def test_b28_weekend_quota_zero_is_shown_as_zero():
    from agent.tray_ui import _fmt_minutes, weekend_minutes

    assert weekend_minutes({"weekend_max_minutes": 0, "weekday_max_minutes": 90}) == 0
    assert weekend_minutes({"weekend_max_minutes": None, "weekday_max_minutes": 90}) == 90
    assert weekend_minutes({}) == 0
    assert _fmt_minutes(0) == "0 phút"


def test_b28_schedule_turned_on_late_warns_once(cache):
    from agent.screentime import ScreenTimeCounter

    warned = []
    st = ScreenTimeCounter(cache, on_schedule_warning=lambda left, th: warned.append((left, th)))
    st.set_policy({**POLICY, "bedtime_start": "12:03", "bedtime_end": "13:00"})
    for s in range(0, 20, 5):
        st._fire_warnings(100, NOON + timedelta(seconds=s))
    assert warned == [(3, 5)]
    st._fire_warnings(100, NOON + timedelta(minutes=2))
    assert warned == [(3, 5), (1, 1)]  # ngưỡng sau vẫn được báo


def test_b28_minutes_before_midnight_stay_on_the_old_day(monkeypatch):
    from datetime import timezone

    from agent import app_controller as mod

    ev = MagicMock()
    ac = mod.AppController(ev)
    ac._day = "2026-12-22"
    ac._tracked[5] = {"name": "game", "fg_seconds": 280.0, "since": time.monotonic()}
    monkeypatch.setattr(mod.clock, "local_now", lambda: datetime(2026, 12, 23, 0, 0, 2))
    monkeypatch.setattr(mod.psutil, "process_iter", lambda *a, **k: [])
    before = datetime.now(timezone.utc)
    ac._scan_once()
    ts = ev.app_stop.call_args.kwargs["ts"]
    late = (before - ts).total_seconds()
    assert 2 < late < 10  # quy về giờ địa phương là 23:59:59 ngày 22


# ---------- B29: DNS ----------
@pytest.fixture
def dns_server():
    """Máy chủ DNS giả trên 127.0.0.1 (UDP và TCP cùng cổng)."""
    import socket

    opened = []

    def start(on_udp, on_tcp=None):
        for _ in range(20):
            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.bind(("127.0.0.1", 0))
            port = u.getsockname()[1]
            t = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                t.bind(("127.0.0.1", port))
                break
            except OSError:
                u.close()
                t.close()
        t.listen(5)
        opened.extend((u, t))

        def udp():
            while True:
                try:
                    data, addr = u.recvfrom(4096)
                except OSError:
                    return
                for r in on_udp(data):
                    u.sendto(r, addr)

        def tcp():
            while True:
                try:
                    c, _ = t.accept()
                except OSError:
                    return
                with c:
                    data = c.recv(4096)
                    if on_tcp:
                        out = on_tcp(data[2:])
                        out = len(out).to_bytes(2, "big") + out
                        c.sendall(out[:7])  # chia nhỏ: phải đọc cho đủ độ dài
                        time.sleep(0.02)
                        c.sendall(out[7:])

        threading.Thread(target=udp, daemon=True).start()
        threading.Thread(target=tcp, daemon=True).start()
        return port

    yield start
    for s in opened:
        s.close()


def _resolver(port):
    from agent.dns_proxy import FilteringResolver

    res = FilteringResolver(MagicMock(), upstream_host="127.0.0.1", upstream_port=port)
    return res


def _truncated(data):
    from dnslib import DNSRecord

    r = DNSRecord.parse(data).reply()
    r.header.tc = 1
    return [r.pack()]


def _answer(data, n=60, ip="1.2.3.4", shift=0):
    from dnslib import QTYPE, RR, A, DNSRecord

    r = DNSRecord.parse(data).reply()
    r.header.id = (r.header.id + shift) & 0xFFFF
    for _ in range(n):
        r.add_answer(RR(r.q.qname, QTYPE.A, rdata=A(ip), ttl=10))
    return r.pack()


def test_b29_truncated_answer_is_asked_again_over_tcp(dns_server):
    from dnslib import DNSRecord

    res = _resolver(dns_server(_truncated, _answer))
    q = DNSRecord.question("example.com")
    out = res.resolve(q, SimpleNamespace(protocol="tcp"))
    assert not out.header.tc and len(out.rr) == 60
    # Máy hỏi bằng UDP chỉ nhận được 512 byte: báo "bị cắt" để máy hỏi lại bằng TCP
    out = res.resolve(q, SimpleNamespace(protocol="udp"))
    assert out.header.tc and out.header.id == q.header.id and len(out.pack()) <= 512


def test_b29_truncated_answer_is_kept_when_tcp_fails(dns_server):
    from dnslib import DNSRecord

    res = _resolver(dns_server(_truncated))
    out = res.resolve(DNSRecord.question("example.com"), SimpleNamespace(protocol="tcp"))
    assert out.header.tc and out.header.rcode == 0


def test_b29_answers_with_wrong_id_or_name_are_ignored(dns_server):
    from dnslib import DNSRecord

    def forged_then_real(data):
        other = DNSRecord.question("other.com")
        other.header.id = DNSRecord.parse(data).header.id
        return [
            _answer(data, 1, "6.6.6.6", shift=1),
            _answer(other.pack(), 1, "6.6.6.7"),
            b"\x00",
            _answer(data, 1, "1.2.3.4"),
        ]

    res = _resolver(dns_server(forged_then_real))
    q = DNSRecord.question("example.com")
    out = res.resolve(q, SimpleNamespace(protocol="udp"))
    assert out.header.id == q.header.id and [str(r.rdata) for r in out.rr] == ["1.2.3.4"]


def test_b29_edns_flags_are_not_treated_as_ttl():
    from dnslib import EDNS0, DNSRecord

    from agent.dns_proxy import clamp_ttl

    r = DNSRecord.question("example.com").reply()
    r.add_ar(EDNS0(flags="do", udp_len=1232))
    before = r.ar[0].ttl
    assert clamp_ttl(r).ar[0].ttl == before
