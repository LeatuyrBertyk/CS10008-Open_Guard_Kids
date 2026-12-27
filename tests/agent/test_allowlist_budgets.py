"""Spec F2: chế độ danh sách cho phép. Spec F1 (NÊN CÓ): ngân sách theo nhóm —
"học tập không giới hạn, trò chơi 45 phút", hai bộ đếm độc lập."""

from types import SimpleNamespace

WIN = r"C:\Windows\System32"
KID = r"C:\Users\kid\Apps"


def _ctl(tmp_path):
    from agent.app_controller import AppController
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    cache = LocalCache(tmp_path / "c.db")
    return AppController(EventQueue(cache, None), cache=cache), cache


def test_allowlist_mode_blocks_everything_not_listed(tmp_path):
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy([], allowlist_mode=True, allowed_apps=["WinWord.exe"])
    assert ctl.block_reason("winword.exe", None, KID + r"\winword.exe") is None
    assert "chưa có trong danh sách" in ctl.block_reason("steam.exe", None, KID + r"\steam.exe")
    assert ctl.block_reason("notepad.exe", None, WIN + r"\notepad.exe")  # không phải thành phần cốt lõi
    # thành phần Windows / trợ năng vẫn chạy
    assert ctl.block_reason("explorer.exe", None, r"C:\Windows\explorer.exe") is None
    assert ctl.block_reason("osk.exe", None, WIN + r"\osk.exe") is None
    # tắt chế độ → như cũ
    ctl.update_policy([], allowlist_mode=False, allowed_apps=["winword"])
    assert ctl.block_reason("steam.exe", None, KID + r"\steam.exe") is None


def test_allowlist_hash_pin_defeats_rename(tmp_path):
    ctl, _ = _ctl(tmp_path)
    word, game = "a" * 64, "b" * 64
    ctl.update_policy(
        [],
        allowlist_mode=True,
        allowed_apps=["winword"],
        allowed_app_hashes={"winword": word, "geogebra": "c" * 64},
    )
    files = {KID + r"\winword.exe": word, KID + r"\game\winword.exe": game, KID + r"\renamed.exe": "c" * 64}
    ctl._hash_cache.get_or_compute = lambda p: files.get(p)
    assert ctl.block_reason("winword.exe", None, KID + r"\winword.exe") is None
    assert ctl.block_reason("winword.exe", None, KID + r"\game\winword.exe")  # game đổi tên
    assert ctl.block_reason("renamed.exe", None, KID + r"\renamed.exe") is None  # theo mã băm


def test_explicit_block_wins_over_allowlist(tmp_path):
    ctl, _ = _ctl(tmp_path)
    ctl.update_policy(["discord"], allowlist_mode=True, allowed_apps=["discord"])
    assert "danh sách bố mẹ chặn" in ctl.block_reason("discord.exe", None, KID + r"\discord.exe")


def test_category_budget_independent_counter(tmp_path):
    ctl, cache = _ctl(tmp_path)
    ctl.update_policy([], category_budgets={"games": 45})
    cache.add_app_seconds("steam", 30 * 60)
    cache.add_app_seconds("winword", 300 * 60)  # học tập: không ảnh hưởng nhóm trò chơi
    ctl._refresh_category_used()
    assert ctl.block_reason("steam.exe", None, KID + r"\steam.exe") is None
    cache.add_app_seconds("robloxplayerbeta", 15 * 60)  # 30 + 15 = 45 phút trò chơi
    ctl._refresh_category_used()
    r = ctl.block_reason("steam.exe", None, KID + r"\steam.exe")
    assert r and "45 phút" in r and "Trò chơi" in r
    assert ctl.block_reason("winword.exe", None, KID + r"\winword.exe") is None
    st = {s["category"]: s for s in ctl.category_status()}
    assert st["games"]["used_minutes"] == 45 and st["games"]["budget_minutes"] == 45


def test_education_not_counted_toward_total_quota(tmp_path, monkeypatch):
    import psutil

    from agent.local_cache import LocalCache
    from agent.screentime import ScreenTimeCounter

    cache = LocalCache(tmp_path / "c.db")
    st = ScreenTimeCounter(cache)
    st.set_policy({"max_minutes_per_day": 60, "quota_exempt_categories": ["education"]})
    names = {1: "WINWORD.EXE", 2: "steam.exe"}
    monkeypatch.setattr(psutil, "Process", lambda pid: SimpleNamespace(name=lambda: names[pid]))
    assert st.is_quota_exempt({"foreground_pid": 1})
    assert not st.is_quota_exempt({"foreground_pid": 2})
    assert not st.is_quota_exempt({})
    st.set_policy({"max_minutes_per_day": 60})
    assert not st.is_quota_exempt({"foreground_pid": 1})
