"""Khóa máy / chế độ danh sách cho phép chỉ đóng ỨNG DỤNG trẻ đang dùng.

Lỗi tìm thấy khi chạy thử thật (giờ ngủ 21:30): agent đóng cả driver touchpad
(syntpenh), dịch vụ âm thanh Realtek, ShellHost, Widgets, bộ gõ Unikey, thử
đóng DefenderSessionHelper mỗi 2 giây, và đóng luôn server OGK chạy cùng máy.
"""

import os

import pytest

from tests.agent.test_allowlist_budgets import _ctl

WIN = os.environ.get("SystemRoot", r"C:\Windows")


def test_lock_is_soft_but_parent_rules_are_hard(tmp_path):
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy(["minecraft"])
    exe = r"C:\Games\minecraft.exe"
    assert ctl.block_decision("minecraft.exe", 1, exe) == (
        "Ứng dụng 'minecraft' nằm trong danh sách bố mẹ chặn",
        False,
    )
    ctl.set_locked(True, "Đến giờ đi ngủ")
    reason, soft = ctl.block_decision("zalo.exe", 2, r"C:\Users\Bin\AppData\Local\Zalo\Zalo.exe")
    assert reason and soft
    ctl.set_locked(False)
    ctl.update_policy([], allowlist_mode=True, allowed_apps=["winword"])
    reason, soft = ctl.block_decision("zalo.exe", 2, r"C:\Users\Bin\AppData\Local\Zalo\Zalo.exe")
    assert reason and soft


@pytest.mark.parametrize(
    "name, exe, windows, expected",
    [
        # thành phần Windows / driver trong %SystemRoot%: không bao giờ đóng khi khóa
        ("ShellHost.exe", WIN + r"\System32\ShellHost.exe", {10}, False),
        (
            "RtkAudUService64.exe",
            WIN + r"\System32\DriverStore\FileRepository\realtek.inf_amd64\RtkAudUService64.exe",
            {10},
            False,
        ),
        # công cụ người dùng của Windows có cửa sổ: vẫn đóng
        ("notepad.exe", WIN + r"\System32\notepad.exe", {10}, True),
        ("cmd.exe", WIN + r"\System32\cmd.exe", {10}, True),
        # tiến trình nền không cửa sổ (driver touchpad, WebView2, Unikey): không đóng
        ("SynTPEnh.exe", r"C:\Program Files\Synaptics\SynTP\SynTPEnh.exe", {99}, False),
        ("UniKeyNT.exe", r"C:\Users\Bin\Desktop\UniKeyNT.exe", set(), False),
        # ứng dụng có cửa sổ: đóng
        ("Zalo.exe", r"C:\Users\Bin\AppData\Local\Zalo\Zalo.exe", {10}, True),
        # không liệt kê được cửa sổ → chỉ còn quy tắc thư mục Windows
        ("Zalo.exe", r"C:\Users\Bin\AppData\Local\Zalo\Zalo.exe", None, True),
    ],
)
def test_soft_target(name, exe, windows, expected):
    from agent.app_controller import AppController

    assert AppController.soft_target(name, 10, exe, windows) is expected


def test_visible_window_pids_never_reads_titles():
    """NT2: chỉ lấy PID chủ cửa sổ, không gọi GetWindowText."""
    import inspect

    from agent import app_controller

    src = inspect.getsource(app_controller.visible_window_pids)
    assert "GetWindowText" not in src
    pids = app_controller.visible_window_pids()
    assert pids is None or isinstance(pids, set)


class _FakeProc:
    def __init__(self, pid, name, exe, create_time=None, deny=False):
        self.pid = pid
        self.info = {"pid": pid, "name": name, "exe": exe, "create_time": create_time}
        self.deny = deny
        self.terminated = 0

    def ppid(self):
        return 1

    def username(self):
        return r"PC\Kid"

    def cmdline(self):
        return [self.info["name"]]

    def terminate(self):
        self.terminated += 1
        if self.deny:
            import psutil

            raise psutil.AccessDenied(self.pid)

    def wait(self, timeout=None):
        return 0


def _scan(monkeypatch, ctl, procs, windows):
    import psutil

    import agent.app_controller as ac

    monkeypatch.setattr(ac.psutil, "process_iter", lambda *a, **k: list(procs))
    monkeypatch.setattr(psutil, "process_iter", lambda *a, **k: list(procs))
    ctl.window_pids = lambda: windows
    ctl._scan_once()


def test_unknown_create_time_is_still_blocked(tmp_path, monkeypatch):
    """create_time = None (không đọc được) không được hiểu nhầm là 'đã thử dừng'."""
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy(["minecraft"])
    p = _FakeProc(5001, "minecraft.exe", r"C:\Games\minecraft.exe", create_time=None)
    _scan(monkeypatch, ctl, [p], {5001})
    assert p.terminated == 1


def test_access_denied_is_tried_once(tmp_path, monkeypatch):
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy(["stubborn"])
    p = _FakeProc(5002, "stubborn.exe", r"C:\Users\Kid\stubborn.exe", create_time=123.0, deny=True)
    for _ in range(3):
        _scan(monkeypatch, ctl, [p], {5002})
    assert p.terminated == 1
