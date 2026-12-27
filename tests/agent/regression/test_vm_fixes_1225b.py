"""Sáu lỗi M1–M6 thấy khi thử máy ảo ngày 25/12, phần agent.

- M1: nút Tổng đài 111 mở trang báo lỗi của trình duyệt khi trang của Tổng đài ngừng.
- M2: nút trang OGK mở trình duyệt, gặp cảnh báo chứng chỉ rồi đòi đăng nhập.
- M3: khóa máy thì trang trường vỡ giao diện vì kho thư viện dùng chung bị chặn.
- M4: thông báo "Trang web bị chặn" hiện liên tục cho địa chỉ Windows / Edge tự gọi.
- M5: danh sách miễn chặn có hai địa chỉ đã đổi chủ.
- M6: ghép máy lỗi mà không nói nguyên nhân mạng.
"""

import re
import socket
import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from shared.allowlist import SCHOOL_PAGE_PARTS, is_domain_allowed
from shared.background_hosts import is_background_host


@pytest.fixture
def dns(tmp_path, monkeypatch):
    pytest.importorskip("dnslib")
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.dns_proxy import FilteringResolver

    r = FilteringResolver(MagicMock(), upstream_host="127.0.0.1")
    r.told = []
    r._on_blocked = lambda qname, reason: r.told.append(qname)
    r.update_policy([], school_domains=["azota.vn"])
    return r


def _ask(resolver, *hosts):
    from dnslib import DNSRecord

    for h in hosts:
        resolver.resolve(DNSRecord.question(h), None)


# ---------- M3 ----------
def test_m3_school_page_parts_open_while_locked(dns):
    from agent.dns_proxy import ALLOW, BLOCK

    dns.set_locked(True, "Khóa thử")
    assert dns.decide("azota.vn")[0] == ALLOW
    for host in SCHOOL_PAGE_PARTS:
        assert dns.decide(host)[0] == ALLOW, host
    # Đúng tên mới mở; kho phục vụ được cả trang web hoàn chỉnh (unpkg.com) thì không
    for host in ("unpkg.com", "googleapis.com", "x.cdn.jsdelivr.net", "cdn.jsdelivr.net.evil.com"):
        assert dns.decide(host)[0] == BLOCK, host


def test_m3_parents_rule_still_blocks_them(dns):
    from agent.dns_proxy import BLOCK

    dns.update_policy(["jsdelivr.net"])
    for locked in (True, False):
        dns.set_locked(locked, "Khóa thử")
        assert dns.decide("cdn.jsdelivr.net")[0] == BLOCK


# ---------- M4 ----------
SEEN_25_12 = (  # máy ảo lúc 13:57 và Edge hồ sơ trống qua bộ lọc lúc khóa
    "functional.events.data.microsoft.com windows.msn.com arc.msn.com edge.microsoft.com www.bing.com "
    "nav-edge.smartscreen.microsoft.com config.edge.skype.com substrate.office.com mss.office.com "
    "login.live.com clients2.google.com www.googletagmanager.com www.google-analytics.com "
    "stats.g.doubleclick.net connect.facebook.net static.hotjar.com www.googleadservices.com"
).split()
TYPED_BY_CHILD = (
    "youtube.com www.youtube.com bing.com www.msn.com google.com www.google.com docs.google.com "
    "facebook.com teams.microsoft.com outlook.live.com web.skype.com roblox.com xmicrosoft.com"
).split()


@pytest.mark.parametrize("host", SEEN_25_12)
def test_m4_addresses_called_by_the_machine(host):
    assert is_background_host(host)
    assert is_background_host(host.upper() + ".")


@pytest.mark.parametrize("host", TYPED_BY_CHILD)
def test_m4_pages_a_child_opens_are_not_background(host):
    assert not is_background_host(host)


def test_m4_no_popup_for_machine_calls_but_popup_for_the_childs_page(dns, caplog):
    dns.set_locked(True, "Khóa thử")
    with caplog.at_level("INFO", logger="ogk.agent.dns_proxy"):
        _ask(dns, *SEEN_25_12, "youtube.com")
    assert dns.told == ["youtube.com"]
    dns.event_queue.blocked_domain.assert_not_called()  # không làm sai số "lượt bị chặn" của bố mẹ
    assert "functional.events.data.microsoft.com" in caplog.text  # vẫn chặn và vẫn ghi log


def test_m4_parents_own_rule_is_always_told(dns):
    dns.update_policy(["bing.com"])
    _ask(dns, "www.bing.com")
    assert dns.told == ["www.bing.com"]


# ---------- M5 ----------
def test_m5_names_with_new_owners_are_not_exempt():
    assert not is_domain_allowed("111.vn") and not is_domain_allowed("cuuhoa.vn")
    assert is_domain_allowed("tongdai111.vn") and is_domain_allowed("115.vn")


# ---------- màn khóa ----------
@pytest.fixture(scope="module")
def _root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def lock(_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    class FakeTop(tray_ui.tk.Toplevel):
        """Không phủ màn hình máy đang chạy test; chỉ ghi lại trạng thái."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            self.fake, self.sizes = {}, []

        def attributes(self, *args):
            if len(args) == 2:
                self.fake[args[0]] = args[1]
                self.sizes.append(args[0])

        def geometry(self, *a):
            self.sizes += a

    monkeypatch.setattr(tray_ui.tk, "Toplevel", FakeTop)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    opened = []
    monkeypatch.setattr(tray_ui, "launch_emergency_browser", lambda url=None: opened.append(url) or True)
    monkeypatch.setattr(tray_ui, "launch_phone_link", lambda: opened.append("phone") or True)
    ui = tray_ui.TrayUI(client=MagicMock())
    ui.root = _root
    st = {"is_locked": True, "lock_reasons": ["remote"], "lock_text": "Phụ huynh 'me' đã khóa máy từ xa"}
    ui.state = st
    ov = ui._overlay = tray_ui.LockOverlay(ui, {**st, "emergency_contacts": []})
    yield SimpleNamespace(ui=ui, ov=ov, opened=opened, tray_ui=tray_ui, root=_root)
    ov.close()
    for w in ui._dialogs.values():
        w.destroy()


def _pump(root, until, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end and not until():
        root.update()
        time.sleep(0.01)
    return until()


def _texts(w):
    out = [w.cget("text")] if w.winfo_class() in ("Button", "Label") else []
    for c in w.winfo_children():
        out += _texts(c)
    return out


def _press(w, text):
    if w.winfo_class() == "Button" and w.cget("text") == text:
        w.invoke()
        return True
    return any(_press(c, text) for c in w.winfo_children())


def test_m1_hotline_page_opens_when_it_answers(lock, monkeypatch):
    asked = []
    monkeypatch.setattr(lock.tray_ui, "site_answers", lambda host: asked.append(host) or True)
    assert _press(lock.ov.win, "Mở trang Tổng đài 111")
    assert "Đang mở..." in _texts(lock.ov.win)
    lock.ov._open_hotline()  # bấm dồn: không mở hai lần
    assert _pump(lock.root, lambda: lock.opened)
    assert asked == ["tongdai111.vn"] and lock.opened == ["https://tongdai111.vn"]
    assert "Mở trang Tổng đài 111" in _texts(lock.ov.win)


def test_m1_hotline_page_down_tells_child_to_call(lock, monkeypatch):
    monkeypatch.setattr(lock.tray_ui, "site_answers", lambda host: False)
    assert _press(lock.ov.win, "Mở trang Tổng đài 111")
    assert _pump(lock.root, lambda: "hotline" in lock.ui._dialogs)
    box = lock.ui._dialogs["hotline"]
    said = " ".join(_texts(box))
    assert "gọi thẳng số 111" in said and "không vào được" in said
    assert lock.opened == [] and lock.ov._compact_until == 0
    assert _press(box, "Gọi điện (Phone Link)")
    assert lock.opened == ["phone"]


def test_m1_waiting_never_hangs_the_lock_screen(lock, monkeypatch):
    hold = threading.Event()
    monkeypatch.setattr(lock.tray_ui, "site_answers", lambda host: hold.wait(10))
    monkeypatch.setattr(lock.ov, "HOTLINE_WAIT", 0.3)
    t0 = time.monotonic()
    lock.ov._open_hotline()
    assert time.monotonic() - t0 < 0.2  # hỏi ở luồng riêng
    assert _pump(lock.root, lambda: "hotline" in lock.ui._dialogs)
    hold.set()


def test_m1_site_answers():
    from agent.tray_ui import site_answers

    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
        assert site_answers("127.0.0.1", port, 1) is True
    assert site_answers("127.0.0.1", port, 1) is False


def test_m2_board_stays_readable_after_the_lock_screen_returns(lock):
    """Hộp thoại / bảng OGK con đang đọc quá 60 giây không bị màn khóa che mất."""
    board = lock.tray_ui.tk.Toplevel(lock.root)
    lock.ui._info = SimpleNamespace(win=board, alive=lambda: True)
    order = []
    lock.ov.win.attributes = lambda *a: order.append(("khóa", a))
    board.lift = lambda *a: order.append(("bảng", "lift"))
    lock.ov._raise_again()
    assert [x[0] for x in order] == ["khóa", "bảng"]
    assert board.fake["-topmost"] is True
    lock.ov.close()
    assert board.fake["-topmost"] is False  # mở khóa rồi thì thành cửa sổ thường
    lock.ui._info = None
    board.destroy()


def test_m4_strip_says_why_other_pages_do_not_open(lock):
    """NT4: đang dùng trình duyệt lúc khóa thì dải trên cùng luôn ghi lý do."""
    ov = lock.ov
    assert ov.box.winfo_manager() == "place" and ov.strip.winfo_manager() == ""
    ov._compact("browser")
    assert ov.browsing()
    assert ov.box.winfo_manager() == "" and ov.strip.winfo_manager() == "place"
    said = " ".join(_texts(ov.strip))
    assert "Phụ huynh 'me' đã khóa máy từ xa" in said and ".edu.vn" in said and "111" in said
    # Lệnh cuối phải là đặt chỗ: Tk bỏ mất lệnh dời chỗ nếu đặt -topmost ngay sau đó
    left, top, right, bottom = lock.tray_ui._work_area(ov.win)
    w, h, x, y = map(int, re.fullmatch(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)", ov.win.sizes[-1]).groups())
    assert h >= ov.strip.winfo_reqheight() and w == right - left  # không cắt mất chữ
    # Nằm sát trên thanh tác vụ: nằm trên cùng thì che mất thanh địa chỉ của trình duyệt
    assert y > (top + bottom) / 2 and y + h <= bottom
    assert _press(ov.strip, "Quay lại màn khóa")
    assert not ov.browsing() and ov.win.fake["-fullscreen"] is True
    assert ov.box.winfo_manager() == "place" and ov.strip.winfo_manager() == ""


def test_m4_popup_only_when_child_can_browse(lock, monkeypatch):
    shown = []
    monkeypatch.setattr(lock.ui, "_show_block_popup", lambda n: shown.append(n["subject"]))
    web = {"id": 1, "type": "web_blocked", "subject": "youtube.com"}
    lock.ui._handle(("block", web))
    assert shown == []  # màn khóa phủ kín: tab cũ tự gọi
    lock.ui._handle(("block", {"id": 2, "type": "app_blocked", "subject": "game"}))
    assert shown == ["game"]
    lock.ov._compact("phone")
    lock.ui._handle(("block", web))
    assert shown == ["game"]
    lock.ov._compact("browser")
    lock.ui._handle(("block", web))
    assert shown == ["game", "youtube.com"]
    lock.ui._overlay = None  # máy không khóa
    lock.ui._handle(("block", web))
    assert shown == ["game", "youtube.com", "youtube.com"]


# ---------- M6 ----------
def _why(url="https://10.0.2.21:8000", pinned=True):
    from agent.enroll import _why_unreachable

    return _why_unreachable(url, pinned)


def test_m6_says_what_is_wrong_with_the_connection(monkeypatch):
    from agent import enroll, net_watch

    monkeypatch.setattr(net_watch, "ipv4_addresses", lambda: frozenset())
    assert "chưa có mạng" in _why()
    monkeypatch.setattr(net_watch, "ipv4_addresses", lambda: frozenset({("Ethernet", "10.0.2.15")}))

    def answer(error):
        def connect(address, timeout):
            assert address == ("10.0.2.21", 8000)
            if error:
                raise error
            return MagicMock()

        monkeypatch.setattr(enroll.socket, "create_connection", connect)

    answer(TimeoutError())
    said = _why()
    assert "Địa chỉ khác" in said and "phát Wi-Fi từ điện thoại" in said
    answer(ConnectionRefusedError())
    assert "OGK Phụ huynh chưa mở" in _why()
    answer(None)
    assert "không khớp dấu vân tay" in _why() and "dấu vân tay, hoặc" not in _why(pinned=False)


def test_m6_reason_reaches_the_pairing_window():
    from agent import enroll

    with socket.create_server(("127.0.0.1", 0)) as s:
        port = s.getsockname()[1]
    with pytest.raises(enroll.EnrollError) as ei:
        enroll.check_server(f"http://127.0.0.1:{port}")
    assert ei.value.code == enroll.UNREACHABLE
    assert f"http://127.0.0.1:{port}" in ei.value.message and "OGK Phụ huynh chưa mở" in ei.value.message
