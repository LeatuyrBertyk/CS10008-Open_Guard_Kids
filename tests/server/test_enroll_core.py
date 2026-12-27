"""Ghép đôi: lõi không giao diện (agent.enroll.enroll_device), CLI và cửa sổ GUI.

Dữ liệu agent nằm trong thư mục tạm (conftest gốc đặt OGK_AGENT_DATA_DIR).
"""

from datetime import datetime

import pytest

from tests.server.conftest import _free_port
from tests.server.test_e2e_agent import _seed


# ==========================================
# Hàm thuần
# ==========================================
def test_code_length_matches_server():
    from agent import enroll
    from server.routers import devices

    assert enroll.CODE_LENGTH == devices.ENROLL_CODE_LENGTH
    assert all(enroll.valid_code(devices._generate_enroll_code()) for _ in range(50))


@pytest.mark.parametrize(
    "raw, ok",
    [
        ("E2ETEST1", True),
        ("e2et-est1", True),  # chữ thường + gạch nối
        (" E2ET EST1 ", True),
        ("ABCDEFG!", False),
        ("ABCDEFGHJ", False),  # 9 ký tự
        ("ABCDEFGĐ", False),  # không phải ASCII
        ("ABC", False),
        ("", False),
    ],
)
def test_valid_code(raw, ok):
    from agent import enroll

    assert enroll.valid_code(raw) is ok


def test_valid_pin():
    from agent import enroll

    assert enroll.valid_pin("")
    assert enroll.valid_pin("AB:" * 31 + "AB")
    assert not enroll.valid_pin("abc123")


@pytest.mark.parametrize(
    "hm, inside",
    [("21:29", False), ("21:30", True), ("23:59", True), ("00:00", True), ("05:59", True), ("06:00", False)],
)
def test_in_bedtime_across_midnight(hm, inside):
    from agent import enroll

    h, m = map(int, hm.split(":"))
    assert enroll.in_bedtime("21:30", "06:00", datetime(2026, 11, 30, h, m)) is inside


def test_in_bedtime_same_day_and_missing():
    from agent import enroll

    assert enroll.in_bedtime("13:00", "14:00", datetime(2026, 11, 30, 13, 30))
    assert not enroll.in_bedtime("13:00", "14:00", datetime(2026, 11, 30, 14, 30))
    assert not enroll.in_bedtime(None, "06:00")


def test_form_problem():
    from agent.enroll_gui import can_submit, form_problem

    good = dict(server="http://127.0.0.1:8000", code="E2ETEST1", pin="", consent=True, allow_http=False)
    assert form_problem(**good) is None
    assert not can_submit(**dict(good, consent=False))
    assert not can_submit(**dict(good, code="ABC"))
    assert not can_submit(**dict(good, server=""))
    assert not can_submit(**dict(good, pin="xyz"))
    remote = dict(good, server="http://192.168.1.10:8000")
    assert "HTTP không mã hóa" in form_problem(**remote)
    assert can_submit(**dict(remote, allow_http=True))


def test_summary_lines_and_minutes():
    from agent.enroll_gui import minutes_text, summary_lines

    assert minutes_text(90) == "1 giờ 30 phút"
    assert minutes_text(45) == "45 phút"
    text = "\n".join(
        summary_lines(
            {
                "child_name": "Bé",
                "device_id": 3,
                "server_url": "https://x:8443",
                "pinned": True,
                "weekday_max_minutes": 120,
                "weekend_max_minutes": 180,
                "bedtime_start": "21:30",
                "bedtime_end": "06:00",
                "blocked_categories": ["adult"],
            }
        )
    )
    assert "Bé" in text and "2 giờ 00 phút" in text and "21:30" in text and "đã chốt" in text


def test_launch_dev_agent_uses_console_python():
    from agent import enroll_gui

    calls = []
    enroll_gui.launch_dev_agent(lambda cmd, **kw: calls.append((cmd, kw)))
    cmd, kw = calls[0]
    assert cmd[1:] == ["-m", "agent.main", "--dev"]
    assert not cmd[0].lower().endswith("pythonw.exe")
    assert kw["cwd"] == str(enroll_gui.PROJECT_ROOT)


# ==========================================
# Lõi với server thật (uvicorn cổng tạm)
# ==========================================
def test_enroll_device_success(live_server):
    base, (TestingSession, _) = live_server
    _seed(TestingSession)
    from agent import config as agent_config
    from agent import enroll
    from agent.local_cache import LocalCache

    s = enroll.enroll_device("e2et-est1", base)
    assert s["child_name"] == "Bé" and s["device_id"]
    assert s["bedtime_start"] and s["weekday_max_minutes"]
    assert agent_config.is_enrolled()
    assert agent_config.get("server_url") == base
    assert LocalCache().get_state("current_policy")

    # Mã đã dùng → lỗi 3 kèm lý do của server
    with pytest.raises(enroll.EnrollError) as ei:
        enroll.enroll_device("E2ETEST1", base)
    assert ei.value.code == enroll.ENROLL_FAILED
    assert "không hợp lệ" in ei.value.message and "Ghép đôi thất bại (" not in ei.value.message


def test_cli_still_works(live_server):
    base, (TestingSession, _) = live_server
    _seed(TestingSession)
    from agent import enroll

    assert enroll.run_enrollment("E2ETEST1", base, None, assume_yes=True) == 0


def test_bad_code_format_fails_without_network():
    from agent import config as agent_config
    from agent import enroll

    with pytest.raises(enroll.EnrollError) as ei:
        enroll.enroll_device("ABC", "http://127.0.0.1:1")
    assert ei.value.code == enroll.ENROLL_FAILED
    assert (
        "server_url" not in agent_config.load_config()
        or agent_config.get("server_url") != "http://127.0.0.1:1"
    )


def test_insecure_http_refused_and_not_saved():
    from agent import config as agent_config
    from agent import enroll

    with pytest.raises(enroll.EnrollError) as ei:
        enroll.enroll_device("E2ETEST1", "http://192.168.1.10:8000")
    assert ei.value.code == enroll.INSECURE_HTTP
    assert agent_config.get("server_url") != "http://192.168.1.10:8000"


def test_unreachable_server():
    from agent import enroll

    with pytest.raises(enroll.EnrollError) as ei:
        enroll.check_server(f"http://127.0.0.1:{_free_port()}")
    assert ei.value.code == enroll.UNREACHABLE


def test_not_writable_data_dir(monkeypatch):
    from agent import config as agent_config
    from agent import enroll

    def deny(_):
        raise PermissionError("Access is denied")

    monkeypatch.setattr(agent_config, "update_config", deny)
    with pytest.raises(enroll.EnrollError) as ei:
        enroll.check_server("http://127.0.0.1:8000")
    assert ei.value.code == enroll.NOT_WRITABLE and "Administrator" in ei.value.message


# ==========================================
# Cửa sổ (cần màn hình; bỏ qua nếu không có)
# ==========================================
@pytest.fixture(scope="module")
def _tk():
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    yield root
    root.destroy()


@pytest.fixture
def tk_root(_tk):
    """Mỗi test một Toplevel (tạo nhiều Tk() trong cùng tiến trình hay lỗi Tcl)."""
    import tkinter as tk

    win = tk.Toplevel(_tk)
    yield win
    try:
        win.destroy()
    except tk.TclError:
        pass


def _pump(app, root, until, timeout=5.0):
    import time

    end = time.time() + timeout
    while time.time() < end and not until():
        root.update()
        time.sleep(0.02)
    return until()


def test_gui_enroll_flow(tk_root):
    from agent import enroll
    from agent.enroll_gui import EnrollApp

    calls, launched = [], []
    summary = {
        "device_id": 7,
        "child_name": "Bé",
        "server_url": "http://127.0.0.1:8000",
        "pinned": False,
        "weekday_max_minutes": 120,
        "weekend_max_minutes": 180,
        "bedtime_start": None,
        "bedtime_end": None,
        "blocked_categories": [],
    }

    def fake_enroll(code, server, pin, allow_http):
        calls.append((code, server, pin, allow_http))
        if len(calls) == 1:
            raise enroll.EnrollError(enroll.ENROLL_FAILED, "Mã ghép đôi không hợp lệ, đã dùng, hoặc hết hạn")
        return summary

    app = EnrollApp(tk_root, enroll_fn=fake_enroll, launch_fn=lambda: launched.append(1))
    app.server_var.set("http://127.0.0.1:8000")
    app.code_var.set("e2etest1")
    assert app.code_var.get() == "E2ETEST1"  # tự viết hoa
    assert str(app.enroll_btn["state"]) == "disabled"  # chưa tích đồng ý
    app.consent_var.set(True)
    assert str(app.enroll_btn["state"]) == "normal"

    app.submit()
    assert _pump(app, tk_root, lambda: not app.busy)
    assert "không hợp lệ" in app.status["text"] and app.result is None

    app.submit()
    assert _pump(app, tk_root, lambda: app.result is not None)
    assert calls[-1] == ("E2ETEST1", "http://127.0.0.1:8000", "", False)
    assert app.header_label["text"] == "Ghép đôi thành công"
    app.start_dev_agent()
    assert launched == [1]


def test_gui_remote_http_shows_lab_option(tk_root):
    from agent.enroll_gui import EnrollApp

    app = EnrollApp(tk_root, enroll_fn=lambda *a: pytest.fail("không được gọi"))
    app.server_var.set("http://192.168.1.10:8000")
    app.code_var.set("E2ETEST1")
    app.consent_var.set(True)
    assert app.http_check.winfo_manager() and app.adv_open
    assert str(app.enroll_btn["state"]) == "disabled"
    app.allow_http_var.set(True)
    assert str(app.enroll_btn["state"]) == "normal"
    app.server_var.set("https://192.168.1.10:8443")
    assert not app.http_check.winfo_manager() and app.allow_http_var.get() is False
