"""Đợt dò lỗi 23/12 (mã B… trong PLAN_DoLoi_SuaLoi_2312.md), phía server và trang web.
Mỗi test đã chạy KHÔNG ĐẠT trên bản 17/12 trước khi sửa."""

from pathlib import Path

import pytest

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.test_f5_security import _mk_user

TEMPLATES = Path(__file__).resolve().parents[3] / "server" / "templates"


@pytest.fixture
def home(client, temp_db):
    """(headers của bố mẹ, id hồ sơ con)."""
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": "Bin", "birth_year": 2017}, headers=h).json()["id"]
    return h, cid


def _enroll(client, h, cid, fp="a", host="PC"):
    code = client.post(f"/api/devices/enroll-codes?child_id={cid}", headers=h).json()["code"]
    r = client.post(
        "/api/devices/enroll",
        json={"device_code": code, "hostname": host, "os_version": "W", "fingerprint": fp * 64},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    return d["device_id"], {"Authorization": "Bearer " + d["access_token"]}


def _ask(client, dh, request_type="extra_time", **extra):
    return client.post(
        "/api/requests", json={"request_type": request_type, "reason": "x", **extra}, headers=dh
    )


def _pending(client, h):
    return client.get("/api/requests?status=pending", headers=h).json()["items"]


def _beat(client, dh, **extra):
    r = client.post("/api/devices/heartbeat", json={"usage_minutes_today": 0, **extra}, headers=dh)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- B2: hai lần gửi cùng mã yêu cầu = một yêu cầu ----------
def test_b2_same_client_request_id_creates_one_request(client, home):
    h, cid = home
    _, dh = _enroll(client, h, cid)
    a = _ask(client, dh, client_request_id="abc-1").json()
    b = _ask(client, dh, client_request_id="abc-1").json()
    assert a["id"] == b["id"] and len(_pending(client, h)) == 1
    _ask(client, dh, client_request_id="abc-2")
    _ask(client, dh)  # agent cũ không gửi mã: vẫn nhận như trước
    _ask(client, dh)
    assert len(_pending(client, h)) == 4


def test_b2_request_id_is_per_device(client, home):
    h, cid = home
    _, d1 = _enroll(client, h, cid, "a")
    _, d2 = _enroll(client, h, cid, "b")
    _ask(client, d1, client_request_id="same")
    _ask(client, d2, client_request_id="same")
    assert len(_pending(client, h)) == 2


# ---------- B3: câu trả lời tối đa 500 ký tự ----------
def test_b3_reply_longer_than_500_is_refused(client, home):
    h, cid = home
    _, dh = _enroll(client, h, cid)
    rid = _ask(client, dh).json()["id"]
    url = f"/api/requests/{rid}/respond"
    r = client.post(url, json={"approved": True, "response_message": "a" * 501}, headers=h)
    assert r.status_code == 400 and "500" in r.json()["detail"]
    assert len(_pending(client, h)) == 1  # yêu cầu chưa bị đóng
    ok = {"approved": True, "response_message": "a" * 500, "grant_minutes": 15}
    assert client.post(url, json=ok, headers=h).status_code == 200
    assert 'id="response-msg" required maxlength="500"' in (TEMPLATES / "requests.html").read_text("utf-8")


# ---------- B4: ngày của phút cộng thêm nằm trong luật đã ký ----------
def test_b4_policy_carries_signed_grant_date(client, home, temp_db):
    from server.services import report_service
    from shared.policy_integrity import verify_policy

    h, cid = home
    did, dh = _enroll(client, h, cid)
    p = client.get("/api/devices/me/policy", headers=dh).json()
    assert "granted_date" not in p  # chưa cộng gì: luật (và chữ ký) giữ như cũ
    client.post(f"/api/devices/{did}/add-time", headers=h)
    p = client.get("/api/devices/me/policy", headers=dh).json()
    today = report_service._now_local().date().isoformat()
    assert p["granted_minutes_today"] == 15 and p["granted_date"] == today
    assert verify_policy(p)[0]
    assert not verify_policy({**p, "granted_date": "2099-01-01"})[0]  # sửa ngày thì chữ ký sai


def test_b4_app_grant_also_carries_date(client, home):
    h, cid = home
    did, dh = _enroll(client, h, cid)
    client.put(f"/api/policies/{did}", json={"app_budgets": {"game": 30}}, headers=h)
    rid = _ask(client, dh, context={"app": "game"}).json()["id"]
    client.post(
        f"/api/requests/{rid}/respond",
        json={"approved": True, "response_message": "ừ", "grant_minutes": 10},
        headers=h,
    )
    p = client.get("/api/devices/me/policy", headers=dh).json()
    assert p["app_extra_minutes"] == {"game": 10} and p["granted_date"]


# ---------- B7: đang gõ lý do từ chối thì danh sách không được vẽ lại ----------
def test_b7_dashboard_auto_refresh_keeps_open_reject_form():
    s = (TEMPLATES / "dashboard.html").read_text("utf-8")
    assert "setInterval(() => { load(); loadPending(true); }, 30000);" in s
    body = s[s.index("async function loadPending(") : s.index("async function respond(")]
    # kiểm cả trước và sau khi chờ server (ô có thể vừa mở trong lúc chờ)
    assert body.count("if (auto && typing().length) return;") >= 2


# ---------- B8: trang Sửa luật mở sẵn không được ghi đè luật mới hơn ----------
def test_b8_stale_policy_page_gets_409(client, home):
    h, cid = home
    did, dh = _enroll(client, h, cid)
    p0 = client.put(f"/api/policies/{did}", json={"blocked_domains": ["game.com"]}, headers=h).json()
    page = {"blocked_domains": p0["blocked_domains"], "policy_version": p0["policy_version"]}
    rid = _ask(client, dh, "report_false_block", context={"domain": "game.com"}).json()["id"]
    client.post(f"/api/requests/{rid}/respond", json={"approved": True, "response_message": "ok"}, headers=h)
    r = client.put(f"/api/policies/{did}", json=page, headers=h)
    assert r.status_code == 409 and "tải lại" in r.json()["detail"].lower()
    now = client.get(f"/api/devices/{did}/policy", headers=h).json()
    assert "game.com" not in now["blocked_domains"]
    # đúng phiên bản thì lưu được; không gửi phiên bản (gọi API trực tiếp) thì như cũ
    ok = client.put(
        f"/api/policies/{did}",
        json={"max_minutes_per_day": 90, "policy_version": now["policy_version"]},
        headers=h,
    )
    assert ok.status_code == 200
    assert client.put(f"/api/policies/{did}", json={"max_minutes_per_day": 80}, headers=h).status_code == 200


def test_b8_policy_page_sends_loaded_version():
    s = (TEMPLATES / "policy_edit.html").read_text("utf-8")
    assert "loadedVersion = p.policy_version" in s
    assert "policy_version: loadedVersion" in s


# ---------- B9: nhiệm vụ đã hủy thì không cộng phút ----------
def _submitted_task(client, h, cid, dh):
    t = client.post(
        f"/api/children/{cid}/tasks", json={"title": "Rửa bát", "reward_minutes": 30}, headers=h
    ).json()
    rid = _ask(client, dh, "task_done", context={"task_id": t["id"]}).json()["id"]
    return t["id"], rid


def _granted(temp_db, did):
    from server.services.policy_service import today_granted_minutes

    db = temp_db[0]()
    try:
        return today_granted_minutes(db, did)
    finally:
        db.close()


def test_b9_cancel_submitted_task_closes_request(client, home, temp_db):
    h, cid = home
    did, dh = _enroll(client, h, cid)
    tid, rid = _submitted_task(client, h, cid, dh)
    assert client.delete(f"/api/tasks/{tid}", headers=h).status_code == 200
    assert _pending(client, h) == []
    r = client.post(
        f"/api/requests/{rid}/respond",
        json={"approved": True, "response_message": "ok", "grant_minutes": 30},
        headers=h,
    )
    assert r.status_code == 400 and _granted(temp_db, did) == 0
    req = client.get("/api/requests?status=all", headers=h).json()["items"][0]
    assert req["status"] == "rejected" and "hủy" in req["parent_response"]  # con có câu trả lời (NT3)


def test_b9_old_pending_request_of_cancelled_task_grants_nothing(client, home, temp_db):
    """Dữ liệu từ bản cũ: nhiệm vụ đã hủy nhưng yêu cầu vẫn đang chờ."""
    from server.db.models import Task

    h, cid = home
    did, dh = _enroll(client, h, cid)
    tid, rid = _submitted_task(client, h, cid, dh)
    db = temp_db[0]()
    db.query(Task).filter(Task.id == tid).update({"status": "cancelled"})
    db.commit()
    db.close()
    url = f"/api/requests/{rid}/respond"
    r = client.post(url, json={"approved": True, "response_message": "ok", "grant_minutes": 30}, headers=h)
    assert r.status_code == 400 and _granted(temp_db, did) == 0
    r = client.post(url, json={"approved": False, "response_message": "đã hủy"}, headers=h)
    assert r.status_code == 200 and _pending(client, h) == []


# ---------- B11: ghép lại máy đã gỡ không nhận lệnh khóa cũ ----------
def test_b11_reenrolled_device_does_not_get_old_lock(client, home):
    h, cid = home
    did, _ = _enroll(client, h, cid)
    client.post(f"/api/devices/{did}/lock?grace_seconds=0", headers=h)
    client.delete(f"/api/devices/{did}", headers=h)
    did2, dh = _enroll(client, h, cid)
    assert did2 == did
    r = _beat(client, dh)
    assert r["commands"] == [] and r["force_lock"] is False
    d = client.get(f"/api/children/{cid}", headers=h).json()["devices"][0]
    assert d["lock_pending"] is False


def test_b11_commands_after_reenroll_still_delivered(client, home):
    h, cid = home
    _enroll(client, h, cid)
    did, dh = _enroll(client, h, cid)
    client.post(f"/api/devices/{did}/lock?grace_seconds=0", headers=h)
    assert [c["action"] for c in _beat(client, dh)["commands"]] == ["lock_now"]


# ---------- B12: thanh "Hôm nay" dùng đúng số của máy còn ghép ----------
@pytest.mark.parametrize("page", ["child_detail.html", "child_view.html"])
def test_b12_today_meter_uses_today_focus(page):
    s = (TEMPLATES / page).read_text("utf-8")
    assert "OGK.quotaToday(" not in s  # trước đây: tổng mọi máy / hạn mức máy đầu tiên
    assert "OGK.usageMeter(f.usage, f.quota" in s


# ---------- B16: câu trả lời gửi lại qua heartbeat tới khi máy con xác nhận ----------
def test_b16_reply_repeated_in_heartbeat_until_acknowledged(client, home):
    h, cid = home
    _, dh = _enroll(client, h, cid)
    rid = _ask(client, dh).json()["id"]
    assert _beat(client, dh)["notices"] == []
    client.post(
        f"/api/requests/{rid}/respond",
        json={"approved": True, "response_message": "Ừ con", "grant_minutes": 20},
        headers=h,
    )
    n = _beat(client, dh)["notices"]
    assert [x["id"] for x in n] == [rid] and "Ừ con" in n[0]["message"] and "+20 phút" in n[0]["message"]


def test_b16_acknowledged_or_old_reply_is_not_repeated(client, home, temp_db):
    from datetime import datetime, timedelta

    from server.db.models import Request as RequestModel

    h, cid = home
    _, dh = _enroll(client, h, cid)
    ids = [_ask(client, dh, client_request_id=str(i)).json()["id"] for i in range(2)]
    for rid in ids:
        client.post(
            f"/api/requests/{rid}/respond", json={"approved": False, "response_message": "không"}, headers=h
        )
    db = temp_db[0]()
    db.query(RequestModel).filter(RequestModel.id == ids[0]).update(
        {"responded_at": datetime.utcnow() - timedelta(hours=30)}
    )
    db.commit()
    db.close()
    assert [x["id"] for x in _beat(client, dh, ack_notice_ids=[ids[1], "rác"])["notices"]] == []


# ---------- B20: hai nhịp heartbeat cùng lúc ở đầu ngày ----------
def test_b20_parallel_daily_usage_does_not_fail(client, home, temp_db):
    import threading
    from types import SimpleNamespace

    from server.db.models import DailyUsage
    from server.services import event_service

    h, cid = home
    did, _ = _enroll(client, h, cid)
    dev, errors = SimpleNamespace(id=did, child_id=cid), []
    for i in range(1, 21):
        bar = threading.Barrier(2)

        def go(minutes, bar=bar, day=f"2026-11-{i:02d}"):
            db = temp_db[0]()
            try:
                bar.wait()
                event_service.upsert_daily_usage(db, dev, day, minutes)
                db.commit()
            except Exception as e:  # noqa: BLE001
                errors.append(repr(e)[:80])
            finally:
                db.close()

        ts = [threading.Thread(target=go, args=(m,)) for m in (5, 5)]
        [t.start() for t in ts]
        [t.join() for t in ts]
    db = temp_db[0]()
    rows = db.query(DailyUsage).filter(DailyUsage.device_id == did, DailyUsage.date.like("2026-11-%")).all()
    assert errors == [] and len(rows) == 20 and {r.minutes for r in rows} == {5}
    db.close()


# ---------- B24: không gửi múi giờ → theo múi giờ của gia đình, không theo UTC ----------
def _freeze_utc(monkeypatch, when):
    from datetime import datetime

    from server.services import event_service, report_service

    class Frozen(datetime):
        @classmethod
        def utcnow(cls):
            return when

    monkeypatch.setenv("OGK_TZ_OFFSET_MINUTES", "420")
    monkeypatch.setattr(event_service, "datetime", Frozen)
    monkeypatch.setattr(report_service, "datetime", Frozen)


def test_b24_default_day_is_the_family_day(client, home, temp_db, monkeypatch):
    from datetime import datetime

    from server.db.models import DailyUsage

    h, cid = home
    did, dh = _enroll(client, h, cid)
    _freeze_utc(monkeypatch, datetime(2026, 12, 22, 19, 30))  # 02:30 ngày 23 ở Việt Nam
    db = temp_db[0]()
    db.add(DailyUsage(device_id=did, child_id=cid, date="2026-12-23", minutes=30))
    db.commit()
    db.close()
    for url, hd in (
        (f"/api/children/{cid}", h),
        (f"/api/reports/summary?child_id={cid}", h),
        ("/api/agent/usage-stats", dh),
    ):
        r = client.get(url, headers=hd).json()
        assert (r["today"]["date"], r["today"]["minutes"], r["total_minutes"]) == ("2026-12-23", 30, 30), url
    r = client.get(f"/api/children/{cid}?tz_offset_minutes=0", headers=h).json()
    assert r["today"]["date"] == "2026-12-22"  # trình duyệt gửi múi giờ thì vẫn theo nó


# ---------- B25: dữ liệu sai kiểu → 400, không phải 500 ----------
def test_b25_wrong_types_are_refused_not_crash(client, home):
    from fastapi.testclient import TestClient

    from server.main import app

    h, cid = home
    did, dh = _enroll(client, h, cid)
    rid = _ask(client, dh).json()["id"]
    c = TestClient(app, raise_server_exceptions=False)
    c.cookies = client.cookies
    cases = [
        ("post", "/api/children", {"name": "A", "birth_year": "abc"}, h),
        ("post", "/api/children", {"name": "A", "birth_year": [2017]}, h),
        ("post", "/api/children", {"name": 123}, h),
        ("patch", f"/api/children/{cid}", {"name": ["x"]}, h),
        ("post", f"/api/children/{cid}/viewer", {"username": 5, "password": "Abcd1234!"}, h),
        ("post", f"/api/children/{cid}/viewer", {"username": "bin", "password": {"a": 1}}, h),
        ("post", f"/api/children/{cid}/tasks", {"title": ["x"], "reward_minutes": 5}, h),
        ("post", "/api/auth/change-password", {"old_password": 1, "new_password": 2}, h),
        ("post", "/api/requests", {"request_type": "extra_time", "reason": 5}, dh),
        ("post", "/api/requests", {"request_type": ["extra_time"], "reason": "x"}, dh),
        ("post", f"/api/requests/{rid}/respond", {"approved": True, "response_message": 5}, h),
        ("post", "/api/events/alerts", {"type": ["clock_tamper"]}, dh),
        ("post", "/api/devices/enroll", {"device_code": 5, "hostname": "x"}, {}),
        ("put", f"/api/policies/{did}", {"blocked_domains": "youtube.com"}, h),
        ("put", f"/api/policies/{did}", {"blocked_domains": 5}, h),
    ]
    got = {f"{m} {u} {b}": getattr(c, m)(u, json=b, headers=hd).status_code for m, u, b, hd in cases}
    assert set(got.values()) == {400}, {k: v for k, v in got.items() if v != 400}


def test_b25_heartbeat_ignores_bad_numbers(client, home):
    h, cid = home
    _, dh = _enroll(client, h, cid)
    body = '{"usage_minutes_today": 1e999, "usage_date": 5, "usage_history": [{"date": "2026-12-01", "minutes": 1e999}]}'
    r = client.post(
        "/api/devices/heartbeat", content=body, headers={**dh, "Content-Type": "application/json"}
    )
    assert r.status_code == 200


def test_b25_only_the_bad_event_is_dropped(client, home):
    import json
    from datetime import datetime

    h, cid = home
    did, dh = _enroll(client, h, cid)
    ts = datetime.utcnow().isoformat()
    good = {"type": "app_start", "subject": "ok", "ts": ts, "client_event_id": "good"}
    bads = [
        {"type": ["app_start"], "subject": "a", "ts": ts, "client_event_id": "b1"},
        {"type": "app_stop", "subject": "a", "ts": "0001-01-01T00:00:00+07:00", "client_event_id": "b2"},
        {"type": "app_stop", "subject": "a", "ts": 5, "client_event_id": "b3"},
    ]
    odd = {"type": "app_start", "subject": "a\ud800b", "ts": ts, "client_event_id": "c\ud800"}
    body = json.dumps({"events": [good, *bads, odd]})
    r = client.post("/api/events", content=body, headers={**dh, "Content-Type": "application/json"})
    assert r.status_code == 200 and (r.json()["accepted"], r.json()["rejected"]) == (2, 3)
    items = client.get(f"/api/events?device_id={did}", headers=h).json()["items"]
    assert {i["subject"] for i in items} == {"ok", "ab"}


# ---------- B26: trang Yêu cầu có "Xem thêm"; biểu đồ nhớ "Xem dạng bảng" ----------
def test_b26_requests_page_loads_more_and_chart_remembers_table():
    html = (TEMPLATES / "requests.html").read_text("utf-8")
    assert "Xem thêm" in html and "has_next" in html
    js = (TEMPLATES.parent / "static" / "app.js").read_text("utf-8")
    chart = js[js.index("barChart(el, rows") : js.index("    _hover(hit, tip, root")]
    assert "_ogkTable" in chart


# ---------- B27: 429 nói đúng thời gian phải chờ ----------
def test_b27_retry_after_is_the_real_wait(client, home):
    codes = [
        client.post("/api/devices/enroll", json={"device_code": "ZZZZZZZZ", "hostname": "x"})
        for _ in range(4)
    ]
    assert [r.status_code for r in codes] == [404, 404, 404, 429]
    r = codes[-1]
    wait = int(r.headers["Retry-After"])
    assert 60 < wait <= 3601 and r.json()["retry_after"] == wait
    minutes = (wait + 59) // 60
    assert f"{minutes} phút" in r.json()["detail"]  # trang web và bộ ghép đôi hiện `detail`


# ---------- B28: "1 ngày" của Top ứng dụng chỉ gồm hôm nay ----------
def test_b28_one_day_report_starts_at_local_midnight(client, home, temp_db, monkeypatch):
    from datetime import datetime, timedelta

    from server.db.models import Event

    h, cid = home
    did, _ = _enroll(client, h, cid)
    now = datetime(2026, 12, 23, 3, 0)  # 10:00 ở Việt Nam
    _freeze_utc(monkeypatch, now)
    db = temp_db[0]()
    for name, hours in (("hom_nay", 2), ("hom_qua", 12)):  # 08:00 hôm nay, 22:00 hôm qua
        for kind in ("app_stop", "blocked_app"):
            ts = now - timedelta(hours=hours)
            db.add(Event(ts=ts, device_id=did, child_id=cid, type=kind, subject=name, duration_sec=600))
    db.commit()
    db.close()
    r = client.get(f"/api/children/{cid}?days=1", headers=h).json()
    assert [a["name"] for a in r["top_apps"]] == ["hom_nay"] and r["blocked_count"] == 1
    r = client.get(f"/api/children/{cid}?days=2", headers=h).json()
    assert len(r["top_apps"]) == 2 and r["blocked_count"] == 2
