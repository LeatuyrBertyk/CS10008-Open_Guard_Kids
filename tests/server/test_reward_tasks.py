"""Spec F1 (CÓ THÌ TỐT): thưởng giờ khi hoàn thành nhiệm vụ do phụ huynh giao.

Vòng đầy đủ: phụ huynh giao → agent thấy qua heartbeat → con báo xong
(request 'task_done') → phụ huynh duyệt → hạn mức hôm nay + phút thưởng.
"""

from tests.server.test_f2_app_hashes import _admin_token, _setup


def _hdr(token):
    return {"Authorization": f"Bearer {token}"}


def test_task_reward_full_flow(client, temp_db):
    info = _setup(temp_db[1])
    parent = _hdr(_admin_token(client))
    device = _hdr(info["token"])

    r = client.post(
        f"/api/children/{info['child_id']}/tasks",
        headers=parent,
        json={"title": "Làm xong bài tập Toán", "reward_minutes": 20},
    )
    assert r.status_code == 200, r.text
    task_id = r.json()["id"]

    hb = client.post("/api/devices/heartbeat", headers=device, json={"usage_minutes_today": 5}).json()
    assert [t["id"] for t in hb["tasks"]] == [task_id]
    base = hb["new_policy"]["max_minutes_per_day"]

    # Agent không tự đặt số phút thưởng (server dùng phút của nhiệm vụ)
    r = client.post(
        "/api/requests",
        headers=device,
        json={
            "request_type": "task_done",
            "reason": "Con đã làm xong",
            "extra_minutes": 120,
            "context": {"task_id": task_id},
        },
    )
    assert r.status_code == 200, r.text
    req_id = r.json()["id"]
    # Gửi lại lần 2 → bị từ chối (đang chờ duyệt)
    assert (
        client.post(
            "/api/requests",
            headers=device,
            json={"request_type": "task_done", "reason": "x", "context": {"task_id": task_id}},
        ).status_code
        == 400
    )

    reqs = client.get("/api/requests?status=pending", headers=parent).json()["items"]
    assert reqs[0]["request_type"] == "task_done" and reqs[0]["extra_minutes"] == 20

    r = client.post(
        f"/api/requests/{req_id}/respond",
        headers=parent,
        json={"approved": True, "response_message": "Giỏi lắm!"},
    )
    assert r.status_code == 200, r.text
    tasks = client.get(f"/api/children/{info['child_id']}/tasks", headers=parent).json()["items"]
    assert tasks[0]["status"] == "done"

    hb = client.post("/api/devices/heartbeat", headers=device, json={"usage_minutes_today": 5}).json()
    assert hb["new_policy"]["max_minutes_per_day"] == base + 20
    assert hb["new_policy"]["granted_minutes_today"] == 20


def test_rejected_task_reopens_and_audit(client, temp_db):
    info = _setup(temp_db[1])
    parent = _hdr(_admin_token(client))
    device = _hdr(info["token"])
    tid = client.post(
        f"/api/children/{info['child_id']}/tasks",
        headers=parent,
        json={"title": "Dọn phòng", "reward_minutes": 10},
    ).json()["id"]
    rid = client.post(
        "/api/requests",
        headers=device,
        json={"request_type": "task_done", "reason": "xong", "context": {"task_id": tid}},
    ).json()["id"]
    client.post(
        f"/api/requests/{rid}/respond",
        headers=parent,
        json={"approved": False, "response_message": "Chưa gọn lắm"},
    )
    t = client.get(f"/api/children/{info['child_id']}/tasks", headers=parent).json()["items"][0]
    assert t["status"] == "open"
    actions = [a["action"] for a in client.get("/api/audit?page_size=50", headers=parent).json()["items"]]
    assert "create_task" in actions


def test_task_validation_and_idor(client, temp_db):
    info = _setup(temp_db[1])
    parent = _hdr(_admin_token(client))
    device = _hdr(info["token"])
    for body in (
        {"title": "", "reward_minutes": 5},
        {"title": "x", "reward_minutes": 0},
        {"title": "x", "reward_minutes": 500},
        {"title": "x" * 200, "reward_minutes": 5},
    ):
        assert (
            client.post(f"/api/children/{info['child_id']}/tasks", headers=parent, json=body).status_code
            == 400
        )
    # Nhiệm vụ của trẻ khác / không tồn tại → 404 với agent
    assert (
        client.post(
            "/api/requests",
            headers=device,
            json={"request_type": "task_done", "reason": "x", "context": {"task_id": 9999}},
        ).status_code
        == 404
    )
    # Thiết bị không được gọi API của phụ huynh
    assert client.post(
        f"/api/children/{info['child_id']}/tasks",
        headers=device,
        json={"title": "hack", "reward_minutes": 120},
    ).status_code in (401, 403)


def test_delete_child_data_removes_tasks(client, temp_db):
    info = _setup(temp_db[1])
    parent = _hdr(_admin_token(client))
    client.post(
        f"/api/children/{info['child_id']}/tasks",
        headers=parent,
        json={"title": "Đọc sách", "reward_minutes": 10},
    )
    r = client.post(f"/api/children/{info['child_id']}/delete-data", headers=parent)
    assert r.status_code == 200, r.text
    from sqlalchemy.orm import sessionmaker

    from server.db.models import Task

    db = sessionmaker(bind=temp_db[1])()
    try:
        assert db.query(Task).count() == 0
    finally:
        db.close()


def test_purged_task_request_reopens_task(client, temp_db):
    """Yêu cầu 'task_done' quá 90 ngày bị xóa → nhiệm vụ không kẹt ở 'submitted'."""
    from datetime import datetime, timedelta

    from server.db.models import Request as RequestModel
    from server.db.models import Task
    from server.services import retention_service

    info = _setup(temp_db[1])
    parent = _hdr(_admin_token(client))
    device = _hdr(info["token"])
    task_id = client.post(
        f"/api/children/{info['child_id']}/tasks",
        headers=parent,
        json={"title": "Tưới cây", "reward_minutes": 5},
    ).json()["id"]
    r = client.post(
        "/api/requests",
        headers=device,
        json={"request_type": "task_done", "reason": "xong", "context": {"task_id": task_id}},
    )
    assert r.status_code == 200, r.text
    db = temp_db[0]()
    try:
        db.query(RequestModel).update({"created_at": datetime.utcnow() - timedelta(days=120)})
        db.commit()
        retention_service.purge_expired_data(db, retention_days=90)
        t = db.query(Task).filter(Task.id == task_id).one()
        assert t.status == "open" and t.request_id is None
    finally:
        db.close()
