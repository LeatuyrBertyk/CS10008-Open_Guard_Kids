"""Hồi quy: danh sách tiến trình miễn chặn phải đối chiếu ĐƯỜNG DẪN tệp.

Trước đây chỉ so tên: đổi tên game thành svchost.exe / explorer.exe là thoát
luật chặn (kể cả SHA-256) và vẫn chạy khi máy đang khóa.
"""

import time

from shared.allowlist import is_emergency_browser, is_process_allowed

WIN = r"C:\Windows\System32"
KID = r"C:\Users\kid\Downloads"


def test_system_name_requires_system_path():
    assert is_process_allowed("svchost.exe", WIN + r"\svchost.exe")
    assert is_process_allowed("explorer.exe", r"C:\Windows\explorer.exe")
    assert not is_process_allowed("svchost.exe", KID + r"\svchost.exe")
    assert not is_process_allowed("explorer.exe", KID + r"\explorer.exe")
    assert not is_process_allowed("game.exe", WIN + r"\game.exe")  # tên lạ: không miễn


def test_accessibility_tools_allowed():
    for n in ("osk.exe", "narrator.exe", "magnify.exe"):
        assert is_process_allowed(n, WIN + "\\" + n)


def test_emergency_browser_only_from_vendor_dir():
    assert is_emergency_browser("msedge.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    assert is_emergency_browser("chrome.exe", r"C:\Program Files\Google\Chrome\Application\chrome.exe")
    # bản cài theo người dùng (trẻ ghi được) / thư mục khác trong Program Files
    assert not is_emergency_browser(
        "chrome.exe", r"C:\Users\kid\AppData\Local\Google\Chrome\Application\chrome.exe"
    )
    assert not is_emergency_browser("chrome.exe", r"C:\Program Files (x86)\Steam\chrome.exe")
    assert not is_emergency_browser("game.exe", r"C:\Program Files (x86)\Microsoft\Edge\Application\game.exe")


def _ctl(tmp_path):
    from agent.app_controller import AppController
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    cache = LocalCache(tmp_path / "c.db")
    return AppController(EventQueue(cache, None), cache=cache)


def test_renamed_game_not_exempt_even_when_hash_blocked(tmp_path):
    ctl = _ctl(tmp_path)
    ctl._hash_cache.get_or_compute = lambda path: "ab" * 32
    ctl.update_policy([], blocked_app_hashes={"game": "ab" * 32})
    assert ctl.block_reason("svchost.exe", None, KID + r"\svchost.exe")
    assert ctl.block_reason("svchost.exe", None, WIN + r"\svchost.exe") is None


def test_lock_kills_renamed_system_name_but_not_real_one(tmp_path, monkeypatch):
    import agent.app_controller as ac

    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    ctl = _ctl(tmp_path)
    ctl.update_policy([])
    ctl.set_locked(True, "Khóa thử")
    assert ctl.block_reason("explorer.exe", None, KID + r"\explorer.exe") == "Khóa thử"
    assert ctl.block_reason("explorer.exe", None, r"C:\Windows\explorer.exe") is None


def test_lock_allows_only_browsers_opened_after_lock(tmp_path, monkeypatch):
    import agent.app_controller as ac

    monkeypatch.setattr(ac, "_flush_dns_cache_async", lambda: None)
    ctl = _ctl(tmp_path)
    ctl.update_policy([])
    edge = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
    before = time.time() - 30
    ctl.set_locked(True, "Khóa thử")
    after = time.time() + 1
    assert ctl.block_reason("msedge.exe", None, edge, create_time=before) == "Khóa thử"
    assert ctl.block_reason("msedge.exe", None, edge, create_time=after) is None
    assert ctl.block_reason("chrome.exe", None, KID + r"\chrome.exe", create_time=after) == "Khóa thử"
    # Không khóa: trình duyệt theo luật thường
    ctl.set_locked(False)
    assert ctl.block_reason("msedge.exe", None, edge, create_time=before) is None
