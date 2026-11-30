"""Hồi quy: ở chế độ service, /activity và /tray-status chỉ nhận yêu cầu từ
biểu tượng khay THẬT (token cục bộ trẻ đọc được, nên token thôi là chưa đủ)."""

import json
import subprocess
import sys
import urllib.request

import pytest

from agent import tray_identity as ti


class FakeProc:
    def __init__(self, exe, cmd):
        self._exe, self._cmd = exe, cmd

    def exe(self):
        return self._exe

    def cmdline(self):
        return self._cmd


def _patch_proc(monkeypatch, exe, cmd):
    import psutil

    monkeypatch.setattr(psutil, "Process", lambda pid: FakeProc(exe, cmd))


def test_genuine_tray_accepted(monkeypatch):
    exe = str(__import__("pathlib").Path(sys.executable).parent / "pythonw.exe")
    _patch_proc(monkeypatch, exe, [exe, "-I", str(ti.TRAY_SCRIPT), "--tray"])
    assert ti.is_genuine_tray(12345)[0]


@pytest.mark.parametrize(
    "cmd_builder",
    [
        lambda exe: [exe, str(ti.TRAY_SCRIPT), "--tray"],  # thiếu -I
        lambda exe: [exe, "-I", "-c", "import x", "--tray"],  # script tự viết
        lambda exe: [exe, "-I", r"C:\Users\kid\fake\agent\main.py", "--tray"],  # bản sao mã
        lambda exe: [exe, "-I", str(ti.TRAY_SCRIPT)],  # không phải khay
    ],
)
def test_impostors_rejected(monkeypatch, cmd_builder):
    exe = sys.executable
    _patch_proc(monkeypatch, exe, cmd_builder(exe))
    assert not ti.is_genuine_tray(12345)[0]


def test_other_interpreter_rejected(monkeypatch):
    exe = r"C:\Users\kid\AppData\Local\Programs\Python\Python312\python.exe"
    _patch_proc(monkeypatch, exe, [exe, "-I", str(ti.TRAY_SCRIPT), "--tray"])
    assert not ti.is_genuine_tray(12345)[0]


def test_unknown_pid_rejected():
    assert not ti.is_genuine_tray(None)[0]


def test_local_server_rejects_script_posting_activity(tmp_path, monkeypatch):
    """Tiến trình khác (dù có token) gọi /activity → 403; GET /state vẫn được."""
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.local_cache import LocalCache
    from agent.local_server import LocalServer

    got = []
    srv = LocalServer(
        LocalCache(tmp_path / "c.db"),
        get_status_func=lambda: {"ok": 1},
        on_activity=got.append,
        port=0,
        verify_tray_caller=True,
    )
    srv.start()
    try:
        port = srv.httpd.server_address[1]
        code = (
            "import json,sys,urllib.request\n"
            "req=urllib.request.Request(f'http://127.0.0.1:{sys.argv[1]}/activity',"
            "data=json.dumps({'idle_seconds':99999}).encode(),"
            "headers={'Authorization':'Bearer '+sys.argv[2],'Content-Type':'application/json'})\n"
            "try:\n print(urllib.request.urlopen(req).status)\n"
            "except Exception as e:\n print(getattr(e,'code',e))\n"
        )
        out = subprocess.run(
            [sys.executable, "-c", code, str(port), srv.token], capture_output=True, text=True, timeout=30
        ).stdout.strip()
        assert out == "403", out
        assert got == []
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/state", headers={"Authorization": f"Bearer {srv.token}"}
        )
        assert urllib.request.urlopen(req).status == 200
        # Cùng tiến trình (chế độ dev: lõi + khay chung 1 tiến trình) → được nhận
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/activity",
            method="POST",
            data=json.dumps({"idle_seconds": 1}).encode(),
            headers={"Authorization": f"Bearer {srv.token}", "Content-Type": "application/json"},
        )
        assert urllib.request.urlopen(req).status == 200
        assert got and got[0]["idle_seconds"] == 1
    finally:
        srv.stop()
