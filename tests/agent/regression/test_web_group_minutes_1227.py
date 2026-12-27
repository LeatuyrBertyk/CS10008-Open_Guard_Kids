"""Ngân sách nhóm tính cả trang web (27/12).

Người dùng đặt nhóm Giải trí 1 phút rồi xem YouTube hơn 1 phút trong Edge: không bị sao, vì
trước đây chỉ đếm phút của ứng dụng. Nay phút xem trang tính vào nhóm của trang; nhóm hết giờ
thì trang của nhóm bị chặn, được cho thêm giờ hoặc sang ngày mới thì mở lại.

Không mở trình duyệt, không đụng tiến trình, mạng hay DNS thật.
"""

import threading
import time
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from agent import browser_site
from agent.dns_proxy import ALLOW, BLOCK, FilteringResolver
from tests.agent.regression.test_vm_fixes_1217 import KID, _ctl, _Proc, _scan

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
FUN = {"category_budgets": {"entertainment": 1}}


class Machine:
    """AppController + bộ lọc DNS nối với nhau như trong service, con đang mở một trang."""

    def __init__(self, tmp_path, monkeypatch, policy=None, web=None):
        from agent import notifications

        monkeypatch.setattr(notifications, "_last", {})
        self.monkeypatch = monkeypatch
        self.ctl, self.cache = _ctl(tmp_path, monkeypatch)
        self.cut, self.relaxed = [], []
        self.dns = FilteringResolver(
            None, on_stale=lambda d, ips: self.cut.append(d), on_relaxed=lambda: self.relaxed.append(1)
        )
        self.ctl.site_group = self.dns.budget_group
        self.ctl.on_spent_groups = self.dns.set_spent_groups
        self.active = True
        self.ctl.is_user_active = lambda s: self.active
        self.proc = _Proc(7, "msedge.exe", EDGE)
        self.set_policy(policy or FUN, web)

    def set_policy(self, policy, web=None):
        self.ctl.update_policy([], **policy)
        self.dns.update_policy([], **(web or {}))

    def watch(self, site, minutes, app="msedge.exe"):
        """Con xem `site` trong `minutes` phút (mỗi lần quét tính tối đa 6 giây)."""
        self.proc.info["name"] = app
        self.ctl.probe = SimpleNamespace(sample=lambda: {"foreground_pid": 7, "foreground_site": site})
        for _ in range(round(minutes * 10)):
            self.ctl._last_scan_mono = time.monotonic() - 6
            _scan(self.monkeypatch, self.ctl, [self.proc])

    def used(self, group="entertainment"):
        self.ctl._refresh_category_used()
        return self.ctl._category_used.get(group, 0.0)

    def notes(self):
        from agent import notifications

        return notifications.list_recent(20)


@pytest.fixture
def machine(tmp_path, monkeypatch):
    return lambda policy=None, web=None: Machine(tmp_path, monkeypatch, policy, web)


# ==========================================
# Đếm phút
# ==========================================
def test_watching_youtube_uses_up_the_entertainment_minutes(machine):
    m = machine({"category_budgets": {"entertainment": 2}})
    m.watch("youtube.com", 1)
    assert m.used() == pytest.approx(1, abs=0.05)
    assert m.dns.decide("www.youtube.com")[0] == ALLOW
    m.cache.add_app_seconds("spotify", 60)  # ứng dụng và trang web dùng chung số phút của nhóm
    assert m.used() == pytest.approx(2, abs=0.05)
    st = m.ctl.category_status()[0]
    assert (st["used_minutes"], st["budget_minutes"]) == (2, 2)


@pytest.mark.parametrize("app", ["msedge.exe", "chrome.exe", "firefox.exe", "browser.exe", "coccoc.exe"])
def test_every_known_browser_counts(machine, app):
    m = machine()
    m.watch("m.youtube.com", 0.5, app=app)
    assert m.used() == pytest.approx(0.5, abs=0.05)


@pytest.mark.parametrize(
    "site, web",
    [
        (None, {}),
        ("example.com", {}),  # chưa phân loại
        ("vi.wikipedia.org", {}),  # nhóm khác
        ("youtube.com", {"allowed_domains": ["youtube.com"]}),  # "Luôn cho phép": hết giờ cũng không đóng
        ("youtube.com", {"school_domains": ["youtube.com"]}),
        ("youtube.com", {"domain_categories": {"youtube.com": "education"}}),  # bố mẹ xếp lại nhóm
        ("youtube.com", {"blocked_categories": ["entertainment"]}),  # đang bị chặn, chỉ là tab mở sẵn
    ],
)
def test_pages_outside_the_group_do_not_use_its_minutes(machine, site, web):
    m = machine(web=web)
    m.watch(site, 2)
    assert m.used() == 0 and m.cache.get_today_activity()["web"].get("entertainment") is None
    assert m.cache.get_today_activity()["apps"]["msedge"] == pytest.approx(120, abs=2)


def test_idle_child_and_other_apps_do_not_count(machine):
    m = machine()
    m.active = False
    m.watch("youtube.com", 2)
    m.active = True
    m.watch("youtube.com", 2, app="notepad++.exe")  # mẫu cũ còn tên trang, ứng dụng đã khác
    assert m.used() == 0


def test_page_the_parents_put_in_a_group_counts_there(machine):
    m = machine({"category_budgets": {"games": 1}}, {"domain_categories": {"tromoi.example": "games"}})
    m.watch("play.tromoi.example", 1.1)
    assert m.dns.decide("tromoi.example")[0] == BLOCK and m.dns.decide("youtube.com")[0] == ALLOW


def test_page_minutes_are_not_counted_twice_for_the_browser(machine):
    """Trình duyệt thuộc "Chưa phân loại": phút xem YouTube chỉ tính vào Giải trí."""
    m = machine({"category_budgets": {"entertainment": 30, "unclassified": 30}})
    m.watch("youtube.com", 3)
    m.watch("example.com", 1)
    assert m.used() == pytest.approx(3, abs=0.05)
    assert m.used("unclassified") == pytest.approx(1, abs=0.05)


# ==========================================
# Hết giờ
# ==========================================
def test_spent_group_blocks_its_pages_at_once(machine):
    m = machine()
    m.dns._recent["youtube.com"] = ({"203.0.113.9"}, time.monotonic() + 60)
    m.watch("youtube.com", 1.2)
    action, reason = m.dns.decide("www.youtube.com")
    assert action == BLOCK and "Đã dùng hết 1 phút cho nhóm 'Giải trí' hôm nay" in reason
    assert m.cut == [["youtube.com"]]  # cắt kết nối đang mở, không đợi trình duyệt hỏi lại
    assert m.dns.decide("rr1---sn.googlevideo.com")[0] == BLOCK  # máy chủ video của YouTube
    assert m.dns.decide("netflix.com")[0] == BLOCK  # trang khác của nhóm, chưa mở lần nào
    for other in ("vi.wikipedia.org", "example.com", "thcs-abc.edu.vn"):
        assert m.dns.decide(other)[0] == ALLOW
    assert m.proc.terminated == 0  # chỉ đóng trang, không đóng trình duyệt


def test_child_is_told_once_with_the_right_button(machine):
    m = machine()
    m.watch("youtube.com", 1.5)
    notes = m.notes()
    assert len(notes) == 1
    n = notes[0]
    assert (n["type"], n["subject"], n["budget_category"]) == ("web_blocked", "youtube.com", "entertainment")
    assert "Đã dùng hết 1 phút" in n["reason"]


def test_dns_block_notification_offers_group_extra_only_when_minutes_ran_out(machine):
    m = machine()
    m.watch("example.com", 0.1)
    m.cache.add_app_seconds("spotify", 60)
    m.ctl._refresh_category_used()
    m.dns._on_blocked("www.youtube.com", m.dns.decide("www.youtube.com")[1])
    m.dns._on_blocked("bad.example", "Trang 'bad.example' nằm trong danh sách bố mẹ chặn")
    assert [n["budget_category"] for n in m.notes()] == ["entertainment", None]


def test_open_tab_does_not_eat_the_extra_minutes(machine):
    m = machine()
    m.watch("youtube.com", 10)  # hết 1 phút, tab vẫn để đó 9 phút
    assert m.used() == pytest.approx(1, abs=0.15)
    m.set_policy({**FUN, "category_extra_minutes": {"entertainment": 15}})
    assert m.dns.decide("youtube.com")[0] == ALLOW and m.relaxed
    m.watch("youtube.com", 14)
    assert m.dns.decide("youtube.com")[0] == ALLOW
    m.watch("youtube.com", 1.5)
    assert "hết 16 phút" in m.dns.decide("youtube.com")[1]


def test_new_day_opens_the_pages_again(machine, monkeypatch):
    from agent import clock

    m = machine()
    m.watch("youtube.com", 1.2)
    assert m.dns.decide("youtube.com")[0] == BLOCK
    monkeypatch.setattr(clock, "today_str", lambda: "2099-01-01")
    m.watch(None, 0.1)
    m.ctl._refresh_category_used()
    assert m.dns.decide("youtube.com")[0] == ALLOW and m.relaxed


def test_removing_the_limit_opens_the_pages_again(machine):
    m = machine()
    m.watch("youtube.com", 1.2)
    m.set_policy({"category_budgets": {}})
    assert m.dns.decide("youtube.com")[0] == ALLOW


def test_always_allowed_and_school_pages_stay_open_when_spent(machine):
    m = machine(web={"allowed_domains": ["youtube.com"], "school_domains": ["azota.vn"]})
    m.cache.add_app_seconds("spotify", 120)
    m.ctl._refresh_category_used()
    assert m.dns.decide("youtube.com")[0] == ALLOW and m.dns.decide("azota.vn")[0] == ALLOW


def test_spent_unclassified_group_never_blocks_unknown_domains(machine):
    """Chặn mọi tên miền chưa biết là làm hỏng cả Windows lẫn ứng dụng khác."""
    m = machine({"category_budgets": {"unclassified": 1}})
    m.cache.add_app_seconds("foo", 120)
    m.ctl._refresh_category_used()
    assert m.ctl._spent_groups and m.dns.decide("example.com")[0] == ALLOW


def test_locked_machine_keeps_the_lock_reason(machine):
    m = machine()
    m.watch("youtube.com", 1.2)
    m.dns.set_locked(True, "Bố mẹ khóa máy")
    m.dns._on_blocked("www.netflix.com", m.dns.decide("www.netflix.com")[1])
    n = m.notes()[-1]
    assert (n["subject"], n["reason"], n["budget_category"]) == ("netflix.com", "Bố mẹ khóa máy", None)


# ==========================================
# Lưu trên máy của con
# ==========================================
def test_cache_keeps_only_group_totals(tmp_path):
    from agent.local_cache import LocalCache

    c = LocalCache(tmp_path / "c.db")
    c.add_web_seconds("entertainment", 30)
    c.add_web_seconds("entertainment", 12.34)
    c.add_web_seconds("", 5)
    act = c.get_today_activity()
    assert act["web"] == {"entertainment": 42.3} and act["apps"] == {} and act["domains"] == {}
    c.reset_for_new_pairing()  # ghép lại không phải cách để được tính lại từ đầu
    assert c.get_today_activity()["web"] == {"entertainment": 42.3}


def test_web_minutes_follow_when_a_wrong_clock_is_fixed(tmp_path):
    from agent.local_cache import LocalCache

    c = LocalCache(tmp_path / "c.db")
    c.set_state("prev_activity", {"date": "2026-12-27", "web": {"entertainment": 60}})
    back = c._activity_back_to("2026-12-27", {"date": "2027-01-05", "web": {"entertainment": 30.5}})
    assert back["web"] == {"entertainment": 90.5}


def test_deleting_local_data_does_not_reset_web_minutes(tmp_path, monkeypatch):
    from agent import logs, notifications
    from agent.local_cache import LocalCache
    from agent.service import AgentCore

    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(logs, "clear_log_files", lambda: None)
    monkeypatch.setattr(notifications, "clear", lambda: None)
    c = LocalCache(tmp_path / "c.db")
    c.set_state("current_policy", FUN)
    c.add_web_seconds("entertainment", 60)
    c.add_domain("youtube.com")
    AgentCore._on_delete_local_data(SimpleNamespace(cache=c, logger=MagicMock(), events=MagicMock()), "t")
    act = c.get_today_activity()
    assert act["web"] == {"entertainment": 60} and act["domains"] == {}


@pytest.mark.parametrize(
    "limits, kept",
    [
        ({}, {}),  # không nhóm nào có giới hạn: không có lý do giữ gì
        ({"entertainment": 5}, {"entertainment": 90}),
        ({"unclassified": 5}, {"other": 160}),  # chỉ cần tổng, để trừ khỏi phút của trình duyệt
        ({"games": 5, "unclassified": 5}, {"games": 10, "other": 150}),
    ],
)
def test_deleting_local_data_keeps_only_limited_groups(limits, kept):
    """F3 xóa toàn bộ dữ liệu: nhóm không có giới hạn thì số giây xem web cũng phải mất."""
    from agent.service import web_seconds_to_keep

    web = {"entertainment": 90, "education": 60, "games": 10}
    assert web_seconds_to_keep(web, {"category_budgets": limits}) == kept


def test_parents_are_told_the_browser_is_asked():
    """Điều kiện sử dụng (bộ cài và cửa sổ ghép đôi) nói rõ phần mềm hỏi trình duyệt đang mở trang nào."""
    from agent.enroll import CONSENT_TEXT

    assert "trình duyệt đang mở" in CONSENT_TEXT and "chỉ giữ TÊN MIỀN" in CONSENT_TEXT


def test_service_connects_the_counter_and_the_filter():
    import inspect

    from agent.service import AgentCore

    src = inspect.getsource(AgentCore.__init__)
    assert "self.app_controller.site_group = self.dns_proxy.resolver.budget_group" in src
    assert "self.app_controller.on_spent_groups = self.dns_proxy.resolver.set_spent_groups" in src
    assert src.index("on_spent_groups") < src.index("_restore_state()")  # có hiệu lực ngay khi máy bật


# ==========================================
# Đọc trang đang mở (khay)
# ==========================================
@pytest.mark.parametrize(
    "url, site",
    [
        ("https://www.youtube.com/watch?v=abc&t=1", "youtube.com"),
        ("http://vi.wikipedia.org/wiki/Toán_học", "vi.wikipedia.org"),
        ("view-source:https://www.tiktok.com/@a", "tiktok.com"),
        ("https://con:matkhau@slither.io:444/io", "slither.io"),
        ("edge://newtab/", ""),
        ("chrome://settings", ""),
        ("about:blank", ""),
        ("file:///C:/Users/a/bai.tap.html", ""),
        ("file://may-chu.vn/a", ""),
        ("https://192.168.56.1:8000/dashboard", ""),
        ("youtube.com", ""),  # chữ gõ dở, không phải địa chỉ của trang
        ("", ""),
        (None, ""),
    ],
)
def test_only_the_domain_is_kept(url, site):
    assert browser_site.site_of(url) == site


def test_the_biggest_web_page_in_the_window_wins():
    docs = [
        ("edge://sync-confirmation-dialog/", 900_000),
        ("https://www.messenger.com/t/1", 90_000),  # thanh bên của Edge
        ("https://www.youtube.com/watch?v=a", 400_000),
        ("devtools://devtools/x", 500_000),
        ("https://an.example.com/", 0),
    ]
    assert browser_site.main_site(docs) == "youtube.com"
    assert browser_site.main_site([("chrome://newtab/", 10)]) == "" == browser_site.main_site([])


@pytest.fixture
def reader(monkeypatch):
    r = browser_site.BrowserSiteReader()
    r._wanted.set()
    front = {"now": (100, 7)}
    monkeypatch.setattr(browser_site, "_browser_in_front", lambda: front["now"])

    def look(*docs, at=(100, 7)):
        front["now"] = at
        r._read_once(SimpleNamespace(documents=lambda hwnd: list(docs)))
        return r.current(7)

    return r, look


def test_reader_follows_the_front_browser_window(reader):
    r, look = reader
    tube = ("https://www.youtube.com/", 10)
    assert look(tube) == "youtube.com" and r.current(8) == "" and r.current(None) == ""
    assert look(at=None) == ""  # ứng dụng khác lên trước
    look(tube)
    assert [look() for _ in range(4)] == ["youtube.com"] * 3 + [""]  # đang chuyển trang / trang trống
    look(tube)
    assert look(at=(101, 7)) == ""  # cửa sổ khác của cùng trình duyệt: không mang tên trang cũ sang
    look(tube)
    assert look(("chrome://newtab/", 10)) == ""


def test_reader_forgets_when_it_is_not_needed_or_stuck(reader, monkeypatch):
    r, look = reader
    look(("https://www.youtube.com/", 10))
    now = time.monotonic()
    monkeypatch.setattr(
        browser_site, "time", SimpleNamespace(monotonic=lambda: now + browser_site.STALE_SECONDS + 1)
    )
    assert r.current(7) == ""  # trình duyệt treo: không tính mãi vào trang cũ
    monkeypatch.undo()
    r.watch(False)
    assert r.current(7) == "" and r._thread is None


def test_probe_accepts_only_a_domain_from_the_tray():
    from agent.activity import ActivityProbe

    probe = ActivityProbe()
    for sent, kept in (
        ("youtube.com", "youtube.com"),
        ("https://www.youtube.com/watch?v=bimat", "youtube.com"),
        ("<script>", None),
        (["x"], None),
        (None, None),
    ):
        probe.report_from_tray({"username": "con", "foreground_pid": 7, "foreground_site": sent})
        assert probe.sample()["foreground_site"] == kept


def test_tray_reads_pages_only_when_a_group_has_a_limit(monkeypatch):
    from agent import activity, tray_ui

    monkeypatch.setattr(tray_ui, "POLL_SECONDS", 0.01)
    monkeypatch.setattr(activity, "foreground_pid", lambda: 7)
    monkeypatch.setattr(activity, "local_sample", lambda: {"foreground_pid": 7})
    states = [
        {"category_budgets": [], "is_locked": False},
        {"category_budgets": [{"category": "games"}], "is_locked": False},
        {"category_budgets": [{"category": "games"}], "is_locked": False},
        {"category_budgets": [{"category": "games"}], "is_locked": True},
    ]
    watched, posted = [], []
    pages = iter(["", "", "youtube.com", "youtube.com"])

    class Client:
        def get(self, path, default=None, **k):
            if path != "/state":
                return default
            st = states[len(watched)]
            if len(watched) == len(states) - 1:
                ui._stop.set()
            return st

        def post(self, path, body=None, **k):
            posted.append((path, body.get("foreground_site")))

    ui = tray_ui.TrayUI(client=Client())
    ui._sites = SimpleNamespace(current=lambda pid: next(pages), watch=watched.append)
    t = threading.Thread(target=ui._poll_loop, daemon=True)
    t.start()
    t.join(5)
    assert not t.is_alive()
    assert watched == [False, True, True, False]
    # Báo ngay khi con chuyển trang, không đợi hết 15 giây
    assert [p for p in posted if p[0] == "/activity"] == [("/activity", ""), ("/activity", "youtube.com")]


def test_block_popup_for_a_page_offers_group_extra_time(tmp_path, monkeypatch):
    tk = pytest.importorskip("tkinter")
    try:
        root = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho tkinter")
    root.withdraw()
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui

    def buttons(w):
        own = [w.cget("text")] if w.winfo_class() == "Button" else []
        return own + [b for c in w.winfo_children() for b in buttons(c)]

    try:
        ui = tray_ui.TrayUI(client=SimpleNamespace(get=lambda *a, **k: {}, post=lambda *a, **k: {}))
        ui.root = root
        page = {"type": "web_blocked", "subject": "youtube.com", "reason": "Đã dùng hết 1 phút"}
        ui._show_block_popup({**page, "budget_category": "entertainment"})
        assert "Xin thêm giờ cho nhóm Giải trí" in buttons(ui._dialogs["block"])
        ui._show_block_popup({**page, "budget_category": None})
        assert "Con nghĩ bị chặn nhầm" in buttons(ui._dialogs["block"])
    finally:
        root.destroy()


def test_kid_apps_are_not_browsers():
    from shared.classification import is_browser

    assert is_browser("BROWSER.EXE") and not is_browser(KID + r"\game.exe") and not is_browser(None)
