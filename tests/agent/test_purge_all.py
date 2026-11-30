"""Test F3 (agent-side): LocalCache.purge_all() — 'xóa đồng thời trong bộ đệm'.

Spec F3: nút 'Xóa toàn bộ dữ liệu của con tôi' xóa dữ liệu TRÊN SERVER và
TRONG BỘ ĐỆM CỦA AGENT. purge_all():
- Xóa TOÀN BỘ pending_events (kể cả chưa gửi — không flush lại lên server)
- Xóa toàn bộ app_state NGOẠI TRỪ định danh thiết bị (device_id, my_key)
"""

from datetime import datetime
from pathlib import Path

from agent.local_cache import LocalCache


def _mk_cache(tmp_path: Path) -> LocalCache:
    return LocalCache(db_path=tmp_path / "cache.db")


def test_purge_all_wipes_pending_events(tmp_path):
    """Mọi sự kiện (gửi/chưa gửi) bị xóa sau purge_all."""
    cache = _mk_cache(tmp_path)
    now = datetime.utcnow()
    for i in range(5):
        cache.save_event("app_start", now, subject=f"app{i}", client_event_id=f"e{i}")
    cache.mark_sent([1, 2])  # 2 event 'đã gửi', 3 'chưa gửi'
    assert cache.count_pending() == 3

    deleted = cache.purge_all()
    assert deleted == 5
    assert cache.count_pending() == 0


def test_purge_all_wipes_state_keeps_identity(tmp_path):
    """app_state bị xóa sạch, NGOẠI TRỪ device_id + my_key (định danh)."""
    cache = _mk_cache(tmp_path)
    cache.set_state("usage_today", {"date": "2026-10-28", "minutes": 40})
    cache.set_state("current_policy", {"max_minutes_per_day": 60})
    cache.set_state("is_locked", False)
    cache.set_state("device_id", 42)
    cache.set_state("my_key", "local-token")

    cache.purge_all()

    # Dữ liệu dùng/chính sách/trạng thái: hết
    assert cache.get_state("usage_today") is None
    assert cache.get_state("current_policy") is None
    assert cache.get_state("is_locked") is None
    # Định danh thiết bị: còn (agent vẫn reconnect/gọi API được)
    assert cache.get_state("device_id") == 42
    assert cache.get_state("my_key") == "local-token"


def test_purge_all_empty_cache_is_noop(tmp_path):
    """Purge cache rỗng: không lỗi, trả về 0."""
    cache = _mk_cache(tmp_path)
    assert cache.purge_all() == 0


def test_purge_all_idempotent(tmp_path):
    """Purge 2 lần liên tiếp: lần 2 không lỗi, trả về 0."""
    cache = _mk_cache(tmp_path)
    cache.save_event("app_start", datetime.utcnow(), subject="chrome")
    cache.purge_all()
    assert cache.purge_all() == 0


# ==========================================
# WS handler 'delete_local_data' (agent nhận lệnh từ server)
# ==========================================
def test_ws_handler_dispatches_delete_local_data():
    """Server đẩy action='delete_local_data' → callback on_delete_local_data được gọi."""
    import asyncio

    from agent.ws_client import AgentWebSocketClient

    calls = []
    client = AgentWebSocketClient(on_delete_local_data=lambda reason: calls.append(reason))

    asyncio.run(
        client._handle_message(
            {
                "type": "command",
                "action": "delete_local_data",
                "reason": "Xóa toàn bộ dữ liệu của con tôi",
            }
        )
    )
    assert calls == ["Xóa toàn bộ dữ liệu của con tôi"]


def test_ws_handler_unknown_action_noop():
    """Action lạ → không crash, không gọi callback."""
    import asyncio

    from agent.ws_client import AgentWebSocketClient

    called = []
    client = AgentWebSocketClient(on_delete_local_data=lambda r: called.append(r))

    asyncio.run(client._handle_message({"type": "command", "action": "something_else"}))
    assert called == []
