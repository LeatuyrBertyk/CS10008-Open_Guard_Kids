"""Ngày 26/12, phần máy con.

- M11: trang "Luôn cho phép" vẫn mở được khi máy khóa.
- Bố mẹ tự xếp trang vào nhóm (`domain_categories`), con tra được trang thuộc nhóm nào.
"""

from unittest.mock import MagicMock
from urllib.parse import unquote

import pytest

from shared.classification import CATEGORIES, category_members, classify_domain


@pytest.fixture
def dns(tmp_path, monkeypatch):
    pytest.importorskip("dnslib")
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.dns_proxy import FilteringResolver

    return FilteringResolver(MagicMock(), upstream_host="127.0.0.1")


def _blocked(r, *domains):
    return [r._is_blocked(d) for d in domains]


# ==========================================
# M11: lúc khóa chỉ mở trang khẩn cấp và trang của trường
# ==========================================
def test_m11_always_allowed_site_closes_while_locked(dns):
    dns.update_policy([], ["youtube.com"], blocked_categories=["entertainment"], school_domains=["azota.vn"])
    sites = ("youtube.com", "m.youtube.com", "azota.vn", "lop.azota.vn", "tongdai111.vn", "thcs-a.edu.vn")
    assert _blocked(dns, *sites) == [False] * 6
    dns.set_locked(True, "Bố mẹ khóa máy")
    assert _blocked(dns, *sites) == [True, True, False, False, False, False]
    assert dns.decide("youtube.com")[1] == "Bố mẹ khóa máy"
    dns.set_locked(False)
    assert _blocked(dns, *sites) == [False] * 6


def test_m11_lock_cuts_open_connections_of_an_allowed_site(dns):
    cut = []
    dns.on_stale = lambda domains, ips: cut.append((domains, ips))
    dns.update_policy([], ["youtube.com"], school_domains=["azota.vn"])
    dns._recent = {"youtube.com": ({"1.1.1.1"}, 1e18), "azota.vn": ({"2.2.2.2"}, 1e18)}
    dns.set_locked(True, "Khóa")
    assert cut == [(["youtube.com"], {"1.1.1.1"})]


def test_m11_allowed_zalo_still_rings_while_locked(dns):
    """Bố mẹ chặn nhóm Mạng xã hội nhưng luôn cho phép Zalo: cuộc gọi lúc khóa vẫn tới (M10)."""
    call = "abc.chat.zalo.me"
    dns.update_policy([], ["zalo.me"], blocked_categories=["social"])
    dns.set_locked(True, "Khóa")
    assert _blocked(dns, call, "zalo.me") == [False, True]
    dns.update_policy([], [], blocked_categories=["social"])
    assert _blocked(dns, call) == [True]


# ==========================================
# Bố mẹ tự xếp nhóm
# ==========================================
def test_parent_group_wins_over_the_table_and_covers_subdomains():
    own = {"slither.io": "games", "youtube.com": "education", "music.youtube.com": "entertainment"}
    want = {
        "slither.io": "games",
        "eu.slither.io": "games",
        "notslither.io": "unclassified",
        "youtube.com": "education",
        "kids.youtube.com": "education",  # có trong bảng sẵn (Giải trí), nhưng bố mẹ xếp cả youtube.com
        "music.youtube.com": "entertainment",
        "roblox.com": "games",
    }
    assert {d: classify_domain(d, own) for d in want} == want
    assert classify_domain("youtube.com") == "entertainment"


def test_parent_group_decides_blocking_at_once(dns):
    relaxed = []
    dns.on_relaxed = lambda: relaxed.append(1)
    rules = {"blocked_domains": [], "blocked_categories": ["games", "entertainment"]}
    dns.update_policy(**rules)
    assert _blocked(dns, "slither.io", "vnexpress.net") == [False, True]
    dns.update_policy(**rules, domain_categories={"slither.io": "games", "vnexpress.net": "education"})
    assert _blocked(dns, "slither.io", "vnexpress.net") == [True, False]
    assert dns.decide("slither.io")[1] == "Trang thuộc nhóm 'Trò chơi' mà bố mẹ chặn"
    assert relaxed == [1]  # vnexpress vào lại được ngay, không phải tắt trình duyệt
    dns.update_policy(**rules)
    assert _blocked(dns, "slither.io", "vnexpress.net") == [False, True]


def test_parent_group_of_a_service_covers_its_companion_servers(dns):
    """youtube.com xếp sang Trò chơi: máy chủ video của nó bị chặn cùng, không báo riêng."""
    dns.update_policy([], blocked_categories=["games"], domain_categories={"youtube.com": "games"})
    assert _blocked(dns, "youtube.com", "r1.googlevideo.com") == [True, True]


def test_service_passes_parent_groups_to_the_filter():
    from agent.service import AgentCore
    from shared import policy_integrity

    core = object.__new__(AgentCore)
    for name in ("agent_config", "cache", "screentime", "app_controller", "logger", "dns_proxy", "events"):
        setattr(core, name, MagicMock())
    core.agent_config.get_policy_key.return_value = "khoa-thu"
    core.agent_config.get.return_value = core.cache.get_state.return_value = None
    core._sync_lock = lambda: None
    body = {"device_id": 1, "policy_version": 2, "domain_categories": {"slither.io": "games"}}
    signed = policy_integrity.sign_policy(body, key="khoa-thu")
    assert core._apply_policy(signed) is True
    assert core.dns_proxy.update_policy.call_args.kwargs["domain_categories"] == {"slither.io": "games"}
    # Nhóm nằm trong phần được ký: sửa trên đường đi thì luật bị từ chối
    assert core._apply_policy({**signed, "domain_categories": {}}) is False


# ==========================================
# Con tra nhóm
# ==========================================
def test_site_info_explains_the_group(dns):
    dns.update_policy([], blocked_categories=["games"], domain_categories={"slither.io": "games"})
    assert dns.site_info("https://www.Slither.io/play?x=1") == {
        "ok": True,
        "domain": "slither.io",
        "category": "games",
        "label": "Trò chơi",
        "blocked": True,
        "reason": "Trang thuộc nhóm 'Trò chơi' mà bố mẹ chặn",
    }
    assert dns.site_info("olm.vn")["blocked"] is False
    for wrong in ("", "youtube", "you tube.com", "1.2.3.4"):
        assert dns.site_info(wrong)["ok"] is False
    dns.event_queue.assert_not_called()
    assert dns.event_queue.method_calls == []  # chỉ hỏi: không ghi như một lần vào trang


def test_lists_follow_the_parent_and_hide_the_unsuitable_group():
    own = {"youtube.com": "education", "slither.io": "games"}
    fun = category_members("entertainment", own)["domains"]
    assert "netflix.com" in fun and not {"youtube.com", "kids.youtube.com"} & set(fun)
    assert "youtube.com" in category_members("entertainment")["domains"]
    hidden = category_members("inappropriate")
    assert hidden["domains"] == hidden["apps"] == [] and hidden["note"]
    assert "robloxplayerbeta" in category_members("games")["apps"]


def test_local_api_answers_the_lookup(tmp_path, monkeypatch, dns):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    import requests

    from agent.local_cache import LocalCache
    from agent.local_server import LocalServer

    dns.update_policy([], domain_categories={"trường.vn": "education"})
    srv = LocalServer(LocalCache(tmp_path / "c.db"), get_status_func=dict, port=0, on_site_info=dns.site_info)
    srv.start()
    try:
        url = f"http://127.0.0.1:{srv.httpd.server_address[1]}/site-info"
        auth = {"Authorization": "Bearer " + srv.token}
        r = requests.get(url, params={"domain": "roblox.com"}, headers=auth, timeout=5)
        assert (r.status_code, r.json()["label"]) == (200, "Trò chơi")
        assert requests.get(url, headers=auth, timeout=5).json()["ok"] is False
        assert requests.get(url, params={"domain": "roblox.com"}, timeout=5).status_code == 401
    finally:
        srv.stop()


# ==========================================
# Bảng của con
# ==========================================
@pytest.fixture(scope="module")
def root():
    tk = pytest.importorskip("tkinter")
    try:
        r = tk.Tk()
    except tk.TclError:
        pytest.skip("không có màn hình cho Tk")
    r.withdraw()
    yield r
    r.destroy()


@pytest.fixture
def tray(root, dns):
    from agent import tray_ui

    policy = {"blocked_categories": ["games"], "domain_categories": {"slither.io": "games"}}
    dns.update_policy([], **policy)

    def get(path, default=None, **k):
        if ui.down:
            return default
        return dns.site_info(unquote(path.split("=", 1)[1]))

    ui = tray_ui.TrayUI(client=MagicMock())
    ui.root, ui.icon, ui.down = root, MagicMock(), False
    ui.client.get = get
    ui.state = {"current_policy": policy, "limit_today": 60}
    yield ui
    for win in root.winfo_children():
        win.destroy()


def _walk(w):
    for c in w.winfo_children():
        yield c
        yield from _walk(c)


def _find(win, cls, text=None):
    return next(c for c in _walk(win) if c.winfo_class() == cls and (text is None or c.cget("text") == text))


def test_child_opens_the_lookup_from_the_info_window(tray):
    tray._open_info(0)
    rules = [str(c.cget("text")) for c in _walk(tray._info.win) if c.winfo_class() == "Label"]
    assert "• Trang bố mẹ tự xếp nhóm: slither.io → Trò chơi" in rules
    _find(tray._info.win, "Button", "Trang web thuộc nhóm nào?").invoke()
    win = tray._dialogs["groups"]
    entry, look = _find(win, "Entry"), _find(win, "Button", "Xem nhóm")

    def answer(text):
        entry.delete(0, "end")
        entry.insert(0, text)
        look.invoke()
        return [str(c.cget("text")) for c in _walk(win) if c.winfo_class() == "Label"]

    blocked = "slither.io thuộc nhóm Trò chơi. Đang bị chặn: Trang thuộc nhóm 'Trò chơi' mà bố mẹ chặn."
    assert blocked in answer("https://slither.io/?a=1&b=2")
    assert "olm.vn thuộc nhóm Giáo dục. Con đang vào được trang này." in answer("olm.vn")
    assert "Con gõ tên trang đủ cả đuôi nhé, ví dụ youtube.com" in answer("youtube")
    tray.down = True
    assert any(t.startswith("Chưa hỏi được phần mềm") for t in answer("olm.vn"))

    # mở lại khi đang mở: đưa lên trước, không mở thêm hộp thứ hai
    tray._ask_site_group()
    assert tray._dialogs["groups"] is win


def test_child_reads_each_group(tray):
    tray._ask_site_group()
    win = tray._dialogs["groups"]
    pick, text = _find(win, "TCombobox"), _find(win, "Text")
    seen = {}
    for i, cat in enumerate(CATEGORIES):
        pick.current(i)
        pick.event_generate("<<ComboboxSelected>>")
        win.update()
        seen[cat] = text.get("1.0", "end")
    assert "olm.vn" in seen["education"] and "winword" in seen["education"]
    assert "Bố mẹ xếp vào nhóm này: slither.io" in seen["games"]
    assert ".example" not in seen["inappropriate"]
    assert "Mọi trang và ứng dụng OGK chưa biết" in seen["unclassified"]


def test_history_shows_group_changes_in_words():
    from agent.tray_ui import FIELD_VI, _short

    assert "domain_categories" in FIELD_VI
    assert _short({"slither.io": "games"}, "domain_categories") == "slither.io → Trò chơi"
    assert _short({}, "domain_categories") == "(không)"
