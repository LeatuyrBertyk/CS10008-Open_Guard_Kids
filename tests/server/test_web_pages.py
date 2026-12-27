"""Smoke test giao diện web: mọi trang render được theo vai trò, và các API
mà JavaScript của trang gọi trả đúng dạng dữ liệu trang cần."""

import re

from tests.server.test_f5_security import _mk_user

PW = "matkhau-dai-123"


def _login(client, username, password=PW):
    r = client.post("/api/auth/login", data={"username": username, "password": password})
    assert r.status_code == 200, r.text
    return {"X-CSRF-Token": r.json()["csrf_token"]}


def _enroll(client, h, child_id):
    code = client.post(f"/api/devices/enroll-codes?child_id={child_id}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={
            "device_code": code,
            "hostname": "PC-CUA-AN",
            "os_version": "Windows 11",
            "fingerprint": "f" * 64,
        },
    )
    assert r.status_code == 200, r.text
    return r.json()["device_id"]


def test_pages_require_login(client, temp_db):
    for path in ("/dashboard", "/child/1", "/child/1/policy", "/requests", "/audit", "/me"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 302 and r.headers["location"] == "/login", path
    assert client.get("/login").status_code == 200
    assert client.get("/register").status_code == 200


def test_parent_pages_and_page_apis(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    child = client.post("/api/children", json={"name": "Bé An", "birth_year": 2017}, headers=h).json()
    cid = child["id"]
    did = _enroll(client, h, cid)

    # Trang render, không còn dùng localStorage/Bearer (cookie + CSRF)
    for path in (
        "/dashboard",
        f"/child/{cid}",
        f"/child/{cid}/policy?device_id={did}",
        "/requests",
        "/audit",
    ):
        r = client.get(path)
        assert r.status_code == 200, path
        assert "localStorage" not in r.text and "Bearer" not in r.text
        assert "pa" in r.text  # navbar hiển thị người đăng nhập

    # dashboard.html
    kids = client.get("/api/reports/dashboard").json()
    assert kids[0]["child_name"] == "Bé An" and kids[0]["devices"][0]["hostname"] == "PC-CUA-AN"

    # child_detail.html
    rep = client.get(f"/api/children/{cid}?days=7&tz_offset_minutes=420").json()
    for k in ("daily", "weekly", "top_apps", "top_domains", "top_blocked", "today", "devices", "requests"):
        assert k in rep
    assert len(rep["daily"]) == 7 and rep["devices"][0]["policy"]["weekday_max_minutes"] >= 0

    # policy_edit.html: PUT đúng payload của form → nhật ký có cũ/mới
    body = {
        "max_minutes_per_day": 90,
        "weekend_max_minutes_per_day": 150,
        "bedtime_start": "21:30",
        "bedtime_end": "06:30",
        "blocked_apps": ["steam.exe"],
        "blocked_app_hashes": {"game.exe": "A" * 64},
        "blocked_domains": ["example.org"],
        "allowed_domains": ["khanacademy.org"],
        "blocked_categories": ["social", "games"],
        "safesearch_enabled": True,
        "schedule": {"mon": "1" * 14 + "0" * 9 + "1" * 25},
    }
    # Dữ liệu sai → 400, luật cũ giữ nguyên (không lặng lẽ bỏ qua)
    for bad in ({"blocked_app_hashes": {"sai": "xyz"}}, {"blocked_categories": ["social", "khong-ton-tai"]}):
        r = client.put(f"/api/policies/{did}", json={**body, **bad}, headers=h)
        assert r.status_code == 400, (bad, r.text)
    p = client.put(f"/api/policies/{did}", json=body, headers=h)
    assert p.status_code == 200, p.text
    p = p.json()
    assert p["weekday_max_minutes"] == 90 and p["weekend_max_minutes"] == 150
    assert p["blocked_categories"] == ["social", "games"]
    assert p["blocked_app_hashes"] == {"game.exe": "a" * 64}
    assert p["schedule"]["mon"][14] == "0" and p["updated_by"] == "pa"
    got = client.get(f"/api/devices/{did}/policy").json()
    assert got["policy_version"] == p["policy_version"]
    # Ô cuối tuần để trống = dùng chung hạn mức ngày thường
    p2 = client.put(f"/api/policies/{did}", json={"weekend_max_minutes_per_day": ""}, headers=h).json()
    assert p2["weekend_max_minutes"] is None

    log = client.get(f"/api/audit?child_id={cid}&page=1&page_size=25").json()
    upd = [i for i in log["items"] if i["action"] == "update_policy"]
    assert upd and upd[-1]["details"]["changes"]["max_minutes_per_day"]["new"] == 90
    assert log["page_info"]["total"] >= 2

    # Nút trên child_detail: khóa / mở / +15 phút
    for act in ("lock", "unlock", "add-time"):
        assert client.post(f"/api/devices/{did}/{act}", headers=h).status_code == 200
    # Tạo tài khoản xem cho con
    v = client.post(
        f"/api/children/{cid}/viewer", json={"username": "an.xem", "password": "conxem-12345"}, headers=h
    )
    assert v.status_code == 200, v.text
    # requests.html
    assert client.get("/api/requests?status=all&page=1&page_size=50").status_code == 200


def test_child_view_pages(client, temp_db):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bé An"}, headers=h).json()["id"]
    _enroll(client, h, cid)
    client.post(
        f"/api/children/{cid}/viewer", json={"username": "an.xem", "password": "conxem-12345"}, headers=h
    )
    t = client.post(
        f"/api/children/{cid}/tasks", json={"title": "Đọc sách 30 phút", "reward_minutes": 10}, headers=h
    )
    assert t.status_code == 200, t.text
    client.post("/api/auth/logout", headers=h)
    client.cookies.clear()

    vh = _login(client, "an.xem", "conxem-12345")
    r = client.get("/me")
    assert r.status_code == 200 and re.search(rf'data-child-id="{cid}"', r.text)
    assert "111" in r.text  # số khẩn cấp luôn hiện
    # Con thấy nhiệm vụ bố mẹ giao trên trang của mình (chỉ xem, không tạo được)
    assert "Nhiệm vụ bố mẹ giao" in r.text
    items = client.get(f"/api/children/{cid}/tasks").json()["items"]
    assert [i["title"] for i in items] == ["Đọc sách 30 phút"]
    assert client.post(f"/api/children/{cid}/tasks", json={"title": "x"}, headers=vh).status_code == 403
    # Trang của phụ huynh chuyển về /me
    assert client.get("/dashboard", follow_redirects=False).headers["location"] == "/me"
    assert client.get(f"/child/{cid}/policy", follow_redirects=False).status_code == 302
    a = client.get("/audit")
    assert a.status_code == 200 and "Bố mẹ đã thay đổi gì" in a.text
    log = client.get("/api/audit?page=1&page_size=25").json()
    assert log["items"] and all(i["ip_address"] is None for i in log["items"])
    rep = client.get(f"/api/children/{cid}?days=7").json()
    assert rep["devices"][0]["policy"] is not None
