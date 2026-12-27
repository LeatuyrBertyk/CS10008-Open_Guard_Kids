"""Chặn tên miền có hiệu lực NGAY với trang đang mở (lỗi: chặn youtube.com
nhưng tab YouTube đang mở vẫn tìm kiếm được).

Không đụng registry, kết nối hay DNS thật: chỉ hàm thuần + giả lập.
"""

import socket
import struct
import types
from unittest.mock import MagicMock

import pytest

dnslib = pytest.importorskip("dnslib")
from dnslib import QTYPE, RR, A, DNSRecord  # noqa: E402


def _resolver(**kw):
    from agent.dns_proxy import FilteringResolver

    calls = []
    r = FilteringResolver(MagicMock(), on_stale=lambda d, ips: calls.append((d, set(ips))), **kw)
    return r, calls


def _answer(name, *ips, ttl=3600):
    rec = DNSRecord.question(name)
    reply = rec.reply()
    for ip in ips:
        reply.add_answer(RR(name, QTYPE.A, rdata=A(ip), ttl=ttl))
    return reply


def test_clamp_ttl_and_answer_ips():
    from agent.dns_proxy import MAX_TTL, answer_ips, clamp_ttl

    rec = _answer("www.youtube.com", "216.239.38.120", "216.239.38.121", ttl=3600)
    clamp_ttl(rec)
    assert all(rr.ttl == MAX_TTL for rr in rec.rr)
    assert answer_ips(rec) == {"216.239.38.120", "216.239.38.121"}
    short = _answer("a.vn", "1.2.3.4", ttl=10)
    assert clamp_ttl(short).rr[0].ttl == 10  # TTL ngắn hơn giữ nguyên


def test_new_block_cuts_recent_connections_once():
    r, calls = _resolver()
    r.update_policy([])
    r._remember("www.youtube.com", _answer("www.youtube.com", "216.239.38.120"))
    r._remember("vnexpress.net", _answer("vnexpress.net", "111.65.250.2"))
    assert calls == []  # luật chưa chặn gì → không cắt

    r.update_policy(["youtube.com"])
    assert calls == [(["youtube.com"], {"216.239.38.120"})]  # tên miền đã chuẩn hóa (bỏ www.)

    r.update_policy(["youtube.com"])  # áp lại cùng luật (heartbeat) → không cắt lần nữa
    assert len(calls) == 1


def test_lock_cuts_everything_except_exempt():
    r, calls = _resolver()
    r.update_policy([])
    r._remember("www.google.com", _answer("www.google.com", "142.250.1.1"))
    r._remember("moet.gov.vn", _answer("moet.gov.vn", "10.0.0.9"))  # miễn chặn (NT6)
    r.set_locked(True, "Hết giờ")
    assert calls == [(["google.com"], {"142.250.1.1"})]
    r.set_locked(True, "Hết giờ")  # vẫn khóa → không gọi lại
    assert len(calls) == 1


def test_expired_entries_ignored(monkeypatch):
    from agent import dns_proxy

    r, calls = _resolver()
    r._remember("www.youtube.com", _answer("www.youtube.com", "216.239.38.120"))
    now = dns_proxy.time.monotonic()
    monkeypatch.setattr(dns_proxy.time, "monotonic", lambda: now + dns_proxy.RECENT_SECONDS + 1)
    r.update_policy(["youtube.com"])
    assert calls == [] and r._recent == {}


def test_resolve_clamps_and_remembers_allowed_answers(monkeypatch):
    r, _ = _resolver()
    r.update_policy([])
    q = DNSRecord.question("vnexpress.net")
    monkeypatch.setattr(r, "_query_upstream", lambda req: _answer("vnexpress.net", "111.65.250.2", ttl=7200))
    out = r.resolve(q, None)
    assert out.rr[0].ttl == 15  # MAX_TTL (60 → 15 giây: sửa 17/12)
    assert r._recent["vnexpress.net"][0] == {"111.65.250.2"}


def test_select_connections_only_web_ports_to_target_ips():
    from agent.conn_reset import select_connections

    def c(ip, port, status="ESTABLISHED", fam=socket.AF_INET):
        return types.SimpleNamespace(family=fam, laddr=("10.0.2.15", 50000), raddr=(ip, port), status=status)

    conns = [
        c("216.239.38.120", 443),
        c("216.239.38.120", 80),
        c("216.239.38.120", 8000),  # không phải cổng web
        c("192.168.1.5", 8000),  # kết nối của agent tới server OGK
        c("1.1.1.1", 443),  # IP khác
        c("216.239.38.120", 443, status="TIME_WAIT"),
        types.SimpleNamespace(family=socket.AF_INET, laddr=("0.0.0.0", 80), raddr=(), status="LISTEN"),
    ]
    got = select_connections(conns, {"216.239.38.120"})
    assert [(x.raddr[1], x.status) for x in got] == [(443, "ESTABLISHED"), (80, "ESTABLISHED")]


def test_tcp_row_network_byte_order():
    from agent.conn_reset import MIB_TCP_STATE_DELETE_TCB, tcp_row_values

    state, la, lp, ra, rp = tcp_row_values(("10.0.2.15", 50000), ("216.239.38.120", 443))
    assert state == MIB_TCP_STATE_DELETE_TCB == 12
    assert struct.pack("<I", ra) == socket.inet_aton("216.239.38.120")
    assert struct.pack("<I", la) == socket.inet_aton("10.0.2.15")
    assert rp == socket.htons(443) and lp == socket.htons(50000)


# ==========================================
# Chính sách Edge/Chrome: tắt QUIC + DoH, gỡ thì trả lại đúng như cũ
# ==========================================
def test_browser_policy_apply_and_remove_roundtrip():
    from agent import browser_policy as bp

    reg = {(r"SOFTWARE\Policies\Google\Chrome", "DnsOverHttpsMode"): ("sz", "secure")}
    read = lambda k, n: reg.get((k, n))  # noqa: E731

    saved = {}
    writes = bp.plan_apply(read, saved)
    assert len(writes) == 6
    assert {(n, t, v) for _, n, t, v in writes} == {
        ("QuicAllowed", "dword", 0),
        ("DnsOverHttpsMode", "sz", "off"),
        ("BuiltInDnsClientEnabled", "dword", 1),  # theo TTL 15 giây của proxy (17/12)
    }
    for k, n, t, v in writes:
        reg[(k, n)] = (t, v)
    assert bp.plan_apply(read, saved) == []  # đã đặt → không ghi lại

    actions = bp.plan_remove(read, saved)
    assert ("set", r"SOFTWARE\Policies\Google\Chrome", "DnsOverHttpsMode", "sz", "secure") in actions
    assert ("delete", r"SOFTWARE\Policies\Microsoft\Edge", "QuicAllowed") in actions
    assert len(actions) == 6


def test_browser_policy_remove_respects_admin_change():
    from agent import browser_policy as bp

    reg = {}
    read = lambda k, n: reg.get((k, n))  # noqa: E731
    saved = {}
    for k, n, t, v in bp.plan_apply(read, saved):
        reg[(k, n)] = (t, v)
    reg[(r"SOFTWARE\Policies\Microsoft\Edge", "QuicAllowed")] = ("dword", 1)  # quản trị viên tự đổi
    actions = bp.plan_remove(read, saved)
    assert not any(a[1:3] == (r"SOFTWARE\Policies\Microsoft\Edge", "QuicAllowed") for a in actions)


def test_browser_policy_restore_keeps_failed_entries(monkeypatch, tmp_path):
    """R3: trả lại lỗi 1 mục → tệp trạng thái giữ đúng mục đó (giá trị gốc);
    lần gỡ sau trả được → tệp bị xóa."""
    import json

    from agent import browser_policy as bp

    chrome_doh = (r"SOFTWARE\Policies\Google\Chrome", "DnsOverHttpsMode")
    reg = {chrome_doh: ("sz", "secure")}
    saved = {}
    for k, n, t, v in bp.plan_apply(lambda k, n: reg.get((k, n)), saved):
        reg[(k, n)] = (t, v)

    state = tmp_path / "browser_policy.json"
    state.write_text(json.dumps(saved), encoding="utf-8")
    monkeypatch.setattr(bp, "_enabled", lambda: True)
    monkeypatch.setattr(bp, "_state_path", lambda: state)
    monkeypatch.setattr(bp, "_reg_read", lambda k, n: reg.get((k, n)))
    monkeypatch.setattr(bp, "_reg_delete", lambda k, n: reg.pop((k, n), None))
    broken = {"on": True}

    def fake_set(k, n, t, v):
        if broken["on"] and (k, n) == chrome_doh:
            raise PermissionError("Access is denied")
        reg[(k, n)] = (t, v)

    monkeypatch.setattr(bp, "_reg_set", fake_set)

    assert bp.remove() == 5  # 5 mục xóa được, mục Chrome DoH lỗi
    left = json.loads(state.read_text(encoding="utf-8"))
    assert left == {bp._id(*chrome_doh): ["sz", "secure"]}
    assert bp.pending_restore() == [bp._id(*chrome_doh)]
    assert reg == {chrome_doh: ("sz", "off")}

    broken["on"] = False
    assert bp.remove() == 1
    assert not state.exists() and bp.pending_restore() == []
    assert reg == {chrome_doh: ("sz", "secure")}  # đúng giá trị gốc của người dùng


def test_browser_policy_noop_outside_installed_build(monkeypatch):
    from agent import browser_policy as bp

    monkeypatch.setattr(bp, "_reg_set", lambda *a: pytest.fail("không được ghi registry khi chạy dev/test"))
    assert bp.apply() == 0 and bp.remove() == 0
