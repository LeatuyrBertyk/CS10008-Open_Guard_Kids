"""Đối chiếu với mô tả đề bài ngày 23/12 (mã Y… trong DoiChieu_YeuCau_2312.md), phía server và
trang web của con. Các test này KHÔNG ĐẠT trên bản build 23/12 09:42 (trừ
test_y4_a_recently_removed_device_is_kept: giữ hành vi vốn đúng)."""

from datetime import datetime, timedelta
from pathlib import Path

import pytest

from tests.server.regression.test_bugfix_regressions import _login
from tests.server.regression.test_bughunt_2312_server import _ask, _beat, _enroll, home  # noqa: F401
from tests.server.test_f5_security import _mk_user

TEMPLATES = Path(__file__).resolve().parents[3] / "server" / "templates"
NO_SUCH_ID = 987654


# ---------- Y1, Y2: trang web của con có đủ như trang của bố mẹ (NT1, NT5) ----------
def test_y1_child_page_has_the_same_report_parts_as_the_parent_page():
    page = (TEMPLATES / "child_view.html").read_text(encoding="utf-8")
    for days in (7, 14, 30):
        assert f'<option value="{days}"' in page
    assert "?days=7&" not in page  # khoảng ngày lấy từ ô chọn, không cố định
    assert "r.weekly" in page and "r.top_blocked" in page
    assert 'id="chart-weekly"' in page and 'id="top-blocked"' in page


def test_y2_child_page_lists_apps_blocked_or_allowed_by_file():
    page = (TEMPLATES / "child_view.html").read_text(encoding="utf-8")
    assert "p.blocked_app_hashes" in page and "p.allowed_app_hashes" in page


# ---------- Y4: hồ sơ máy đã gỡ và bản sao lưu cũng chỉ giữ 90 ngày (F3) ----------
def _remove(client, h, temp_db, device_id, days_ago):
    from server.db.models import Device

    assert client.delete(f"/api/devices/{device_id}", headers=h).status_code == 200
    with temp_db[0]() as db:
        db.get(Device, device_id).revoked_at = datetime.utcnow() - timedelta(days=days_ago)
        db.commit()


def _purge(temp_db):
    from server.services.retention_service import purge_expired_data

    with temp_db[0]() as db:
        return purge_expired_data(db)


def test_y4_device_removed_over_90_days_ago_is_deleted(client, home, temp_db):  # noqa: F811
    from server.db.models import Device, Policy

    h, cid = home
    did, dh = _enroll(client, h, cid)
    _ask(client, dh)
    keep, _ = _enroll(client, h, cid, "b", "PC2")
    _remove(client, h, temp_db, did, 91)
    _purge(temp_db)
    with temp_db[0]() as db:
        assert [d.id for d in db.query(Device).all()] == [keep]
        assert {p.device_id for p in db.query(Policy).all()} == {keep}


def test_y4_a_recently_removed_device_is_kept(client, home, temp_db):  # noqa: F811
    from server.db.models import Device

    h, cid = home
    did, _ = _enroll(client, h, cid)
    _remove(client, h, temp_db, did, 89)
    _purge(temp_db)
    with temp_db[0]() as db:
        assert db.get(Device, did) is not None


def _backup(temp_db, when, tag="pre-autoinc"):
    db_file = Path(temp_db[1].url.database)
    f = db_file.with_name(f"{db_file.stem}.{tag}-{when:%Y%m%d-%H%M%S}.db")
    f.write_bytes(b"ban sao")
    return f


def test_y4_old_database_backups_are_deleted(client, home, temp_db):  # noqa: F811
    old = _backup(temp_db, datetime.utcnow() - timedelta(days=91))
    old2 = _backup(temp_db, datetime.utcnow() - timedelta(days=200), "legacy")
    new = _backup(temp_db, datetime.utcnow() - timedelta(days=5))
    other = new.with_name("bai-tap.db")  # tệp không phải của OGK: không đụng
    other.write_bytes(b"x")
    _purge(temp_db)
    assert not old.exists() and not old2.exists()
    assert new.exists() and other.exists() and Path(temp_db[1].url.database).exists()


# ---------- Y5: "Xóa toàn bộ dữ liệu của con tôi" là xóa thật (F3) ----------
def test_y5_nothing_is_left_in_the_database_file(client, home, temp_db):  # noqa: F811
    h, cid = home
    _, dh = _enroll(client, h, cid, host="MAY-CUA-BIN")
    secret = "trang-bi-mat-cua-con"
    ts = datetime.utcnow().isoformat() + "+00:00"
    for i in range(3):
        r = client.post(
            "/api/events",
            json={
                "events": [
                    {
                        "type": "domain_query",
                        "subject": f"{secret}-{i}-{n}.example",
                        "duration_sec": 0,
                        "ts": ts,
                        "client_event_id": f"{i}-{n}",
                    }
                    for n in range(50)
                ]
            },
            headers=dh,
        )
        assert r.status_code == 200, r.text
    db_file = Path(temp_db[1].url.database)
    backup = _backup(temp_db, datetime.utcnow())

    def on_disk():
        files = [db_file, *(db_file.with_name(db_file.name + s) for s in ("-wal", "-journal"))]
        return b"".join(f.read_bytes() for f in files if f.exists())

    assert secret.encode() in on_disk()
    r = client.post(f"/api/children/{cid}/delete-data", json={"confirm": "Bin"}, headers=h)
    assert r.status_code == 200, r.text
    assert secret.encode() not in on_disk()
    assert not backup.exists()


def test_y5_server_connections_overwrite_deleted_rows(tmp_path):
    import sqlite3

    from server.db.session import _enable_sqlite_wal

    conn = sqlite3.connect(tmp_path / "x.db")  # không mở engine thật: nó trỏ vào server/ogk.db
    _enable_sqlite_wal(conn, None)
    assert conn.execute("PRAGMA secure_delete").fetchone()[0] == 1
    conn.close()


# ---------- Y6: hỏi bản ghi của người khác = hỏi id không có thật (F5) ----------
POLICY = {
    "schedule": {},
    "weekday_max_minutes": 60,
    "weekend_max_minutes": 60,
    "blocked_apps": [],
    "blocked_domains": [],
    "blocked_categories": [],
}
ROUTES = [
    ("GET", "/api/children/{child}", None),
    ("PATCH", "/api/children/{child}", {"name": "X"}),
    ("POST", "/api/children/{child}/lock", {}),
    ("POST", "/api/children/{child}/unlock", {}),
    ("POST", "/api/children/{child}/viewer", {"username": "conxem", "password": "matkhau-dai-123"}),
    ("POST", "/api/children/{child}/delete-data", {"confirm": "Bin"}),
    ("GET", "/api/children/{child}/tasks", None),
    ("POST", "/api/children/{child}/tasks", {"title": "Rửa bát", "reward_minutes": 10}),
    ("GET", "/api/audit?child_id={child}", None),
    ("POST", "/api/devices/enroll-codes?child_id={child}", None),
    ("GET", "/api/devices/enroll-codes?child_id={child}", None),
    ("GET", "/api/events?device_id={device}", None),
    ("GET", "/api/devices/{device}/policy", None),
    ("PUT", "/api/policies/{device}", POLICY),
    ("POST", "/api/devices/{device}/lock", {}),
    ("POST", "/api/devices/{device}/unlock", {}),
    ("POST", "/api/devices/{device}/add-time", {"minutes": 15}),
    ("DELETE", "/api/devices/{device}", None),
    ("POST", "/api/requests/{request}/respond", {"approved": False, "response_message": "ok"}),
    ("DELETE", "/api/tasks/{task}", None),
]


def _sign_in(client, username):
    """Header đủ dùng cho một người (cookie nằm trong header): nhiều người dùng chung `client`."""
    client.cookies.clear()
    h = {**_login(client, username), "Cookie": "; ".join(f"{k}={v}" for k, v in client.cookies.items())}
    client.cookies.clear()
    return h


@pytest.fixture
def two_homes(client, home, temp_db):  # noqa: F811
    """Dữ liệu của nhà A và phiên đăng nhập của phụ huynh nhà B."""
    h, cid = home
    did, dh = _enroll(client, h, cid)
    rid = _ask(client, dh).json()["id"]
    r = client.post(f"/api/children/{cid}/tasks", json={"title": "Dọn phòng", "reward_minutes": 5}, headers=h)
    ids = {"child": cid, "device": did, "request": rid, "task": r.json()["id"]}
    _mk_user(temp_db[0], "nguoi-khac")
    return ids, _sign_in(client, "pa"), _sign_in(client, "nguoi-khac")


@pytest.mark.parametrize("method, path, body", ROUTES, ids=[f"{m} {p}" for m, p, _ in ROUTES])
def test_y6_other_parents_records_look_like_they_do_not_exist(client, two_homes, method, path, body):
    ids, owner, stranger = two_homes
    kw = {"json": body} if body is not None else {}
    real = client.request(method, path.format(**ids), headers=stranger, **kw)
    fake = client.request(method, path.format(**dict.fromkeys(ids, NO_SUCH_ID)), headers=stranger, **kw)
    assert (real.status_code, real.json()) == (fake.status_code, fake.json())
    assert real.status_code == 404, real.text
    # và với chủ thật thì đường dẫn, dữ liệu gửi trên là đúng (404 không phải do test gửi sai);
    # 409 = "máy đang không bị khóa", trả lời của riêng lệnh mở khóa
    mine = client.request(method, path.format(**ids), headers=owner, **kw)
    assert mine.status_code == (409 if path.endswith("/unlock") else 200), mine.text


def test_y6_child_account_still_gets_403_when_it_tries_to_change_things(client, two_homes, temp_db):
    ids, _, _ = two_homes
    _mk_user(temp_db[0], "bin-xem", role="child_view", child_id=ids["child"])
    c = _sign_in(client, "bin-xem")
    for device in (ids["device"], NO_SUCH_ID):  # theo vai trò, không lộ id nào có thật
        assert client.put(f"/api/policies/{device}", json=POLICY, headers=c).status_code == 403
    assert client.get(f"/api/children/{ids['child']}", headers=c).status_code == 200


# ---------- Y8: yêu cầu hết hạn cũng được trả lời trên máy con (NT3) ----------
def _make_old(temp_db, rid, days=1):
    from server.db.models import Request

    with temp_db[0]() as db:
        db.get(Request, rid).created_at = datetime.utcnow() - timedelta(days=days)
        db.commit()


def test_y8_child_is_told_when_a_request_expires(client, home, temp_db):  # noqa: F811
    h, cid = home
    _, dh = _enroll(client, h, cid)
    rid = _ask(client, dh, extra_minutes=15).json()["id"]
    _make_old(temp_db, rid)
    # chỉ có máy con kết nối: bố mẹ không mở trang Yêu cầu
    notices = _beat(client, dh)["notices"]
    assert [(n["title"], n["id"]) for n in notices] == [("Yêu cầu xin thêm giờ đã hết hạn", rid)]
    assert "gửi lại" in notices[0]["message"]
    assert _beat(client, dh)["notices"]  # chưa báo đã nhận thì gửi lại
    assert not _beat(client, dh, ack_notice_ids=[rid]).get("notices")
