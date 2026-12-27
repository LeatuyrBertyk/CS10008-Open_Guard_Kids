"""2.1: "Khóa mọi máy của con" bằng 1 lệnh (như Family pause).

Con có 2 máy (1 online qua WS, 1 offline): mỗi máy 1 lệnh + 1 dòng nhật ký,
phản hồi gộp sent/queued. Mở khóa bỏ qua máy không khóa. Phụ huynh khác: 403/404.
"""

from tests.server.test_f5_security import _mk_user
from tests.server.test_quota_per_device import _enroll
from tests.server.test_web_pages import _login


def _setup(client, temp_db, monkeypatch, online_index=0):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bé An", "birth_year": 2016}, headers=h).json()["id"]
    ids = [_enroll(client, h, cid, f"PC-{i}", str(i) * 64)[0] for i in range(2)]
    online = {ids[online_index]}

    async def fake_send(device_id, action, **kw):
        return 1 if device_id in online else 0

    monkeypatch.setattr("server.routers.devices.send_command", fake_send)
    return h, cid, ids


def _rows(temp_db, model, **flt):
    db = temp_db[0]()
    try:
        return db.query(model).filter_by(**flt).all()
    finally:
        db.close()


def test_lock_all_sends_one_command_per_device(client, temp_db, monkeypatch):
    from server.db.models import AuditLog, DeviceCommand

    h, cid, ids = _setup(client, temp_db, monkeypatch)
    r = client.post(f"/api/children/{cid}/lock", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["sent"] == 1 and body["queued"] == 1 and body["grace_seconds"] == 60
    assert [d["device_id"] for d in body["devices"]] == ids
    assert "2 máy" in body["message"] and "offline" in body["message"]
    for did in ids:
        cmds = _rows(temp_db, DeviceCommand, device_id=did)
        assert [c.action for c in cmds] == ["lock_now"] and cmds[0].payload["grace_seconds"] == 60
    logs = _rows(temp_db, AuditLog, action="lock_device")
    assert sorted(x.target for x in logs) == sorted(f"device:{d}" for d in ids)


def test_lock_all_immediate_and_bounds(client, temp_db, monkeypatch):
    h, cid, ids = _setup(client, temp_db, monkeypatch)
    r = client.post(f"/api/children/{cid}/lock?grace_seconds=0", headers=h)
    assert r.status_code == 200 and "tức thì" in r.json()["message"]
    assert client.post(f"/api/children/{cid}/lock?grace_seconds=301", headers=h).status_code == 422


def test_unlock_all_skips_devices_not_locked(client, temp_db, monkeypatch):
    from server.db.models import AuditLog, DeviceCommand

    h, cid, ids = _setup(client, temp_db, monkeypatch)
    # Chưa máy nào khóa → 409 cho cả nhóm
    assert client.post(f"/api/children/{cid}/unlock", headers=h).status_code == 409
    # Khóa riêng máy thứ 2 → mở khóa nhóm chỉ đụng máy đó
    assert client.post(f"/api/devices/{ids[1]}/lock", headers=h).status_code == 200
    r = client.post(f"/api/children/{cid}/unlock", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert [d["device_id"] for d in body["devices"]] == [ids[1]] and body["skipped"] == [ids[0]]
    assert _rows(temp_db, DeviceCommand, device_id=ids[0], action="unlock") == []
    assert len(_rows(temp_db, DeviceCommand, device_id=ids[1], action="unlock")) == 1
    assert len(_rows(temp_db, AuditLog, action="unlock_device")) == 1


def test_lock_all_other_parent_denied(client, temp_db, monkeypatch):
    from server.db.models import DeviceCommand

    _h, cid, ids = _setup(client, temp_db, monkeypatch)
    _mk_user(temp_db[0], "pb")
    hb = _login(client, "pb")
    for act in ("lock", "unlock"):
        assert client.post(f"/api/children/{cid}/{act}", headers=hb).status_code in (403, 404)
    assert client.post("/api/children/99999/lock", headers=hb).status_code == 404
    assert all(_rows(temp_db, DeviceCommand, device_id=d) == [] for d in ids)


def test_lock_all_child_without_devices(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bé Na", "birth_year": 2017}, headers=h).json()["id"]
    r = client.post(f"/api/children/{cid}/lock", headers=h)
    assert r.status_code == 409 and "chưa có máy" in r.json()["detail"]
