"""Sửa lỗi thử máy ảo 17/12 (đợt 2).

1. nslookup "No response from server": DNS của card mạng = 127.0.0.1, ::1 nhưng
   proxy chỉ nghe 127.0.0.1 → nghe thêm ::1.
2. Khay: hạn mức tách phần bố mẹ cho thêm hôm nay.
3. Nhãn "lượt" tên miền → "số lần (mỗi 10 phút tính 1)".
4. Chặn/bỏ chặn youtube nhanh hơn: TTL 15 giây, BuiltInDnsClientEnabled, cắt
   lại ở 10/20/35/65 giây, chặn kèm tên miền đi kèm (googlevideo.com...).
"""

import socket
import time
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]


def _resolver():
    from agent.dns_proxy import FilteringResolver

    return FilteringResolver(MagicMock(), upstream_host="192.0.2.1")


def _remember(r, domain, ip="203.0.113.7"):
    from dnslib import QTYPE, RR, A, DNSRecord

    rec = DNSRecord.question(domain).reply()
    rec.add_answer(RR(domain, QTYPE.A, rdata=A(ip), ttl=15))
    r._remember(domain, rec)


# ---------- 4a. Tên miền đi kèm ----------
def test_companion_owners_table():
    from shared.classification import companion_owners

    assert companion_owners("rr3---sn-8qj-i5oe.googlevideo.com") == ("youtube.com", "youtubekids.com")
    assert companion_owners("i.ytimg.com") == ("youtube.com", "youtubekids.com")
    assert companion_owners("youtu.be") == ("youtube.com",)
    assert companion_owners("notgooglevideo.com") == ()
    assert companion_owners("wikipedia.org") == ()


def test_blocking_youtube_blocks_video_servers():
    from agent.dns_proxy import ALLOW, BLOCK

    r = _resolver()
    host = "rr3---sn-8qj-i5oe.googlevideo.com"
    assert r.decide(host)[0] == ALLOW  # chưa chặn gì
    r.update_policy(["youtube.com"])
    action, reason = r.decide(host)
    assert action == BLOCK and "youtube.com" in reason
    assert r.decide("i.ytimg.com")[0] == BLOCK
    assert r.decide("youtu.be")[0] == BLOCK
    assert r.decide("www.google.com")[0] == ALLOW  # không chặn lan sang Google
    r.update_policy([])
    assert r.decide(host)[0] == ALLOW  # bỏ chặn → mở lại


def test_youtube_kids_in_use_keeps_video_servers():
    """Chặn youtube.com nhưng con đang xem YouTube Kids: googlevideo vẫn mở."""
    from agent.dns_proxy import ALLOW, BLOCK

    r = _resolver()
    r.update_policy(["youtube.com"])
    assert r.decide("x.googlevideo.com")[0] == BLOCK
    _remember(r, "www.youtubekids.com")
    assert r.decide("x.googlevideo.com")[0] == ALLOW
    assert r.decide("youtu.be")[0] == BLOCK  # chỉ youtube.com dùng → vẫn chặn
    # YouTube Kids cũng bị chặn → không còn lý do mở
    r.update_policy(["youtube.com", "youtubekids.com"])
    assert r.decide("x.googlevideo.com")[0] == BLOCK


def test_youtube_kids_used_long_ago_does_not_count(monkeypatch):
    from agent import dns_proxy
    from agent.dns_proxy import BLOCK

    r = _resolver()
    r.update_policy(["youtube.com"])
    _remember(r, "www.youtubekids.com")
    later = time.monotonic() + dns_proxy.COMPANION_ACTIVE_SECONDS + 5
    monkeypatch.setattr(dns_proxy.time, "monotonic", lambda: later)
    assert r.decide("x.googlevideo.com")[0] == BLOCK


def test_companion_follows_category_and_allow_lists():
    from agent.dns_proxy import ALLOW, BLOCK

    r = _resolver()
    r.update_policy([], blocked_categories=["entertainment"])  # youtube + youtubekids đều thuộc nhóm
    assert r.decide("x.googlevideo.com")[0] == BLOCK
    # bố mẹ "luôn cho phép" youtube.com → máy chủ video của nó cũng được
    r.update_policy([], allowed_domains=["youtube.com"], blocked_categories=["entertainment"])
    assert r.decide("x.googlevideo.com")[0] == ALLOW
    # cho phép thẳng tên miền đi kèm
    r.update_policy(["youtube.com"], allowed_domains=["googlevideo.com"])
    assert r.decide("x.googlevideo.com")[0] == ALLOW


def test_companion_block_is_quiet_but_main_block_notifies(monkeypatch):
    """googlevideo.com bị chặn kèm: không popup/sự kiện riêng (trang chính đã báo)."""
    from dnslib import DNSRecord

    r = _resolver()
    r.update_policy(["youtube.com"])
    calls = []
    monkeypatch.setattr(r, "_on_blocked", lambda q, reason: calls.append(q))
    r.resolve(DNSRecord.question("x.googlevideo.com"), None)
    assert calls == []
    r.resolve(DNSRecord.question("www.youtube.com"), None)
    assert calls == ["www.youtube.com"]
    # máy đang khóa: vẫn báo như trước
    r.set_locked(True, "Bố mẹ khóa máy")
    r.resolve(DNSRecord.question("x.googlevideo.com"), None)
    assert calls[-1] == "x.googlevideo.com"


def test_blocking_youtube_cuts_open_video_connections():
    """Tab đang phát video: kết nối tới googlevideo.com cũng bị cắt."""
    got = []
    from agent.dns_proxy import FilteringResolver

    r = FilteringResolver(
        MagicMock(), upstream_host="192.0.2.1", on_stale=lambda d, ips: got.append((d, ips))
    )
    _remember(r, "www.youtube.com", "203.0.113.1")
    _remember(r, "rr1---sn-abc.googlevideo.com", "203.0.113.2")
    _remember(r, "vi.wikipedia.org", "203.0.113.3")
    r.update_policy(["youtube.com"])
    domains, ips = got[0]
    assert domains == ["rr1---sn-abc.googlevideo.com", "youtube.com"]
    assert ips == {"203.0.113.1", "203.0.113.2"}


# ---------- 4b. Hiệu lực nhanh hơn ----------
def test_faster_effect_constants():
    from agent import browser_policy, conn_reset, dns_proxy

    assert dns_proxy.MAX_TTL == 15
    assert conn_reset.ENFORCE_RETRY_DELAYS[0] <= 10
    assert max(conn_reset.ENFORCE_RETRY_DELAYS) > 60  # vẫn quá hạn bộ đệm 60 giây (bộ phân giải Windows)
    assert list(conn_reset.ENFORCE_RETRY_DELAYS) == sorted(conn_reset.ENFORCE_RETRY_DELAYS)
    assert ("BuiltInDnsClientEnabled", "dword", 1) in browser_policy.VALUES


# ---------- 1. Proxy nghe cả ::1 ----------
def test_proxy_listens_on_ipv4_and_ipv6(monkeypatch):
    from agent import dns_proxy

    seen = []

    class FakeServer:
        def __init__(self, resolver, port, address, tcp):
            seen.append((address, tcp))

        def start_thread(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(dns_proxy, "DNSServer", FakeServer)
    monkeypatch.setattr(dns_proxy.DNSProxy, "_start_block_page", lambda self: None)
    p = dns_proxy.DNSProxy(event_queue=None)
    p.start(port=53)
    assert sorted(seen) == [("127.0.0.1", False), ("127.0.0.1", True), ("::1", False), ("::1", True)]
    assert len(p.servers) == 4


def test_proxy_ipv6_failure_only_warns(monkeypatch, caplog):
    """Máy tắt IPv6: chỉ cảnh báo, proxy IPv4 vẫn chạy."""
    from agent import dns_proxy

    class FakeServer:
        def __init__(self, resolver, port, address, tcp):
            if ":" in address:
                raise OSError(10047, "Address family not supported")

        def start_thread(self):
            pass

        def stop(self):
            pass

    monkeypatch.setattr(dns_proxy, "DNSServer", FakeServer)
    monkeypatch.setattr(dns_proxy.DNSProxy, "_start_block_page", lambda self: None)
    p = dns_proxy.DNSProxy(event_queue=None)
    with caplog.at_level("INFO"):
        p.start(port=53)
    assert len(p.servers) == 2
    assert not [r for r in caplog.records if r.levelname == "ERROR"]
    assert any(r.levelname == "WARNING" and "[::1]:53" in r.getMessage() for r in caplog.records)
    assert "DNS proxy chạy tại 127.0.0.1 cổng 53" in caplog.text


def _free_port():
    for _ in range(50):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s4:
            s4.bind(("127.0.0.1", 0))
            port = s4.getsockname()[1]
            try:
                with socket.socket(socket.AF_INET6, socket.SOCK_DGRAM) as s6:
                    s6.bind(("::1", port))
                return port
            except OSError:
                continue
    pytest.skip("không tìm được cổng trống chung IPv4/IPv6")


def test_real_proxy_answers_over_ipv6(monkeypatch):
    """Proxy thật trả lời truy vấn gửi tới [::1] (như nslookup hỏi máy chủ đầu tiên)."""
    from dnslib import DNSRecord

    if not socket.has_ipv6:
        pytest.skip("máy không có IPv6")
    from agent import dns_proxy

    monkeypatch.setattr(dns_proxy.DNSProxy, "_start_block_page", lambda self: None)
    p = dns_proxy.DNSProxy(event_queue=None)
    p.resolver.update_policy(["example.com"])
    port = _free_port()
    p.start(port=port)
    try:
        for family, host in ((socket.AF_INET6, "::1"), (socket.AF_INET, "127.0.0.1")):
            with socket.socket(family, socket.SOCK_DGRAM) as s:
                s.settimeout(3)
                s.sendto(DNSRecord.question("www.example.com").pack(), (host, port))
                ans = DNSRecord.parse(s.recvfrom(4096)[0])
            assert [str(rr.rdata) for rr in ans.rr] == ["0.0.0.0"], host  # bị chặn, trả lời ngay
    finally:
        p.stop()


# ---------- 2. Khay: tách phần bố mẹ cho thêm ----------
def test_quota_breakdown_shows_granted_minutes():
    from agent.tray_ui import quota_breakdown

    st = {"usage_minutes_today": 17, "limit_today": 68, "current_policy": {"granted_minutes_today": 47}}
    assert (
        quota_breakdown(st)
        == "Đã dùng 17 phút trên 1 giờ 8 phút (21 phút ngày thường + 47 phút bố mẹ cho thêm hôm nay)."
    )
    st = {"usage_minutes_today": 5, "limit_today": 90, "is_weekend": True, "current_policy": {}}
    assert quota_breakdown(st) == "Đã dùng 5 phút trên 1 giờ 30 phút (cuối tuần)."
    assert quota_breakdown({}).startswith("Đã dùng")


# ---------- 3. Nhãn số lần vào tên miền ----------
def test_domain_count_labels_explain_10_minute_window():
    detail = (ROOT / "server/templates/child_detail.html").read_text(encoding="utf-8")
    child = (ROOT / "server/templates/child_view.html").read_text(encoding="utf-8")
    for page in (detail, child):
        assert "lượt" not in page.split("chart-domains")[0][-200:]
        assert "10 phút" in page
    assert '" lượt"' not in detail and '" lượt"' not in child


# ---------- N1/N2: gợi ý giao diện ----------
def test_app_extra_modal_names_the_app_and_removed_device_actions_disabled():
    req = (ROOT / "server/templates/requests.html").read_text(encoding="utf-8")
    assert 'id="grant-label"' in req and "Cộng thêm cho ${btn.dataset.grantFor}" in req
    dash = (ROOT / "server/templates/dashboard.html").read_text(encoding="utf-8")
    assert "!d.agent_removed_at" in dash and "` cho ${esc(r.grant_for)}`" in dash
    detail = (ROOT / "server/templates/child_detail.html").read_text(encoding="utf-8")
    assert "d.agent_removed_at ? removedActions(d)" in detail
    body = detail.split("function removedActions")[1].split("\nfunction ")[0]
    assert "disabled" in body and 'data-act="remove"' in body and 'data-act="lock"' not in body
