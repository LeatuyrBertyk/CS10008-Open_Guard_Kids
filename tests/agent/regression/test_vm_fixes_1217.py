"""Sửa lỗi người dùng thấy khi thử máy ảo (17/12), phía agent.

- Khóa máy không đóng ứng dụng nào: service (session 0) không thấy cửa sổ của
  trẻ → khay gửi danh sách PID có cửa sổ (chỉ PID, NT2) kèm mẫu /activity.
- Discord thu xuống khay: giờ đã dùng không được gửi tới khi tiến trình thoát
  → chốt giờ mọi ứng dụng đang theo dõi, kể cả khi đã rời cửa sổ trước.
- Hết giờ riêng của ứng dụng: popup mời "Xin thêm giờ cho X"; bố mẹ duyệt thì
  giới hạn riêng hôm nay = phút đặt + phút cộng thêm.
- Mở khóa trong 65 giây sau khi khóa: lần cắt kết nối lại vẫn chạy.
- Khóa máy cắt kết nối Windows Update (tên miền con đánh số).
- Tab "Bố mẹ đã thay đổi gì" của trẻ cũ tới 5 phút sau khi luật đổi.
- Gỡ OGK: bộ gỡ báo server.

Không đụng tiến trình, mạng, registry hay service thật.
"""

import time
from unittest.mock import MagicMock

KID = r"C:\Users\kid\Downloads"


# ---------- 1. Khóa máy đóng ứng dụng dựa trên danh sách cửa sổ của khay ----------
def test_probe_uses_tray_window_pids(monkeypatch):
    from agent import activity

    monkeypatch.setattr(activity, "visible_window_pids", lambda: {999})
    p = activity.ActivityProbe()
    assert p.window_pids() == {999}  # chưa có khay báo: tự đo (chế độ dev)
    p.report_from_tray({"window_pids": [10, "11", "x", -3, True, 0, 12.5]})
    assert p.window_pids() == {10, 11}  # chỉ số nguyên dương
    p._samples[""]["at"] = time.monotonic() - activity.TRAY_SAMPLE_MAX_AGE - 1
    assert p.window_pids() == {999}  # mẫu của khay đã cũ
    p.report_from_tray({"window_pids": list(range(1, 10_000))})
    assert len(p.window_pids()) == activity.MAX_WINDOW_PIDS  # khay gửi bậy cũng không phình


def test_local_sample_sends_only_pids(monkeypatch):
    from agent import activity

    monkeypatch.setattr(activity, "visible_window_pids", lambda: {7, 3})
    s = activity.local_sample()
    assert s["window_pids"] == [3, 7]
    monkeypatch.setattr(activity, "visible_window_pids", lambda: None)
    assert activity.local_sample()["window_pids"] is None


def test_service_wires_tray_window_pids():
    import inspect

    from agent import service

    assert "self.app_controller.window_pids = self.probe.window_pids" in inspect.getsource(service.AgentCore)


class _Proc:
    def __init__(self, pid, name, exe):
        self.pid = pid
        self.info = {"pid": pid, "name": name, "exe": exe, "create_time": 1.0}
        self.terminated = 0

    def ppid(self):
        return 1

    def username(self):
        return r"PC\Kid"

    def cmdline(self):
        return [self.info["name"]]

    def terminate(self):
        self.terminated += 1

    def wait(self, timeout=None):
        return 0


def _ctl(tmp_path, monkeypatch, queue=None):
    import agent.app_controller as ac
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    cache = LocalCache(tmp_path / "c.db")
    return ac.AppController(queue or EventQueue(cache, None), cache=cache), cache


def _scan(monkeypatch, ctl, procs):
    import psutil

    import agent.app_controller as ac

    monkeypatch.setattr(ac.psutil, "process_iter", lambda *a, **k: list(procs))
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: list(procs))
    ctl._scan_once()


def test_lock_kills_windowed_apps_reported_by_tray(tmp_path, monkeypatch):
    from agent import activity

    ctl, _ = _ctl(tmp_path, monkeypatch)
    probe = activity.ActivityProbe()
    ctl.window_pids = probe.window_pids
    monkeypatch.setattr(activity, "visible_window_pids", lambda: set())  # session 0: không thấy gì
    ctl.update_policy([])
    ctl.set_locked(True, "Khóa thử")
    notepad = _Proc(4808, "Notepad.exe", KID + r"\Notepad.exe")
    background = _Proc(4900, "helper.exe", KID + r"\helper.exe")
    _scan(monkeypatch, ctl, [notepad, background])
    assert notepad.terminated == 0  # lỗi cũ: service không thấy cửa sổ nào → không đóng gì
    probe.report_from_tray({"window_pids": [4808]})
    _scan(monkeypatch, ctl, [notepad, background])
    assert notepad.terminated == 1
    assert background.terminated == 0  # tiến trình nền không có cửa sổ: để yên


# ---------- 2. Chốt giờ cả ứng dụng đã thu xuống khay ----------
def test_background_app_checkpointed(tmp_path, monkeypatch):
    import agent.app_controller as ac

    q = MagicMock()
    ctl, _ = _ctl(tmp_path, monkeypatch, queue=q)
    clock = [1000.0]
    monkeypatch.setattr(ac.time, "monotonic", lambda: clock[0])
    discord = _Proc(77, "Discord.exe", KID + r"\Discord.exe")
    ctl.probe = MagicMock()
    ctl.probe.sample.return_value = {"foreground_pid": 77}
    _scan(monkeypatch, ctl, [discord])
    for _ in range(30):  # dùng 1 phút ở cửa sổ trước (mỗi lần quét 2 giây)
        clock[0] += 2
        _scan(monkeypatch, ctl, [discord])
    ctl.probe.sample.return_value = {"foreground_pid": None}  # thu xuống khay, vẫn chạy
    clock[0] += 300
    _scan(monkeypatch, ctl, [discord])
    q.app_stop.assert_called_once()  # lỗi cũ: không gửi gì tới khi Discord thoát
    name, secs = q.app_stop.call_args.args
    assert name == "discord" and secs == 60
    assert 77 in ctl._tracked
    clock[0] += 300
    _scan(monkeypatch, ctl, [discord])
    assert q.app_stop.call_count == 1  # không có giờ mới thì không gửi bản 0 giây


# ---------- 3. Xin thêm giờ cho riêng một ứng dụng ----------
def test_app_extra_minutes_extend_only_that_app(tmp_path, monkeypatch):
    ctl, cache = _ctl(tmp_path, monkeypatch)
    ctl.update_policy([], app_budgets={"notepad": 1, "steam": 5})
    cache.add_app_seconds("notepad", 90)
    ctl._refresh_category_used()
    assert ctl.block_reason("notepad.exe", None, KID + r"\notepad.exe")
    assert ctl.app_budget_exhausted("notepad.exe")
    ctl.update_policy(
        [], app_budgets={"notepad": 1, "steam": 5}, app_extra_minutes={"Notepad.exe": 15, "roblox": 9}
    )
    assert ctl.block_reason("notepad.exe", None, KID + r"\notepad.exe") is None
    assert not ctl.app_budget_exhausted("notepad")
    st = {a["app"]: a for a in ctl.app_status()}
    assert st["notepad"]["budget_minutes"] == 16 and st["notepad"]["extra_minutes"] == 15
    assert "extra_minutes" not in st["steam"]
    assert "roblox" not in st  # cộng cho ứng dụng không có giới hạn riêng: bỏ qua


def test_budget_flag_only_for_budget_blocks(tmp_path, monkeypatch):
    ctl, cache = _ctl(tmp_path, monkeypatch)
    ctl.update_policy(["notepad"], app_budgets={"notepad": 1})
    cache.add_app_seconds("notepad", 120)
    ctl._refresh_category_used()
    assert not ctl.app_budget_exhausted("notepad")  # bị chặn theo danh sách, không vì hết giờ
    ctl.update_policy([], app_budgets={"notepad": 1})
    ctl.set_locked(True, "Khóa")
    assert not ctl.app_budget_exhausted("notepad")  # đang khóa máy


def test_block_notification_carries_budget_app(tmp_path, monkeypatch):
    from agent import notifications

    monkeypatch.setattr(notifications, "_last", {})  # bỏ chống trùng 30 giây của test khác
    ctl, cache = _ctl(tmp_path, monkeypatch)
    ctl.window_pids = lambda: {5}
    ctl.update_policy([], app_budgets={"notepad": 1})
    cache.add_app_seconds("notepad", 120)
    p = _Proc(5, "notepad.exe", KID + r"\notepad.exe")
    _scan(monkeypatch, ctl, [p])
    assert p.terminated == 1
    n = notifications.list_recent(5)[-1]
    assert n["subject"] == "notepad" and n["budget_app"] == "notepad"


def test_service_sends_app_in_extra_time_request():
    from types import SimpleNamespace

    from agent.service import AgentCore

    client = MagicMock()
    client.create_request.return_value = {"id": 3}
    core = SimpleNamespace(client=client, logger=MagicMock())
    r = AgentCore._handle_extra_time_request(
        core, {"reason": "làm bài", "extra_minutes": 15, "app": "Notepad"}
    )
    assert r["ok"]
    assert client.create_request.call_args.kwargs["context"] == {"app": "notepad"}
    AgentCore._handle_extra_time_request(core, {"reason": "làm bài", "extra_minutes": 15})
    assert client.create_request.call_args.kwargs["context"] is None


# ---------- 4. Cắt lại kết nối: hỏi lại luật ----------
def test_enforce_retry_skipped_after_unlock(monkeypatch):
    from agent import conn_reset

    monkeypatch.setattr(conn_reset.os, "name", "nt")
    monkeypatch.setattr(conn_reset, "flush_dns_cache_async", lambda: None)
    dropped, timers = [], []
    monkeypatch.setattr(conn_reset, "drop_connections", lambda ips: dropped.append(1) or (1, []))

    class FakeTimer:
        def __init__(self, delay, fn, args=()):
            self.fn, self.args, self.daemon = fn, args, False
            timers.append(self)

        def start(self):
            pass

    class FakeThread(FakeTimer):
        def __init__(self, target, args=(), daemon=False, name=""):
            super().__init__(0, target, args)

    monkeypatch.setattr(conn_reset.threading, "Timer", FakeTimer)
    monkeypatch.setattr(conn_reset.threading, "Thread", FakeThread)
    blocked = {"youtube.com": True}
    conn_reset.enforce_async(["youtube.com"], {"1.2.3.4"}, still_blocked=lambda d: blocked[d])
    timers[0].fn(*timers[0].args)  # lần đầu: luôn cắt
    timers[1].fn(*timers[1].args)  # +30 giây, còn chặn
    blocked["youtube.com"] = False  # bố mẹ mở khóa / bỏ chặn
    timers[2].fn(*timers[2].args)  # +65 giây: thôi
    assert len(dropped) == 2


def test_dns_proxy_passes_recheck(monkeypatch):
    import agent.conn_reset as cr
    from agent import dns_proxy

    calls = []
    monkeypatch.setattr(cr, "enforce_async", lambda d, ips, still_blocked=None: calls.append(still_blocked))
    p = dns_proxy.DNSProxy(MagicMock())
    p.resolver.on_stale(["youtube.com"], {"1.2.3.4"})
    assert calls and calls[0] is not None and calls[0].__self__ is p.resolver


# ---------- 5. Windows Update không bị cắt khi khóa máy ----------
def test_windows_update_subdomains_exempt():
    from shared.allowlist import is_domain_allowed

    for d in (
        "2.au.download.windowsupdate.com",
        "1d.tlu.dl.delivery.mp.microsoft.com",
        "fe3.delivery.mp.microsoft.com",
        "sls.update.microsoft.com",
        "windowsupdate.com",
    ):
        assert is_domain_allowed(d), d
    assert not is_domain_allowed("evilwindowsupdate.com")
    assert not is_domain_allowed("api.msn.com")
    assert not is_domain_allowed("xbox.microsoft.com")  # không miễn cả *.microsoft.com


# ---------- 6. Nhật ký cho trẻ tải lại ngay khi luật đổi ----------
def test_child_views_refreshed_right_after_policy_change(tmp_path):
    from agent.heartbeat import HeartbeatThread

    hb = HeartbeatThread.__new__(HeartbeatThread)
    hb._beats = 1
    hb._views_stale = False
    hb._wake = MagicMock()
    hb.refresh_child_views = MagicMock()
    hb.refresh_child_views_soon()
    assert hb._views_stale and hb._wake.set.called
    import inspect

    src = inspect.getsource(HeartbeatThread._send_once)
    assert "self._views_stale" in src


# ---------- 7. Gỡ cài: báo server, không chặn việc gỡ ----------
def test_uninstall_notice(monkeypatch):
    from agent import config as agent_config
    from agent import installer

    sent = []

    class FakeClient:
        def push_alert(self, kind, details=None, ts=None):
            sent.append((kind, details))
            return {"ok": True}

    monkeypatch.setattr(agent_config, "is_enrolled", lambda: True)
    monkeypatch.setattr("agent.client.ServerClient", FakeClient)
    monkeypatch.setenv("USERNAME", "Admin")
    assert installer.notify_uninstalled(timeout=5)
    assert sent == [("agent_uninstalled", {"user": "Admin"})]

    class SlowClient:
        def push_alert(self, *a, **k):
            time.sleep(3)

    monkeypatch.setattr("agent.client.ServerClient", SlowClient)
    t0 = time.monotonic()
    assert installer.notify_uninstalled(timeout=0.2) is False  # mất mạng: không bắt bộ gỡ chờ
    assert time.monotonic() - t0 < 2
    monkeypatch.setattr(agent_config, "is_enrolled", lambda: False)
    assert installer.notify_uninstalled() is False


def test_uninstaller_passes_flag():
    from pathlib import Path

    iss = (Path(__file__).resolve().parents[3] / "packaging" / "ogk.iss").read_text(encoding="utf-8")
    assert 'Parameters: "--cleanup --uninstalling"' in iss
    # cài đè (PrepareToInstall) vẫn chỉ --cleanup: không báo nhầm "đã gỡ"
    assert "Exec(OldExe, '--cleanup', ''" in iss


def test_main_cleanup_flag(monkeypatch):
    from agent import installer, main

    seen = []
    monkeypatch.setattr(installer, "cleanup", lambda notify_server=False: seen.append(notify_server) or 0)
    monkeypatch.setattr(main, "setup_logging", lambda *a, **k: None)
    for argv, want in ((["--cleanup"], False), (["--cleanup", "--uninstalling"], True)):
        try:
            main.main(argv)
        except SystemExit as e:
            assert e.code == 0
    assert seen == [False, True]


# ---------- 8. Khay: popup hết giờ riêng mời "Xin thêm giờ cho …" ----------
def test_block_popup_offers_app_extra_time(tmp_path, monkeypatch):
    import pytest

    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    posted = []

    class Client:
        def post(self, path, body=None, **k):
            posted.append((path, body))
            return {"ok": True, "message": "Đã gửi"}

        def get(self, path, default=None, **k):
            return default

    def texts(w):
        out = [w.cget("text")] if w.winfo_class() in ("Button", "Label") else []
        for c in w.winfo_children():
            out += texts(c)
        return out

    def press(w, text):
        for c in w.winfo_children():
            if c.winfo_class() == "Button" and c.cget("text") == text:
                c.invoke()
                return True
            if press(c, text):
                return True
        return False

    try:
        ui = tray_ui.TrayUI(client=Client())
        ui.root = root
        n = {
            "type": "app_blocked",
            "subject": "notepad",
            "reason": "Ứng dụng 'notepad' đã dùng hết 1 phút hôm nay",
        }
        ui._show_block_popup(n)
        assert "Con nghĩ bị chặn nhầm" in texts(ui._dialogs["block"])  # chặn thường: như cũ
        ui._show_block_popup({**n, "budget_app": "notepad"})
        popup = ui._dialogs["block"]
        assert "Con nghĩ bị chặn nhầm" not in texts(popup)
        assert press(popup, "Xin thêm giờ cho notepad")
        ask = ui._dialogs["ask"]
        assert ask._ogk_kind == "extra:notepad"
        entry = next(c for c in ask.winfo_children()[-1].winfo_children() if c.winfo_class() == "Entry")
        entry.insert(0, "Con chưa viết xong bài")
        assert press(ask, "Gửi bố mẹ")
        deadline = time.time() + 3
        while not posted and time.time() < deadline:
            root.update()
            time.sleep(0.05)
        assert posted == [
            (
                "/request-extra-time",
                {"reason": "Con chưa viết xong bài", "extra_minutes": 15, "app": "notepad"},
            )
        ]
    finally:
        root.destroy()
