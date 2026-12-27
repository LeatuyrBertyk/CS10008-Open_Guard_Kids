"""2.2: giới hạn thời gian RIÊNG từng ứng dụng (mẫu Nghị định 147/2024: 60 phút/1 game/ngày).

Bộ đếm từng ứng dụng độc lập với bộ đếm nhóm: hết giờ Roblox thì Roblox bị đóng,
game khác vẫn chạy tới khi hết ngân sách nhóm. Báo trước 5 phút, mỗi mục 1 lần/ngày.
"""

from tests.agent.test_allowlist_budgets import KID, _ctl


def test_app_budget_blocks_only_that_app(tmp_path):
    ctl, cache = _ctl(tmp_path)
    ctl.update_policy([], app_budgets={"RobloxPlayerBeta.exe": 60})
    cache.add_app_seconds("robloxplayerbeta", 59 * 60)
    ctl._refresh_category_used()
    assert ctl.block_reason("RobloxPlayerBeta.exe", None, KID + r"\RobloxPlayerBeta.exe") is None
    cache.add_app_seconds("robloxplayerbeta", 60)
    ctl._refresh_category_used()
    r = ctl.block_reason("RobloxPlayerBeta.exe", None, KID + r"\RobloxPlayerBeta.exe")
    assert r and "robloxplayerbeta" in r and "60 phút" in r
    assert ctl.block_reason("steam.exe", None, KID + r"\steam.exe") is None  # game khác vẫn chạy
    assert ctl.app_status() == [{"app": "robloxplayerbeta", "used_minutes": 60, "budget_minutes": 60}]


def test_app_and_category_counters_independent(tmp_path):
    ctl, cache = _ctl(tmp_path)
    ctl.update_policy([], category_budgets={"games": 180}, app_budgets={"robloxplayerbeta": 60, "steam": 60})
    cache.add_app_seconds("robloxplayerbeta", 60 * 60)
    cache.add_app_seconds("steam", 30 * 60)
    ctl._refresh_category_used()
    assert ctl.block_reason("robloxplayerbeta.exe", None, KID + r"\robloxplayerbeta.exe")  # hết riêng
    assert ctl.block_reason("steam.exe", None, KID + r"\steam.exe") is None  # còn 30 phút riêng
    st = {s["category"]: s for s in ctl.category_status()}
    assert st["games"]["used_minutes"] == 90  # nhóm vẫn cộng cả 2 game
    # Nhóm hết trước ngân sách riêng → nhóm thắng
    cache.add_app_seconds("minecraftlauncher", 90 * 60)
    ctl._refresh_category_used()
    r = ctl.block_reason("steam.exe", None, KID + r"\steam.exe")
    assert r and "Trò chơi" in r


def test_zero_budget_blocks_immediately_and_bad_entries_ignored(tmp_path):
    ctl, _cache = _ctl(tmp_path)
    ctl.update_policy([], app_budgets={"tiktok": 0, "x": "abc", "": 5})
    ctl._refresh_category_used()
    assert ctl.block_reason("TikTok.exe", None, KID + r"\TikTok.exe")
    assert [a["app"] for a in ctl.app_status()] == ["tiktok"]


def test_warns_once_five_minutes_before(tmp_path):
    ctl, cache = _ctl(tmp_path)
    got = []
    ctl.on_budget_warning = lambda title, msg: got.append(msg)
    ctl.update_policy([], app_budgets={"steam": 60}, category_budgets={"games": 180})
    cache.add_app_seconds("steam", 54 * 60)
    ctl._refresh_category_used()
    assert got == []
    cache.add_app_seconds("steam", 60)  # 55 phút: còn 5
    ctl._refresh_category_used()
    ctl._refresh_category_used()
    assert len(got) == 1 and "steam" in got[0] and "5 phút" in got[0]
    cache.add_app_seconds("steam", 10 * 60)  # đã hết → không báo "sắp hết" nữa
    ctl._refresh_category_used()
    assert len(got) == 1


def test_service_passes_app_budgets_and_status(tmp_path):
    from agent.app_controller import AppController

    calls = {}

    class Ctl(AppController):
        def update_policy(self, *a, **kw):
            calls.update(kw)

    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    cache = LocalCache(tmp_path / "c.db")
    ctl = Ctl(EventQueue(cache, None), cache=cache)
    ctl.update_policy([], app_budgets={"steam": 60})
    assert calls["app_budgets"] == {"steam": 60}
    # service._apply_policy chuyển app_budgets từ luật xuống app_controller
    import inspect

    from agent import service

    src = inspect.getsource(service.AgentCore._apply_policy)
    assert 'app_budgets=policy.get("app_budgets")' in src
