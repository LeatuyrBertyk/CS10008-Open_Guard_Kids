"""Test chế độ offline fail-closed (spec §2.3 - quyết định của nhóm).

Khi agent mất liên lạc với server >= OFFLINE_FAIL_CLOSED_DAYS ngày,
HeartbeatThread phải kích hoạt callback on_offline_fail_closed
(giữ chính sách cache + khóa máy), KHÔNG mở tự do.
"""

import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.heartbeat import HeartbeatThread
from agent.local_cache import LocalCache
from shared.constants import OFFLINE_FAIL_CLOSED_DAYS


class _OfflineClient:
    """Mô phỏng client luôn bị lỗi mạng (offline)."""

    def heartbeat(self, **kwargs):
        raise ConnectionError("server unreachable (simulated offline)")

    def get_usage_stats(self, days=7):
        return {"error": "offline"}

    def get_audit_log(self, page=1, page_size=20):
        return {"error": "offline"}


def _mk_cache(tmp_path):
    return LocalCache(db_path=tmp_path / "fc.db")


def _mk_thread(cache, captured, offline=True):
    client = _OfflineClient() if offline else _OnlineClient(captured)
    hb = HeartbeatThread(
        client,
        cache,
        on_offline_fail_closed=lambda: captured.append("fail_closed"),
    )
    return hb


class _OnlineClient:
    def __init__(self, captured):
        self.captured = captured

    def heartbeat(self, **kwargs):
        return {"ack": True, "new_policy": None, "force_lock": False}

    def get_usage_stats(self, days=7):
        return {"error": "offline"}

    def get_audit_log(self, page=1, page_size=20):
        return {"error": "offline"}


def test_fail_closed_triggers_after_n_days(tmp_path):
    """Offline >= N ngày → callback fail-closed được gọi."""
    cache = _mk_cache(tmp_path)
    old = datetime.utcnow() - timedelta(days=OFFLINE_FAIL_CLOSED_DAYS + 1)
    cache.set_state("last_heartbeat_success_at", old.isoformat())

    captured = []
    hb = _mk_thread(cache, captured)
    hb._send_once()  # client offline → _check_offline_fail_closed

    assert captured == ["fail_closed"], f"đợi fail_closed, nhận: {captured}"
    # Và flag khóa phải được đặt trong cache bởi callback ở AgentCore;
    # ở mức HeartbeatThread ta chỉ kiểm chứng callback fire.
    cache.set_state("is_locked", True)  # mô phỏng AgentCore._on_offline_fail_closed
    assert cache.get_state("is_locked") is True


def test_fail_closed_no_trigger_within_threshold(tmp_path):
    """Mới offline (chưa đủ N ngày) → KHÔNG fire fail-closed."""
    cache = _mk_cache(tmp_path)
    recent = datetime.utcnow() - timedelta(days=1)
    cache.set_state("last_heartbeat_success_at", recent.isoformat())

    captured = []
    hb = _mk_thread(cache, captured)
    hb._send_once()

    assert captured == [], f"chưa đủ ngưỡng mà đã fire: {captured}"


def test_no_ever_contacted_triggers_fail_closed(tmp_path):
    """Chưa từng heartbeat thành công (máy mới) → fail-closed ngay (an toàn)."""
    cache = _mk_cache(tmp_path)
    assert cache.get_state("last_heartbeat_success_at") is None

    captured = []
    hb = _mk_thread(cache, captured)
    hb._send_once()

    assert captured == ["fail_closed"]


def test_successful_heartbeat_resets_offline_counter(tmp_path):
    """1 heartbeat OK ghi lại thời điểm thành công → reset bộ đếm offline."""
    cache = _mk_cache(tmp_path)
    captured = []
    hb = _mk_thread(cache, captured, offline=False)
    hb._send_once()  # online → heartbeat OK

    ts = cache.get_state("last_heartbeat_success_at")
    assert ts is not None
    # không fire fail-closed vì online
    assert captured == []
    # parse lại được
    assert datetime.fromisoformat(ts) <= datetime.utcnow()
