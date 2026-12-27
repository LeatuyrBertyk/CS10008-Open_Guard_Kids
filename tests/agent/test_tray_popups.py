"""Popup của khay không chồng chất; đếm ngược khóa luôn thấy được; biểu tượng khay được ghim (NT1).

Lỗi tìm thấy khi chạy thử trên máy ảo:
- mỗi cảnh báo / thông báo chặn mở thêm một cửa sổ mới, không tự đóng, chồng lên nhau;
- bấm "Con lưu xong rồi" thì cửa sổ đếm ngược biến mất, con không còn thấy thời gian còn lại;
- Windows 11 giấu biểu tượng khay mới vào mục "^" nên con không thấy khay.
"""

import types

import pytest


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
    def __init__(self):
        self.posts = []

    def post(self, path, body=None, **k):
        self.posts.append((path, body))
        return {"ok": True, "message": "Đã gửi tới bố mẹ."}

    def get(self, path, default=None, **k):
        return default


@pytest.fixture
def app(_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    if not tray_ui.HAS_TK:
        pytest.skip("không có tkinter")
    ui = tray_ui.TrayUI(client=_Client())
    ui.root = _root
    yield tray_ui, ui
    for w in list(ui._dialogs.values()):
        try:
            w.destroy()
        except Exception:
            pass
    if ui._countdown is not None:
        ui._countdown.close()


def _toplevels(root):
    return [w for w in root.winfo_children() if w.winfo_class() == "Toplevel" and w.winfo_exists()]


def test_warnings_and_block_popups_do_not_stack(app):
    _, ui = app
    before = len(_toplevels(ui.root))
    for rem in (10, 5, 1):
        ui._show_warning({"kind": "quota", "remaining_minutes": rem, "message": "Lưu bài nhé"})
    for d in ("a.com", "b.com", "c.com"):
        ui._show_block_popup({"type": "domain_blocked", "subject": d, "reason": "x"})
    # 3 cảnh báo + 3 thông báo chặn → chỉ còn 1 cảnh báo + 1 thông báo chặn (cái mới nhất)
    assert len(_toplevels(ui.root)) - before == 2


def test_ask_dialogs_are_single_instance(app):
    """Các form xin dùng chung MỘT ô: bấm lại cùng nút không mở thêm; bấm nút
    khác thì form mới thay form cũ (lỗi cũ: nhiều form cộng dồn)."""
    _, ui = app
    before = len(_toplevels(ui.root))
    ui._ask_unlock()
    first = ui._dialogs["ask"]
    ui._ask_unlock()
    assert ui._dialogs["ask"] is first  # cùng loại → giữ form đang mở
    ui._ask_extra_time()
    ui._ask_false_block(None)
    ui._ask_task_done({"id": 7, "title": "Đọc sách", "reward_minutes": 10})
    ui._ask_extra_time()
    assert len(_toplevels(ui.root)) - before == 1
    assert ui._dialogs["ask"]._ogk_kind == "extra"


def _widgets(w):
    out = [w]
    for c in w.winfo_children():
        out += _widgets(c)
    return out


def _find(win, cls, text=None):
    return [w for w in _widgets(win) if w.winfo_class() == cls and (text is None or w.cget("text") == text)]


def _assert_fully_visible(root, win, button_text):
    """Lỗi tìm thấy trên máy ảo: hộp thoại bị đặt cố định chiều cao trước khi có
    nội dung → chỉ thấy dải tiêu đề, mất ô nhập và nút Gửi."""
    for _ in range(5):
        root.update()
    assert win.winfo_height() >= win.winfo_reqheight() - 1, (win.winfo_height(), win.winfo_reqheight())
    (btn,) = _find(win, "Button", button_text)
    assert btn.winfo_ismapped()
    assert btn.winfo_rooty() + btn.winfo_height() <= win.winfo_rooty() + win.winfo_height()


@pytest.mark.parametrize(
    "open_form, button, needs_entry",
    [
        (lambda ui: ui._ask_extra_time(), "Gửi bố mẹ", True),
        (
            lambda ui: ui._ask_false_block({"type": "domain_blocked", "subject": "a.com", "reason": "x"}),
            "Gửi bố mẹ",
            True,
        ),
        (
            lambda ui: ui._ask_task_done({"id": 7, "title": "Đọc sách", "reward_minutes": 10}),
            "Báo bố mẹ",
            True,
        ),
        (lambda ui: ui._ask_unlock(), "Gửi bố mẹ", True),
        (
            lambda ui: ui._show_warning({"kind": "quota", "remaining_minutes": 5, "message": "m"}),
            "Con biết rồi",
            False,
        ),
        (
            lambda ui: ui._show_block_popup({"type": "app_blocked", "subject": "x.exe", "reason": "r"}),
            "Con hiểu rồi",
            False,
        ),
    ],
)
def test_dialog_shows_inputs_and_buttons(app, open_form, button, needs_entry):
    _, ui = app
    open_form(ui)
    win = ui._dialogs.get("ask") or ui._dialogs.get("warning") or ui._dialogs.get("block")
    if needs_entry:
        assert _find(win, "Entry")
    _assert_fully_visible(ui.root, win, button)


def test_countdown_shows_seconds_and_buttons(app):
    _, ui = app
    ui._update_countdown({"id": "p2", "seconds_left": 60, "by": "admin", "kind": "remote"})
    win = ui._countdown.win
    _assert_fully_visible(ui.root, win, "Con lưu xong rồi")
    assert any("giây" in str(w.cget("text")) for w in _find(win, "Label"))


@pytest.mark.parametrize(
    "open_form, path, body_key",
    [
        (lambda ui: ui._ask_extra_time(), "/request-extra-time", "reason"),
        (lambda ui: ui._ask_unlock(), "/request-unlock", "reason"),
        (
            lambda ui: ui._ask_false_block({"type": "domain_blocked", "subject": "a.com", "reason": "x"}),
            "/report-false-block",
            "reason",
        ),
        (
            lambda ui: ui._ask_task_done({"id": 7, "title": "Đọc sách", "reward_minutes": 10}),
            "/task-done",
            "task_id",
        ),
    ],
)
def test_forms_send_request(app, open_form, path, body_key):
    """Điền lý do → bấm Gửi → khay gọi đúng API cục bộ của agent."""
    _, ui = app
    open_form(ui)
    win = ui._dialogs["ask"]
    for e in _find(win, "Entry"):
        e.insert(0, "Con cần làm bài")
    send = [b for b in _find(win, "Button") if b.cget("text") in ("Gửi bố mẹ", "Báo bố mẹ")]
    send[0].invoke()
    for _ in range(50):
        ui.root.update()
        if ui.client.posts:
            break
        import time

        time.sleep(0.02)
    assert ui.client.posts and ui.client.posts[0][0] == path
    assert body_key in ui.client.posts[0][1]


def test_countdown_hidden_becomes_mini_bar_with_time_left(app):
    tray_ui, ui = app
    ui._update_countdown({"id": "p1", "seconds_left": 60, "by": "admin", "kind": "remote"})
    cd = ui._countdown
    cd._hide()  # con bấm "Con lưu xong rồi"
    assert cd.win.state() == "withdrawn"
    assert cd.mini is not None and cd.mini.winfo_exists()
    cd._tick()
    assert "Máy khóa sau" in cd.mini_count.cget("text") and "giây" in cd.mini_count.cget("text")
    cd._show_full()  # bấm "Xem" → cửa sổ lớn hiện lại, thanh nhỏ đóng
    assert cd.mini is None and cd.win.state() != "withdrawn"
    ui._update_countdown(None)  # máy đã khóa / bố mẹ hủy → đóng hết
    assert ui._countdown is None


class _FakeKey:
    def __init__(self, values):
        self.values = values

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _fake_winreg(entries):
    """entries: {subkey: {"ExecutablePath": ..., ...}} — giả HKCU\\Control Panel\\NotifyIconSettings."""
    root = _FakeKey(entries)
    names = list(entries)

    def open_key(parent, name, *a):
        if parent is root:
            return _FakeKey(entries[name])
        return root

    def enum_key(key, i):
        if i >= len(names):
            raise OSError
        return names[i]

    def query(key, name):
        if name not in key.values:
            raise OSError
        return key.values[name], 4

    def set_value(key, name, _r, _t, value):
        key.values[name] = value

    return types.SimpleNamespace(
        HKEY_CURRENT_USER=object(),
        KEY_READ=1,
        KEY_SET_VALUE=2,
        REG_DWORD=4,
        OpenKey=open_key,
        EnumKey=enum_key,
        QueryValueEx=query,
        SetValueEx=set_value,
    )


def test_promote_tray_icon_only_ogk(monkeypatch):
    import sys

    from agent import tray_ui

    entries = {
        "1": {"ExecutablePath": "{6D809377-6AF0-444B-8957-A3773F02200E}\\OGK\\OGK.exe"},
        "2": {"ExecutablePath": "C:\\Program Files\\Other\\other.exe"},
        "3": {"ExecutablePath": "C:\\Program Files\\OGK\\OGK.exe", "IsPromoted": 0},
    }
    monkeypatch.setitem(sys.modules, "winreg", _fake_winreg(entries))
    assert tray_ui.promote_tray_icon("C:\\Program Files\\OGK\\OGK.exe") == 2
    assert entries["1"]["IsPromoted"] == 1 and entries["3"]["IsPromoted"] == 1
    assert "IsPromoted" not in entries["2"]  # không đụng biểu tượng của ứng dụng khác
