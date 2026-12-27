"""N1: luật lên phiên bản mới thì trẻ được báo — cả khi luật đến qua heartbeat
(không có WebSocket) — và không báo trùng khi WS cũng gửi thông báo."""

from types import SimpleNamespace

from agent.local_cache import LocalCache
from agent.service import AgentCore

TITLE = AgentCore.POLICY_UPDATED_TITLE


def _core(tmp_path, version):
    notes = []
    core = SimpleNamespace(
        cache=LocalCache(db_path=tmp_path / "n.db"),
        _policy={"policy_version": version},
        _notify=lambda t, m: notes.append(t),
        POLICY_UPDATED_TITLE=TITLE,
    )
    core._notify_policy_changed = lambda p, n: AgentCore._notify_policy_changed(core, p, n)
    return core, notes


def test_heartbeat_version_bump_notifies_once(tmp_path):
    core, notes = _core(tmp_path, 8)
    core._notify_policy_changed(7, 8)
    core._notify_policy_changed(7, 8)  # cùng phiên bản đến lại (WS + heartbeat)
    core._notify_policy_changed(8, 8)  # chỉ đổi chữ ký (cộng giờ) → không báo
    assert notes == [TITLE]
    core._notify_policy_changed(8, 9)
    assert notes == [TITLE, TITLE]


def test_first_policy_after_enroll_not_announced(tmp_path):
    core, notes = _core(tmp_path, 1)
    core._notify_policy_changed(None, 1)
    assert notes == []


def test_ws_notice_deduplicated_after_agent_announced(tmp_path):
    core, notes = _core(tmp_path, 9)
    core._notify_policy_changed(8, 9)
    AgentCore._on_notify_received(core, TITLE, "Mở bảng thông tin để xem chi tiết.")
    assert notes == [TITLE]
    # Thông báo khác vẫn hiện bình thường
    AgentCore._on_notify_received(core, "Thiết bị đã được gỡ khỏi OGK", "…")
    assert notes == [TITLE, "Thiết bị đã được gỡ khỏi OGK"]


def test_ws_notice_shown_if_policy_was_rejected(tmp_path):
    """Luật qua WS sai chữ ký → không áp, phiên bản không đổi → thông báo WS vẫn hiện."""
    core, notes = _core(tmp_path, 9)
    core.cache.set_state("notified_policy_version", 8)
    AgentCore._on_notify_received(core, TITLE, "…")
    assert notes == [TITLE]
