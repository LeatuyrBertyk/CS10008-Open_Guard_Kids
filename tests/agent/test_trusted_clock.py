"""Hồi quy (spec F1 — chống chỉnh đồng hồ): agent tính ngày/lịch theo giờ
tin cậy (mốc server + múi giờ gia đình), KHÔNG theo múi giờ Windows mà tài
khoản thường của trẻ đổi được."""

import pytest

from agent import clock


@pytest.fixture(autouse=True)
def _reset():
    clock.reset()
    yield
    clock.reset()


def _cache(tmp_path):
    from agent.local_cache import LocalCache

    return LocalCache(tmp_path / "c.db")


def test_day_follows_family_timezone_not_windows(tmp_path):
    cache = _cache(tmp_path)
    clock.configure(cache)
    # Server: 20:00 UTC; gia đình ở UTC+7 → đã sang 03:00 ngày hôm sau
    clock.on_server_time("2026-01-01T20:00:00", tz_offset_minutes=420)
    assert clock.today_str() == "2026-01-02"
    assert clock.local_now().hour == 3
    clock.on_server_time("2026-01-01T20:00:00", tz_offset_minutes=-720)
    assert clock.today_str() == "2026-01-01"


def test_saved_timezone_survives_restart_and_windows_tz_change(tmp_path, monkeypatch):
    cache = _cache(tmp_path)
    clock.configure(cache)
    clock.on_server_time(None, tz_offset_minutes=420)
    clock.reset()
    # Trẻ đổi múi giờ Windows sang UTC+14 rồi agent khởi động lại
    monkeypatch.setattr(clock, "_os_offset_minutes", lambda: 14 * 60)
    clock.configure(cache)
    assert clock.status()["tz_offset_minutes"] == 420


def test_first_run_records_os_timezone_once(tmp_path, monkeypatch):
    cache = _cache(tmp_path)
    monkeypatch.setattr(clock, "_os_offset_minutes", lambda: 420)
    clock.configure(cache)
    monkeypatch.setattr(clock, "_os_offset_minutes", lambda: 840)
    clock.reset()
    clock.configure(cache)
    assert clock.status()["tz_offset_minutes"] == 420


def test_server_time_corrects_wrong_pc_clock_and_alerts(tmp_path):
    import time
    from datetime import datetime, timedelta

    cache = _cache(tmp_path)
    clock.configure(cache)
    jumps = []
    srv = datetime.utcfromtimestamp(time.time()) - timedelta(hours=3)  # máy chạy nhanh 3 giờ
    clock.on_server_time(srv.isoformat(), 420, on_jump=jumps.append)
    assert abs((clock.utc_now() - srv).total_seconds()) < 5
    assert jumps and jumps[0] < -3 * 3600 + 10
    # Lệch nhỏ (độ trễ mạng) không báo động
    jumps.clear()
    clock.on_server_time((srv + timedelta(seconds=1)).isoformat(), 420, on_jump=jumps.append)
    assert not jumps


def test_usage_day_uses_trusted_clock(tmp_path):
    cache = _cache(tmp_path)
    clock.configure(cache)
    clock.on_server_time("2026-01-01T10:00:00", tz_offset_minutes=420)
    cache.add_usage_minutes(30)
    assert cache.get_usage_date() == "2026-01-01"
    assert cache.get_usage_today() == 30
    # "Đổi múi giờ" kiểu cũ không còn tác dụng: chỉ server đổi được múi giờ
    clock.on_server_time("2026-01-01T10:00:00", tz_offset_minutes=420)
    assert cache.get_usage_today() == 30
