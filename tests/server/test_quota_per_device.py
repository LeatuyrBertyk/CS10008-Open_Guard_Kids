"""U6 (phương án a): hạn mức tính RIÊNG từng máy.

Con có 2 máy, mỗi máy 90 phút, đã dùng 60 + 50: không máy nào hết giờ, nên
thanh "Hôm nay" không được hiện "110/90 — vượt" (cộng 2 máy / hạn mức máy đầu).
"""

from datetime import datetime

from tests.server.test_f5_security import _mk_user
from tests.server.test_web_pages import _login

QUOTA = {"max_minutes_per_day": 90, "weekend_max_minutes_per_day": 90}


def _today() -> str:
    from server.services import policy_service

    return (datetime.utcnow() + policy_service.local_utc_offset()).date().isoformat()


def _enroll(client, h, child_id, host, fp):
    code = client.post(f"/api/devices/enroll-codes?child_id={child_id}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={"device_code": code, "hostname": host, "os_version": "Windows 11", "fingerprint": fp},
    )
    assert r.status_code == 200, r.text
    return r.json()["device_id"], r.json()["access_token"]


def _beat(client, token, minutes):
    r = client.post(
        "/api/devices/heartbeat",
        json={"usage_minutes_today": minutes, "usage_date": _today(), "is_locked": False},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert r.status_code == 200, r.text


def _setup(client, temp_db, uses):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bé An", "birth_year": 2016}, headers=h).json()["id"]
    devs = []
    for i, used in enumerate(uses):
        did, tok = _enroll(client, h, cid, f"PC-{i + 1}", f"{i + 1:x}" * 64)
        assert client.put(f"/api/policies/{did}", json=QUOTA, headers=h).status_code == 200
        _beat(client, tok, used)
        devs.append(did)
    return cid, devs


def test_two_devices_meter_follows_device_closest_to_limit(client, temp_db):
    cid, (d1, d2) = _setup(client, temp_db, [60, 50])

    kid = client.get("/api/reports/dashboard").json()[0]
    by_id = {d["id"]: d for d in kid["devices"]}
    assert by_id[d1]["quota_today"] == 90 and by_id[d1]["remaining_today"] == 30
    assert by_id[d2]["usage_today"] == 50 and by_id[d2]["remaining_today"] == 40
    # Thanh "Hôm nay" theo máy gần hết giờ nhất, không cộng 2 máy
    assert (kid["usage_today"], kid["quota_today"]) == (60, 90)
    assert kid["today_device"] == "PC-1"
    assert kid["usage_today_total"] == 110
    assert kid["week_quota"] is None  # biểu đồ tuần là tổng → không vẽ đường hạn mức 1 máy

    rep = client.get(f"/api/children/{cid}?days=7").json()
    assert rep["today_focus"] == {
        "device_id": d1,
        "hostname": "PC-1",
        "usage": 60,
        "quota": 90,
        "multi": True,
    }
    assert {d["id"]: d["remaining_today"] for d in rep["devices"]} == {d1: 30, d2: 40}


def test_single_device_unchanged(client, temp_db):
    _setup(client, temp_db, [95])
    kid = client.get("/api/reports/dashboard").json()[0]
    assert (kid["usage_today"], kid["quota_today"], kid["today_device"]) == (95, 90, None)
    assert kid["week_quota"] == 90
    assert kid["devices"][0]["remaining_today"] == 0


def test_usage_from_yesterday_not_shown_as_today(client, temp_db):
    """Máy offline từ hôm qua: "Hôm nay" = 0, không lấy số phút cuối của ngày cũ."""
    from datetime import timedelta

    from server.db.models import DailyUsage, Device

    _cid, (did,) = _setup(client, temp_db, [80])
    db = temp_db[0]()
    try:
        dev = db.get(Device, did)
        dev.last_seen = dev.last_seen - timedelta(days=1)
        row = db.query(DailyUsage).filter(DailyUsage.device_id == did).one()
        row.date = (datetime.fromisoformat(_today()) - timedelta(days=1)).date().isoformat()
        db.commit()
    finally:
        db.close()
    d = client.get("/api/reports/dashboard").json()[0]["devices"][0]
    assert d["usage_today"] == 0 and d["remaining_today"] == 90


def test_child_view_page_uses_per_device_focus(client, temp_db):
    """AG3: trang /me của con từng lấy TỔNG các máy (140) so với hạn mức 1 máy (105)
    → báo nhầm "Đã hết giờ hôm nay". Con phải thấy đúng số bố mẹ thấy (NT5)."""
    cid, (d1, d2) = _setup(client, temp_db, [60, 80])
    parent_view = client.get(f"/api/children/{cid}?days=7").json()

    _mk_user(temp_db[0], "be-an", role="child_view", child_id=cid)
    client.cookies.clear()
    _login(client, "be-an")
    kid_view = client.get(f"/api/children/{cid}?days=7").json()
    assert kid_view["today_focus"] == parent_view["today_focus"]
    assert kid_view["today_focus"]["multi"] is True and kid_view["today_focus"]["usage"] == 80
    assert {d["id"]: d["remaining_today"] for d in kid_view["devices"]} == {d1: 30, d2: 10}

    html = client.get("/me").text
    assert "r.today_focus" in html  # thanh "Hôm nay" theo máy gần hết giờ nhất
    assert "d.remaining_today" in html  # mỗi máy ghi đã dùng / còn lại
