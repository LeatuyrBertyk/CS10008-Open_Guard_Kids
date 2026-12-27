"""Bắt tay WebSocket chạy THẬT (uvicorn / websockets + TLS thật), không qua TestClient.

AG1: server từ chối token sai bằng close 1008. Gọi close() trước accept() thì
Uvicorn thật trả HTTP 403; TestClient che mất khác biệt này.

AG5.4: agent phải so dấu vân tay SHA-256 TRƯỚC khi gửi request Upgrade có
Authorization: Bearer. Nếu so sau, server giả đã lấy được token.
"""

import asyncio
import logging
import ssl

import pytest


def test_bad_token_closed_with_1008_on_real_uvicorn(live_server):
    import websockets
    from websockets.exceptions import ConnectionClosed, InvalidStatus

    base, _ = live_server
    url = base.replace("http://", "ws://") + "/ws/agent/1"

    async def go():
        async with websockets.connect(
            url, additional_headers={"Authorization": "Bearer token-gia"}, open_timeout=5
        ) as ws:
            await ws.recv()

    with pytest.raises(ConnectionClosed) as ei:
        try:
            asyncio.run(go())
        except InvalidStatus as e:  # 403 ở bước bắt tay = lỗi AG1
            pytest.fail(f"server từ chối bằng HTTP {e.response.status_code}, không phải close 1008")
    assert ei.value.rcvd.code == 1008


def _tls_server_ctx(tmp_path):
    from server import certs

    fp, _ = certs.generate(tmp_path, days=1)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(tmp_path / "cert.pem", tmp_path / "key.pem")
    return ctx, fp


def _run_agent_against(tmp_path, monkeypatch, pin):
    """Server websockets TLS thật ghi lại header của mọi request Upgrade nhận được."""
    from websockets.asyncio.server import serve

    from agent import config as agent_config
    from agent.ws_client import AgentWebSocketClient

    ctx, real_fp = _tls_server_ctx(tmp_path)
    seen = []

    def process_request(conn, request):
        seen.append(request.headers.get("Authorization"))

    async def handler(ws):
        await ws.send('{"type": "hello"}')

    async def go():
        async with serve(handler, "127.0.0.1", 0, ssl=ctx, process_request=process_request) as srv:
            port = srv.sockets[0].getsockname()[1]
            cfg = {"server_url": f"https://127.0.0.1:{port}", "server_cert_sha256": pin(real_fp)}
            monkeypatch.setattr(agent_config, "load_config", lambda: cfg)
            ws = AgentWebSocketClient(token_provider=lambda: "BI-MAT-THIET-BI")
            await asyncio.wait_for(ws.connect_and_listen(1), timeout=10)

    asyncio.run(go())
    return seen


def test_wrong_pin_never_sends_token(tmp_path, monkeypatch, caplog):
    caplog.set_level(logging.ERROR, logger="ogk.agent.ws")
    seen = _run_agent_against(tmp_path, monkeypatch, pin=lambda fp: "00" * 32)
    assert seen == []  # server giả không nhận được request nào, kể cả token
    assert "KHÔNG khớp" in caplog.text


def test_right_pin_connects_with_bearer(tmp_path, monkeypatch):
    seen = _run_agent_against(tmp_path, monkeypatch, pin=lambda fp: fp)
    assert seen == ["Bearer BI-MAT-THIET-BI"]
