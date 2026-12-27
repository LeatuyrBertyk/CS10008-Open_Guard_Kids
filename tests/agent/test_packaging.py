"""Bản cài OGK-Setup.exe: đường dẫn khi đóng gói, nhận diện khay, tự bật/tắt
lọc DNS, việc của bộ cài, service chờ ghép đôi, cửa sổ ghép đôi ở bản cài.

KHÔNG chạy lệnh thật (PowerShell, icacls, SCM): mọi thao tác hệ thống đi qua
hàm/runner giả.
"""

import json
import sys
import threading
import types
from pathlib import Path

import pytest


# ==========================================
# Đường dẫn
# ==========================================
@pytest.fixture
def frozen(monkeypatch, tmp_path):
    """Giả lập bản cài: sys.frozen + exe nằm trong <tmp>/Program Files/OGK."""
    app = tmp_path / "Program Files" / "OGK"
    app.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(app / "OGK.exe"))
    monkeypatch.setenv("ProgramData", str(tmp_path / "ProgramData"))
    monkeypatch.delenv("OGK_AGENT_DATA_DIR", raising=False)
    return app


def test_paths_dev_mode():
    from agent import paths

    assert not paths.is_frozen()
    assert paths.app_dir() == paths.project_root()
    assert (paths.app_dir() / "agent" / "paths.py").exists()


def test_paths_frozen(frozen, tmp_path):
    from agent import config, paths

    assert paths.is_frozen()
    assert paths.app_dir() == frozen.resolve()
    assert paths.agent_exe() == frozen.resolve() / "OGK.exe"
    assert paths.enroll_exe() == frozen.resolve() / "OGK-GhepDoi.exe"
    assert config.data_dir() == tmp_path / "ProgramData" / "OGK"
    assert config.data_dir().is_dir()


def test_env_data_dir_still_wins(frozen, monkeypatch, tmp_path):
    from agent import config

    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path / "custom"))
    assert config.data_dir() == tmp_path / "custom"


# ==========================================
# Nhận diện khay thật ở bản cài
# ==========================================
def test_tray_command_frozen(frozen):
    from agent import tray_identity

    assert tray_identity.tray_command() == [str(frozen.resolve() / "OGK.exe"), "--tray"]


def _fake_process(monkeypatch, exe, cmd):
    import psutil

    class P:
        def __init__(self, pid):
            pass

        def exe(self):
            return exe

        def cmdline(self):
            return cmd

    monkeypatch.setattr(psutil, "Process", P)


@pytest.mark.parametrize(
    "exe_name, args, ok",
    [
        ("OGK.exe", ["--tray"], True),
        ("OGK.exe", ["--TRAY"], True),
        ("OGK.exe", [], False),
        ("OGK.exe", ["--tray", "--service"], False),
        ("OGK.exe", ["--tray", "--cleanup"], False),
        ("khac.exe", ["--tray"], False),
    ],
)
def test_genuine_tray_frozen(frozen, monkeypatch, exe_name, args, ok):
    from agent import tray_identity

    exe = str(frozen / exe_name)
    _fake_process(monkeypatch, exe, [exe] + args)
    assert tray_identity.is_genuine_tray(4242)[0] is ok


def test_copied_exe_elsewhere_is_rejected(frozen, monkeypatch, tmp_path):
    """Trẻ chép OGK.exe ra Desktop rồi chạy bản sửa đổi → không được nhận là khay thật."""
    from agent import tray_identity

    fake = str(tmp_path / "Desktop" / "OGK.exe")
    _fake_process(monkeypatch, fake, [fake, "--tray"])
    ok, why = tray_identity.is_genuine_tray(4242)
    assert not ok and "lạ" in why


def test_python_tray_rejected_when_frozen(frozen, monkeypatch):
    from agent import tray_identity

    _fake_process(
        monkeypatch, r"C:\Python\pythonw.exe", [r"C:\Python\pythonw.exe", "-I", "main.py", "--tray"]
    )
    assert not tray_identity.is_genuine_tray(4242)[0]


# ==========================================
# Tự bật / tắt lọc DNS
# ==========================================
WIFI = {"index": 12, "name": "Wi-Fi", "servers": ["192.168.1.1"], "static": "", "dhcp": "192.168.1.1"}
LAN = {
    "index": 7,
    "name": "Ethernet",
    "servers": ["8.8.8.8"],
    "static": "8.8.8.8,1.1.1.1",
    "dhcp": "10.0.0.1",
}


def test_parse_adapters_shapes():
    from agent.dns_setup import parse_adapters

    assert parse_adapters("") == []
    assert parse_adapters("không phải json") == []
    one = parse_adapters(json.dumps(WIFI))  # PowerShell trả 1 object khi chỉ có 1 card
    assert one == [
        {"index": 12, "name": "Wi-Fi", "servers": ["192.168.1.1"], "static": [], "dhcp": ["192.168.1.1"]}
    ]
    two = parse_adapters(json.dumps([WIFI, LAN]))
    assert two[1]["static"] == ["8.8.8.8", "1.1.1.1"]


def test_split_servers_drops_garbage():
    from agent.dns_setup import split_servers

    assert split_servers("8.8.8.8, 1.1.1.1 ;rác; 8.8.8.8") == ["8.8.8.8", "1.1.1.1"]
    assert split_servers(None) == []


def test_set_script_uses_only_integers():
    from agent.dns_setup import build_set_script

    script = build_set_script([12, "7"])
    assert "-InterfaceIndex 12 -ServerAddresses ('127.0.0.1','::1')" in script
    assert "-InterfaceIndex 7 " in script and script.endswith("Clear-DnsClientCache")
    assert build_set_script([]) == ""
    with pytest.raises(ValueError):
        build_set_script(["7; Remove-Item C:\\"])


def test_restore_script_static_dhcp_and_loopback():
    from agent.dns_setup import build_restore_script

    script = build_restore_script(
        [(7, ["8.8.8.8", "1.1.1.1"]), (12, []), (3, ["127.0.0.1"]), (4, ["x; evil"])]
    )
    assert "-InterfaceIndex 7 -ServerAddresses ('8.8.8.8','1.1.1.1')" in script
    assert "-InterfaceIndex 12 -ResetServerAddresses" in script
    assert "-InterfaceIndex 3 -ResetServerAddresses" in script  # 127.0.0.1 không phải DNS gốc
    assert "-InterfaceIndex 4 -ResetServerAddresses" in script and "evil" not in script


class FakePS:
    """Runner PowerShell giả: giữ trạng thái DNS của các card."""

    def __init__(self, adapters):
        self.adapters = {a["name"]: dict(a) for a in adapters}
        self.scripts = []

    def __call__(self, script):
        self.scripts.append(script)
        if script.startswith("[Console]"):  # QUERY_SCRIPT
            return json.dumps(list(self.adapters.values()))
        if "-contains '127.0.0.1'" in script:  # CHECK_SCRIPT
            return json.dumps([a["index"] for a in self.adapters.values() if "127.0.0.1" in a["static"]])
        for cmd in script.split("; "):  # chạy lần lượt như PowerShell thật
            for a in self.adapters.values():
                tag = f"-InterfaceIndex {a['index']} "
                if tag + "-ResetServerAddresses" in cmd:
                    a["static"], a["servers"] = "", a["dhcp"].split(",")
                elif tag + "-ServerAddresses " in cmd:
                    ips = [s.strip("'") for s in cmd.split("(")[1].rstrip(")").split(",")]
                    a["static"], a["servers"] = ",".join(ips), [i for i in ips if ":" not in i]
        return ""


def test_apply_then_restore_roundtrip(tmp_path):
    from agent.dns_setup import DnsManager

    ps = FakePS([WIFI, LAN])
    m = DnsManager(tmp_path / "dns_backup.json", runner=ps)
    upstream = m.apply()
    assert upstream == "192.168.1.1"  # Wi-Fi dùng DHCP → DNS của router
    assert all(a["static"].startswith("127.0.0.1") for a in ps.adapters.values())
    backup = m.load_backup()
    assert backup["Wi-Fi"]["static"] == [] and backup["Ethernet"]["static"] == ["8.8.8.8", "1.1.1.1"]

    n = len(ps.scripts)
    assert m.apply() == "192.168.1.1"  # áp lại: không đặt lại card đã lọc
    assert len(ps.scripts) == n + 1  # chỉ truy vấn

    assert m.restore() is True
    assert ps.adapters["Wi-Fi"]["static"] == ""  # về DHCP
    assert ps.adapters["Ethernet"]["static"] == "8.8.8.8,1.1.1.1"  # đúng DNS tĩnh cũ
    assert not (tmp_path / "dns_backup.json").exists()


def test_new_adapter_is_filtered_and_upstream_follows_network(tmp_path):
    """Đổi sang Wi-Fi khác (DHCP cấp DNS mới) → card mới cũng bị lọc, DNS gốc đổi theo."""
    from agent.dns_setup import DnsManager

    ps = FakePS([WIFI])
    m = DnsManager(tmp_path / "b.json", runner=ps)
    m.apply()
    ps.adapters.clear()
    ps.adapters["Wi-Fi 2"] = {
        "index": 20,
        "name": "Wi-Fi 2",
        "servers": ["10.1.1.1"],
        "static": "",
        "dhcp": "10.1.1.1",
    }
    assert m.apply() == "10.1.1.1"
    assert ps.adapters["Wi-Fi 2"]["static"].startswith("127.0.0.1")


def test_leftover_loopback_without_backup_goes_to_dhcp(tmp_path):
    """Agent trước bị tắt đột ngột khi card còn trỏ 127.0.0.1 → không coi 127.0.0.1 là DNS gốc."""
    from agent.dns_setup import DnsManager

    stuck = dict(WIFI, static="127.0.0.1,::1", servers=["127.0.0.1"])
    ps = FakePS([stuck])
    m = DnsManager(tmp_path / "b.json", runner=ps)
    assert m.apply() == "192.168.1.1"
    assert m.load_backup()["Wi-Fi"]["static"] == []
    m.restore()
    assert ps.adapters["Wi-Fi"]["static"] == ""


def test_restore_if_needed_does_nothing_without_backup(tmp_path):
    from agent.dns_setup import DnsManager

    ps = FakePS([WIFI])
    assert DnsManager(tmp_path / "b.json", runner=ps).restore_if_needed() is False
    assert ps.scripts == []


# ==========================================
# AgentCore: chỉ service mới đổi DNS; dừng thì trả lại
# ==========================================
def test_core_dns_guard_and_release(monkeypatch):
    from agent import dns_setup
    from agent.service import AgentCore

    calls = []

    class FakeManager:
        upstreams = ["192.168.1.1"]

        def apply(self):
            calls.append("apply")
            core.stopped.set()
            return "192.168.1.1"

        def restore(self):
            calls.append("restore")

    monkeypatch.setattr(dns_setup, "DnsManager", FakeManager)
    core = AgentCore.__new__(AgentCore)
    core.logger = types.SimpleNamespace(info=lambda *a: None, error=lambda *a: None)
    core.stopped = threading.Event()
    core._dns_lock = threading.Lock()
    core._dns_released = False
    core.dns_manager = None
    from agent.dns_proxy import FilteringResolver

    core.dns_proxy = types.SimpleNamespace(
        servers=["udp"], resolver=FilteringResolver(None, upstream_host="8.8.8.8")
    )

    core._dns_guard_loop()
    assert calls == ["apply"] and core.dns_proxy.resolver.upstream_host == "192.168.1.1"
    core._release_dns()
    assert calls == ["apply", "restore"]
    core.stopped.clear()
    core._dns_guard_loop()  # đã trả DNS → không bật lại nữa
    assert calls == ["apply", "restore"]


def test_wait_until_enrolled():
    from agent.service import wait_until_enrolled

    state = {"n": 0}

    def enrolled():
        state["n"] += 1
        return state["n"] >= 3

    assert wait_until_enrolled(lambda t: False, enrolled, interval=0) is True
    assert wait_until_enrolled(lambda t: True, lambda: False, interval=0) is False


# ==========================================
# Việc của bộ cài
# ==========================================
def test_acl_commands_match_install_service_bat(tmp_path):
    from agent.installer import acl_commands

    data = tmp_path / "OGK"
    cmds = acl_commands(data)
    assert cmds[0] == [
        "icacls",
        str(data),
        "/inheritance:r",
        "/grant:r",
        "*S-1-5-18:(OI)(CI)F",
        "*S-1-5-32-544:(OI)(CI)F",
        "*S-1-5-32-545:(RX)",
    ]
    assert cmds[1] == ["icacls", str(data / "local_token.txt"), "/grant", "*S-1-5-32-545:R"]


def test_service_binpath_quotes_program_files(frozen):
    from agent.installer import service_binpath

    assert service_binpath() == f'"{frozen.resolve() / "OGK.exe"}" --service'


def test_setup_data_creates_token_and_sets_acl(frozen, tmp_path):
    from agent.installer import setup_data

    ran = []
    d = setup_data(run=lambda cmd: ran.append(cmd) or 0)
    assert d == tmp_path / "ProgramData" / "OGK"
    assert (d / "local_token.txt").read_text().strip()
    assert [c[0] for c in ran] == ["icacls", "icacls"]


def test_failure_actions_restart():
    pytest.importorskip("win32service")
    import win32service

    from agent.installer import failure_actions

    fa = failure_actions()
    assert fa["ResetPeriod"] == 60
    assert fa["Actions"] == [(win32service.SC_ACTION_RESTART, ms) for ms in (5000, 10000, 30000)]


# ==========================================
# Điểm vào OGK.exe
# ==========================================
def test_selftest_writes_report(tmp_path):
    from agent.main import run_selftest

    out = tmp_path / "selftest.txt"
    code = run_selftest(str(out))
    text = out.read_text(encoding="utf-8")
    assert code == 0, text
    assert "ĐẠT" in text and "OK   agent.dns_setup" in text


def test_double_click_frozen_shows_message(frozen, monkeypatch):
    from agent import main as agent_main

    shown = []
    monkeypatch.setattr(agent_main, "message_box", lambda text, *a, **k: shown.append(text))
    monkeypatch.setattr(agent_main, "setup_logging", lambda *a: None)
    agent_main.main([])
    assert shown and "Ghép đôi OGK" in shown[0]


def test_tray_without_token_explains_instead_of_cli(frozen, monkeypatch):
    from agent import main as agent_main

    shown = []
    monkeypatch.setattr(agent_main, "message_box", lambda text, *a, **k: shown.append(text))
    assert agent_main.run_tray_only() == 1
    assert "Ghép đôi OGK" in shown[0] and "python" not in shown[0]


# ==========================================
# Cửa sổ ghép đôi ở bản cài
# ==========================================
@pytest.fixture(scope="module")
def _tk():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def tk_root(_tk):
    import tkinter as tk

    win = tk.Toplevel(_tk)
    yield win
    try:
        win.destroy()
    except tk.TclError:
        pass


def _pump(root, until, timeout=5.0):
    import time

    end = time.time() + timeout
    while time.time() < end and not until():
        root.update()
        time.sleep(0.02)
    return until()


SUMMARY = {
    "device_id": 3,
    "child_name": "Bin",
    "server_url": "https://192.168.1.50:8000",
    "pinned": True,
    "weekday_max_minutes": 120,
    "weekend_max_minutes": 180,
    "bedtime_start": None,
    "bedtime_end": None,
    "blocked_categories": [],
}


def test_installed_gui_start_protection(tk_root):
    from agent.enroll_gui import EnrollApp

    calls = []
    app = EnrollApp(tk_root, enroll_fn=lambda *a: SUMMARY, launch_fn=lambda: calls.append(1), installed=True)
    app._show_success(SUMMARY)
    tk_root.update()
    assert app.start_btn["text"] == "Bắt đầu bảo vệ"
    texts = " ".join(
        w.cget("text") for w in app.body.winfo_children() if hasattr(w, "cget") and "text" in w.keys()
    )
    assert "install_service" not in texts and "dev" not in texts
    app.start_dev_agent()
    assert _pump(tk_root, lambda: app.started)
    assert calls == [1] and "đang bảo vệ" in app.status["text"]


def test_installed_gui_start_failure_reenables_button(tk_root):
    from agent.enroll_gui import EnrollApp

    def boom():
        raise RuntimeError("Service OGKAgent chưa chạy được")

    app = EnrollApp(tk_root, enroll_fn=lambda *a: SUMMARY, launch_fn=boom, installed=True)
    app._show_success(SUMMARY)
    app.start_dev_agent()
    assert _pump(tk_root, lambda: not app.busy)
    assert not app.started and "chưa chạy được" in app.status["text"]
    assert str(app.start_btn["state"]) == "normal"


def test_dev_gui_keeps_dev_button(tk_root):
    from agent.enroll_gui import EnrollApp

    app = EnrollApp(tk_root, enroll_fn=lambda *a: SUMMARY, launch_fn=lambda: None, installed=False)
    app._show_success(SUMMARY)
    assert app.start_btn["text"] == "Chạy thử agent (dev)"


def test_data_dir_writable(tmp_path, monkeypatch):
    from agent import enroll_gui

    assert enroll_gui.data_dir_writable() is True
    monkeypatch.setattr(enroll_gui.agent_config, "data_dir", lambda: Path(tmp_path / "khong-ton-tai" / "x"))
    assert enroll_gui.data_dir_writable() is False
