"""Màn hình khóa: nút trình duyệt không bị lợi dụng để thoát khóa; nút mở trang OGK của con.

Lỗi tìm thấy khi chạy thử trên máy ảo: bấm "Mở trình duyệt (trang trường học)"
thì màn khóa thu thành dải nhỏ 10 phút VÀ ngừng canh cửa sổ trước → con dùng
được File Explorer / Settings / Task Manager (thành phần Windows không bị đóng)
trong lúc máy đang khóa; bấm lại để kéo dài mãi.
"""

import pytest

from agent.dns_proxy import ALLOW, BLOCK, FilteringResolver


def test_server_host_never_blocked_even_when_locked():
    r = FilteringResolver(None, upstream_host="127.0.0.1")
    r.update_policy(blocked_domains=["ogk.example.vn"], blocked_categories=[])
    r.set_server_host("ogk.example.vn")
    r.set_locked(True, "Máy đang bị khóa")
    assert r.decide("ogk.example.vn")[0] == ALLOW  # agent vẫn gửi được "xin mở khóa"
    assert r.decide("api.ogk.example.vn")[0] == ALLOW
    assert r.decide("youtube.com")[0] == BLOCK
    assert r.decide("example.vn")[0] == BLOCK  # chỉ đúng tên server, không mở cả tên miền cha
    r.set_server_host("10.255.77.207")  # server dùng IP: không thêm miễn chặn nào
    assert r._server_host is None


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
        """Không thật sự phủ toàn màn hình máy đang chạy test; chỉ ghi lại trạng thái."""

        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self.withdraw()
            self.fake = {}

        def attributes(self, *args):
            if len(args) == 2:
                self.fake[args[0]] = args[1]
                return None
            return super().attributes(*args)

        def geometry(self, *a):
            return None

    monkeypatch.setattr(tray_ui.tk, "Toplevel", FakeTop)
    monkeypatch.setattr(tray_ui, "_force_foreground", lambda w: None)
    opened = []
    monkeypatch.setattr(tray_ui, "launch_emergency_browser", lambda url=None: opened.append(url) or True)
    ui = tray_ui.TrayUI(client=_Client())
    ui.root = _root
    st = {
        "is_locked": True,
        "lock_reasons": ["remote"],
        "emergency_contacts": [{"number": "111", "label": "Bảo vệ trẻ em"}],
        "child_portal_url": "https://10.255.77.207:8000/me",
    }
    ui.state = st
    ov = tray_ui.LockOverlay(ui, st)
    yield tray_ui, ov, opened
    ov.close()


def _texts(w):
    out = [w.cget("text")] if w.winfo_class() in ("Button", "Label") else []
    for c in w.winfo_children():
        out += _texts(c)
    return out


def _press(w, text):
    for c in w.winfo_children():
        if c.winfo_class() == "Button" and c.cget("text") == text:
            c.invoke()
            return True
        if _press(c, text):
            return True
    return False


def test_button_opens_child_ogk_page_not_school(overlay):
    _, ov, opened = overlay
    texts = _texts(ov.win)
    assert "Mở trang OGK của em" in texts
    assert not any("trang trường học)" in t for t in texts)
    assert _press(ov.win, "Mở trang OGK của em")
    assert opened == ["https://10.255.77.207:8000/me"]
    assert ov._compact_until > 0  # thu nhỏ để con dùng trình duyệt


def test_leaving_browser_while_compact_restores_full_lock(overlay, monkeypatch):
    _, ov, _ = overlay
    ov._compact()
    ov._grace_until = 0  # bỏ qua thời gian chờ trình duyệt mở
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "browser")
    ov._guard()
    assert ov._compact_until > 0  # đang ở trình duyệt khẩn cấp → vẫn thu nhỏ
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "foreign")  # sang File Explorer / Settings...
    ov._guard()
    assert ov._compact_until == 0
    assert ov.win.fake.get("-fullscreen") is True and ov.win.fake.get("-topmost") is True


def test_browser_not_allowed_when_not_compact(overlay, monkeypatch):
    _, ov, _ = overlay
    calls = []
    monkeypatch.setattr(ov.win, "lift", lambda *a: calls.append("lift"))
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "browser")
    ov._guard()
    assert calls == ["lift"]


def test_ogk_dialog_does_not_pause_guard(overlay, monkeypatch):
    """Mở hộp "Xin bố mẹ mở khóa" không còn tắt việc canh màn khóa 60 giây."""
    tray_ui, ov, _ = overlay
    monkeypatch.setattr(ov.app, "_ask_unlock", lambda: None)
    ov._ask()
    calls = []
    monkeypatch.setattr(ov.win, "lift", lambda *a: calls.append("lift"))
    monkeypatch.setattr(ov, "_foreground_kind", lambda: "foreign")  # Alt+Tab sang ứng dụng khác
    ov._guard()
    assert calls == ["lift"]
