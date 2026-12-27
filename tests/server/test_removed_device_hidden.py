"""Hồi quy W3 (thử máy ảo 12/12): bấm "Gỡ" báo thành công nhưng máy vẫn hiện.

Gỡ máy chỉ thu hồi token (bản ghi giữ lại cho lịch sử), còn trang của trẻ,
trang tổng quan và trang Sửa luật lại liệt kê MỌI máy. Trang Sửa luật còn
mặc định mở máy đầu tiên — có thể là máy đã gỡ, nên bố mẹ sửa luật mà máy
thật không đổi gì.
"""

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user


def _setup(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    return h, cid


def _enroll(client, h, cid, fingerprint, hostname):
    code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={
            "device_code": code,
            "hostname": hostname,
            "os_version": "Windows 11",
            "fingerprint": fingerprint,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["device_id"]


def _add_usage_today(temp_db, device_id, child_id, minutes):
    from server.db.models import DailyUsage
    from server.services.report_service import _now_local

    db = temp_db[0]()
    try:
        db.add(
            DailyUsage(
                device_id=device_id, child_id=child_id, date=_now_local().date().isoformat(), minutes=minutes
            )
        )
        db.commit()
    finally:
        db.close()


def test_removed_device_hidden_but_history_kept(client, temp_db):
    h, cid = _setup(client, temp_db)
    old = _enroll(client, h, cid, "a" * 64, "PC-CU")
    new = _enroll(client, h, cid, "b" * 64, "PC-MOI")
    _add_usage_today(temp_db, old, cid, 30)

    r = client.delete(f"/api/devices/{old}", headers=h)
    assert r.status_code == 200, r.text

    # Trang của trẻ + trang Sửa luật (cùng gọi /api/children/{id})
    s = client.get(f"/api/children/{cid}?days=7", headers=h).json()
    assert [d["id"] for d in s["devices"]] == [new]
    assert s["device"]["id"] == new  # trang Sửa luật mặc định mở máy còn ghép
    assert s["current_policy"] is not None
    assert s["total_minutes"] == 30  # lịch sử của máy đã gỡ vẫn còn trong báo cáo

    # Trang tổng quan
    k = next(x for x in client.get("/api/reports/dashboard", headers=h).json() if x["child_id"] == cid)
    assert [d["id"] for d in k["devices"]] == [new]
    assert k["device_count"] == 1
    assert k["device_id"] == new
    assert sum(w["minutes"] for w in k["week"]) == 30  # biểu đồ 7 ngày giữ phút của máy đã gỡ


def test_remove_only_device_then_reenroll_shows_again(client, temp_db):
    h, cid = _setup(client, temp_db)
    did = _enroll(client, h, cid, "c" * 64, "PC")
    assert client.delete(f"/api/devices/{did}", headers=h).status_code == 200

    s = client.get(f"/api/children/{cid}", headers=h).json()
    assert s["devices"] == [] and s["device"] is None and s["current_policy"] is None
    k = next(x for x in client.get("/api/reports/dashboard", headers=h).json() if x["child_id"] == cid)
    assert k["devices"] == [] and k["device_count"] == 0

    # Ghép lại cùng máy → dùng lại bản ghi cũ và hiện lại
    assert _enroll(client, h, cid, "c" * 64, "PC") == did
    s = client.get(f"/api/children/{cid}", headers=h).json()
    assert [d["id"] for d in s["devices"]] == [did]
