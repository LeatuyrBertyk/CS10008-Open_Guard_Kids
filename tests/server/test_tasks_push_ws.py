"""Lỗi thử trên máy ảo: giao nhiệm vụ rất lâu mới hiện trên máy con.

Trước: chỉ thông báo đi qua WS, còn DANH SÁCH nhiệm vụ chỉ tới cùng heartbeat (≤ 60 giây).
Giờ: giao / hủy / duyệt nhiệm vụ → server đẩy luôn danh sách qua WS (tin "tasks").
"""

from tests.server.regression.test_bugfix_regressions import _setup_child_device


def _spy(monkeypatch):
    sent = []

    async def fake_send(device_id, message):
        sent.append((device_id, message))
        return 1

    monkeypatch.setattr("server.services.ws_manager.ws_manager.send_to_device", fake_send)
    return sent


def _task_msgs(sent):
    return [m for _d, m in sent if m.get("type") == "tasks"]


def test_create_and_cancel_task_push_list(client, temp_db, monkeypatch):
    h, cid, did, _dev = _setup_child_device(client, temp_db)
    sent = _spy(monkeypatch)
    r = client.post(
        f"/api/children/{cid}/tasks", json={"title": "Làm bài Toán", "reward_minutes": 15}, headers=h
    )
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    msgs = _task_msgs(sent)
    assert (
        len(msgs) == 1 and msgs[0]["tasks"][0]["id"] == tid and msgs[0]["tasks"][0]["title"] == "Làm bài Toán"
    )
    # danh sách đi TRƯỚC thông báo
    kinds = [m.get("type") for _d, m in sent]
    assert kinds.index("tasks") < kinds.index("notify")
    sent.clear()
    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 200
    msgs = _task_msgs(sent)
    assert len(msgs) == 1 and msgs[0]["tasks"] == []  # đã hủy → biến khỏi khay


def test_approving_task_done_pushes_list(client, temp_db, monkeypatch):
    h, cid, did, dev = _setup_child_device(client, temp_db)
    tid = client.post(
        f"/api/children/{cid}/tasks", json={"title": "Dọn phòng", "reward_minutes": 10}, headers=h
    ).json()["id"]
    r = client.post(
        "/api/requests",
        headers=dev,
        json={"request_type": "task_done", "reason": "Con dọn xong rồi", "context": {"task_id": tid}},
    )
    assert r.status_code == 200, r.text
    req_id = client.get("/api/requests?status=pending", headers=h).json()["items"][0]["id"]
    sent = _spy(monkeypatch)
    r = client.post(
        f"/api/requests/{req_id}/respond", json={"approved": True, "response_message": "Giỏi lắm"}, headers=h
    )
    assert r.status_code == 200, r.text
    msgs = _task_msgs(sent)
    assert msgs and msgs[-1]["tasks"][0]["status"] == "done"


def test_agent_ws_client_stores_pushed_tasks(tmp_path):
    import asyncio

    from agent.heartbeat import store_tasks
    from agent.local_cache import LocalCache
    from agent.ws_client import AgentWebSocketClient

    cache = LocalCache(tmp_path / "c.db")
    ws = AgentWebSocketClient(on_tasks=lambda t: store_tasks(cache, t))
    asyncio.run(
        ws._handle_message(
            {
                "type": "tasks",
                "tasks": [{"id": 7, "title": "Đọc sách", "reward_minutes": 20, "status": "open"}],
            }
        )
    )
    assert cache.get_state("tasks") == [
        {"id": 7, "title": "Đọc sách", "reward_minutes": 20, "status": "open"}
    ]
    asyncio.run(ws._handle_message({"type": "tasks", "tasks": "rác"}))  # sai kiểu → giữ nguyên
    assert cache.get_state("tasks")[0]["id"] == 7


def test_child_submitting_task_pushes_list(client, temp_db, monkeypatch):
    """A18: con bấm "xong" → danh sách (trạng thái submitted) đi luôn tới các máy của con."""
    h, cid, did, dev = _setup_child_device(client, temp_db)
    tid = client.post(
        f"/api/children/{cid}/tasks", json={"title": "Tưới cây", "reward_minutes": 5}, headers=h
    ).json()["id"]
    sent = _spy(monkeypatch)
    r = client.post(
        "/api/requests",
        headers=dev,
        json={"request_type": "task_done", "reason": "Xong rồi", "context": {"task_id": tid}},
    )
    assert r.status_code == 200, r.text
    msgs = _task_msgs(sent)
    assert msgs and msgs[-1]["tasks"][0]["status"] == "submitted"
