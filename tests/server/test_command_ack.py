"""Hồi quy: lệnh từ xa giao ÍT NHẤT MỘT LẦN, có xác nhận.

Trước đây lệnh bị coi là "đã giao" ngay khi nằm trong phản hồi heartbeat:
phản hồi rớt giữa đường thì lệnh khóa của phụ huynh mất hẳn.
"""

from server.rate_limiter import limiter
from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user
from tests.server.test_rate_limit_keys import _enroll


def _hb(client, dev, ack=None):
    limiter.reset()  # test gọi heartbeat dồn dập
    r = client.post("/api/devices/heartbeat", json={"ack_command_ids": ack or []}, headers=dev)
    assert r.status_code == 200, r.text
    return r.json()["commands"]


def test_command_redelivered_until_acked(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    dev_a, dev_b = _enroll(client, h, cid, 2)
    did_a = client.get("/api/devices/", headers=h).json()["items"][0]["id"]

    r = client.post(f"/api/devices/{did_a}/lock?grace_seconds=0", headers=h)
    assert r.status_code == 200
    first = _hb(client, dev_a)
    assert [c["action"] for c in first] == ["lock_now"]
    # phản hồi trước "bị rớt" → heartbeat sau vẫn có lệnh
    assert [c["id"] for c in _hb(client, dev_a)] == [first[0]["id"]]
    # máy KHÁC không xác nhận hộ được
    _hb(client, dev_b, ack=[first[0]["id"]])
    assert [c["id"] for c in _hb(client, dev_a)] == [first[0]["id"]]
    # xác nhận đúng máy → thôi gửi
    assert _hb(client, dev_a, ack=[first[0]["id"], "rác"]) == []
    assert _hb(client, dev_a) == []
