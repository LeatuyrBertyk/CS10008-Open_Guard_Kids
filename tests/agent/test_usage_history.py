"""L18 (03/12/2026): máy offline qua nửa đêm không được mất số phút của ngày cũ.

Sang ngày mới, agent cất số phút cuối của ngày cũ vào hàng chờ; heartbeat gửi
kèm `usage_history`, server lưu từng ngày vào daily_usage rồi agent bỏ khỏi
hàng chờ.
"""

from datetime import date, timedelta

from agent.heartbeat import HeartbeatThread
from agent.local_cache import LocalCache


def _cache(tmp_path, monkeypatch, day):
    box = {"day": day}
    monkeypatch.setattr(LocalCache, "_today_str", staticmethod(lambda: box["day"]))
    return LocalCache(db_path=tmp_path / "u.db"), box


def test_rollover_keeps_previous_day_minutes(tmp_path, monkeypatch):
    cache, box = _cache(tmp_path, monkeypatch, "2026-12-01")
    cache.add_usage_minutes(95)
    box["day"] = "2026-12-02"
    assert cache.get_usage_today() == 0
    assert cache.get_unsent_usage_days() == [{"date": "2026-12-01", "minutes": 95}]


def test_add_after_midnight_does_not_carry_yesterday(tmp_path, monkeypatch):
    """Phút đầu tiên sau nửa đêm (add trước get) không được cộng dồn số của hôm qua."""
    cache, box = _cache(tmp_path, monkeypatch, "2026-12-01")
    cache.add_usage_minutes(95)
    box["day"] = "2026-12-02"
    cache.add_usage_minutes(1)
    assert cache.get_usage_today() == 1
    assert cache.get_unsent_usage_days() == [{"date": "2026-12-01", "minutes": 95}]


def test_clock_rollback_does_not_archive_or_reset(tmp_path, monkeypatch):
    cache, box = _cache(tmp_path, monkeypatch, "2026-12-02")
    cache.add_usage_minutes(40)
    box["day"] = "2026-12-01"  # lùi đồng hồ
    assert cache.get_usage_today() == 40
    assert cache.get_unsent_usage_days() == []


def test_history_capped_and_acked(tmp_path, monkeypatch):
    cache, box = _cache(tmp_path, monkeypatch, "2026-11-01")
    start = date(2026, 11, 1)
    for i in range(20):
        box["day"] = (start + timedelta(days=i)).isoformat()
        cache.add_usage_minutes(10 + i)
    box["day"] = (start + timedelta(days=20)).isoformat()
    cache.get_usage_today()
    pending = cache.get_unsent_usage_days()
    assert len(pending) == LocalCache.UNSENT_USAGE_MAX_DAYS
    assert pending[-1] == {"date": "2026-11-20", "minutes": 29}
    cache.ack_usage_days([p["date"] for p in pending[:-1]])
    assert cache.get_unsent_usage_days() == [{"date": "2026-11-20", "minutes": 29}]


class _Client:
    def __init__(self, fail=False):
        self.fail = fail
        self.calls = []

    def heartbeat(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise ConnectionError("offline")
        return {"ack": True}


def test_heartbeat_sends_history_and_acks_only_on_success(tmp_path, monkeypatch):
    cache, box = _cache(tmp_path, monkeypatch, "2026-12-01")
    cache.add_usage_minutes(95)
    box["day"] = "2026-12-02"
    cache.add_usage_minutes(3)

    offline = _Client(fail=True)
    HeartbeatThread(offline, cache)._send_once()
    assert offline.calls[0]["usage_history"] == [{"date": "2026-12-01", "minutes": 95}]
    assert cache.get_unsent_usage_days()  # mất mạng → vẫn giữ để gửi lại

    online = _Client()
    HeartbeatThread(online, cache)._send_once()
    assert online.calls[0]["usage_history"] == [{"date": "2026-12-01", "minutes": 95}]
    assert online.calls[0]["usage_minutes_today"] == 3
    assert cache.get_unsent_usage_days() == []

    again = _Client()
    HeartbeatThread(again, cache)._send_once()
    assert "usage_history" not in again.calls[0]  # không còn gì để gửi
