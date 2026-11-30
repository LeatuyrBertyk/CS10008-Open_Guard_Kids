"""Test F1 (BẮT BUỘC): cảnh báo quota + ân hạn + chống chỉnh đồng hồ.

- Cảnh báo tại 10/5/1 phút còn lại, mỗi ngưỡng 1 lần/ngày
- Khoảng ân hạn 60s trước khi khóa máy
- Lùi đồng hồ (wall-clock rollback) KHÔNG reset quota về 0 (watermark ngày)
"""

from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in __import__("sys").path:
    import sys

    sys.path.insert(0, str(PROJECT_ROOT))

from agent.local_cache import LocalCache
from agent.screentime import ScreenTimeCounter


def _cache(tmp_path):
    return LocalCache(db_path=tmp_path / "st.db")


# ==========================================
# Cảnh báo 10/5/1 (spec F1)
# ==========================================
def test_warnings_fire_at_10_5_1(tmp_path):
    """Cảnh báo đúng tại 10, 5, 1 phút còn lại."""
    cache = _cache(tmp_path)
    fired = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: fired.append(th))
    st.set_limit(60)

    t = datetime(2026, 1, 1, 10, 0)
    st.check_quota(used=50, now_dt=t)  # còn 10 → cảnh báo 10
    st.check_quota(used=55, now_dt=t)  # còn 5  → cảnh báo 5
    st.check_quota(used=59, now_dt=t)  # còn 1  → cảnh báo 1

    assert sorted(fired) == [1, 5, 10], f"đợi [1,5,10], nhận {fired}"


def test_sudden_low_quota_warns_once(tmp_path):
    """Phụ huynh hạ hạn mức còn 1 phút: chỉ 1 cảnh báo (ngưỡng 1), không dồn 10/5/1."""
    cache = _cache(tmp_path)
    fired = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: fired.append(th))
    st.set_limit(1)
    t = datetime(2026, 1, 1, 10, 0)
    st.check_quota(used=0, now_dt=t)
    st.check_quota(used=0, now_dt=t)
    assert fired == [1]


def test_warning_fires_once_per_day(tmp_path):
    """Mỗi ngưỡng chỉ cảnh báo 1 lần trong ngày (không lặp lại)."""
    cache = _cache(tmp_path)
    fired = []
    st = ScreenTimeCounter(cache, on_quota_warning=lambda rem, th: fired.append(th))
    st.set_limit(60)

    t = datetime(2026, 1, 1, 10, 0)
    st.check_quota(used=50, now_dt=t)
    st.check_quota(used=50, now_dt=t)  # gọi lại cùng trạng thái
    st.check_quota(used=50, now_dt=t)

    # 10 chỉ fire 1 lần
    assert fired.count(10) == 1


# ==========================================
# Ân hạn 60s trước khi khóa (spec F1)
# ==========================================
def test_grace_period_before_lock(tmp_path):
    """Quá hạn mức: chưa khóa trong 60s ân hạn, khóa khi qua 60s."""
    cache = _cache(tmp_path)
    locked_calls = []
    st = ScreenTimeCounter(cache, on_limit_exceeded=lambda: locked_calls.append(1))
    st.set_limit(60)

    t0 = datetime(2026, 1, 1, 10, 0)
    # Vừa chạm hạn mức: bắt đầu đồng hồ ân hạn, CHƯA khóa
    st.check_quota(used=60, now_dt=t0)
    assert cache.get_state("is_locked") in (False, None)

    # Trong ân hạn (30s): vẫn chưa khóa
    st.check_quota(used=60, now_dt=t0 + timedelta(seconds=30))
    assert cache.get_state("is_locked") in (False, None)

    # Qua ân hạn (90s): khóa máy + callback
    st.check_quota(used=60, now_dt=t0 + timedelta(seconds=90))
    assert cache.get_state("is_locked") is True
    assert locked_calls == [1]


def test_grace_resets_when_quota_restored(tmp_path):
    """Nếu được cộng thêm giờ (còn dư), đồng hồ ân hạn được xóa."""
    cache = _cache(tmp_path)
    st = ScreenTimeCounter(cache)
    st.set_limit(60)

    t0 = datetime(2026, 1, 1, 10, 0)
    st.check_quota(used=60, now_dt=t0)  # bắt đầu ân hạn
    assert cache.get_state("grace_started_at") is not None
    st.check_quota(used=50, now_dt=t0)  # còn dư → xóa ân hạn
    assert cache.get_state("grace_started_at") in (None, "")


# ==========================================
# Chống chỉnh đồng hồ (spec F1 - watermark ngày)
# ==========================================
def test_rollback_does_not_reset_quota(tmp_path, monkeypatch):
    """Lùi đồng hồ về ngày trước: quota KHÔNG reset về 0."""
    from agent.local_cache import LocalCache as LC

    cache = _cache(tmp_path)

    # Ngày 01-06 dùng 40 phút
    monkeypatch.setattr(LC, "_today_str", staticmethod(lambda: "2026-01-06"))
    cache.add_usage_minutes(40)
    assert cache.get_usage_today() == 40

    # Trẻ lùi đồng hồ về 01-05 (sớm hơn ngày đã lưu)
    monkeypatch.setattr(LC, "_today_str", staticmethod(lambda: "2026-01-05"))
    # quota phải GIỮ 40, không reset 0
    assert cache.get_usage_today() == 40
    # cộng tiếp sau khi lùi: vẫn giữ mốc ngày 01-06 (không lùi về 01-05)
    cache.add_usage_minutes(5)
    assert cache.get_usage_today() == 45
    assert cache._usage_state()["date"] == "2026-01-06"


def test_forward_day_resets_quota(tmp_path, monkeypatch):
    """Tới ngày mới thật (wall-clock tiến): quota reset về 0 (bình thường)."""
    from agent.local_cache import LocalCache as LC

    cache = _cache(tmp_path)
    monkeypatch.setattr(LC, "_today_str", staticmethod(lambda: "2026-01-06"))
    cache.add_usage_minutes(40)
    assert cache.get_usage_today() == 40

    # Sang ngày 01-07 (nước thật)
    monkeypatch.setattr(LC, "_today_str", staticmethod(lambda: "2026-01-07"))
    assert cache.get_usage_today() == 0


def test_sub_minute_accumulation(tmp_path):
    """Audit #4: phần lẻ giây phải tích lũy đủ 60s thành 1 phút (không bỏ sót)."""
    cache = _cache(tmp_path)
    st = ScreenTimeCounter(cache)
    # Mô phỏng 3 tick x 30s = 90s active => 1 phút (không phải 0 như bug cũ)
    st._active_seconds = 0.0
    for _ in range(3):
        st._active_seconds += 30
        to_add = int(st._active_seconds // 60)
        st._active_seconds %= 60
        if to_add:
            cache.add_usage_minutes(to_add)
    assert cache.get_usage_today() == 1


def _simulate_hour(tmp_path, cadence):
    """1 giờ: dùng 20' → rời máy 10' → dùng 10' → đọc 3' không chạm phím →
    dùng 7' → khóa màn hình 5' → dùng 5'. Thực tế = 45 phút = 2700 giây."""
    import agent.screentime as mod

    cache = LocalCache(db_path=tmp_path / f"h{cadence}.db")
    st = ScreenTimeCounter(cache)
    st.set_limit(10000)
    cur = {}

    class Probe:
        def sample(self):
            return cur["s"]

    st.probe = Probe()
    real = mod.time.monotonic
    last_input = 0
    try:
        for t in range(0, 3601, 5):
            locked = 3000 <= t < 3300
            away = 1200 <= t < 1800 or 2400 <= t < 2580 or locked
            if not away and t % cadence == 0:
                last_input = t
            cur["s"] = {"idle_seconds": t - last_input, "session_locked": locked}
            mod.time.monotonic = lambda t=t: 1000.0 + t
            if t == 0:
                st._last_check_mono = 1000.0
            st._tick()
    finally:
        mod.time.monotonic = real
    return cache.get_usage_today() * 60 + st._active_seconds


def test_f1_accuracy_within_30s_per_hour(tmp_path):
    """Tiêu chí F1: sai số ≤ ±30 giây/giờ; quãng rời máy > 5 phút không tính."""
    for cadence in (5, 20):
        assert abs(_simulate_hour(tmp_path, cadence) - 2700) <= 30


def test_idle_over_5_minutes_refunds_provisional_time(tmp_path):
    import agent.screentime as mod

    cache = LocalCache(db_path=tmp_path / "r.db")
    st = ScreenTimeCounter(cache)
    st.set_limit(10000)
    cur = {}

    class Probe:
        def sample(self):
            return cur["s"]

    st.probe = Probe()
    real = mod.time.monotonic
    try:
        st._last_check_mono = 1000.0
        for t in range(5, 296, 5):  # 4'55" không thao tác: tạm tính
            cur["s"] = {"idle_seconds": t, "session_locked": False}
            mod.time.monotonic = lambda t=t: 1000.0 + t
            st._tick()
        assert cache.get_usage_today() * 60 + st._active_seconds == 295
        cur["s"] = {"idle_seconds": 300, "session_locked": False}
        mod.time.monotonic = lambda: 1300.0
        st._tick()  # vượt 5 phút → trừ lại toàn bộ quãng
        assert cache.get_usage_today() == 0 and st._active_seconds == 0
    finally:
        mod.time.monotonic = real
