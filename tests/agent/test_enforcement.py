"""Cưỡng chế phía agent: lịch 7x48 + giờ ngủ, hạn mức ngày thường/cuối
tuần, rảnh tay 5 phút, lý do khóa, DNS (nhóm / SafeSearch / DoH), nhóm
ứng dụng, sự kiện theo lược đồ spec, tiêu chí F2."""

import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agent import lock_state  # noqa: E402
from agent.local_cache import LocalCache  # noqa: E402
from agent.screentime import ScreenTimeCounter  # noqa: E402

MON = datetime(2026, 1, 5)  # thứ Hai
SAT = datetime(2026, 1, 10)  # thứ Bảy


def _policy(**kw):
    p = {
        "weekday_max_minutes": 60,
        "weekend_max_minutes": 120,
        "granted_minutes_today": 0,
        "bedtime_start": "21:30",
        "bedtime_end": "06:00",
        "schedule": {},
    }
    p.update(kw)
    return p


def _st(tmp_path, **kw):
    cache = LocalCache(db_path=tmp_path / "e.db")
    st = ScreenTimeCounter(cache, **kw)
    return cache, st


# ---------------- F1 ----------------
def test_weekday_vs_weekend_quota(tmp_path):
    _, st = _st(tmp_path)
    st.set_policy(_policy())
    assert st.limit_for(MON.replace(hour=10)) == 60
    assert st.limit_for(SAT.replace(hour=10)) == 120
    st.set_policy(_policy(granted_minutes_today=15))
    assert st.limit_for(MON.replace(hour=10)) == 75


def test_bedtime_locks_and_morning_unlocks(tmp_path):
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    st.check_quota(used=0, now_dt=MON.replace(hour=21, minute=35))
    assert lock_state.SCHEDULE in lock_state.reasons(cache)
    assert cache.get_state("is_locked") is True
    assert "đi ngủ" in lock_state.describe(cache)
    st.check_quota(used=0, now_dt=MON.replace(day=6, hour=7))
    assert not lock_state.is_locked(cache)


def test_weekly_grid_blocks_slot(tmp_path):
    cache, st = _st(tmp_path)
    row = "1" * 48
    row = row[:28] + "00" + row[30:]  # chặn 14:00–15:00 thứ Hai
    st.set_policy(_policy(schedule={"mon": row}))
    st.check_quota(used=0, now_dt=MON.replace(hour=14, minute=10))
    assert lock_state.SCHEDULE in lock_state.reasons(cache)
    st.check_quota(used=0, now_dt=MON.replace(hour=15, minute=0))
    assert lock_state.SCHEDULE not in lock_state.reasons(cache)


def test_schedule_warnings_before_bedtime(tmp_path):
    warned = []
    cache, st = _st(tmp_path, on_schedule_warning=lambda rem, th: warned.append(th))
    st.set_policy(_policy())
    for minute in (20, 25, 29):  # 21:20 → còn 10, 21:25 → 5, 21:29 → 1
        st.check_quota(used=0, now_dt=MON.replace(hour=21, minute=minute))
    assert warned == [10, 5, 1]


def test_grant_unlocks_quota_lock(tmp_path):
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    t = MON.replace(hour=10)
    st.check_quota(used=60, now_dt=t)
    st.check_quota(used=60, now_dt=t.replace(minute=2))
    assert lock_state.QUOTA in lock_state.reasons(cache)
    st.set_policy(_policy(granted_minutes_today=15))  # phụ huynh duyệt +15
    st.check_quota(used=60, now_dt=t.replace(minute=3))
    assert not lock_state.is_locked(cache)


def test_parent_override_suppresses_quota_lock(tmp_path):
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    day = MON.replace(hour=15)
    lock_state.set_override_today(cache, day)
    st.check_quota(used=500, now_dt=day)
    st.check_quota(used=500, now_dt=day.replace(minute=5))
    assert not lock_state.is_locked(cache)


def test_quota_override_does_not_skip_bedtime(tmp_path):
    """L19: miễn hạn mức hôm nay KHÔNG được bỏ giờ đi ngủ tối nay."""
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    lock_state.set_override_today(cache, MON.replace(hour=15))
    st.check_quota(used=500, now_dt=MON.replace(hour=22))
    assert lock_state.reasons(cache) == [lock_state.SCHEDULE]


def test_schedule_override_only_until_end_of_blocked_interval(tmp_path):
    """L19: mở khóa giờ ngủ lúc 00:20 → dùng được tới 06:00; hạn mức trong ngày
    và giờ ngủ 21:30 tối đó vẫn áp dụng."""
    from shared.schedule import minutes_until_allowed

    cache, st = _st(tmp_path)
    p = _policy()
    st.set_policy(p)
    t0 = MON.replace(hour=0, minute=20)
    assert minutes_until_allowed(p, t0) == 5 * 60 + 40
    lock_state.set_schedule_override(cache, MON.replace(hour=6))
    st.check_quota(used=0, now_dt=t0)
    assert not lock_state.is_locked(cache)
    st.check_quota(used=500, now_dt=MON.replace(hour=15))
    st.check_quota(used=500, now_dt=MON.replace(hour=15, minute=2))
    assert lock_state.reasons(cache) == [lock_state.QUOTA]
    lock_state.remove(cache, lock_state.QUOTA)
    st.check_quota(used=0, now_dt=MON.replace(hour=22))
    assert lock_state.SCHEDULE in lock_state.reasons(cache)


def test_unlock_schedule_lock_sets_override_until_allowed(tmp_path):
    """Lệnh 'Mở khóa' khi đang khóa giờ ngủ: miễn lịch tới lúc được dùng lại, KHÔNG miễn hạn mức."""
    from datetime import timedelta

    from agent import clock

    cache, st = _st(tmp_path)
    now = clock.local_now().replace(second=0, microsecond=0)
    # giờ ngủ bao trùm "bây giờ", kết thúc sau 90 phút
    end = now + timedelta(minutes=90)
    p = _policy(bedtime_start=f"{(now - timedelta(minutes=30)):%H:%M}", bedtime_end=f"{end:%H:%M}")
    cache.set_state("current_policy", p)
    lock_state.add(cache, lock_state.SCHEDULE, "Giờ ngủ")
    notes = []
    _unlock(cache, _fake_core(cache, notes))
    assert not lock_state.is_locked(cache)
    assert not lock_state.override_active(cache)
    assert lock_state.schedule_override_until(cache) == end
    assert lock_state.schedule_override_active(cache, now)
    assert not lock_state.schedule_override_active(cache, end)
    assert f"tới {end:%H:%M}" in notes[-1][1]


def _fake_core(cache, notes=None):
    from types import SimpleNamespace

    from agent.remote_lock import RemoteLockCountdown

    notes = notes if notes is not None else []
    return SimpleNamespace(
        cache=cache,
        _notify=lambda *a: notes.append(a),
        _sync_lock=lambda: None,
        _quota_grace_status=lambda: None,
        remote_lock=RemoteLockCountdown(cache, on_locked=lambda by: None),
    )


def _unlock(cache, fake=None):
    """Gọi AgentCore.handle_command('unlock') trên một core giả tối thiểu."""
    from agent.service import AgentCore

    AgentCore.handle_command(fake or _fake_core(cache), {"action": "unlock", "by": "me"})


def test_unlock_during_countdown_cancels_without_override(tmp_path):
    """'Mở khóa' khi máy còn đang đếm ngược = hủy lệnh khóa, không miễn hạn mức cả ngày."""
    from agent.service import AgentCore

    cache, _st_ = _st(tmp_path)
    notes = []
    fake = _fake_core(cache, notes)
    AgentCore.handle_command(fake, {"action": "lock_now", "by": "me", "grace_seconds": 60})
    assert fake.remote_lock.status() is not None and not lock_state.is_locked(cache)
    _unlock(cache, fake)
    assert fake.remote_lock.status() is None
    assert not lock_state.is_locked(cache) and not lock_state.override_active(cache)
    assert notes[-1][0] == "Bố mẹ đã hủy lệnh khóa máy"


def test_legacy_lock_command_without_grace_locks_immediately(tmp_path):
    from agent.service import AgentCore

    cache, _st_ = _st(tmp_path)
    AgentCore.handle_command(_fake_core(cache), {"action": "lock_now", "by": "me"})
    assert lock_state.REMOTE in lock_state.reasons(cache)


def test_unlocking_remote_lock_keeps_daily_quota(tmp_path):
    """Mở một lần 'Khóa ngay' KHÔNG được bỏ hạn mức/giờ ngủ của cả ngày."""
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    lock_state.add(cache, lock_state.REMOTE, "Phụ huynh khóa")
    _unlock(cache)
    assert not lock_state.is_locked(cache)
    assert not lock_state.override_active(cache)
    t = MON.replace(hour=10)
    st.check_quota(used=60, now_dt=t)
    st.check_quota(used=60, now_dt=t.replace(minute=2))
    assert lock_state.QUOTA in lock_state.reasons(cache)


def test_unlocking_quota_lock_overrides_rest_of_day(tmp_path):
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    lock_state.add(cache, lock_state.QUOTA, "Hết giờ")
    _unlock(cache)
    assert lock_state.override_active(cache)
    assert lock_state.schedule_override_until(cache) is None
    from agent import clock

    # 10:00 hôm nay (ngoài giờ ngủ) để test không phụ thuộc giờ chạy
    st.check_quota(used=500, now_dt=clock.local_now().replace(hour=10, minute=0))
    assert not lock_state.is_locked(cache)


def test_remote_lock_survives_quota_changes(tmp_path):
    cache, st = _st(tmp_path)
    st.set_policy(_policy())
    lock_state.add(cache, lock_state.REMOTE, "Phụ huynh khóa")
    st.check_quota(used=0, now_dt=MON.replace(hour=10))
    assert lock_state.reasons(cache) == [lock_state.REMOTE]


def test_idle_and_session_lock_not_counted(tmp_path):
    _, st = _st(tmp_path)
    assert st.is_user_active({"idle_seconds": 30, "session_locked": False})
    assert not st.is_user_active({"idle_seconds": 301, "session_locked": False})
    assert not st.is_user_active({"idle_seconds": 1, "session_locked": True})


def test_idle_time_does_not_accumulate(tmp_path):
    class Probe:
        def __init__(self):
            self.s = {"idle_seconds": 1000, "session_locked": False}

        def sample(self):
            return self.s

    cache, st = _st(tmp_path, probe=Probe())
    st._last_check_mono = 0
    import agent.screentime as mod

    real = mod.time.monotonic
    try:
        mod.time.monotonic = lambda: 10.0
        st._tick()
        assert st._active_seconds == 0
        st.probe.s = {"idle_seconds": 0, "session_locked": False}
        mod.time.monotonic = lambda: 20.0
        st._tick()
        assert st._active_seconds == 10.0
    finally:
        mod.time.monotonic = real


# ---------------- F2 ----------------
def _resolver(**kw):
    from agent.dns_proxy import FilteringResolver
    from shared.classification import default_blocked_categories

    r = FilteringResolver(event_queue=None)
    r.update_policy(
        kw.get("blocked", []),
        kw.get("allowed", []),
        blocked_categories=kw.get("cats", default_blocked_categories(9)),
        safesearch=kw.get("safesearch", True),
    )
    return r


def test_dns_categories_doh_canary_safesearch():
    from agent.dns_proxy import ALLOW, BLOCK, NXDOMAIN, SAFESEARCH, safesearch_target

    r = _resolver()
    assert r.decide("www.facebook.com")[0] == BLOCK
    assert "Mạng xã hội" in r.decide("www.facebook.com")[1]
    assert r.decide("khongphuhop-sim-01.example")[0] == BLOCK
    assert r.decide("vi.wikipedia.org")[0] == ALLOW
    assert r.decide("use-application-dns.net")[0] == NXDOMAIN
    assert r.decide("cloudflare-dns.com")[0] == BLOCK
    assert r.decide("www.google.com.vn")[0] == SAFESEARCH
    assert safesearch_target("www.google.com") == "forcesafesearch.google.com"
    assert safesearch_target("www.youtube.com") == "restrict.youtube.com"
    assert safesearch_target("www.bing.com") == "strict.bing.com"
    assert safesearch_target("duckduckgo.com") == "safe.duckduckgo.com"
    assert _resolver(safesearch=False).decide("www.google.com")[0] == ALLOW
    # Phụ huynh cho phép riêng 1 trang trong nhóm bị chặn (vd sau "chặn nhầm")
    assert _resolver(allowed=["discord.com"]).decide("discord.com")[0] == ALLOW


def test_f2_acceptance_default_policy_6_11():
    sys.path.insert(0, str(ROOT / "scripts"))
    import eval_f2

    res = eval_f2.evaluate()
    assert res["block_total"] == 50 and res["edu_total"] == 20
    assert res["block_rate"] >= 0.95, res["missed"]
    assert res["false_positives"] == []


def test_app_category_blocking(tmp_path):
    from agent.app_controller import AppController
    from agent.events import EventQueue

    cache = LocalCache(db_path=tmp_path / "a.db")
    ctl = AppController(EventQueue(cache), cache=cache)
    ctl.update_policy([], {}, blocked_categories=["games"], updated_by="pa")
    reason = ctl.block_reason("RobloxPlayerBeta.exe")
    assert reason is None or "Trò chơi" in reason
    assert "Trò chơi" in (ctl.block_reason("steam.exe") or "")
    assert ctl.block_reason("notepad.exe") is None
    assert ctl.block_reason("explorer.exe") is None  # NT6: không bao giờ chặn


# ---------------- F3 ----------------
def test_event_queue_spec_schema_and_dedupe(tmp_path):
    from agent.events import EventQueue

    cache = LocalCache(db_path=tmp_path / "q.db")
    q = EventQueue(cache)
    assert q.record("web_visit", "x.com") is None  # ngoài tập đóng → loại
    q.domain_query("https://www.vnexpress.net/thoi-su?id=1")
    q.domain_query("video.vnexpress.net")
    q.blocked_domain("m.facebook.com")
    q.blocked_domain("www.facebook.com")
    rows = cache.get_pending_events()
    assert [(r["type"], r["subject"]) for r in rows] == [
        ("domain_query", "vnexpress.net"),
        ("blocked_domain", "facebook.com"),
    ]
    assert rows[0]["ts"].endswith("+00:00")  # UTC
    assert set(rows[0]) >= {"type", "subject", "duration_sec", "ts", "client_event_id"}


def test_revoked_agent_purges_unsent_events_on_stop(tmp_path, monkeypatch):
    """Bị gỡ khỏi tài khoản phụ huynh: sự kiện chưa gửi không được nằm lại trên máy."""
    import logging
    import threading
    from types import SimpleNamespace

    from agent import notifications
    from agent.service import AgentCore

    monkeypatch.setattr(notifications, "clear", lambda: None)
    cache = LocalCache(db_path=tmp_path / "r.db")
    cache.save_event("app_start", MON, subject="bai_tap")
    assert cache.count_pending() == 1
    stub = SimpleNamespace(stop=lambda: None, flush_now=lambda timeout: None)
    fake = SimpleNamespace(
        stopped=threading.Event(),
        _stop_lock=threading.Lock(),
        logger=logging.getLogger("t"),
        _ws_stop=threading.Event(),
        _ws_wake=threading.Event(),
        net_watch=stub,
        app_controller=stub,
        screentime=stub,
        heartbeat=stub,
        events=stub,
        dns_proxy=None,
        local_server=stub,
        cache=cache,
        _purge_on_stop=True,
    )
    fake._purge_after_revoke = lambda: AgentCore._purge_after_revoke(fake)
    fake._stop_parts = lambda: AgentCore._stop_parts(fake)
    AgentCore.stop(fake)
    assert fake.stopped.is_set()
    assert cache.count_pending() == 0


def test_quota_grace_is_visible_to_tray(tmp_path):
    """F1-4: 60 giây ân hạn phải hiện cho trẻ (đếm ngược), không chạy ngầm."""
    from datetime import timedelta
    from types import SimpleNamespace

    from agent import clock, lock_state
    from agent.service import AgentCore

    cache = LocalCache(db_path=tmp_path / "g.db")
    fake = SimpleNamespace(cache=cache)
    assert AgentCore._quota_grace_status(fake) is None
    cache.set_state("grace_started_at", (clock.local_now() - timedelta(seconds=20)).isoformat())
    st = AgentCore._quota_grace_status(fake)
    assert st["kind"] == "quota" and 38 <= st["seconds_left"] <= 41
    lock_state.add(cache, lock_state.QUOTA, "hết giờ")
    assert AgentCore._quota_grace_status(fake) is None  # đã khóa → màn khóa thay thế
