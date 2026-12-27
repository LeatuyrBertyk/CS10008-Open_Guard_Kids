"""Sửa lỗi người dùng thấy khi thử máy ảo ngày 25/12, phần agent.

- Khóa máy tức thì: không có thông báo, không hiện màn khóa. Hai luồng của service chờ khóa
  của nhau (đồng hồ ↔ bộ đệm) nên service đứng hẳn, khay không hỏi được trạng thái.
- Khóa lúc máy con mất mạng: có mạng lại gần 1 phút sau mới khóa.
- Số liệu ở bảng của con và trang của bố mẹ không giống nhau.
- Khóa máy thì không ai gọi Zalo tới được.

Không đụng tiến trình, cửa sổ, DNS hay Zalo thật trên máy chạy test.
"""

import asyncio
import os
import shutil
import threading
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from agent import activity, call_apps, clock, lock_state, signature
from agent.call_apps import CallApps
from agent.local_cache import LocalCache

VISIBLE_WINDOWS = activity.visible_windows  # bản thật; trong từng test, conftest thay bằng bản rỗng
ZALO = r"C:\Users\kid\AppData\Local\Programs\Zalo\Zalo.exe"
ZALO_CALL = r"C:\Users\kid\AppData\Local\Programs\Zalo\Zalo-26.12.10\plugins\capture\ZaloCall.exe"


def _utc():
    return datetime.now(timezone.utc).replace(tzinfo=None).isoformat()


def _wait_for(cond, timeout=5.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end and not cond():
        time.sleep(0.01)
    return cond()


# ---------- 1. Service đứng khi khóa máy ----------
def test_clock_does_not_hold_its_lock_while_saving(tmp_path):
    """Ghi bộ đệm trong lúc còn giữ khóa của đồng hồ là đủ để hai luồng chờ nhau mãi."""
    saved = []

    class Cache(LocalCache):
        def set_state(self, key, value):
            if key == clock.STATE_KEY:
                saved.append(clock._lock.acquire(timeout=0.2))
                if saved[-1]:
                    clock._lock.release()
            super().set_state(key, value)

    cache = Cache(tmp_path / "c.db")
    clock.configure(cache)  # lần chạy đầu: ghi múi giờ
    clock.on_server_time(_utc(), 420)
    assert saved == [True, True]
    assert cache.get_state(clock.STATE_KEY)["source"] == "server"


def test_lock_state_still_readable_while_everything_runs(tmp_path):
    """Khóa máy, chặn trang, đếm giờ và nhịp báo cáo cùng lúc: khay vẫn đọc được "đang khóa"."""
    cache = LocalCache(tmp_path / "c.db")
    clock.configure(cache)
    stop, turns = threading.Event(), {}

    def run(name, step):
        turns[name] = 0
        while not stop.is_set():
            step()
            turns[name] += 1

    steps = {
        "nhịp báo cáo": lambda: clock.on_server_time(_utc(), 420),
        "chặn trang": lambda: cache.add_blocked("web", "example.com"),
        "đếm ứng dụng": lambda: cache.add_app_seconds("notepad", 1),
        "đếm phút": cache.get_usage_today,
    }
    threads = [threading.Thread(target=run, args=x, daemon=True) for x in steps.items()]
    for t in threads:
        t.start()
    time.sleep(1.5)
    answer = []
    reader = threading.Thread(
        target=lambda: answer.append((lock_state.add(cache, lock_state.REMOTE), lock_state.is_locked(cache))),
        daemon=True,
    )
    reader.start()
    reader.join(5)
    before = dict(turns)
    moving = _wait_for(lambda: all(turns[k] > before[k] for k in steps))
    stop.set()
    assert answer == [(True, True)]
    assert moving, turns


# ---------- 2. Có mạng lại thì khóa ngay ----------
class _FlakyClient:
    """Server không tới được `down` lần đầu, sau đó giao lệnh khóa."""

    def __init__(self, down, error=requests.ConnectionError):
        self.calls, self.down, self.error = 0, down, error

    def heartbeat(self, **kw):
        self.calls += 1
        if self.calls <= self.down:
            raise self.error("mất mạng")
        return {"server_time": _utc(), "commands": [{"id": 1, "action": "lock_now"}]}

    def get_usage_stats(self, days):
        return {}

    def get_audit_log(self, **kw):
        return {}


def _heartbeat(tmp_path, client, monkeypatch, retry=0.05, interval=60):
    from agent import heartbeat

    monkeypatch.setattr(heartbeat, "MIN_GAP_SECONDS", 0)
    monkeypatch.setattr(heartbeat, "OFFLINE_RETRY_SECONDS", retry)
    monkeypatch.setattr(heartbeat, "HEARTBEAT_INTERVAL_SECONDS", interval)
    got = []
    hb = heartbeat.HeartbeatThread(client, LocalCache(tmp_path / "h.db"), on_command=got.append)
    return hb, got


def test_waiting_lock_command_arrives_soon_after_reconnect(tmp_path, monkeypatch):
    hb, got = _heartbeat(tmp_path, _FlakyClient(down=3), monkeypatch)
    hb.start()
    try:
        assert _wait_for(lambda: got, 3)  # trước đây: đợi đủ một nhịp 60 giây
    finally:
        hb.stop()


def test_offline_retry_is_well_under_a_minute():
    from agent import heartbeat, net_watch

    assert heartbeat.OFFLINE_RETRY_SECONDS <= 5
    assert net_watch.CHECK_SECONDS <= 2


def test_server_that_answers_with_an_error_is_not_flooded(tmp_path, monkeypatch):
    def answered(msg):
        return requests.HTTPError(msg, response=SimpleNamespace(status_code=500, headers={}))

    client = _FlakyClient(down=99, error=answered)
    hb, _ = _heartbeat(tmp_path, client, monkeypatch)
    hb.start()
    time.sleep(0.5)
    hb.stop()
    assert client.calls == 1


def test_long_outage_writes_one_line_not_thousands(tmp_path, monkeypatch, caplog):
    hb, _ = _heartbeat(tmp_path, _FlakyClient(down=20), monkeypatch)
    with caplog.at_level("INFO", logger="ogk.agent.heartbeat"):
        for _ in range(21):
            hb._send_once()
    lines = [r.getMessage() for r in caplog.records]
    assert sum("Heartbeat thất bại" in x for x in lines) == 1
    assert sum("liên lạc lại được" in x for x in lines) == 1


def test_network_watch_reports_only_a_new_address():
    from agent.net_watch import NetworkWatch

    now, seen = [frozenset()], []
    w = NetworkWatch(lambda: seen.append(1), read=lambda: now[0])
    wifi, other = ("Wi-Fi", "10.0.2.15"), ("Wi-Fi", "192.168.1.9")
    steps = [
        (frozenset({wifi}), False),  # lần đọc đầu tiên: agent vừa khởi động, đang tự liên lạc
        (frozenset({wifi}), False),
        (frozenset(), False),  # rút dây
        (frozenset({wifi}), True),  # cắm lại
        (frozenset({other}), True),  # sang Wi-Fi khác
    ]
    for addresses, expected in steps:
        now[0] = addresses
        assert w.check() is expected
    assert len(seen) == 2


def test_real_addresses_exclude_loopback_and_no_dhcp():
    from agent.net_watch import ipv4_addresses

    assert not [a for _, a in ipv4_addresses() if a.startswith(("127.", "169.254."))]


def test_network_back_wakes_heartbeat_and_command_channel():
    from agent.service import AgentCore

    connects = []
    core = AgentCore.__new__(AgentCore)
    core.logger = MagicMock()
    core.heartbeat = MagicMock()
    core.agent_config = SimpleNamespace(get=lambda k: 7)
    core._ws_stop, core._ws_wake = threading.Event(), threading.Event()

    async def connect(device_id):
        connects.append(time.monotonic())

    core.ws_client = SimpleNamespace(connect_and_listen=connect)
    t = threading.Thread(target=core._ws_thread, daemon=True)
    t.start()
    assert _wait_for(lambda: connects)
    core._on_network_changed()
    core.heartbeat.trigger_now.assert_called_once()
    try:
        assert _wait_for(lambda: len(connects) == 2, 4)  # không đợi hết WS_RETRY_SECONDS
    finally:
        core._ws_stop.set()
        core._ws_wake.set()
        t.join(3)


def test_command_channel_reports_when_connected(monkeypatch):
    """Vừa nối lại kênh lệnh là lấy ngay các lệnh bấm lúc mất kết nối."""
    import websockets

    from agent import config
    from agent.ws_client import AgentWebSocketClient

    class Socket:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        def __aiter__(self):
            return self

        async def __anext__(self):
            raise StopAsyncIteration

    monkeypatch.setattr(websockets, "connect", lambda *a, **k: Socket())
    monkeypatch.setattr(config, "load_config", lambda: {"server_url": "http://127.0.0.1:1"})
    called = []
    asyncio.run(AgentWebSocketClient(on_connected=lambda: called.append(1)).connect_and_listen(1))
    assert called == [1]


# ---------- 3. Số liệu hai bên ----------
def _provider(tmp_path):
    from agent.local_server import LocalStateProvider

    return LocalStateProvider(LocalCache(tmp_path / "p.db"), lambda: {})


def test_child_sees_apps_used_less_than_half_a_minute(tmp_path):
    p = _provider(tmp_path)
    p.cache.add_app_seconds("chrome", 125)
    p.cache.add_app_seconds("notepad", 20)
    assert p.get_today()["apps"] == [{"name": "chrome", "minutes": 2.1}, {"name": "notepad", "minutes": 0.3}]


def test_opening_the_report_asks_for_a_fresh_copy(tmp_path):
    p, asked = _provider(tmp_path), []
    p.on_stats_viewed = lambda: asked.append(1)
    p.get_usage_stats(7)
    assert asked == [1]  # chưa có bản nào
    old = (datetime.utcnow() - timedelta(minutes=4)).isoformat()
    p.cache.set_state("usage_stats_7d", {"total_minutes": 5, "computed_at": old})
    assert p.get_usage_stats(7)["total_minutes"] == 5  # trả bản lưu ngay, không bắt con chờ
    assert asked == [1]  # vừa xin xong: không dồn
    p._stats_asked -= 60
    p.get_usage_stats(7)
    assert asked == [1, 1]
    p._stats_asked -= 60
    p.cache.set_state("usage_stats_7d", {"computed_at": datetime.utcnow().isoformat()})
    p.get_usage_stats(7)
    assert asked == [1, 1]  # bản lưu còn mới


def test_open_tab_updates_itself():
    from agent import tray_ui
    from agent.tray_ui import InfoWindow

    data, drawn = [{"usage_minutes": 1}], []
    w = InfoWindow.__new__(InfoWindow)
    w.app = SimpleNamespace(client=SimpleNamespace(get=lambda path, default=None: data[0]))
    w.nb = SimpleNamespace(index=lambda _: tray_ui.TAB_TODAY)
    w.alive, w._update_task_tab_title = lambda: True, lambda st: None
    w.render = lambda keep_scroll=False: drawn.append(keep_scroll)
    w._data, w._data_at = {"usage_minutes": 1}, time.monotonic()
    data[0] = {"usage_minutes": 2}
    w.refresh_now({})
    assert drawn == []  # vừa hỏi xong
    w._data_at -= tray_ui.DATA_REFRESH_SECONDS
    w.refresh_now({})
    assert drawn == [True]  # số mới, giữ nguyên chỗ đang cuộn
    data[0], w._data_at = {}, w._data_at - tray_ui.DATA_REFRESH_SECONDS
    w.refresh_now({})
    assert drawn == [True]  # không hỏi được: giữ số cũ, không vẽ thành 0 phút


# ---------- 4. Cuộc gọi Zalo khi máy khóa ----------
EXPLORER = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "explorer.exe")


def test_signature_of_a_real_file_and_of_a_modified_copy(tmp_path):
    assert signature.signer_organization(EXPLORER) == "Microsoft Corporation"
    copy = tmp_path / "zalo.exe"
    shutil.copyfile(EXPLORER, copy)
    assert signature.signer_organization(str(copy)) == "Microsoft Corporation"
    raw = bytearray(copy.read_bytes())
    raw[len(raw) // 2] ^= 0xFF
    copy.write_bytes(raw)
    assert signature.signer_organization(str(copy)) is None  # sửa một byte là chữ ký hỏng
    plain = tmp_path / "game.exe"
    plain.write_bytes(b"MZ khong co chu ky")
    assert signature.signer_organization(str(plain)) is None


def test_text_after_the_signed_part_does_not_count(tmp_path):
    full = open(EXPLORER, "rb").read()
    fake = tmp_path / "ZaloCall.exe"
    fake.write_bytes(full + b"\\ZaloCall.pdb")
    assert b"\\ZaloCall.pdb" not in signature.signed_part(str(fake))
    assert full.startswith(signature.signed_part(str(fake)))


@pytest.mark.parametrize(
    "name, signer, product, content, expected",
    [
        ("Zalo.exe", "VNG GROUP JSC", "Zalo", b"", True),
        ("Zalo.exe", "VNG CORPORATION", "Zalo", b"", True),  # bản cũ
        ("Zalo.exe", "VNG GROUP JSC", "ZingSpeed Mobile", b"", False),  # trò chơi cùng hãng, đổi tên
        ("Zalo.exe", None, "Zalo", b"", False),  # tự đặt tên sản phẩm, không ký được
        ("Zalo.exe", "Someone Else", "Zalo", b"", False),
        ("ZaloCall.exe", "VNG GROUP JSC", None, b"C:\\x\\ZaloCall.pdb", True),
        ("ZaloCall.exe", "VNG GROUP JSC", None, b"C:\\x\\Game.pdb", False),
        ("ZaloCall.exe", None, None, b"C:\\x\\ZaloCall.pdb", False),
    ],
)
def test_only_the_real_zalo_is_recognised(monkeypatch, name, signer, product, content, expected):
    monkeypatch.setattr(signature, "signer_organization", lambda p: signer)
    monkeypatch.setattr(signature, "product_name", lambda p: product)
    monkeypatch.setattr(signature, "signed_part", lambda p: content)
    assert call_apps.verify(name, "x") is expected


def test_signature_is_checked_once_and_off_the_scan_thread(tmp_path):
    exe, go, checked = tmp_path / "ZaloCall.exe", threading.Event(), []
    exe.write_bytes(b"x")

    def check(name, path):
        checked.append(threading.current_thread().name)
        return go.wait(5)

    apps = CallApps(check=check)
    assert apps.genuine("ZaloCall.exe", str(exe)) is None  # đang kiểm: vòng quét không phải chờ
    assert not apps.is_call_window("ZaloCall.exe", str(exe))  # chưa chắc thì chưa cho lên trên màn khóa
    go.set()
    assert _wait_for(lambda: apps.genuine("ZaloCall.exe", str(exe)))
    assert apps.is_call_window("ZaloCall.exe", str(exe))
    assert checked == ["zalo-check"]
    exe.write_bytes(b"da bi thay")  # tệp bị thay → kiểm lại
    assert _wait_for(lambda: len(checked) == 2 or apps.genuine("ZaloCall.exe", str(exe)) is None)
    assert apps.genuine("game.exe", str(exe)) is False
    assert apps.genuine("Zalo.exe", str(tmp_path / "khong-co.exe")) is False


def _ctl(tmp_path, monkeypatch, genuine=(ZALO, ZALO_CALL)):
    import agent.app_controller as ac
    from agent.events import EventQueue

    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    cache = LocalCache(tmp_path / "a.db")
    ctl = ac.AppController(EventQueue(cache, None), cache=cache)
    ctl.call_apps.genuine = lambda name, exe: exe in genuine
    return ctl


def test_lock_keeps_real_zalo_running_but_not_a_fake(tmp_path, monkeypatch):
    ctl = _ctl(tmp_path, monkeypatch)
    ctl.update_policy([])
    ctl.set_locked(True, "Khóa thử")
    assert ctl.block_reason("Zalo.exe", 1, ZALO) is None
    assert ctl.block_reason("ZaloCall.exe", 2, ZALO_CALL) is None
    assert ctl.block_reason("Zalo.exe", 3, r"C:\Users\kid\Desktop\Zalo.exe") == "Khóa thử"
    assert ctl.block_reason("Discord.exe", 4, r"C:\Users\kid\Discord.exe") == "Khóa thử"


def test_parents_rule_for_zalo_still_wins(tmp_path, monkeypatch):
    ctl = _ctl(tmp_path, monkeypatch)
    for locked in (True, False):
        ctl.set_locked(locked, "Khóa thử")
        ctl.update_policy(["zalo.exe"])
        assert "bố mẹ chặn" in ctl.block_reason("Zalo.exe", 1, ZALO)
        assert "bố mẹ chặn" in ctl.block_reason("ZaloCall.exe", 2, ZALO_CALL)
        ctl.update_policy([], blocked_categories=["social"])
        assert ctl.block_reason("Zalo.exe", 1, ZALO) and ctl.block_reason("ZaloCall.exe", 2, ZALO_CALL)
        ctl.update_policy([], app_budgets={"zalo": 0})
        assert "hết" in ctl.block_reason("Zalo.exe", 1, ZALO)
        ctl.update_policy([], allowlist_mode=True, allowed_apps=["winword"])
        assert ctl.block_reason("Zalo.exe", 1, ZALO) and ctl.block_reason("ZaloCall.exe", 2, ZALO_CALL)
        # Bố mẹ cho phép Zalo thì chương trình gọi đi kèm cũng chạy được
        ctl.update_policy([], allowlist_mode=True, allowed_apps=["zalo"])
        assert ctl.block_reason("Zalo.exe", 1, ZALO) is None
        assert ctl.block_reason("ZaloCall.exe", 2, ZALO_CALL) is None
        assert ctl.block_reason("ZaloCall.exe", 3, r"C:\Users\kid\ZaloCall.exe")


@pytest.fixture
def dns():
    pytest.importorskip("dnslib")
    from agent.dns_proxy import FilteringResolver

    return FilteringResolver(MagicMock(), upstream_host="127.0.0.1")


def test_locked_dns_opens_call_servers_not_zalo_on_the_web(dns):
    from agent.dns_proxy import ALLOW, BLOCK

    dns.update_policy([])
    dns.set_locked(True, "Khóa thử")
    for d in ("ws2-msg.chat.zalo.me", "voicecall-wpa.chat.zalo.me", "voicecall-wpa.zalo.me"):
        assert dns.decide(d)[0] == ALLOW, d
    assert dns.decide("convers-wpa.api.zaloapp.com")[0] == ALLOW
    for d in ("chat.zalo.me", "id.zalo.me", "zalo.me", "res-zalo.zadn.vn", "xchat.zalo.me.evil.com"):
        assert dns.decide(d)[0] == BLOCK, d
    assert dns.decide("youtube.com")[0] == BLOCK


@pytest.mark.parametrize("rule", [{"blocked_domains": ["zalo.me"]}, {"blocked_categories": ["social"]}])
def test_parents_block_of_zalo_domain_still_wins(dns, rule):
    from agent.dns_proxy import BLOCK

    dns.update_policy(**{"blocked_domains": [], **rule})
    for locked in (True, False):
        dns.set_locked(locked, "Khóa thử")
        assert dns.decide("voicecall-wpa.chat.zalo.me")[0] == BLOCK


def test_locking_does_not_cut_the_call_server(dns):
    dns.update_policy([])
    soon = time.monotonic() + 100
    dns._recent = {
        "youtube.com": ({"1.1.1.1"}, soon),
        "chat.zalo.me": ({"49.213.0.1", "49.213.0.2"}, soon),
        "ws2-msg.chat.zalo.me": ({"49.213.0.1"}, soon),  # chung máy chủ với trang chat trên web
    }
    dns.set_locked(True, "Khóa thử")
    domains, ips = dns.stale_targets()
    assert domains == ["chat.zalo.me", "youtube.com"]
    assert ips == {"1.1.1.1", "49.213.0.2"}


def test_zalo_images_blocked_while_locked_do_not_pop_up(dns, monkeypatch):
    from dnslib import DNSRecord

    told = []
    monkeypatch.setattr(dns, "_on_blocked", lambda qname, reason: told.append(qname))
    dns.update_policy([])
    dns.set_locked(True, "Khóa thử")
    for name in ("res-zalo.zadn.vn", "s120-ava-talk.zadn.vn", "youtube.com"):
        dns.resolve(DNSRecord.question(name), None)
    assert told == ["youtube.com"]


# --- màn khóa ---
@pytest.fixture(scope="module")
def _root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    yield root
    root.destroy()


ME, CALL, CHAT, OTHER = 100, 201, 301, 401  # mã cửa sổ giả


@pytest.fixture
def overlay(_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    class FakeTop(tray_ui.tk.Toplevel):
        """Không phủ màn hình máy đang chạy test; chỉ ghi lại trạng thái."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()

        def attributes(self, *args):
            return None

        def geometry(self, *a):
            return None

    stack = [ME]  # thứ tự chồng cửa sổ, trên cùng trước
    monkeypatch.setattr(tray_ui.tk, "Toplevel", FakeTop)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    monkeypatch.setattr(tray_ui, "_hwnd", lambda w: ME)
    monkeypatch.setattr(tray_ui, "_put_on_top", lambda h: (stack.remove(h), stack.insert(0, h)))
    ui = tray_ui.TrayUI(client=MagicMock())
    ui.root = _root
    st = {"is_locked": True, "lock_reasons": ["remote"], "emergency_contacts": []}
    ui.state = st
    ov = tray_ui.LockOverlay(ui, st)
    ov.win.lift = lambda *a: (stack.remove(ME), stack.insert(0, ME))
    owners = {CALL: ("ZaloCall.exe", ZALO_CALL), CHAT: ("Zalo.exe", ZALO), OTHER: ("explorer.exe", None)}
    ov._owner_of = lambda pid: owners.get(pid, ("OGK.exe", None))
    ov._call_apps.genuine = lambda name, exe: exe in (ZALO, ZALO_CALL)
    size = {CALL: (400, 300)}
    monkeypatch.setattr(
        activity,
        "visible_windows",
        lambda: [activity.Window(h, h, *size.get(h, (800, 600))) for h in stack],
    )
    yield SimpleNamespace(ov=ov, stack=stack, size=size, owners=owners, tray_ui=tray_ui)
    ov.close()


def test_incoming_call_window_is_shown_above_the_lock_screen(overlay):
    overlay.stack[:] = [ME, OTHER, CHAT, CALL]
    overlay.ov._keep_calls_on_top()
    assert overlay.stack == [CALL, ME, OTHER, CHAT]  # chỉ cuộc gọi; cửa sổ chat vẫn bị che
    assert overlay.ov._compact_until == 0  # màn khóa vẫn phủ kín màn hình


def test_fake_call_window_stays_under_the_lock_screen(overlay):
    overlay.owners[CALL] = ("ZaloCall.exe", r"C:\Users\kid\game\ZaloCall.exe")
    overlay.stack[:] = [ME, CALL]
    overlay.ov._keep_calls_on_top()
    assert overlay.stack == [ME, CALL]


def test_tiny_helper_window_is_ignored(overlay):
    overlay.size[CALL] = (1, 1)
    overlay.stack[:] = [ME, CALL]
    overlay.ov._keep_calls_on_top()
    assert overlay.stack == [ME, CALL]


def test_zalo_message_popup_goes_under_while_the_call_stays(overlay):
    overlay.stack[:] = [CHAT, CALL, ME]
    overlay.ov._keep_calls_on_top()
    assert overlay.stack == [CALL, ME, CHAT]


def test_talking_on_a_call_is_not_interrupted(overlay, monkeypatch):
    overlay.stack[:] = [CALL, ME, CHAT]
    monkeypatch.setattr(overlay.ov, "_foreground_kind", lambda: "call")
    overlay.ov._guard()
    assert overlay.stack == [CALL, ME, CHAT]
    # Alt+Tab sang khung chat: màn khóa kéo lên lại, cuộc gọi vẫn ở trên cùng
    overlay.stack[:] = [CHAT, CALL, ME]
    monkeypatch.setattr(overlay.ov, "_foreground_kind", lambda: "foreign")
    overlay.ov._guard()
    assert overlay.stack == [CALL, ME, CHAT]


def test_foreground_call_window_is_recognised(overlay, monkeypatch):
    import psutil

    def fake(name, exe):
        monkeypatch.setattr(overlay.tray_ui, "_foreground_pid", lambda: 4242)
        monkeypatch.setattr(
            psutil, "Process", lambda pid: SimpleNamespace(name=lambda: name, exe=lambda: exe)
        )
        return overlay.ov._foreground_kind()

    assert fake("ZaloCall.exe", ZALO_CALL) == "call"
    assert fake("Zalo.exe", ZALO) == "foreign"  # khung chat: không được dùng khi khóa
    assert fake("ZaloCall.exe", r"C:\Users\kid\ZaloCall.exe") == "foreign"


def test_visible_windows_reads_no_titles():
    """NT2: chỉ mã cửa sổ, PID và kích thước."""
    import inspect

    assert "GetWindowText" not in inspect.getsource(VISIBLE_WINDOWS)
    assert activity.Window._fields == ("hwnd", "pid", "width", "height")
    found = VISIBLE_WINDOWS()
    assert found is None or all(w.pid > 0 for w in found)
