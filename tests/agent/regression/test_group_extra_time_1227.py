"""Xin thêm giờ cho cả một nhóm ứng dụng (27/12), phía agent.

Nhóm Giáo dục đặt 10 phút, dùng hết thì cửa sổ báo chặn trước đây chỉ có nút "Con nghĩ bị
chặn nhầm" (bố mẹ đồng ý cũng không mở được). Nay có "Xin thêm giờ cho nhóm Giáo dục": phút
bố mẹ cho được ký kèm luật, cộng vào giới hạn của nhóm, chỉ trong ngày.

Không đụng tiến trình, mạng, registry hay service thật.
"""

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from tests.agent.regression.test_vm_fixes_1217 import KID, _ctl, _Proc, _scan

NOTEPAD = KID + r"\notepad.exe"
WORD = KID + r"\winword.exe"


def _spent(tmp_path, monkeypatch, minutes=10, **policy):
    """Nhóm Giáo dục giới hạn 10 phút, con đã dùng Word `minutes` phút."""
    ctl, cache = _ctl(tmp_path, monkeypatch)
    policy = {"category_budgets": {"education": 10}, **policy}
    ctl.update_policy([], **policy)
    cache.add_app_seconds("winword", minutes * 60)
    ctl._refresh_category_used()
    return ctl, cache, policy


def test_group_extra_minutes_open_every_app_of_that_group(tmp_path, monkeypatch):
    ctl, cache, policy = _spent(tmp_path, monkeypatch, category_budgets={"education": 10, "games": 5})
    assert ctl.block_reason("winword.exe", None, WORD) and ctl.block_reason("notepad.exe", None, NOTEPAD)
    ctl.update_policy([], **policy, category_extra_minutes={"education": 15, "social": 9})
    assert ctl.block_reason("winword.exe", None, WORD) is None
    assert ctl.block_reason("notepad.exe", None, NOTEPAD) is None
    st = {c["category"]: c for c in ctl.category_status()}
    assert st["education"]["budget_minutes"] == 25 and st["education"]["extra_minutes"] == 15
    assert st["games"]["budget_minutes"] == 5 and "extra_minutes" not in st["games"]
    assert "social" not in st  # cộng cho nhóm không có giới hạn: bỏ qua
    cache.add_app_seconds("notepad", 15 * 60)  # dùng hết cả phần được cho thêm
    ctl._refresh_category_used()
    assert "25 phút cho nhóm 'Giáo dục'" in ctl.block_reason("winword.exe", None, WORD)


def test_app_own_limit_still_applies_inside_the_group(tmp_path, monkeypatch):
    """Bố mẹ cho nhóm thêm giờ không mở ứng dụng đã hết giới hạn RIÊNG của nó, và ngược lại
    (người dùng chốt 27/12: hai bộ đếm độc lập, cái nào hết trước thì đóng)."""
    ctl, cache, policy = _spent(tmp_path, monkeypatch, minutes=4, app_budgets={"notepad": 6})
    cache.add_app_seconds("notepad", 6 * 60)
    ctl._refresh_category_used()
    ctl.update_policy([], **policy, category_extra_minutes={"education": 15})
    assert "'notepad' đã dùng hết 6 phút" in ctl.block_reason("notepad.exe", None, NOTEPAD)
    assert ctl.block_reason("winword.exe", None, WORD) is None
    ctl.update_policy([], **policy, app_extra_minutes={"notepad": 15})
    assert "nhóm 'Giáo dục'" in ctl.block_reason("notepad.exe", None, NOTEPAD)


def test_group_extra_expires_at_midnight_offline(tmp_path, monkeypatch):
    from agent import app_controller as mod

    day = ["2026-12-27"]
    ctl, cache = _ctl(tmp_path, monkeypatch)
    monkeypatch.setattr(mod.clock, "today_str", lambda: day[0])
    monkeypatch.setattr(mod.psutil, "process_iter", lambda *a, **k: [])
    policy = {"category_budgets": {"education": 10}, "category_extra_minutes": {"education": 15}}
    ctl.update_policy([], **policy, extra_date=day[0])
    assert ctl.category_status()[0]["budget_minutes"] == 25
    day[0] = "2026-12-28"
    ctl._scan_once()  # qua nửa đêm, chưa liên lạc được với bố mẹ
    assert ctl.category_status()[0]["budget_minutes"] == 10
    ctl.update_policy([], **policy, extra_date="2026-12-27")  # khởi động lại, áp luật đã lưu
    assert ctl.category_status()[0]["budget_minutes"] == 10


def test_warning_fires_again_when_the_extra_part_runs_low(tmp_path, monkeypatch):
    ctl, cache, policy = _spent(tmp_path, monkeypatch, minutes=0)
    said = []
    ctl.on_budget_warning = lambda title, text: said.append(text)
    cache.add_app_seconds("winword", 6 * 60)
    ctl._refresh_category_used()
    ctl.update_policy([], **policy, category_extra_minutes={"education": 15})
    assert len(said) == 1  # vừa được cho thêm: chưa báo
    cache.add_app_seconds("winword", 15 * 60)
    ctl._refresh_category_used()
    assert len(said) == 2 and "còn khoảng 4 phút cho nhóm 'giáo dục'" in said[1].lower()


@pytest.mark.parametrize(
    "policy, app, want_app, want_category",
    [
        ({}, "notepad", None, "education"),
        ({"app_budgets": {"notepad": 0}}, "notepad", "notepad", None),  # giới hạn riêng xét trước
        ({"blocked_categories": ["education"]}, "notepad", None, None),  # bố mẹ chặn cả nhóm
    ],
)
def test_block_notification_says_which_limit_ran_out(
    tmp_path, monkeypatch, policy, app, want_app, want_category
):
    from agent import notifications

    monkeypatch.setattr(notifications, "_last", {})
    ctl, cache, _ = _spent(tmp_path, monkeypatch, **policy)
    ctl.window_pids = lambda: {5}
    p = _Proc(5, f"{app}.exe", NOTEPAD)
    _scan(monkeypatch, ctl, [p])
    assert p.terminated == 1
    n = notifications.list_recent(5)[-1]
    assert (n["budget_app"], n["budget_category"]) == (want_app, want_category)


def test_locked_machine_does_not_offer_group_extra(tmp_path, monkeypatch):
    from agent import notifications

    monkeypatch.setattr(notifications, "_last", {})
    ctl, cache, _ = _spent(tmp_path, monkeypatch)
    ctl.window_pids = lambda: {5}
    ctl.set_locked(True, "Bố mẹ khóa máy")
    _scan(monkeypatch, ctl, [_Proc(5, "notepad.exe", NOTEPAD)])
    n = notifications.list_recent(5)[-1]
    assert n["locked"] and n["budget_category"] is None


def test_service_sends_group_in_extra_time_request():
    from agent.service import AgentCore

    client = MagicMock()
    client.create_request.return_value = {"id": 3}
    core = SimpleNamespace(client=client, logger=MagicMock())
    ask = {"reason": "làm bài", "extra_minutes": 15}
    assert AgentCore._handle_extra_time_request(core, {**ask, "category": "education"})["ok"]
    assert client.create_request.call_args.kwargs["context"] == {"category": "education"}
    client.create_request.reset_mock()
    # nhóm lạ: báo lỗi, không lặng lẽ biến thành xin giờ cả ngày
    assert not AgentCore._handle_extra_time_request(core, {**ask, "category": "abc"})["ok"]
    client.create_request.assert_not_called()


def test_service_applies_signed_group_extra():
    import inspect

    from agent.service import AgentCore

    src = inspect.getsource(AgentCore._apply_policy)
    assert 'category_extra_minutes=policy.get("category_extra_minutes")' in src


def test_tray_history_says_what_the_minutes_were_for():
    from agent.tray_ui import _request_line

    r = {"request_type": "extra_time", "extra_minutes": 15, "status": "approved", "created_at": None}
    assert "(15 phút cho nhóm Giáo dục)" in _request_line({**r, "grant_for": "nhóm Giáo dục"})
    assert "(15 phút)" in _request_line(r)  # máy chủ bản cũ chưa gửi trường này


def test_group_block_is_not_prefilled_as_a_false_block():
    from datetime import datetime

    from agent.tray_ui import TrayUI

    now = datetime.now().isoformat(timespec="seconds")
    assert TrayUI._just_blocked({"timestamp": now})
    assert not TrayUI._just_blocked({"timestamp": now, "budget_category": "education"})


def test_block_popup_offers_group_extra_time(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    posted = []

    class Client:
        def post(self, path, body=None, **k):
            posted.append((path, body))
            return {"ok": True, "message": "Đã gửi"}

        def get(self, path, default=None, **k):
            return default

    def walk(w):
        yield w
        for c in w.winfo_children():
            yield from walk(c)

    def press(w, text):
        next(c for c in walk(w) if c.winfo_class() == "Button" and c.cget("text") == text).invoke()

    try:
        ui = tray_ui.TrayUI(client=Client())
        ui.root = root
        ui._show_block_popup(
            {
                "type": "app_blocked",
                "subject": "winword",
                "reason": "Đã dùng hết 10 phút cho nhóm 'Giáo dục' hôm nay",
                "budget_app": None,
                "budget_category": "education",
            }
        )
        popup = ui._dialogs["block"]
        assert "Con nghĩ bị chặn nhầm" not in [
            c.cget("text") for c in walk(popup) if c.winfo_class() == "Button"
        ]
        press(popup, "Xin thêm giờ cho nhóm Giáo dục")
        ask = ui._dialogs["ask"]
        assert ask._ogk_kind == "extra:nhóm Giáo dục"
        next(c for c in walk(ask) if c.winfo_class() == "Entry").insert(0, "Con chưa làm xong bài")
        press(ask, "Gửi bố mẹ")
        deadline = time.time() + 3
        while not posted and time.time() < deadline:
            root.update()
            time.sleep(0.05)
        body = {"reason": "Con chưa làm xong bài", "extra_minutes": 15, "category": "education"}
        assert posted == [("/request-extra-time", body)]
    finally:
        root.destroy()
