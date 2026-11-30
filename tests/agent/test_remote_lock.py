"""Khóa máy từ xa có báo trước 60 giây (agent/remote_lock.py)."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(ROOT))

from agent import lock_state  # noqa: E402
from agent.local_cache import LocalCache  # noqa: E402
from agent.remote_lock import STATE_KEY, RemoteLockCountdown, clamp_grace  # noqa: E402


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def _mk(tmp_path):
    cache = LocalCache(db_path=tmp_path / "c.db")
    clock = FakeClock()
    fired = []
    rl = RemoteLockCountdown(cache, on_locked=fired.append, clock=clock)
    return cache, clock, fired, rl


def test_countdown_then_lock(tmp_path):
    cache, clock, fired, rl = _mk(tmp_path)
    assert rl.request("pa", "Phụ huynh 'pa' đã khóa máy từ xa", 60) == "countdown"
    assert not lock_state.is_locked(cache)  # chưa khóa: con còn thời gian lưu bài
    st = rl.status()
    assert st["by"] == "pa" and st["seconds_left"] == 60 and st["grace_seconds"] == 60
    assert cache.get_state(STATE_KEY)["by"] == "pa"

    clock.t += 59
    assert rl.tick() is False and not lock_state.is_locked(cache)
    assert rl.status()["seconds_left"] == 1

    clock.t += 1
    assert rl.tick() is True
    assert lock_state.REMOTE in lock_state.reasons(cache)
    assert "pa" in lock_state.describe(cache)
    assert fired == ["pa"] and rl.status() is None and cache.get_state(STATE_KEY) is None


def test_immediate_lock_with_zero_grace(tmp_path):
    cache, _clock, fired, rl = _mk(tmp_path)
    assert rl.request("pa", "", 0) == "locked"
    assert lock_state.REMOTE in lock_state.reasons(cache) and fired == ["pa"]
    assert rl.request("pa", "", 60) == "already_locked"
    assert fired == ["pa"]  # không ghi sự kiện khóa lần hai


def test_cancel_during_countdown(tmp_path):
    cache, clock, fired, rl = _mk(tmp_path)
    rl.request("pa", "", 60)
    clock.t += 30
    assert rl.cancel() is True
    clock.t += 100
    assert rl.tick() is False
    assert not lock_state.is_locked(cache) and fired == [] and cache.get_state(STATE_KEY) is None
    assert rl.cancel() is False


def test_second_lock_cannot_extend_but_can_shorten(tmp_path):
    cache, clock, _fired, rl = _mk(tmp_path)
    rl.request("pa", "", 60)
    clock.t += 50
    rl.request("pa", "", 60)  # không được kéo dài thêm 60 giây
    assert rl.status()["seconds_left"] == 10
    rl.request("pa", "", 5)  # rút ngắn được
    assert rl.status()["seconds_left"] == 5
    assert rl.request("pa", "", 0) == "locked"  # "Khóa tức thì" trong lúc đếm ngược
    assert lock_state.is_locked(cache)


def test_wall_clock_change_does_not_delay_lock(tmp_path):
    """Đếm ngược theo đồng hồ đơn điệu: lùi đồng hồ hệ thống không có tác dụng."""
    cache, clock, _fired, rl = _mk(tmp_path)
    rl.request("pa", "", 60)
    clock.t += 60  # monotonic vẫn tăng dù trẻ chỉnh giờ Windows
    assert rl.tick() is True and lock_state.is_locked(cache)


def test_restart_during_countdown_locks_immediately(tmp_path):
    cache, _clock, _fired, rl = _mk(tmp_path)
    rl.request("pa", "Phụ huynh 'pa' đã khóa máy từ xa", 60)
    # Agent bị tắt giữa chừng → tiến trình mới đọc lại cache
    fired2 = []
    rl2 = RemoteLockCountdown(cache, on_locked=fired2.append, clock=FakeClock())
    assert rl2.restore() is True
    assert lock_state.REMOTE in lock_state.reasons(cache) and fired2 == ["pa"]
    assert cache.get_state(STATE_KEY) is None
    assert rl2.restore() is False


def test_clamp_grace():
    assert clamp_grace(None) == 60
    assert clamp_grace("abc") == 60
    assert clamp_grace(-5) == 0
    assert clamp_grace(10_000) == 300
    assert clamp_grace(30) == 30
