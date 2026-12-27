"""Sửa lỗi người dùng thấy khi thử máy ảo (16/12).

- NT6: khóa máy đóng mất Phone Link (gọi điện khẩn cấp) → miễn cho Phone Link thật.
- Ứng dụng Store/UWP không được tính giờ: cửa sổ trước thuộc ApplicationFrameHost.
- "Top ứng dụng" chỉ tính ứng dụng đã đóng → agent chốt giờ định kỳ (mỗi phút, từ 25/12).
- Bỏ chặn youtube phải tắt mở lại trình duyệt → xóa bộ đệm DNS khi luật nới, TTL
  câu trả lời "bị chặn" còn 5 giây.
- W1/W4 (phía mạng): cắt lại kết nối ở +30 giây và +65 giây.

Không đụng registry, DNS, kết nối hay tiến trình thật: chỉ hàm thuần + giả lập.
"""

import time
from unittest.mock import MagicMock

import pytest

from shared.allowlist import is_emergency_call_app

PHONE = r"C:\Program Files\WindowsApps\Microsoft.YourPhone_1.24012.105.0_x64__8wekyb3d8bbwe\PhoneExperienceHost.exe"
KID = r"C:\Users\kid\Downloads"


# ---------- Phone Link ----------
def test_phone_link_only_from_windowsapps_package():
    assert is_emergency_call_app("PhoneExperienceHost.exe", PHONE)
    assert is_emergency_call_app("phoneexperiencehost", PHONE.lower())
    # đổi tên game thành PhoneExperienceHost.exe ở thư mục trẻ ghi được: không miễn
    assert not is_emergency_call_app("PhoneExperienceHost.exe", KID + r"\PhoneExperienceHost.exe")
    # đúng thư mục WindowsApps nhưng gói khác
    other = r"C:\Program Files\WindowsApps\Some.Game_1.0_x64__abc\PhoneExperienceHost.exe"
    assert not is_emergency_call_app("PhoneExperienceHost.exe", other)
    # tên khác trong gói Phone Link
    assert not is_emergency_call_app("game.exe", PHONE.replace("PhoneExperienceHost", "game"))
    assert not is_emergency_call_app("PhoneExperienceHost.exe", None)


def _ctl(tmp_path, monkeypatch, queue=None):
    import agent.app_controller as ac
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    cache = LocalCache(tmp_path / "c.db")
    return ac.AppController(queue or EventQueue(cache, None), cache=cache)


def test_lock_keeps_real_phone_link_only(tmp_path, monkeypatch):
    ctl = _ctl(tmp_path, monkeypatch)
    ctl.update_policy([])
    ctl.set_locked(True, "Khóa thử")
    assert ctl.block_reason("PhoneExperienceHost.exe", None, PHONE) is None
    assert ctl.block_reason("PhoneExperienceHost.exe", None, KID + r"\PhoneExperienceHost.exe") == "Khóa thử"
    assert ctl.block_reason("game.exe", None, KID + r"\game.exe") == "Khóa thử"


def test_allowlist_mode_keeps_real_phone_link(tmp_path, monkeypatch):
    ctl = _ctl(tmp_path, monkeypatch)
    ctl.update_policy([], allowlist_mode=True, allowed_apps=["notepad.exe"])
    assert ctl.block_reason("PhoneExperienceHost.exe", None, PHONE) is None
    assert ctl.block_reason("PhoneExperienceHost.exe", None, KID + r"\PhoneExperienceHost.exe")


# ---------- Ứng dụng Store (ApplicationFrameHost) ----------
def test_pick_hosted_pid_prefers_child_process():
    from agent.activity import pick_hosted_pid

    assert pick_hosted_pid(100, [100, 100, 4321, 999]) == 4321  # Store/Notepad Win11
    assert pick_hosted_pid(100, [100]) == 100  # khung chưa có nội dung: giữ khung
    assert pick_hosted_pid(100, []) == 100
    assert pick_hosted_pid(100, [0, 100]) == 100  # pid 0 không hợp lệ


# ---------- Chốt giờ định kỳ ----------
def test_foreground_app_checkpointed_every_minute(tmp_path, monkeypatch):
    import agent.app_controller as ac

    q = MagicMock()
    ctl = _ctl(tmp_path, monkeypatch, queue=q)
    clock = [1000.0]
    monkeypatch.setattr(ac.time, "monotonic", lambda: clock[0])

    ctl._track_foreground(42, "winstore.app.exe", 0.0)
    q.app_start.assert_called_once_with("winstore.app.exe")
    for _ in range(29):  # 29 lần quét × 2 giây = 58 giây: chưa tới 1 phút
        clock[0] += 2
        ctl._track_foreground(42, "winstore.app.exe", 2.0)
    q.app_stop.assert_not_called()
    clock[0] += 2
    ctl._track_foreground(42, "winstore.app.exe", 2.0)
    q.app_stop.assert_called_once_with("winstore.app.exe", 60)  # chốt phút đầu, app vẫn mở
    assert 42 in ctl._tracked

    clock[0] += 2
    ctl._track_foreground(42, "winstore.app.exe", 2.0)
    ctl._finish(42)  # đóng app: chỉ gửi phần còn lại, không đếm trùng
    assert q.app_stop.call_args_list[-1].args == ("winstore.app.exe", 2)
    assert sum(c.args[1] for c in q.app_stop.call_args_list) == 62


# ---------- DNS: bỏ chặn có hiệu lực ngay ----------
dnslib = pytest.importorskip("dnslib")


def _resolver():
    from agent.dns_proxy import FilteringResolver

    relaxed = []
    r = FilteringResolver(MagicMock(), on_stale=lambda d, ips: None, on_relaxed=lambda: relaxed.append(1))
    r.update_policy(["youtube.com"], allowed_domains=["vnexpress.net"], blocked_categories=["games"])
    relaxed.clear()
    return r, relaxed


def test_relax_on_unblock_allow_category_or_unlock():
    r, relaxed = _resolver()
    r.update_policy(["youtube.com", "tiktok.com"], ["vnexpress.net"], ["games"])  # chỉ CHẶN thêm
    assert relaxed == []
    r.update_policy(["tiktok.com"], ["vnexpress.net"], ["games"])  # bỏ chặn youtube
    assert len(relaxed) == 1
    r.update_policy(["tiktok.com"], ["vnexpress.net", "youtube.com"], ["games"])  # thêm "luôn cho phép"
    assert len(relaxed) == 2
    r.update_policy(["tiktok.com"], ["vnexpress.net", "youtube.com"], [])  # bỏ nhóm
    assert len(relaxed) == 3
    r.update_policy(["tiktok.com"], ["vnexpress.net", "youtube.com"], [])  # heartbeat: không đổi
    assert len(relaxed) == 3

    r.set_locked(True, "Khóa thử")
    assert len(relaxed) == 3  # khóa là siết lại, không xóa bộ đệm kiểu "nới"
    r.set_locked(False)
    assert len(relaxed) == 4
    r.set_locked(False)  # đã mở rồi: không gọi lại
    assert len(relaxed) == 4


def test_relax_on_safesearch_off():
    r, relaxed = _resolver()
    r.update_policy(["youtube.com"], ["vnexpress.net"], ["games"], safesearch=True)
    assert relaxed == []
    r.update_policy(["youtube.com"], ["vnexpress.net"], ["games"], safesearch=False)
    assert relaxed == [1]


def test_relax_callback_error_does_not_break_policy():
    from agent.dns_proxy import ALLOW, FilteringResolver

    def boom():
        raise OSError("không chạy được ipconfig")

    r = FilteringResolver(MagicMock(), on_relaxed=boom)
    r.update_policy(["youtube.com"])
    r.update_policy([])
    assert r.decide("youtube.com")[0] == ALLOW


def test_blocked_answer_has_short_ttl():
    from dnslib import DNSRecord

    from agent.dns_proxy import BLOCK_TTL

    r, _ = _resolver()
    assert BLOCK_TTL <= 5
    for qtype in ("A", "AAAA"):
        out = r.resolve(DNSRecord.question("www.youtube.com", qtype), None)
        assert out.rr and all(rr.ttl == BLOCK_TTL for rr in out.rr)
    r.block_ip = "127.0.0.2"  # trang chặn đang chạy
    out = r.resolve(DNSRecord.question("www.youtube.com", "A"), None)
    assert str(out.rr[0].rdata) == "127.0.0.2" and out.rr[0].ttl == BLOCK_TTL


def test_recent_memory_covers_long_sessions():
    from agent.dns_proxy import RECENT_SECONDS

    assert RECENT_SECONDS >= 6 * 60 * 60  # xem YouTube cả buổi rồi mới bị chặn vẫn cắt được


def test_dns_proxy_wires_relax_async():
    from agent import conn_reset, dns_proxy

    p = dns_proxy.DNSProxy(MagicMock())
    assert p.resolver.on_relaxed is conn_reset.relax_async


# ---------- Cắt kết nối lặp lại ----------
def test_enforce_retries_after_browser_dns_cache_expires(monkeypatch):
    from agent import conn_reset

    monkeypatch.setattr(conn_reset.os, "name", "nt")
    flushed, dropped, timers = [], [], []
    monkeypatch.setattr(conn_reset, "flush_dns_cache_async", lambda: flushed.append(1))
    monkeypatch.setattr(
        conn_reset, "drop_connections", lambda ips: dropped.append(set(ips)) or (2, ["msedge.exe"])
    )

    class FakeTimer:
        def __init__(self, delay, fn, args=()):
            self.delay, self.fn, self.args, self.daemon = delay, fn, args, False
            timers.append(self)

        def start(self):
            pass

    class FakeThread(FakeTimer):
        def __init__(self, target, args=(), daemon=False, name=""):
            super().__init__(0, target, args)

    monkeypatch.setattr(conn_reset.threading, "Timer", FakeTimer)
    monkeypatch.setattr(conn_reset.threading, "Thread", FakeThread)

    conn_reset.enforce_async(["youtube.com"], {"216.239.38.120"})
    assert flushed == [1]
    assert [t.delay for t in timers] == [0, 10, 20, 35, 65]  # 17/12: thêm 10, 20 giây (TTL 15)
    assert all(t.delay == 0 or t.daemon for t in timers)
    assert max(conn_reset.ENFORCE_RETRY_DELAYS) > 60  # quá hạn bộ đệm DNS riêng của trình duyệt (60 s)
    for t in timers:
        t.fn(*t.args)
    assert dropped == [{"216.239.38.120"}] * (1 + len(conn_reset.ENFORCE_RETRY_DELAYS))


def test_relax_async_flushes(monkeypatch):
    from agent import conn_reset

    monkeypatch.setattr(conn_reset.os, "name", "nt")
    flushed = []
    monkeypatch.setattr(conn_reset, "flush_dns_cache_async", lambda: flushed.append(1))
    conn_reset.relax_async()
    assert flushed == [1]


# ---------- Màn khóa: nút Phone Link ----------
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


class _Client:
    def post(self, *a, **k):
        return {"ok": True}

    def get(self, path, default=None, **k):
        return default


@pytest.fixture
def overlay(_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    if not tray_ui.HAS_TK:
        pytest.skip("không có tkinter")

    class FakeTop(tray_ui.tk.Toplevel):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()

        def attributes(self, *args):
            if len(args) == 2:
                return None
            return super().attributes(*args)

        def geometry(self, *a):
            return None

    monkeypatch.setattr(tray_ui.tk, "Toplevel", FakeTop)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    monkeypatch.setattr(tray_ui, "launch_emergency_browser", lambda url=None: True)
    phone = []
    monkeypatch.setattr(tray_ui, "launch_phone_link", lambda: phone.append(1) or True)
    ui = tray_ui.TrayUI(client=_Client())
    ui.root = _root
    st = {"is_locked": True, "lock_reasons": ["remote"], "emergency_contacts": []}
    ui.state = st
    ov = tray_ui.LockOverlay(ui, st)
    yield tray_ui, ov, phone
    ov.close()


def _press(w, text):
    for c in w.winfo_children():
        if c.winfo_class() == "Button" and c.cget("text") == text:
            c.invoke()
            return True
        if _press(c, text):
            return True
    return False


def test_lock_screen_phone_link_button(overlay, monkeypatch):
    _, ov, phone = overlay
    assert _press(ov.win, "Gọi điện (Phone Link)")
    assert phone == [1]
    assert ov._compact_until > time.monotonic() and ov._compact_for == "phone"

    # Phone Link ở trước lúc màn khóa đang thu nhỏ: không phủ lại
    raised = []
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "phone")
    monkeypatch.setattr(ov, "_fullscreen", lambda: raised.append("full"))
    monkeypatch.setattr(ov.win, "lift", lambda *a: raised.append("lift"))
    ov._grace_until = 0
    ov._guard()
    assert raised == []
    # Hết lúc thu nhỏ mà Phone Link vẫn ở trước: kéo màn khóa lên
    ov._compact_until = 0
    ov._guard()
    assert "lift" in raised


def test_lock_screen_phone_link_missing_shows_warning(overlay, monkeypatch):
    tray_ui, ov, _ = overlay
    monkeypatch.setattr(tray_ui, "launch_phone_link", lambda: False)
    warned = []
    monkeypatch.setattr(tray_ui.messagebox, "showwarning", lambda *a, **k: warned.append(a[0]))
    ov._compact_until = 0
    assert _press(ov.win, "Gọi điện (Phone Link)")
    assert warned == ["Không mở được Phone Link"]
    assert ov._compact_until == 0  # không thu nhỏ khi không mở được gì
