"""Hồi quy: dừng LocalServer khi chưa start không được treo (shutdown() chờ
serve_forever() mãi mãi) — vd dịch vụ Windows bị dừng giữa lúc khởi động."""

import threading


def test_stop_without_start_does_not_hang(tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.local_cache import LocalCache
    from agent.local_server import LocalServer

    srv = LocalServer(LocalCache(tmp_path / "c.db"), get_status_func=lambda: {})
    t = threading.Thread(target=srv.stop, daemon=True)
    t.start()
    t.join(3)
    assert not t.is_alive(), "LocalServer.stop() treo khi chưa start"
