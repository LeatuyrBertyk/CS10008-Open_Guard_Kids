"""NT4: tên miền bị chặn → trình duyệt thấy trang giải thích lý do (không phải trang trắng)."""

import urllib.request

from dnslib import DNSRecord

from agent.block_page import BlockPageServer
from agent.dns_proxy import FilteringResolver


def _resolver():
    r = FilteringResolver(None, upstream_host="127.0.0.1")
    r.update_policy(["game.example"], updated_by="Mẹ <Lan>", updated_at="2026-11-30")
    return r


def test_blocked_a_record_points_to_block_page_when_running():
    r = _resolver()
    q = DNSRecord.question("www.game.example", "A")
    assert str(r.resolve(q, None).rr[0].rdata) == "0.0.0.0"
    r.block_ip = "127.0.0.2"
    assert str(r.resolve(q, None).rr[0].rdata) == "127.0.0.2"
    aaaa = r.resolve(DNSRecord.question("www.game.example", "AAAA"), None)
    assert not aaaa.rr  # để trình duyệt dùng IPv4 → tới trang chặn
    # DoH vẫn 0.0.0.0 (không phải trang người dùng mở)
    doh = r.resolve(DNSRecord.question("dns.google", "A"), None)
    assert str(doh.rr[0].rdata) == "0.0.0.0"


def test_block_page_shows_reason_owner_and_escapes_html():
    r = _resolver()
    srv = BlockPageServer(r.explain, host="127.0.0.1", port=0)
    assert srv.start()
    try:
        port = srv.httpd.server_address[1]
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/secret/path?q=1", headers={"Host": "www.game.example"}
        )
        body = urllib.request.urlopen(req, timeout=5).read().decode("utf-8")
        assert "game.example" in body and "danh sách bố mẹ chặn" in body
        assert "Mẹ &lt;Lan&gt;" in body and "<Lan>" not in body
        assert "111" in body
        assert "secret" not in body  # không phản chiếu đường dẫn
    finally:
        srv.stop()


def test_block_page_port_busy_falls_back():
    a = BlockPageServer(lambda d: ("", "", ""), host="127.0.0.1", port=0)
    assert a.start()
    try:
        b = BlockPageServer(lambda d: ("", "", ""), host="127.0.0.1", port=a.httpd.server_address[1])
        assert b.start() is False and not b.running
    finally:
        a.stop()


def test_local_api_port_cannot_be_hijacked(tmp_path, monkeypatch):
    """Tiến trình khác không bind chồng được lên cổng API cục bộ (SO_EXCLUSIVEADDRUSE)."""
    import socket

    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.local_cache import LocalCache
    from agent.local_server import LocalServer

    srv = LocalServer(LocalCache(tmp_path / "c.db"), get_status_func=dict, port=0)
    try:
        port = srv.httpd.server_address[1]
        s = socket.socket()
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
            hijacked = True
        except OSError:
            hijacked = False
        finally:
            s.close()
        assert not hijacked
    finally:
        srv.httpd.server_close()
