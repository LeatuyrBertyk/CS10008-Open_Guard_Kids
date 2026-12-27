"""L17: gỡ cài app phụ huynh phải xóa mục tự khởi động ở hồ sơ của BỐ MẸ, kể cả
khi bộ gỡ chạy bằng tài khoản Administrator khác (nhập ở hộp UAC)."""

import logging

from parent_app import main

EXE = r"C:\Program Files\OGK Phu huynh\OGK-PhuHuynh.exe"
RUN = main.AUTOSTART_KEY
LOG = logging.getLogger("test")


class FakeWinreg:
    """Giả HKEY_USERS: {sid: {tên giá trị Run: dữ liệu}}."""

    HKEY_USERS = "HKU"
    KEY_READ, KEY_SET_VALUE = 1, 2

    def __init__(self, hives):
        self.hives = hives

    def EnumKey(self, root, i):
        keys = list(self.hives)
        if i >= len(keys):
            raise OSError("no more")
        return keys[i]

    def OpenKey(self, root, path, res, access):
        sid, sub = path.split("\\", 1)
        if sub != RUN or self.hives.get(sid) is None:
            raise FileNotFoundError(path)
        hive = self.hives[sid]

        class K:
            def __enter__(s):
                return hive

            def __exit__(s, *a):
                return False

        return K()

    def QueryValueEx(self, key, name):
        if name not in key:
            raise FileNotFoundError(name)
        return key[name], 1

    def DeleteValue(self, key, name):
        del key[name]


def test_removes_only_entries_pointing_to_this_exe():
    reg = FakeWinreg(
        {
            ".DEFAULT": {},
            "S-1-5-21-1-1001": {main.AUTOSTART_VALUE: f'"{EXE}"', "OneDrive": "x"},  # bố mẹ
            "S-1-5-21-1-1001_Classes": {main.AUTOSTART_VALUE: f'"{EXE}"'},
            "S-1-5-21-1-500": {main.AUTOSTART_VALUE: EXE.upper()},  # admin, không ngoặc kép
            "S-1-5-21-1-1002": {main.AUTOSTART_VALUE: r'"D:\OGK khac\OGK-PhuHuynh.exe"'},  # bản cài khác
            "S-1-5-18": None,  # không có khóa Run
        }
    )
    assert main.remove_autostart_all_users(LOG, exe=EXE, winreg=reg) == 2
    assert reg.hives["S-1-5-21-1-1001"] == {"OneDrive": "x"}
    assert reg.hives["S-1-5-21-1-500"] == {}
    assert main.AUTOSTART_VALUE in reg.hives["S-1-5-21-1-1002"]  # giữ nguyên
    assert main.AUTOSTART_VALUE in reg.hives["S-1-5-21-1-1001_Classes"]  # không phải hồ sơ


def test_same_exe_parsing():
    assert main._same_exe(f'"{EXE}" --minimized', EXE)
    assert main._same_exe(EXE.lower(), EXE)
    assert not main._same_exe("", EXE)
    assert not main._same_exe(r'"C:\Khac\OGK-PhuHuynh.exe"', EXE)


def test_cli_flag_exits_without_starting_app(monkeypatch, tmp_path):
    monkeypatch.setattr(main.tempfile, "gettempdir", lambda: str(tmp_path))  # log gỡ cài không ra %TEMP% thật
    called = []
    monkeypatch.setattr(main, "remove_autostart_all_users", lambda log: called.append(1) or 0)
    monkeypatch.setattr(main, "run_app", lambda: (_ for _ in ()).throw(AssertionError("không được mở app")))
    monkeypatch.setattr(main.sys, "platform", "win32")
    assert main.main(["--remove-autostart"]) == 0
    assert called == [1]
    _close_uninstall_log()


def _close_uninstall_log():
    lg = logging.getLogger("ogk.parent.uninstall")
    for h in list(lg.handlers):
        h.close()
        lg.removeHandler(h)


def test_same_exe_folder_name_containing_exe():
    exe = r"C:\Apps\tools.exes\OGK-PhuHuynh.exe"
    assert main._same_exe(exe + " --minimized", exe)  # không ngoặc kép, thư mục có ".exe"
    assert not main._same_exe(r"C:\Apps\tools.exes\Khac.exe", exe)


def test_permission_error_is_logged_not_swallowed(caplog):
    """AG6: PermissionError từng bị gộp chung với FileNotFoundError → mất dấu."""

    class Denied(FakeWinreg):
        def DeleteValue(self, key, name):
            raise PermissionError(5, "Access is denied")

    reg = Denied({"S-1-5-21-1-1001": {main.AUTOSTART_VALUE: f'"{EXE}"'}, "S-1-5-18": None})
    caplog.set_level(logging.INFO, logger="test")
    assert main.remove_autostart_all_users(LOG, exe=EXE, winreg=reg) == 0
    warns = [r for r in caplog.records if r.levelno == logging.WARNING]
    # chỉ hồ sơ bị từ chối quyền mới cảnh báo; hồ sơ thiếu khóa Run thì bỏ qua lặng lẽ
    assert len(warns) == 1 and "S-1-5-21-1-1001" in warns[0].getMessage()


def test_cli_flag_writes_log_file_to_temp(monkeypatch, tmp_path):
    """Bản đóng gói không có console: kết quả gỡ phải nằm trong tệp log ở %TEMP%."""
    monkeypatch.setattr(main.tempfile, "gettempdir", lambda: str(tmp_path))
    monkeypatch.setattr(main, "remove_autostart_all_users", lambda log: 1)
    monkeypatch.setattr(main.sys, "platform", "win32")
    assert main.main(["--remove-autostart"]) == 0
    _close_uninstall_log()
    text = (tmp_path / "OGK-PhuHuynh-uninstall.log").read_text(encoding="utf-8")
    assert "đã xóa 1 mục tự khởi động" in text
