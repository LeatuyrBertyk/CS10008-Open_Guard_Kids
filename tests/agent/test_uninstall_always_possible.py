"""Danh mục cấm #2 — không "chống gỡ": người có quyền quản trị gỡ được OGK ở MỌI lúc.

Lỗi thấy khi chạy thử trên máy ảo: tới giờ ngủ (máy khóa) thì không gỡ được OGK —
màn khóa che Settings và agent đóng cửa sổ bộ gỡ như mọi ứng dụng khác.

Nay: agent không bao giờ đóng bộ gỡ THẬT của OGK (so SHA-256, cả bản sao pha 2 của
Inno Setup trong %TEMP%); màn khóa có nút "Gỡ cài đặt OGK" (Windows hỏi mật khẩu
admin) và nhường chỗ khi bộ gỡ ở cửa sổ trước. Trẻ dùng tài khoản Standard vẫn
không gỡ được (UAC), và không dùng tên "unins000.exe" để lách màn khóa được.
"""

import shutil
import time

import pytest

from agent.uninstaller import UninstallerMatcher, find_uninstaller

KID = r"C:\Users\kid\Downloads"


@pytest.fixture
def install(tmp_path):
    app = tmp_path / "Program Files" / "OGK"
    app.mkdir(parents=True)
    unins = app / "unins000.exe"
    unins.write_bytes(b"MZ-real-uninstaller-" + bytes(range(256)) * 40)
    (app / "OGK.exe").write_bytes(b"MZ-ogk")
    # Inno Setup pha 2: chép NGUYÊN tệp sang %TEMP%\is-XXXX-uninstall.tmp\_unins.tmp
    phase2 = tmp_path / "Temp" / "is-AB12CD-uninstall.tmp"
    phase2.mkdir(parents=True)
    shutil.copy2(unins, phase2 / "_unins.tmp")
    return app, unins, phase2 / "_unins.tmp"


def test_find_uninstaller(install, tmp_path):
    app, unins, _ = install
    assert find_uninstaller(app) == unins
    assert find_uninstaller(tmp_path / "khong-co") is None
    assert find_uninstaller() is None  # chạy từ mã nguồn: không có bộ gỡ


def test_matcher_accepts_real_uninstaller_and_phase2_copy(install, tmp_path):
    app, unins, phase2 = install
    m = UninstallerMatcher(app)
    assert m.available()
    assert m.matches(str(unins))
    assert m.matches(str(phase2))
    # Game đổi tên thành _unins.tmp / unins000.exe ở chỗ khác → khác SHA-256
    fake = tmp_path / "Downloads" / "unins000.exe"
    fake.parent.mkdir()
    fake.write_bytes(b"MZ-game")
    assert not m.matches(str(fake))
    same_size = tmp_path / "Downloads" / "_unins.tmp"
    same_size.write_bytes(b"X" * unins.stat().st_size)  # cùng cỡ, khác nội dung
    assert not m.matches(str(same_size))
    assert not m.matches(None)
    assert not m.matches(str(tmp_path / "khong-ton-tai.exe"))


def test_matcher_follows_reinstall(install):
    app, unins, phase2 = install
    m = UninstallerMatcher(app)
    assert m.matches(str(phase2))
    unins.write_bytes(b"MZ-new-version" * 100)  # cài bản mới → bộ gỡ mới
    assert not m.matches(str(phase2))  # bản sao của bộ gỡ cũ
    assert m.matches(str(unins))


# ---------- agent (service) không đóng bộ gỡ ----------
def _ctl(tmp_path, app, monkeypatch):
    import agent.app_controller as ac
    from agent.app_controller import AppController
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    cache = LocalCache(tmp_path / "c.db")
    ctl = AppController(EventQueue(cache, None), cache=cache)
    ctl.uninstaller = UninstallerMatcher(app)
    return ctl


def test_locked_device_never_kills_ogk_uninstaller(install, tmp_path, monkeypatch):
    app, unins, phase2 = install
    ctl = _ctl(tmp_path, app, monkeypatch)
    ctl.update_policy([])
    ctl.set_locked(True, "Đến giờ ngủ")
    assert ctl.block_decision("unins000.exe", 100, str(unins)) == (None, False)
    assert ctl.block_decision("_unins.tmp", 101, str(phase2)) == (None, False)
    # Tên giống nhưng không phải bộ gỡ thật → vẫn bị đóng khi khóa
    assert ctl.block_reason("unins000.exe", 102, KID + r"\unins000.exe") == "Đến giờ ngủ"
    assert ctl.block_reason("game.exe", 103, KID + r"\game.exe") == "Đến giờ ngủ"


def test_allowlist_mode_and_blocked_names_never_kill_uninstaller(install, tmp_path, monkeypatch):
    app, unins, phase2 = install
    ctl = _ctl(tmp_path, app, monkeypatch)
    ctl.update_policy(["unins000", "_unins"], allowlist_mode=True, allowed_apps=["notepad"])
    assert ctl.block_reason("unins000.exe", 100, str(unins)) is None
    assert ctl.block_reason("_unins.tmp", 101, str(phase2)) is None
    assert ctl.block_reason("game.exe", 103, KID + r"\game.exe")  # chế độ cho phép vẫn chặn app khác


# ---------- màn khóa ----------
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


class _Client:
    def post(self, *a, **k):
        return {"ok": True}

    def get(self, path, default=None, **k):
        return default


@pytest.fixture
def overlay(_root, tmp_path, monkeypatch, install):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path / "data"))
    from agent import paths, tray_ui

    if not tray_ui.HAS_TK:
        pytest.skip("không có tkinter")
    app, unins, phase2 = install
    # Giả lập bản cài: OGK.exe nằm trong thư mục có unins000.exe
    monkeypatch.setattr(paths, "is_frozen", lambda: True)
    monkeypatch.setattr(paths, "app_dir", lambda: app)

    class FakeTop(tray_ui.tk.Toplevel):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            self.fake = {}

        def attributes(self, *args):
            if len(args) == 2:
                self.fake[args[0]] = args[1]
                return None
            return super().attributes(*args)

        def geometry(self, *a):
            return None

    monkeypatch.setattr(tray_ui.tk, "Toplevel", FakeTop)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    started = []
    monkeypatch.setattr("os.startfile", lambda p: started.append(p), raising=False)
    ui = tray_ui.TrayUI(client=_Client())
    ui.root = _root
    st = {"is_locked": True, "lock_reasons": ["schedule"], "emergency_contacts": []}
    ui.state = st
    ov = tray_ui.LockOverlay(ui, st)
    yield tray_ui, ov, started, install
    ov.close()


def _press(w, prefix):
    for c in w.winfo_children():
        if c.winfo_class() == "Button" and str(c.cget("text")).startswith(prefix):
            c.invoke()
            return True
        if _press(c, prefix):
            return True
    return False


def test_lock_screen_has_uninstall_button_that_runs_real_uninstaller(overlay):
    _, ov, started, (app, unins, _) = overlay
    assert _press(ov.win, "Gỡ cài đặt OGK")
    assert started == [str(unins)]  # ShellExecute → Windows hỏi mật khẩu quản trị
    assert ov._compact_for == "uninstall" and ov._compact_until > 0


def test_no_uninstall_button_when_running_from_source(_root, monkeypatch, tmp_path):
    from agent import paths, tray_ui

    if not tray_ui.HAS_TK:
        pytest.skip("không có tkinter")
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(paths, "is_frozen", lambda: False)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    ui = tray_ui.TrayUI(client=_Client())
    ui.root = _root
    ov = tray_ui.LockOverlay(ui, {"emergency_contacts": []})
    try:
        ov.win.withdraw()
        assert not _press(ov.win, "Gỡ cài đặt OGK")
    finally:
        ov.close()


def test_overlay_yields_to_uninstaller_then_restores(overlay, monkeypatch):
    _, ov, _, _ = overlay
    lifts = []
    monkeypatch.setattr(ov.win, "lift", lambda *a: lifts.append("lift"))
    # Bộ gỡ (đã qua UAC) ở cửa sổ trước → màn khóa tự thu nhỏ, không kéo lên đè
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "uninstaller")
    ov._guard()
    assert ov._compact_for == "uninstall" and ov._compact_until > 0 and lifts == []
    # Trong lúc gỡ mà chuyển sang cửa sổ khác → phủ lại ngay (không lợi dụng để thoát khóa)
    ov._grace_until = 0
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "foreign")
    ov._guard()
    assert ov._compact_until == 0 and lifts == ["lift"]
    assert ov.win.fake.get("-fullscreen") is True


def test_cancelled_uac_restores_full_lock(overlay, monkeypatch):
    _, ov, _, _ = overlay
    assert _press(ov.win, "Gỡ cài đặt OGK")
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "ok")  # hủy UAC → quay lại màn khóa
    ov._guard()
    assert ov._compact_until > 0  # còn đang chờ người lớn nhập mật khẩu
    ov._uninstall_until = time.monotonic() - 1
    ov._uninstaller_seen = time.monotonic() - ov.UNINSTALL_IDLE - 1
    ov._guard()
    assert ov._compact_until == 0 and ov.win.fake.get("-fullscreen") is True


def test_foreground_kind_identifies_uninstaller(overlay, monkeypatch, tmp_path):
    tray_ui, ov, _, (app, unins, phase2) = overlay
    import psutil

    procs = {}

    class FakeProc:
        def __init__(self, pid):
            self._name, self._exe = procs[pid]

        def name(self):
            return self._name

        def exe(self):
            if self._exe is None:
                raise psutil.AccessDenied()  # tiến trình đã nâng quyền admin của tài khoản khác
            return self._exe

    monkeypatch.setattr(psutil, "Process", FakeProc)
    fake = tmp_path / "unins000.exe"
    fake.write_bytes(b"MZ-game")
    procs.update(
        {
            11: ("_unins.tmp", str(phase2)),  # bộ gỡ thật, pha 2
            12: ("unins000.exe", None),  # đã nâng quyền: không đọc được exe
            13: ("unins000.exe", str(fake)),  # trẻ đổi tên game
            14: ("explorer.exe", r"C:\Windows\explorer.exe"),
        }
    )
    for pid, want in ((11, "uninstaller"), (12, "uninstaller"), (13, "foreign"), (14, "foreign")):
        monkeypatch.setattr(tray_ui, "_foreground_pid", lambda pid=pid: pid)
        assert ov._foreground_kind() == want, pid
