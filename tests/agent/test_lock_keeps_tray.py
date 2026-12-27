"""Lỗi thử trên máy ảo (bản cài): bấm "Khóa tức thì" → máy con không hiện màn khóa,
không thấy thông báo; khóa báo trước 60 giây → hết đếm ngược "không bị gì", một lúc
sau mới khóa.

Nguyên nhân: khay OGK.exe --tray do khóa Run (HKLM) chạy lúc đăng nhập → tiến trình
cha là explorer, không phải service, và tên không phải python → AppController không
nhận ra là của OGK. Máy vừa khóa, khay đang có cửa sổ (đếm ngược / màn khóa) → bị đóng
như ứng dụng thường; watchdog chạy lại khay sau một lúc mới thấy màn khóa.
"""

from tests.agent.test_allowlist_budgets import _ctl
from tests.agent.test_lock_soft_kill import _FakeProc, _scan


def _frozen_install(monkeypatch, tmp_path):
    from agent import paths

    inst = tmp_path / "Program Files" / "OGK"
    inst.mkdir(parents=True)
    monkeypatch.setattr(paths, "is_frozen", lambda: True)
    monkeypatch.setattr(paths, "app_dir", lambda: inst)
    return inst


def test_locked_scan_keeps_installed_tray_and_enroll_window(tmp_path, monkeypatch):
    inst = _frozen_install(monkeypatch, tmp_path)
    ctl, _ = _ctl(tmp_path)
    ctl.set_locked(True, "Phụ huynh 'pa' đã khóa máy từ xa")
    tray = _FakeProc(6001, "OGK.exe", str(inst / "OGK.exe"))
    enroll = _FakeProc(6002, "OGK-GhepDoi.exe", str(inst / "OGK-GhepDoi.exe"))
    game = _FakeProc(6003, "Zalo.exe", r"C:\Users\Kid\AppData\Local\Zalo\Zalo.exe")
    _scan(monkeypatch, ctl, [tray, enroll, game], {6001, 6002, 6003})
    assert tray.terminated == 0 and enroll.terminated == 0
    assert game.terminated == 1  # ứng dụng thường vẫn bị đóng khi khóa


def test_renamed_game_outside_install_dir_not_exempt(tmp_path, monkeypatch):
    _frozen_install(monkeypatch, tmp_path)
    ctl, _ = _ctl(tmp_path)
    ctl.set_locked(True, "khóa")
    fake = _FakeProc(6004, "OGK.exe", r"C:\Users\Kid\Downloads\OGK.exe")
    _scan(monkeypatch, ctl, [fake], {6004})
    assert fake.terminated == 1


def test_allowlist_mode_keeps_tray(tmp_path, monkeypatch):
    inst = _frozen_install(monkeypatch, tmp_path)
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy([], allowlist_mode=True, allowed_apps=["winword"])
    tray = _FakeProc(6005, "OGK.exe", str(inst / "ogk.exe"))  # Windows không phân biệt hoa/thường
    _scan(monkeypatch, ctl, [tray], {6005})
    assert tray.terminated == 0


def test_dev_mode_does_not_exempt_by_path(tmp_path):
    from agent.app_controller import is_ogk_binary
    from agent.paths import agent_exe

    assert is_ogk_binary(str(agent_exe())) is False  # dev: khay là python, đã có quy tắc riêng
    assert is_ogk_binary(None) is False


def test_long_path_prefix_and_short_name_still_match(tmp_path, monkeypatch):
    r"""psutil có thể trả \\?\C:\... hoặc tên ngắn 8.3; app_dir() là dạng thường."""
    import os

    from agent.app_controller import is_ogk_binary

    inst = _frozen_install(monkeypatch, tmp_path)
    exe = inst / "OGK.exe"
    exe.write_bytes(b"")
    assert is_ogk_binary("\\\\?\\" + str(exe))
    try:
        import ctypes

        buf = ctypes.create_unicode_buffer(512)
        n = ctypes.windll.kernel32.GetShortPathNameW(str(exe), buf, 512)
        short = buf.value if n else ""
    except (AttributeError, OSError):
        short = ""
    if short and os.path.normcase(short) != os.path.normcase(str(exe)):
        assert is_ogk_binary(short)


def test_exe_access_denied_falls_back_safely(tmp_path, monkeypatch):
    """proc.exe() ném AccessDenied → không miễn (không biết đường dẫn), không vỡ vòng quét."""
    _frozen_install(monkeypatch, tmp_path)
    ctl, _ = _ctl(tmp_path)
    ctl.set_locked(True, "khóa")

    class Denied(_FakeProc):
        def exe(self):
            import psutil

            raise psutil.AccessDenied(self.pid)

    p = Denied(6006, "Zalo.exe", None)
    del p.info["exe"]  # buộc _is_protected gọi proc.exe()
    _scan(monkeypatch, ctl, [p], {6006})
    assert p.terminated == 1
