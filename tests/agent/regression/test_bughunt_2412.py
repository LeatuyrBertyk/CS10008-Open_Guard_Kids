"""Hồi quy đợt dò lỗi lần 3 (Z1–Z18, sửa 24/12/2026), phần agent.

Mỗi mục có test cho lỗi, và test giữ đúng đề bài ở những chỗ cách sửa dễ chạm
tới yêu cầu (quota không tăng, khóa trong 5 giây, không lưu URL đầy đủ...).
"""

import json
import logging
import sys
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import clock, lock_state
from agent.local_cache import LocalCache
from agent.screentime import ScreenTimeCounter

DAY = 86400


@pytest.fixture(autouse=True)
def _clean_clock():
    clock.reset()
    yield
    clock.reset()


class PcClock:
    """Đồng hồ giả cho agent.clock: `wall` = Windows lệch bao nhiêu giây, `passed` = số
    giây trôi qua thật (đồng hồ đơn điệu cũng chạy)."""

    def __init__(self, wall=0.0):
        self.wall, self.passed = wall, 0.0

    def time(self):
        return time.time() + self.passed + self.wall

    def monotonic(self):
        return time.monotonic() + self.passed

    def server_iso(self):
        return datetime.utcfromtimestamp(time.time() + self.passed).isoformat()

    def day(self, plus=0):
        return (datetime.utcfromtimestamp(time.time() + self.passed + plus * DAY + 7 * 3600)).strftime(
            "%Y-%m-%d"
        )


@pytest.fixture
def pc(monkeypatch):
    c = PcClock()
    monkeypatch.setattr(clock, "time", c)
    monkeypatch.setattr(clock, "_os_offset_minutes", lambda: 420)
    return c


def _cache(tmp_path, name="c.db"):
    return LocalCache(db_path=tmp_path / name)


# ==========================================
# Z1: đồng hồ Windows sai rồi được chỉnh đúng
# ==========================================
def test_z1_windows_fixing_its_clock_does_not_move_the_day(tmp_path, pc):
    cache = _cache(tmp_path)
    pc.wall = -3 * DAY
    clock.configure(cache)
    clock.on_server_time(pc.server_iso(), 420)
    cache.add_usage_minutes(60)
    pc.wall = 0  # Windows tự đồng bộ giờ, trước nhịp heartbeat kế tiếp
    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 60)
    for d in (1, 2):  # các ngày sau đếm lại từ 0
        pc.passed = d * DAY
        assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 0)
        cache.add_usage_minutes(60)


def test_z1_clock_change_is_still_reported(tmp_path, pc):
    """F1: chỉnh đồng hồ phải bị ghi nhận, dù giờ tin cậy không còn nhảy theo."""
    clock.configure(_cache(tmp_path))
    jumps = []
    clock.on_server_time(pc.server_iso(), 420, on_jump=jumps.append)
    assert not jumps
    pc.wall = 2 * 3600
    clock.on_server_time(pc.server_iso(), 420, on_jump=jumps.append)
    assert len(jumps) == 1 and abs(jumps[0] + 2 * 3600) < 10


def test_z1_pull_back_gives_no_extra_quota(tmp_path, pc):
    """Bộ đếm đã nhảy sang ngày tương lai lúc chưa có giờ server: kéo về hôm nay thì
    60 phút đã dùng phải còn nguyên, cộng thêm phần đếm dưới ngày sai."""
    cache = _cache(tmp_path)
    clock.configure(cache)
    cache.add_usage_minutes(60)
    cache.add_app_seconds("game", 600)
    pc.wall = 3 * DAY
    assert cache.get_usage_today() == 0  # chưa có giờ server nên chưa biết ngày này sai
    cache.add_usage_minutes(5)
    cache.add_app_seconds("game", 60)
    clock.on_server_time(pc.server_iso(), 420)
    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 65)
    act = cache.get_today_activity()
    assert (act["date"], act["apps"]) == (pc.day(), {"game": 660})
    assert cache.get_unsent_usage_days() == []
    pc.passed = DAY
    assert cache.get_usage_today() == 0 and cache.get_today_activity()["apps"] == {}


def test_z1_heartbeat_pulls_back_before_dropping_sent_days(tmp_path, pc):
    from agent.heartbeat import HeartbeatThread

    cache = _cache(tmp_path)
    clock.configure(cache)
    cache.add_usage_minutes(60)
    pc.wall = 3 * DAY
    sent = []

    class Client:
        def heartbeat(self, **kw):
            sent.append(kw)
            return {"server_time": pc.server_iso(), "tz_offset_minutes": 420}

        def get_usage_stats(self, days=7):
            return {"error": "x"}

        def get_audit_log(self, page=1, page_size=20):
            return {"error": "x"}

    hb = HeartbeatThread(client=Client(), cache=cache, current_policy=lambda: {})
    hb._send_once()
    assert sent[0]["usage_history"] == [{"date": pc.day(), "minutes": 60}]
    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 60)


def test_z1_restart_offline_after_windows_was_corrected(tmp_path, pc):
    cache = _cache(tmp_path)
    pc.wall = -3 * DAY
    clock.configure(cache)
    clock.on_server_time(pc.server_iso(), 420)
    cache.add_usage_minutes(10)
    clock.reset()
    pc.wall, pc.passed = 0, 60  # bật lại máy, máy của bố mẹ đang tắt
    clock.configure(cache)
    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 10)


@pytest.mark.parametrize("wall", [-3 * DAY, 3 * DAY, -3600])
def test_z1_restart_offline_keeps_offset_when_clock_is_still_wrong(tmp_path, pc, wall):
    cache = _cache(tmp_path)
    pc.wall = wall
    clock.configure(cache)
    clock.on_server_time(pc.server_iso(), 420)
    clock.reset()
    pc.passed = 600
    clock.configure(cache)
    assert not clock.synced() and clock.today_str() == pc.day()


def test_z1_stuck_counter_recovers_after_pairing_again(tmp_path, pc):
    cache = _cache(tmp_path)
    clock.configure(cache)
    cache.set_state("usage_today", {"date": pc.day(plus=30), "minutes": 60})
    cache.reset_for_new_pairing()
    clock.on_server_time(pc.server_iso(), 420)
    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 60)  # hôm nay không được thêm giờ
    pc.passed = DAY
    assert cache.get_usage_today() == 0


def test_z1_pairing_again_during_a_false_day_keeps_todays_minutes(tmp_path, pc, monkeypatch):
    """Đồng hồ Windows đi trước một ngày rồi ghép lại máy: 50 phút hôm nay đã bị cất vào
    hàng chờ, không được mất khi hàng chờ bị bỏ (nếu mất thì con có thêm giờ)."""
    from agent import config as agent_config
    from agent import enroll

    cache = _cache(tmp_path)
    clock.configure(cache)
    cache.add_usage_minutes(50)
    cache.add_app_seconds("game.exe", 1200)
    pc.wall = DAY  # chưa có giờ server
    cache.add_usage_minutes(5)
    cache.add_app_seconds("game.exe", 60)
    assert cache.get_usage_today() == 5

    creds = {"policy_signing_key": "cu"}

    class Client:
        base_url, cert_pin = "https://10.0.0.2:8000", ""

        def enroll(self, code):
            creds["policy_signing_key"] = "moi"
            return {"device_id": 1, "policy": {}, "server_time": pc.server_iso(), "tz_offset_minutes": 420}

    monkeypatch.setattr(agent_config, "load_credentials", lambda: dict(creds))
    monkeypatch.setattr(enroll, "check_server", lambda *a, **k: Client())
    monkeypatch.setattr("agent.local_cache.LocalCache", lambda *a, **k: cache)
    enroll.enroll_device("ABCD2345", "https://10.0.0.2:8000")

    assert (cache.get_usage_date(), cache.get_usage_today()) == (pc.day(), 55)
    assert cache.get_today_activity()["apps"]["game.exe"] == 1260
    assert cache.get_unsent_usage_days() == []


def test_z1_rollback_without_server_keeps_the_day(tmp_path, pc):
    """Con lùi đồng hồ lúc mất mạng: vẫn giữ ngày đã lưu như trước (spec F1)."""
    cache = _cache(tmp_path)
    clock.configure(cache)
    cache.add_usage_minutes(40)
    today = pc.day()
    pc.wall = -DAY
    assert (cache.get_usage_date(), cache.get_usage_today()) == (today, 40)


# ==========================================
# Z15: việc đo thời gian không theo đồng hồ Windows
# ==========================================
def test_z15_wrong_windows_clock_is_not_seven_days_offline(tmp_path, pc):
    from agent.heartbeat import HeartbeatThread

    cache = _cache(tmp_path)
    clock.configure(cache)
    clock.on_server_time(pc.server_iso(), 420)
    cache.set_state("last_heartbeat_success_at", clock.utc_now().isoformat())
    closed = []
    hb = HeartbeatThread.__new__(HeartbeatThread)
    hb.cache, hb.on_offline_fail_closed = cache, lambda: closed.append(1)
    pc.wall, pc.passed = 10 * DAY, 120
    hb._check_offline_fail_closed()
    assert not closed
    pc.wall, pc.passed = 0, 7 * DAY + 60  # đủ 7 ngày thật thì vẫn khóa (§2.3)
    hb._check_offline_fail_closed()
    assert closed


def test_z15_old_tray_sample_expires_when_clock_goes_back(monkeypatch):
    from agent import activity

    now = SimpleNamespace(wall=1000000.0, mono=500.0)
    monkeypatch.setattr(activity, "time", SimpleNamespace(time=lambda: now.wall, monotonic=lambda: now.mono))
    probe = activity.ActivityProbe()
    probe.report_from_tray({"username": "bo", "idle_seconds": 0, "session_locked": False})
    now.wall -= 3 * 3600
    now.mono += 600
    probe.report_from_tray({"username": "con", "idle_seconds": 1200, "session_locked": False})
    assert probe.sample()["username"] == "con"


# ==========================================
# Z2: thư mục trong C:\Windows mà tài khoản thường ghi được
# ==========================================
WIN = r"C:\Windows"
WRITABLE = [WIN + r"\Tasks", WIN + r"\tracing", WIN + r"\Temp\x", WIN + r"\System32\spool\drivers\color"]


@pytest.fixture
def _windir(monkeypatch):
    monkeypatch.setenv("SystemRoot", WIN)


@pytest.mark.parametrize("folder", WRITABLE)
def test_z2_user_writable_windows_folders_are_not_trusted(_windir, folder):
    from shared.allowlist import is_process_allowed, is_windows_component

    assert not is_process_allowed("explorer.exe", folder + r"\explorer.exe")
    assert not is_windows_component("game.exe", folder + r"\game.exe")


@pytest.mark.parametrize(
    "name, path",
    [
        ("explorer.exe", WIN + r"\explorer.exe"),
        ("osk.exe", WIN + r"\System32\osk.exe"),  # bàn phím ảo
        ("narrator.exe", WIN + r"\System32\Narrator.exe"),
        ("magnify.exe", WIN + r"\System32\Magnify.exe"),
        ("taskhostw.exe", WIN + r"\System32\taskhostw.exe"),  # cùng chữ đầu với thư mục Tasks
    ],
)
def test_z2_accessibility_and_windows_tools_stay_trusted(_windir, name, path):
    """NT6: siết thư mục không được chạm tới công cụ trợ năng và thành phần Windows."""
    from shared.allowlist import is_process_allowed, is_windows_component

    assert is_process_allowed(name, path)
    assert is_windows_component(name, path)


def test_z2_lock_closes_game_hidden_in_windows_folder(_windir):
    from agent.app_controller import AppController

    exe = WIN + r"\System32\spool\drivers\color\game.exe"
    assert AppController.soft_target("game.exe", 1, exe, {1})
    assert not AppController.soft_target("shellhost.exe", 1, WIN + r"\System32\ShellHost.exe", {1})


# ==========================================
# Z3, Z5: bố mẹ cho thêm giờ lúc máy khóa theo lịch / giờ ngủ
# ==========================================
NIGHT = {
    "weekday_max_minutes": 600,
    "weekend_max_minutes": 600,
    "bedtime_start": "21:00",
    "bedtime_end": "06:00",
}


class Night:
    """Agent thật ở phần khóa: nhận lệnh như qua WebSocket, đếm giờ theo `at`."""

    def __init__(self, tmp_path, monkeypatch, at, policy=NIGHT):
        from agent.remote_lock import RemoteLockCountdown
        from agent.service import AgentCore

        self.at = at
        monkeypatch.setattr(clock, "local_now", lambda: self.at)
        self.cache = _cache(tmp_path)
        self.cache.set_state("current_policy", policy)
        self.warned = []
        self.st = ScreenTimeCounter(self.cache, on_schedule_warning=lambda rem, th: self.warned.append(rem))
        self.st.set_policy(policy)
        c = self.core = AgentCore.__new__(AgentCore)
        c.logger, c.cache, c._policy = logging.getLogger("test"), self.cache, policy
        for name in ("app_controller", "heartbeat", "events", "dns_proxy"):
            setattr(c, name, MagicMock())
        c.screentime = self.st
        c.remote_lock = RemoteLockCountdown(self.cache, on_locked=lambda by: None)
        self._id = 0
        self.tick()

    def tick(self, **later):
        self.at += timedelta(**later)
        self.st.check_quota(0)
        return lock_state.reasons(self.cache)

    def add_time(self, minutes, age=0, **extra):
        self._id += 1
        self.core.handle_command(
            {
                "id": self._id,
                "action": "add_time",
                "by": "bo",
                "minutes": minutes,
                "age_seconds": age,
                **extra,
            }
        )

    def notes(self):
        return [f"{n['title']}: {n['message']}" for n in self.cache.get_state("recent_notices") or []]


def test_z3_extra_time_opens_exactly_that_long_then_locks_again(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 22, 0, 0))
    assert lock_state.reasons(n.cache) == ["schedule"]
    n.add_time(30, via_request=7)
    assert not lock_state.is_locked(n.cache)  # mở ngay, không đợi nhịp đếm giờ
    assert n.notes() == [
        "Bố mẹ cho con dùng máy thêm: Máy mở tới 22:30 rồi khóa lại, con lưu bài trước giờ đó nhé."
    ]
    seen = {}
    for sec in range(5, 31 * 60, 5):
        before = len(n.warned)
        locked = bool(n.tick(seconds=5))
        if len(n.warned) > before:
            seen[n.warned[-1]] = sec
        assert locked == (sec >= 30 * 60), sec  # khóa lại đúng mốc, trong một nhịp 5 giây
    assert n.warned == [10, 5, 1]  # F1: báo trước như giờ khóa thường
    assert (seen[10], seen[5], seen[1]) == (20 * 60, 25 * 60, 29 * 60)


def test_z3_second_grant_is_added_to_the_first(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 22, 0))
    n.add_time(15)
    n.tick(minutes=10)
    n.add_time(15)
    assert lock_state.schedule_override_until(n.cache) == datetime(2026, 12, 23, 22, 30)


def test_z3_never_opens_past_the_blocked_period(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 5, 50, 30))
    n.add_time(60)
    assert lock_state.schedule_override_until(n.cache) == datetime(2026, 12, 23, 6, 0)
    assert n.notes() == ["Bố mẹ cho con dùng máy thêm: Máy mở tới 06:00."]


def test_z3_old_command_does_not_open_the_machine_later(tmp_path, monkeypatch):
    """Lệnh bấm lúc 20:00 nằm chờ vì máy tắt, máy bật lại 22:00: không tự mở giờ ngủ."""
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 22, 0))
    n.add_time(15, age=2 * 3600)
    assert lock_state.reasons(n.cache) == ["schedule"]


def test_z3_daytime_grant_does_not_touch_tonights_bedtime(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 15, 0))
    n.add_time(15)
    assert lock_state.schedule_override_until(n.cache) is None
    assert n.notes() == ["Được cộng thêm giờ: Phụ huynh 'bo' cộng thêm 15 phút cho hôm nay."]
    assert n.tick(hours=6) == ["schedule"]


def test_z3_grant_keeps_a_remote_lock(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 22, 0))
    lock_state.add(n.cache, lock_state.REMOTE)
    n.add_time(15)
    assert lock_state.reasons(n.cache) == ["remote"]


def test_f1_schedule_still_locks_within_five_seconds(tmp_path, monkeypatch):
    """Z5 chỉ đổi câu chữ: đúng giờ là khóa, không có 60 giây ân hạn cộng thêm."""
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 20, 59, 58))
    assert lock_state.reasons(n.cache) == []
    assert n.tick(seconds=5) == ["schedule"]


# ==========================================
# Z5, Z6, Z12, Z18: khay
# ==========================================
@pytest.fixture(scope="module")
def root():
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho Tk")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def tray(root):
    from agent import tray_ui

    ui = tray_ui.TrayUI(client=MagicMock())
    ui.root, ui.icon, ui._last_toast = root, MagicMock(), -1e9
    ui.notes = []
    ui.client.get = lambda path, default=None, **k: {"items": ui.notes}
    yield ui
    for win in root.winfo_children():
        win.destroy()


def _walk(w):
    for c in w.winfo_children():
        yield c
        yield from _walk(c)


def _texts(win):
    return [str(c.cget("text")) for c in _walk(win) if "text" in c.keys()]


def _entries(win):
    return [c for c in _walk(win) if c.winfo_class() == "Entry"]


def _press(win, text):
    next(c for c in _walk(win) if c.winfo_class() == "Button" and c.cget("text") == text).invoke()


@pytest.fixture
def taskbar(monkeypatch):
    """Biểu tượng pystray thật, thanh tác vụ giả: từ chối `refusals` lần đầu, rồi mới nhận."""
    if sys.platform != "win32":
        pytest.skip("thanh tác vụ Windows")
    from pystray._util import win32

    from agent import tray_ui

    bar = SimpleNamespace(held=set(), refusals=3, present=True)

    def shell_notify_icon(code, data):
        if code == win32.NIM_ADD:
            if bar.refusals > 0:
                bar.refusals -= 1
                return 0
            bar.held.add(data.hID)
        elif code == win32.NIM_DELETE:
            bar.held.discard(data.hID)
        return int(data.hID in bar.held)

    monkeypatch.setattr(win32, "Shell_NotifyIcon", shell_notify_icon)
    monkeypatch.setattr(tray_ui, "_has_taskbar", lambda: bar.present)
    monkeypatch.setattr(tray_ui, "ICON_CHECK_SECONDS", 0.01)
    monkeypatch.setattr(tray_ui, "ICON_GIVE_UP_SECONDS", 0.5)
    ui = bar.ui = tray_ui.TrayUI(client=MagicMock())
    ui._show_startup_notification = MagicMock()
    ui.icon = tray_ui.pystray.Icon("ogk_test", tray_ui.create_icon_image(tray_ui.BLUE), "OGK")
    ui.icon.run_detached()
    ui.icon._setup_thread.join(5)
    assert ui.icon.visible and not bar.held  # pystray vẫn nói đang hiện
    bar.keeper = threading.Thread(target=ui._keep_icon_loop, daemon=True)
    yield bar
    ui._stop.set()
    bar.keeper.join(5)
    ui.icon.stop()


def _wait(cond, seconds=5):
    end = time.monotonic() + seconds
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


def test_z18_icon_refused_at_logon_is_added_again(taskbar):
    taskbar.keeper.start()
    assert _wait(lambda: taskbar.ui._show_startup_notification.called)  # lần đầu mất theo biểu tượng
    assert taskbar.held and not taskbar.ui.client.post.called


def test_z18_agent_stops_when_the_icon_cannot_be_shown(taskbar):
    """F5: không hiện được thì phải dừng. Explorer bị tắt thì không tính, kẻo thành cách thoát."""
    taskbar.refusals, taskbar.present = 10**9, False
    taskbar.keeper.start()
    time.sleep(1)
    assert not taskbar.ui.client.post.called
    taskbar.present = True
    assert _wait(taskbar.ui._stop.is_set)
    path, body = taskbar.ui.client.post.call_args.args
    assert path == "/tray-status" and body["available"] is False


def test_z5_schedule_warning_says_when_it_locks(tray):
    tray._show_warning({"kind": "schedule", "remaining_minutes": 5, "message": "", "lock_at": "21:00"})
    text = " ".join(_texts(tray._dialogs["warning"]))
    assert "Đúng 21:00 máy khóa ngay" in text and "60 giây" not in text
    tray._show_warning({"kind": "quota", "remaining_minutes": 5, "message": ""})
    assert "60 giây" in " ".join(_texts(tray._dialogs["warning"]))  # hết hạn mức: vẫn có ân hạn


def test_z5_warning_carries_the_lock_time(tmp_path, monkeypatch):
    n = Night(tmp_path, monkeypatch, datetime(2026, 12, 23, 20, 50, 3))
    n.core._on_warning("schedule", 10)
    assert n.cache.get_state("quota_warning")["lock_at"] == "21:00"


def test_z6_parents_message_is_not_replaced_when_unlocking(tray):
    tray._overlay, tray._seen_notices = MagicMock(), set()
    note = {"id": 5, "title": "Máy đã được mở khóa", "message": "làm nốt bài nhé"}
    tray._on_state({"is_locked": False, "remaining_minutes": 60, "recent_notices": [note]})
    tray._on_state({"is_locked": False, "remaining_minutes": 60, "recent_notices": [note]})
    assert [c.args[0] for c in tray.icon.notify.call_args_list] == ["làm nốt bài nhé"]


def test_z6_plain_unlock_still_says_something(tray):
    tray._overlay, tray._seen_notices = MagicMock(), set()
    tray._on_state({"is_locked": False, "remaining_minutes": 60, "recent_notices": []})
    assert [c.args[0] for c in tray.icon.notify.call_args_list] == ["Máy đã mở khóa. Chúc con dùng máy vui!"]


def _note(minutes_ago=1, **kw):
    ts = (datetime.now() - timedelta(minutes=minutes_ago)).isoformat(timespec="seconds")
    return {
        "id": 1,
        "type": "app_blocked",
        "subject": "notepad",
        "reason": "trong danh sách",
        "timestamp": ts,
        **kw,
    }


@pytest.mark.parametrize(
    "note, filled",
    [
        (_note(), "notepad"),
        (_note(minutes_ago=11), ""),  # lần chặn cũ
        (_note(budget_app="notepad"), ""),  # hết giờ riêng, không phải bị chặn nhầm
        (_note(timestamp="hỏng"), ""),
    ],
)
def test_z12_only_a_fresh_real_block_is_prefilled(tray, note, filled):
    tray.notes = [note]
    tray._ask_false_block(None)
    assert _entries(tray._dialogs["ask"])[0].get() == filled


def test_z12_edited_name_is_judged_again(tray):
    tray._send_async = MagicMock()
    tray._ask_false_block(_note())
    win = tray._dialogs["ask"]
    subject, reason = _entries(win)
    reason.insert(0, "con cần")
    _press(win, "Gửi bố mẹ")
    assert tray._send_async.call_args.args[3]["kind"] == "app_blocked"
    subject.delete(0, "end")
    subject.insert(0, "https://www.youtube.com/watch?v=abc")
    _press(win, "Gửi bố mẹ")
    body = tray._send_async.call_args.args[3]
    assert (body["kind"], body["block_reason"]) == (None, None)

    from agent.service import AgentCore

    core = AgentCore.__new__(AgentCore)
    core.client, core.logger = MagicMock(), logging.getLogger("test")
    core._handle_false_block_report(body)
    assert "app" not in core.client.create_request.call_args.kwargs["context"]  # NT2: là trang web


# ==========================================
# Z11: giờ được dùng lại
# ==========================================
def test_z11_back_time_accounts_for_bedtime_and_next_day():
    from shared.schedule import is_time_allowed

    wed = "1" * 38 + "0" * 6 + "1" * 4  # chặn 19:00–22:00, rồi tới giờ ngủ 22:00–06:00
    pol = {"schedule": {"wed": wed}, "bedtime_start": "22:00", "bedtime_end": "06:00"}
    ok, why = is_time_allowed(pol, datetime(2026, 12, 23, 20, 0))
    assert not ok and "Được dùng lại lúc 06:00 ngày 24/12." in why
    ok, why = is_time_allowed({"schedule": {"wed": wed}}, datetime(2026, 12, 23, 20, 0))
    assert not ok and why.endswith("Được dùng lại lúc 22:00.")
    ok, why = is_time_allowed(
        {"schedule": {d: "0" * 48 for d in ("wed", "thu")}}, datetime(2026, 12, 23, 9, 0)
    )
    assert not ok and "24 giờ tới" in why


# ==========================================
# Z16, Z17: DNS
# ==========================================
def _resolve(up, qtype="A"):
    from dnslib import DNSRecord

    from agent.dns_proxy import FilteringResolver

    r = FilteringResolver(event_queue=None)
    r.update_policy([], safesearch=True)
    r._query_upstream = up
    return r.resolve(DNSRecord.question("www.google.com", qtype), SimpleNamespace(protocol="udp"))


def test_z16_safesearch_reports_failure_when_upstream_is_down():
    from dnslib import RCODE

    rep = _resolve(lambda q: None)
    assert rep.header.rcode == RCODE.SERVFAIL and not rep.rr


def test_z16_safesearch_answer_is_unchanged_when_upstream_works():
    """F2: nslookup vẫn phải thấy forcesafesearch.google.com, kể cả khi không có IPv6."""
    from dnslib import QTYPE, RCODE, RR, A

    def up(q):
        rep = q.reply()
        if q.q.qtype == QTYPE.A:
            rep.add_answer(RR(q.q.qname, QTYPE.A, rdata=A("216.239.38.120"), ttl=300))
        return rep

    a, aaaa = _resolve(up), _resolve(up, "AAAA")
    assert a.header.rcode == aaaa.header.rcode == RCODE.NOERROR
    assert [str(rr.rdata) for rr in a.rr] == ["forcesafesearch.google.com.", "216.239.38.120"]
    assert [str(rr.rdata) for rr in aaaa.rr] == ["forcesafesearch.google.com."]


def test_z17_backup_follows_a_new_static_dns(tmp_path):
    from agent import dns_setup

    m = dns_setup.DnsManager(backup_path=tmp_path / "dns.json", runner=lambda script: "[]")
    card = {"name": "Ethernet", "index": 5, "servers": ["1.1.1.1"], "static": ["1.1.1.1"], "dhcp": []}
    m.adapters = lambda: [dict(card)]

    def saved():
        return json.loads((tmp_path / "dns.json").read_text(encoding="utf-8"))["Ethernet"]["static"]

    m.apply()
    assert saved() == ["1.1.1.1"]
    for static, want in (
        (["127.0.0.1", "::1"], ["1.1.1.1"]),  # OGK đang lọc: giữ bản lưu
        (["8.8.4.4"], ["8.8.4.4"]),  # người quản trị đổi DNS
        (["127.0.0.1", "8.8.8.8"], ["8.8.4.4"]),
        ([], ["8.8.4.4"]),  # về DHCP: có thể do chính OGK, không đụng bản lưu
    ):
        card.update(static=static, servers=static)
        m.apply()
        assert saved() == want, static
