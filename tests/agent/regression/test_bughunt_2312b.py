"""Đợt dò lỗi lần 2 ngày 23/12 (mã E… trong PLAN_DoLoi_SuaLoi_2312b.md), phía agent.
Các test này KHÔNG ĐẠT trên bản build 23/12 08:14 (trừ hai test giữ hành vi vốn đúng: test_e4_successful…, test_e7_unlock_pressed…).

Chỉ dùng thư mục tạm và cổng ngẫu nhiên trên 127.0.0.1: không đụng dữ liệu, DNS, registry,
service hay tiến trình thật.
"""

import json
import logging
import socket
import sys
import threading
import time
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import lock_state

POLICY = {"weekday_max_minutes": 30, "weekend_max_minutes": 30, "max_minutes_per_day": 30, "schedule": {}}
NOON = datetime(2026, 12, 23, 12, 0)  # thứ Tư


@pytest.fixture(autouse=True)
def _agent_data(monkeypatch, tmp_path):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path / "agent-data"))
    from agent import clock

    clock.reset()
    yield
    clock.reset()


@pytest.fixture
def cache(tmp_path):
    from agent.local_cache import LocalCache

    return LocalCache(tmp_path / "cache.db")


def _core(cache, **parts):
    """AgentCore không chạy __init__ (không mở cổng), chỉ có phần cần thử."""
    from agent.remote_lock import RemoteLockCountdown
    from agent.service import AgentCore

    c = AgentCore.__new__(AgentCore)
    c.logger = logging.getLogger("test")
    c.cache = cache
    c.stopped, c._ws_stop, c._ws_wake = threading.Event(), threading.Event(), threading.Event()
    c._stop_lock, c._dns_lock = threading.Lock(), threading.Lock()
    c._dns_released, c.dns_manager = False, None
    c.manage_dns = c.require_tray = False
    c._policy, c.ws_client = {}, None
    parts_of_agent = ("app_controller", "screentime", "heartbeat", "events", "dns_proxy", "local_server")
    for name in (*parts_of_agent, "net_watch"):
        setattr(c, name, MagicMock())
    c.remote_lock = RemoteLockCountdown(cache, on_locked=c._on_remote_locked)
    for k, v in parts.items():
        setattr(c, k, v)
    return c


def _notes(cache):
    return [n["title"] for n in cache.get_state("recent_notices") or []]


def _wait_for(cond, timeout=5):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        time.sleep(0.02)
    return cond()


# ---------- E1: dừng agent khi máy bố mẹ tắt ----------
def test_e1_dns_is_given_back_before_waiting_for_the_network(cache):
    steps = []
    core = _core(cache, manage_dns=True)
    core.dns_manager = SimpleNamespace(restore=lambda: steps.append("trả DNS"))
    core.events.flush_now.side_effect = lambda *a: steps.append(("gửi nốt", a))
    core.dns_proxy.stop.side_effect = lambda: steps.append("tắt proxy")
    core.stop()
    assert [s if isinstance(s, str) else s[0] for s in steps] == ["trả DNS", "gửi nốt", "tắt proxy"]
    (limit,) = steps[1][1]  # có giới hạn thời gian
    assert 0 < limit <= 10


def test_e1_last_flush_gives_up_and_keeps_the_events(cache):
    from agent.events import EventQueue

    release = threading.Event()
    client = SimpleNamespace(push_events=lambda batch: release.wait(20), push_alert=lambda *a: None)
    q = EventQueue(cache, client)
    q.app_stop("notepad", 60)
    t0 = time.monotonic()
    q.flush_now(0.3)
    took, left = time.monotonic() - t0, cache.count_pending()
    release.set()
    assert took < 5 and left == 1  # chưa gửi được thì còn trong cache cho lần chạy sau


def test_e1_no_tray_unlocks_without_waiting_for_the_network(cache):
    steps = []
    core = _core(cache)
    core.app_controller.set_locked.side_effect = lambda v, *a: steps.append("mở khóa")
    core.events.flush_now.side_effect = lambda *a: steps.append("gửi nốt")
    core._stop_no_tray("thử")
    assert steps[0] == "mở khóa" and core.events.alert.called


def test_e1_dns_guard_never_turns_filter_back_on_while_stopping(cache):
    """Bộ gỡ trả DNS trong lúc service đang dừng: vòng canh DNS không được đặt lại 127.0.0.1."""
    core = _core(cache, manage_dns=True)
    core.dns_manager = MagicMock()
    busy = core._dns_lock
    busy.acquire()  # vòng canh DNS đang bận chạy PowerShell
    t = threading.Thread(target=core._release_dns)
    t.start()
    flagged = _wait_for(lambda: core._dns_released, 2)
    busy.release()
    t.join(5)
    assert flagged


def test_e1_two_callers_stop_only_once(cache):
    """SvcStop và vòng chính của service cùng gọi stop(): người sau chờ người trước xong."""
    core = _core(cache)
    core.events.flush_now.side_effect = lambda *a: time.sleep(0.3)
    ts = [threading.Thread(target=core.stop) for _ in range(2)]
    [t.start() for t in ts]
    [t.join(10) for t in ts]
    assert core.events.flush_now.call_count == 1 and core.stopped.is_set()


def test_e1_restart_waits_until_the_old_service_has_stopped(monkeypatch):
    from agent import installer

    seen = {}

    def stop(timeout=installer.stop_service.__defaults__[0]):
        seen["timeout"] = timeout
        return True

    monkeypatch.setattr(installer, "stop_service", stop)
    monkeypatch.setattr(installer, "start_service", lambda *a, **k: True)
    assert installer.restart_service() is True
    assert seen["timeout"] >= 60


def test_e1_cleanup_of_a_hung_service_restores_dns_after_killing_it(monkeypatch):
    from agent import browser_policy, dns_setup, installer

    steps = []
    fake_dns = SimpleNamespace(restore_if_needed=lambda: steps.append("trả DNS"))
    monkeypatch.setattr(dns_setup, "DnsManager", lambda *a, **k: fake_dns)
    monkeypatch.setattr(browser_policy, "remove", lambda *a, **k: None)
    monkeypatch.setattr(browser_policy, "pending_restore", lambda *a, **k: [])
    monkeypatch.setattr(installer, "stop_service", lambda *a, **k: False)
    monkeypatch.setattr(installer, "delete_service", lambda: steps.append("xóa đăng ký"))
    proc = SimpleNamespace(kill=lambda: steps.append("tắt tiến trình"))
    monkeypatch.setattr(installer, "other_agent_processes", lambda: [proc])
    assert installer.cleanup() == 1
    assert steps[:3] == ["xóa đăng ký", "tắt tiến trình", "trả DNS"]
    assert steps.count("xóa đăng ký") == 1


# ---------- E2: cổng 53 bị chương trình khác giữ ----------
def test_e2_port_53_busy_gives_dns_back_then_tries_again(cache, monkeypatch):
    from agent import browser_policy, dns_setup, service

    calls = []

    class FakeDns:
        upstreams = ["192.168.1.1"]

        def restore_if_needed(self):
            calls.append("trả DNS")
            return True

        def apply(self):
            calls.append("bật lọc")
            return "192.168.1.1"

        def restore(self):
            calls.append("dừng")

    class Proxy:
        """Mở được cổng ở lần thử thứ 3 (chương trình kia đã tắt)."""

        def __init__(self):
            self.servers, self.tries, self.resolver = [], 0, MagicMock()

        def start(self):
            self.tries += 1
            if self.tries >= 3:
                self.servers = ["udp"]

        def set_locked(self, *a):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(dns_setup, "DnsManager", FakeDns)
    monkeypatch.setattr(browser_policy, "apply", lambda *a, **k: None)
    monkeypatch.setattr(browser_policy, "remove", lambda *a, **k: None)
    monkeypatch.setattr(service, "DNS_GUARD_SECONDS", 0.05)
    core = _core(cache, manage_dns=True, dns_proxy=Proxy())
    core.start()
    ok = _wait_for(lambda: "bật lọc" in calls)
    core.stop()
    assert ok and calls[0] == "trả DNS"


def test_e2_proxy_without_ipv4_udp_counts_as_not_running():
    from agent.dns_proxy import DNSProxy

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as other:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            other.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        other.bind(("127.0.0.1", 0))
        proxy = DNSProxy(MagicMock())
        proxy.start(port=other.getsockname()[1])
        servers = list(proxy.servers)
        proxy.stop()
    assert servers == []


# ---------- E3: agent lỗi thì service phải tự chạy lại ----------
@pytest.mark.skipif(sys.platform != "win32", reason="cần pywin32")
def test_e3_crash_reaches_the_service_manager_and_dns_is_given_back(monkeypatch):
    from agent import config as agent_config
    from agent import dns_setup, service

    restored = []

    def boom(*a, **k):
        raise OSError("cổng 9999 đang bị dùng")

    monkeypatch.setattr(service, "AgentCore", boom)
    monkeypatch.setattr(service, "servicemanager", MagicMock())
    monkeypatch.setattr(agent_config, "is_enrolled", lambda: True)
    fake_dns = SimpleNamespace(restore_if_needed=lambda: restored.append(1))
    monkeypatch.setattr(dns_setup, "DnsManager", lambda *a, **k: fake_dns)
    svc = service.OGKAgentService.__new__(service.OGKAgentService)
    svc.core, svc.stop_event = None, service.win32event.CreateEvent(None, 0, 0, None)
    with pytest.raises(OSError):  # nuốt lỗi = SCM coi là dừng bình thường, không chạy lại
        svc.SvcDoRun()
    assert restored


def test_e3_service_is_registered_to_restart_on_error_exit(monkeypatch):
    from agent import installer

    w = MagicMock()
    w.SERVICE_CONFIG_FAILURE_ACTIONS_FLAG = "flag"
    monkeypatch.setitem(sys.modules, "win32service", w)
    installer.register_service('"C:\\OGK.exe" --service')
    assert any(c.args[1:] == ("flag", True) for c in w.ChangeServiceConfig2.call_args_list)


# ---------- E4: kiểm tra / ghép không thành thì giữ server cũ ----------
GOOD = {"server_url": "https://192.168.1.10:8000", "server_cert_sha256": "a" * 64, "device_id": 7}


def test_e4_failed_check_keeps_the_working_server():
    from agent import config as agent_config
    from agent import enroll

    agent_config.update_config(dict(GOOD))
    with socket.socket() as s:  # cổng không ai nghe
        s.bind(("127.0.0.1", 0))
        with pytest.raises(enroll.EnrollError):
            enroll.check_server(f"http://127.0.0.1:{s.getsockname()[1]}", "")
    cfg = agent_config.load_config()
    assert {k: cfg.get(k) for k in GOOD} == GOOD


def test_e4_successful_pairing_saves_server_and_fingerprint(monkeypatch):
    from agent import client as client_mod
    from agent import config as agent_config
    from agent import enroll

    agent_config.update_config(dict(GOOD))
    data = {"device_id": 9, "access_token": "a", "refresh_token": "r", "policy_signing_key": "k"}
    monkeypatch.setattr(client_mod.ServerClient, "ping", lambda self: True)
    monkeypatch.setattr(
        client_mod.requests.Session,
        "post",
        lambda self, *a, **k: SimpleNamespace(status_code=200, json=lambda: dict(data)),
    )
    s = enroll.enroll_device("ABCD2345", "https://10.0.0.2:8000", "B" * 64)
    cfg = agent_config.load_config()
    assert (cfg["server_url"], cfg["server_cert_sha256"]) == ("https://10.0.0.2:8000", "b" * 64)
    assert cfg["device_id"] == 9 and s["pinned"]


# ---------- E6: tài khoản của con có quyền Administrators ----------
def test_e6_admin_check_runs_again_when_someone_logs_on(cache, monkeypatch):
    from agent import privileges, service

    logged_on = [set(), set(), {"PC\\con"}]  # bật máy, chưa ai đăng nhập
    checks, waits = [], []

    def admins():
        checks.append(1)
        return ["PC\\con"] if not logged_on[0] == set() else []

    monkeypatch.setattr(privileges, "interactive_users", lambda: logged_on[0])
    monkeypatch.setattr(privileges, "logged_on_admins", admins)

    class Ev:
        def is_set(self):
            return len(waits) >= 6

        def wait(self, s):
            waits.append(s)
            if len(logged_on) > 1:
                logged_on.pop(0)

    core = _core(cache, stopped=Ev())
    core._privilege_check_loop()
    assert max(waits) <= 60 and cache.get_state("admin_users_logged_on") == ["PC\\con"]
    assert core.events.alert.call_count == 1  # mỗi ngày một cảnh báo
    assert len(checks) == 2 and service.PRIVILEGE_CHECK_SECONDS > 3600  # không chạy PowerShell mỗi phút


@pytest.mark.skipif(sys.platform != "win32", reason="cần PowerShell")
def test_e6_vietnamese_account_names_are_read_correctly(monkeypatch):
    """Chạy PowerShell thật; chỉ thay danh sách thành viên nhóm bằng hai tên cho sẵn."""
    from agent import privileges

    real = privileges._run

    def run(cmd):
        names = "@{Name='PC\\Th'+[char]0x1EAF+'ng'},@{Name='PC\\'+[char]0x110+'an'}"
        fake = "function Get-LocalGroupMember { " + names + " | % { [pscustomobject]$_ } };"
        return real(cmd[:-1] + [fake + cmd[-1]])

    monkeypatch.setattr(privileges, "_run", run)
    assert privileges.admin_members() == {"PC\\Thắng", "PC\\Đan"}


def test_e6_unreadable_admin_group_is_not_taken_as_safe(monkeypatch):
    from agent import privileges

    monkeypatch.setattr(privileges, "interactive_users", lambda: {"PC\\con"})
    monkeypatch.setattr(privileges, "admin_members", set)
    with pytest.raises(RuntimeError):
        privileges.logged_on_admins()


# ---------- E7: lệnh nằm chờ lúc máy tắt ----------
def _at(monkeypatch, now):
    from agent import clock

    monkeypatch.setattr(clock, "local_now", lambda: now)


def test_e7_yesterdays_unlock_does_not_cancel_todays_rules(cache, monkeypatch):
    _at(monkeypatch, NOON.replace(hour=22))
    cache.set_state("current_policy", {**POLICY, "bedtime_start": "21:30", "bedtime_end": "06:00"})
    for reason in (lock_state.REMOTE, lock_state.QUOTA, lock_state.SCHEDULE):
        lock_state.add(cache, reason)
    core = _core(cache)
    core.handle_command({"id": 1, "action": "unlock", "by": "bo", "age_seconds": 26 * 3600})
    assert lock_state.reasons(cache) == [lock_state.QUOTA, lock_state.SCHEDULE]  # "Khóa ngay" đã gỡ
    assert not lock_state.override_active(cache) and lock_state.schedule_override_until(cache) is None
    assert _notes(cache) == ["Bố mẹ đã gỡ lệnh khóa máy"]


def test_e7_unlock_pressed_before_midnight_still_covers_the_same_night(cache, monkeypatch):
    _at(monkeypatch, NOON.replace(hour=0, minute=10))
    cache.set_state("current_policy", {**POLICY, "bedtime_start": "21:30", "bedtime_end": "06:00"})
    lock_state.add(cache, lock_state.SCHEDULE)
    _core(cache).handle_command({"id": 1, "action": "unlock", "by": "bo", "age_seconds": 1200})
    assert not lock_state.is_locked(cache)
    assert lock_state.schedule_override_until(cache) == NOON.replace(hour=6)


def test_e7_yesterdays_extra_time_is_not_announced_today(cache, monkeypatch):
    _at(monkeypatch, NOON)
    core = _core(cache)
    core.handle_command({"id": 1, "action": "add_time", "by": "bo", "minutes": 15, "age_seconds": 13 * 3600})
    assert _notes(cache) == []
    core.handle_command({"id": 2, "action": "add_time", "by": "bo", "minutes": 15, "age_seconds": 60})
    assert _notes(cache) == ["Được cộng thêm giờ"]


# ---------- E8: nhịp báo bị từ chối vì gửi dày ----------
def _heartbeat(cache, monkeypatch, replies):
    from agent import heartbeat

    monkeypatch.setattr(heartbeat, "MIN_GAP_SECONDS", 0.2)
    sent = []

    def beat(**kw):
        sent.append(kw["is_locked"])
        r = replies.pop(0) if replies else {}
        if isinstance(r, Exception):
            raise r
        return r

    client = SimpleNamespace(
        heartbeat=beat, get_usage_stats=lambda days: {}, get_audit_log=lambda **k: {}, get_policy=dict
    )
    return heartbeat.HeartbeatThread(client, cache), sent


def test_e8_refused_heartbeat_is_sent_again_soon(cache, monkeypatch):
    e = Exception("429")
    e.response = SimpleNamespace(status_code=429, headers={"Retry-After": "0.3"})
    hb, sent = _heartbeat(cache, monkeypatch, [e])
    hb.start()
    ok = _wait_for(lambda: len(sent) >= 2, 4)  # trước đây: chờ đủ 60 giây
    hb.stop()
    assert ok


def test_e8_changes_close_together_become_one_heartbeat(cache, monkeypatch):
    hb, sent = _heartbeat(cache, monkeypatch, [])
    hb.start()
    _wait_for(lambda: len(sent) == 1)
    for _ in range(5):  # khóa, luật mới, câu trả lời... trong cùng một lúc
        hb.trigger_now()
        time.sleep(0.02)
    _wait_for(lambda: len(sent) == 2)
    time.sleep(0.5)
    hb.stop()
    assert len(sent) == 2


# ---------- E9: đã được dùng tới hết hôm nay thì không báo "sắp hết giờ" ----------
def test_e9_no_quota_warning_after_parents_lift_the_limit(cache):
    from agent.screentime import ScreenTimeCounter

    warns = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: warns.append(rem))
    st.set_policy(POLICY)
    lock_state.set_override_today(cache, NOON)
    st.check_quota(26, NOON)
    assert warns == []
    st.check_quota(26, NOON + timedelta(days=1))  # chỉ miễn hôm đó: hôm sau báo như thường
    assert warns == [4]


# ---------- E12: báo cáo 7 ngày cũ phải ghi lúc cập nhật ----------
def test_e12_week_tab_shows_when_the_report_was_loaded():
    from agent.tray_ui import InfoWindow, _local_time

    lines, at = [], (datetime.utcnow() - timedelta(days=3)).isoformat()
    stats = {"total_minutes": 300, "blocked_count": 0, "daily": [], "computed_at": at}
    fake = SimpleNamespace(
        app=SimpleNamespace(client=SimpleNamespace(get=lambda *a: stats)),
        _l=lambda f, text, **k: lines.append(text),
        _bars=lambda *a, **k: None,
        _days=SimpleNamespace(get=lambda: 7),
        _day_choice=lambda f: None,
    )
    InfoWindow._week(fake, None)
    assert any(_local_time(at) in x for x in lines)


# ---------- E13: DNS chính của mạng không trả lời ----------
@pytest.fixture
def two_dns():
    """DNS chính im lặng trên 127.0.0.1, DNS phụ trả lời trên 127.0.0.5 (cùng cổng)."""
    from dnslib import QTYPE, RR, A, DNSRecord

    dead = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    dead.bind(("127.0.0.1", 0))
    good = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    good.bind(("127.0.0.5", dead.getsockname()[1]))

    def serve():
        while True:
            try:
                data, addr = good.recvfrom(4096)
            except OSError:
                return
            r = DNSRecord.parse(data).reply()
            r.add_answer(RR(r.q.qname, QTYPE.A, rdata=A("1.2.3.4"), ttl=10))
            good.sendto(r.pack(), addr)

    threading.Thread(target=serve, daemon=True).start()
    yield dead.getsockname()[1]
    dead.close()
    good.close()


def test_e13_second_dns_server_answers_when_the_first_is_silent(two_dns, monkeypatch):
    from dnslib import DNSRecord

    from agent import dns_proxy

    monkeypatch.setattr(dns_proxy, "UPSTREAM_TIMEOUT_SECONDS", 0.4)
    r = dns_proxy.FilteringResolver(MagicMock(), upstream_host="127.0.0.1", upstream_port=two_dns)
    r.set_upstreams(["127.0.0.1", "127.0.0.5"])
    ask = lambda: r.resolve(DNSRecord.question("example.com"), SimpleNamespace(protocol="udp"))  # noqa: E731
    assert len(ask().rr) == 1
    t0 = time.monotonic()
    ask()  # đã chuyển sang DNS phụ: không chờ DNS chính mỗi lần
    assert time.monotonic() - t0 < 0.3
    r.set_upstreams(["127.0.0.1", "127.0.0.5"])  # vòng canh DNS mỗi phút: mạng không đổi
    assert r.upstream_host == "127.0.0.5"
    r._fallback_until = 0  # đủ lâu thì thử lại DNS chính
    monkeypatch.setattr(
        r, "_ask_udp", lambda req, host: SimpleNamespace(header=SimpleNamespace(tc=0), at=host)
    )
    assert r._query_upstream(None).at == "127.0.0.1"


def test_e13_every_dns_server_of_the_network_is_kept(tmp_path):
    from agent.dns_setup import DnsManager

    adapter = {"index": 1, "name": "Wi-Fi", "servers": [], "static": "", "dhcp": "192.168.1.1 8.8.4.4"}
    m = DnsManager(
        tmp_path / "b.json", runner=lambda s: json.dumps([adapter]) if "Get-NetAdapter" in s else ""
    )
    assert m.apply() == "192.168.1.1" and m.upstreams == ["192.168.1.1", "8.8.4.4"]


# ---------- E15: hai luồng cùng sửa lý do khóa ----------
def test_e15_lock_reason_survives_another_thread(cache):
    stop, lost = threading.Event(), 0

    def flip():
        while not stop.is_set():
            lock_state.add(cache, lock_state.SCHEDULE)
            lock_state.remove(cache, lock_state.SCHEDULE)

    t = threading.Thread(target=flip, daemon=True)
    t.start()
    end = time.monotonic() + 3
    while time.monotonic() < end:
        lock_state.add(cache, lock_state.REMOTE)
        time.sleep(0.002)
        lost += lock_state.REMOTE not in lock_state.reasons(cache)
        lock_state.remove(cache, lock_state.REMOTE)
    stop.set()
    t.join(5)
    assert lost == 0


# ---------- E16: mở khóa trong 60 giây ân hạn hết giờ ----------
def test_e16_unlock_during_quota_grace_really_keeps_the_machine_open(cache):
    from agent import clock

    now = clock.local_now()
    cache.set_state("grace_started_at", (now - timedelta(seconds=20)).isoformat())
    _core(cache).handle_command({"id": 1, "action": "unlock", "by": "bo"})
    assert lock_state.override_active(cache) and cache.get_state("grace_started_at") is None


# ---------- E19: hai thông báo sát nhau ----------
def test_e19_both_notices_reach_the_tray(cache, monkeypatch):
    from agent import tray_ui

    core = _core(cache)
    core._notify("Được cộng thêm giờ", "a")
    core._notify("Bố mẹ đã trả lời", "b")
    notes = cache.get_state("recent_notices")
    assert len({n["id"] for n in notes}) == 2
    t, shown = tray_ui.TrayUI(client=MagicMock()), []
    t.icon, t._last_color = SimpleNamespace(notify=lambda msg, title: shown.append(title)), "x"
    st = {"remaining_minutes": 60, "recent_notices": notes}
    t._on_state(st)
    assert shown == ["Được cộng thêm giờ"]  # cái sau chờ, không đè mất cái trước
    t._last_toast -= tray_ui.TOAST_GAP_SECONDS
    t._on_state(st)
    t._last_toast -= tray_ui.TOAST_GAP_SECONDS
    t._on_state(st)
    assert shown == ["Được cộng thêm giờ", "Bố mẹ đã trả lời"]
