"""Hồi quy: trẻ tắt biểu tượng khay → service chạy lại khay (báo phụ huynh)
trước; chỉ dừng hẳn khi chạy lại nhiều lần vẫn không có khay (F5/NT1)."""

import logging
import threading
from types import SimpleNamespace

import agent.service as svc
import agent.tray_identity as ti


def _fake_core(alive_after=None):
    calls = {"launch": 0, "alerts": [], "stopped_why": None}
    stopped = threading.Event()

    def tray_alive():
        return alive_after is not None and calls["launch"] >= alive_after

    def stop_no_tray(why):
        calls["stopped_why"] = why
        stopped.set()

    core = SimpleNamespace(
        stopped=stopped,
        logger=logging.getLogger("t"),
        probe=SimpleNamespace(tray_alive=tray_alive),
        _user_logged_on=lambda: True,
        events=SimpleNamespace(alert=lambda kind, d=None: calls["alerts"].append(kind)),
        _stop_no_tray=stop_no_tray,
    )
    return core, calls


def _run(monkeypatch, core, calls):
    monkeypatch.setattr(svc, "TRAY_GRACE_SECONDS", 0)
    monkeypatch.setattr(svc, "TRAY_RELAUNCH_WAIT_SECONDS", 0)
    monkeypatch.setattr(svc, "TRAY_CHECK_SECONDS", 0.01)

    def fake_launch():
        calls["launch"] += 1
        return True

    monkeypatch.setattr(ti, "launch_tray", fake_launch)
    t = threading.Thread(target=svc.AgentCore._tray_watchdog, args=(core,), daemon=True)
    t.start()
    t.join(3)
    core.stopped.set()
    t.join(1)


def test_relaunch_then_stop_when_tray_never_returns(monkeypatch):
    core, calls = _fake_core(alive_after=None)
    _run(monkeypatch, core, calls)
    assert calls["launch"] == svc.TRAY_RELAUNCH_ATTEMPTS
    assert calls["alerts"].count("tray_restarted") == svc.TRAY_RELAUNCH_ATTEMPTS
    assert calls["stopped_why"] and "chạy lại" in calls["stopped_why"]


def test_relaunch_succeeds_agent_keeps_running(monkeypatch):
    core, calls = _fake_core(alive_after=1)
    _run(monkeypatch, core, calls)
    assert calls["launch"] == 1
    assert calls["stopped_why"] is None
