"""Bảng thông tin của con: nhiệm vụ có tab riêng, nội dung cuộn được, nút luôn hiện.

Lỗi tìm thấy khi chạy thử thật: cửa sổ cố định 640x600 không cuộn; nhiệm vụ
nằm cuối tab "Bây giờ" nên trên màn hình phóng to 125% bị khuất, thanh nút
"Xin thêm giờ" / "Con nghĩ bị chặn nhầm" cũng bị che.
"""

import pytest

STATE = {
    "usage_minutes_today": 25,
    "limit_today": 300,
    "current_policy": {"blocked_categories": ["social"], "bedtime_start": "21:30", "bedtime_end": "06:00"},
    "tasks": [
        {"id": 1, "title": "Làm bài tập Toán", "reward_minutes": 20, "status": "open"},
        {"id": 2, "title": "Đọc sách", "reward_minutes": 10, "status": "submitted"},
    ],
}


@pytest.fixture(scope="module")
def _root():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()  # một Tk() cho cả module (tạo nhiều Tk() hay lỗi Tcl)
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def info(_root, tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    if not tray_ui.HAS_TK:
        pytest.skip("không có tkinter")
    root = _root
    asked = []

    class App:
        _button = staticmethod(tray_ui.TrayUI._button)
        state = dict(STATE)

        def __init__(self):
            self.root = root

        def _ask_task_done(self, t):
            asked.append(t["id"])

        def __getattr__(self, name):
            return lambda *a, **k: None

    w = tray_ui.InfoWindow(App())
    yield tray_ui, w, root, asked
    w.win.destroy()


def _widgets(w):
    out = [w]
    for c in w.winfo_children():
        out += _widgets(c)
    return out


def _buttons(frame, text):
    return [b for b in _widgets(frame) if b.winfo_class() == "Button" and b.cget("text") == text]


def test_menu_opens_tasks_tab_directly(info):
    tray_ui, w, root, asked = info
    assert tray_ui.TAB_TITLES[tray_ui.TAB_TASKS] == "Nhiệm vụ"
    w.show(tray_ui.TAB_TASKS)
    root.update()
    assert w.nb.index("current") == tray_ui.TAB_TASKS
    assert w.nb.tab(tray_ui.TAB_TASKS, "text") == "Nhiệm vụ (1)"  # đếm việc đang giao
    done = _buttons(w.tabs[tray_ui.TAB_TASKS], "Con làm xong rồi")
    assert len(done) == 1  # chỉ việc đang giao mới có nút
    done[0].invoke()
    assert asked == [1]


def test_now_tab_points_to_tasks(info):
    tray_ui, w, root, _ = info
    w.show(tray_ui.TAB_NOW)
    root.update()
    see = _buttons(w.tabs[tray_ui.TAB_NOW], "Xem nhiệm vụ")
    assert see
    see[0].invoke()
    root.update()
    assert w.nb.index("current") == tray_ui.TAB_TASKS


def test_buttons_visible_even_when_window_is_small(info):
    tray_ui, w, root, _ = info
    w.win.geometry("720x440")
    w.show(tray_ui.TAB_NOW)
    for _ in range(5):
        root.update()
    for text in ("Xin thêm giờ", "Con nghĩ bị chặn nhầm"):
        (b,) = _buttons(w.win, text)
        assert b.winfo_ismapped()
        assert b.winfo_rooty() + b.winfo_height() <= w.win.winfo_rooty() + w.win.winfo_height()


def test_refresh_redraws_only_on_change(info):
    tray_ui, w, root, _ = info
    w.show(tray_ui.TAB_NOW)
    root.update()
    first = w.tabs[tray_ui.TAB_NOW].winfo_children()[0]
    w.refresh_now(w.app.state)  # không đổi → giữ nguyên widget (không nháy, giữ vị trí cuộn)
    assert first.winfo_exists()
    w.app.state = dict(STATE, tasks=[])
    w.refresh_now(w.app.state)
    assert not first.winfo_exists()
    assert w.nb.tab(tray_ui.TAB_TASKS, "text") == "Nhiệm vụ"
