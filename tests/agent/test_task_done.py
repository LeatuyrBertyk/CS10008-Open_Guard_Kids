"""Spec F1: con báo xong nhiệm vụ từ biểu tượng khay → agent gửi request 'task_done'."""

import logging
from types import SimpleNamespace

from agent.local_cache import LocalCache
from agent.service import AgentCore


def _core(tmp_path, fail=False):
    sent = []

    def create_request(kind, reason, extra_minutes=15, context=None):
        if fail:
            raise RuntimeError("offline")
        sent.append((kind, reason, context))
        return {"id": 1}

    cache = LocalCache(tmp_path / "c.db")
    cache.set_state("tasks", [{"id": 7, "title": "Làm bài Toán", "reward_minutes": 20, "status": "open"}])
    core = SimpleNamespace(
        cache=cache, logger=logging.getLogger("t"), client=SimpleNamespace(create_request=create_request)
    )
    return core, sent


def test_task_done_sends_request_and_marks_submitted(tmp_path):
    core, sent = _core(tmp_path)
    r = AgentCore._handle_task_done(core, {"task_id": 7, "note": "con làm cả bài nâng cao"})
    assert r["ok"] and "20 phút" in r["message"]
    assert sent[0][0] == "task_done" and sent[0][2] == {"task_id": 7}
    assert "Làm bài Toán" in sent[0][1]
    assert core.cache.get_state("tasks")[0]["status"] == "submitted"


def test_task_done_unknown_or_offline(tmp_path):
    core, sent = _core(tmp_path)
    assert not AgentCore._handle_task_done(core, {"task_id": 99})["ok"]
    assert not AgentCore._handle_task_done(core, {"task_id": "x"})["ok"]
    (tmp_path / "offline").mkdir()
    core, _ = _core(tmp_path / "offline", fail=True)
    r = AgentCore._handle_task_done(core, {"task_id": 7})
    assert not r["ok"] and core.cache.get_state("tasks")[0]["status"] == "open"
