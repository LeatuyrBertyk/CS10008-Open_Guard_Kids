"""Lỗi tìm thấy khi test trên máy ảo:

1. Nút "Mở khóa" bấm được (và ghi nhật ký "mở khóa máy") cả khi máy của con
   không khóa → nay chỉ mở khóa / hủy lệnh khóa khi thật sự có khóa.
2. SQLite cấp lại id đã xóa: xóa toàn bộ dữ liệu trẻ id 2 rồi tạo trẻ mới →
   trẻ mới cũng id 2 và thấy dòng "xóa toàn bộ dữ liệu" của hồ sơ cũ.
"""

import sqlite3
from datetime import datetime, timedelta

from tests.server.test_f5_security import _mk_user
from tests.server.test_schema_migration import _point_to
from tests.server.test_web_pages import _enroll, _login


def _parent_child_device(client, temp_db, name="Bé An"):
    _mk_user(temp_db[0], "pa")
    h = _login(client, "pa")
    cid = client.post("/api/children", json={"name": name}, headers=h).json()["id"]
    return h, cid, _enroll(client, h, cid)


def _device_row(client, h, cid, did):
    devs = client.get(f"/api/children/{cid}?days=7", headers=h).json()["devices"]
    return next(d for d in devs if d["id"] == did)


# ---------- 1. Nút "Mở khóa" ----------
def test_unlock_refused_when_device_not_locked(client, temp_db):
    from server.db.models import AuditLog, DeviceCommand

    h, cid, did = _parent_child_device(client, temp_db)
    row = _device_row(client, h, cid, did)
    assert row["is_locked"] is False and row["lock_pending"] is False
    r = client.post(f"/api/devices/{did}/unlock", headers=h)
    assert r.status_code == 409 and "không bị khóa" in r.json()["detail"]
    db = temp_db[0]()
    try:  # không tạo lệnh, không ghi nhật ký "mở khóa" giả
        assert db.query(DeviceCommand).filter(DeviceCommand.action == "unlock").count() == 0
        assert db.query(AuditLog).filter(AuditLog.action == "unlock_device").count() == 0
    finally:
        db.close()


def test_lock_with_countdown_can_be_cancelled(client, temp_db):
    h, cid, did = _parent_child_device(client, temp_db)
    assert client.post(f"/api/devices/{did}/lock?grace_seconds=60", headers=h).status_code == 200
    assert _device_row(client, h, cid, did)["lock_pending"] is True  # dashboard: "Hủy lệnh khóa"
    assert client.post(f"/api/devices/{did}/unlock", headers=h).status_code == 200
    assert _device_row(client, h, cid, did)["lock_pending"] is False
    assert client.post(f"/api/devices/{did}/unlock", headers=h).status_code == 409  # đã hủy rồi


def test_instant_lock_then_unlock(client, temp_db):
    h, cid, did = _parent_child_device(client, temp_db)
    assert client.post(f"/api/devices/{did}/lock?grace_seconds=0", headers=h).status_code == 200
    assert client.post(f"/api/devices/{did}/unlock", headers=h).status_code == 200


def test_locked_by_quota_or_schedule_can_be_unlocked(client, temp_db):
    """Máy tự khóa (hết giờ / lịch) — agent báo is_locked qua heartbeat."""
    from server.db.models import Device

    h, cid, did = _parent_child_device(client, temp_db)
    db = temp_db[0]()
    try:
        db.get(Device, did).is_locked = True
        db.commit()
    finally:
        db.close()
    row = _device_row(client, h, cid, did)
    assert row["is_locked"] is True and row["lock_pending"] is False
    assert client.post(f"/api/devices/{did}/unlock", headers=h).status_code == 200


def test_delivered_lock_stops_pending_after_grace(client, temp_db):
    from server.db.models import DeviceCommand

    h, cid, did = _parent_child_device(client, temp_db)
    client.post(f"/api/devices/{did}/lock?grace_seconds=60", headers=h)
    db = temp_db[0]()
    try:  # agent nhận lệnh từ lâu nhưng không báo khóa (vd bố mẹ đã mở trên máy) → hết "sắp khóa"
        cmd = db.query(DeviceCommand).filter(DeviceCommand.action == "lock_now").one()
        cmd.delivered_at = datetime.utcnow() - timedelta(minutes=10)
        db.commit()
    finally:
        db.close()
    assert _device_row(client, h, cid, did)["lock_pending"] is False


# ---------- 2. Không cấp lại id đã xóa ----------
def test_new_child_after_delete_gets_new_id_and_clean_audit(client, temp_db):
    h, cid, did = _parent_child_device(client, temp_db)
    r = client.post(f"/api/children/{cid}/delete-data", json={}, headers=h)
    assert r.status_code == 200, r.text
    cid2 = client.post("/api/children", json={"name": "Bé Bình"}, headers=h).json()["id"]
    assert cid2 > cid  # AUTOINCREMENT: id đã xóa không bị cấp lại
    did2 = _enroll(client, h, cid2)
    assert did2 > did
    items = client.get(f"/api/audit?child_id={cid2}&page=1&page_size=50", headers=h).json()["items"]
    assert "delete_all_data" not in [i["action"] for i in items]


def test_audit_scoped_by_creation_time_even_if_id_reused(client, temp_db):
    """DB cũ có thể đã cấp lại id: dòng nhật ký cũ cùng target không được lộ
    sang hồ sơ mới (kể cả sang phụ huynh khác)."""
    from server.db.models import AuditLog, Child

    h, cid, did = _parent_child_device(client, temp_db)
    db = temp_db[0]()
    try:
        created = db.get(Child, cid).created_at
        db.add(
            AuditLog(
                username="phu_huynh_khac",
                action="delete_all_data",
                target=f"child:{cid}",
                details={"events_deleted": 32},
                timestamp=created - timedelta(minutes=5),
            )
        )
        db.add(
            AuditLog(
                username="system",
                action="remove_device",
                target=f"device:{did}",
                timestamp=created - timedelta(minutes=5),
            )
        )
        db.commit()
    finally:
        db.close()
    items = client.get(f"/api/audit?child_id={cid}&page=1&page_size=50", headers=h).json()["items"]
    actions = [i["action"] for i in items]
    assert "delete_all_data" not in actions and "remove_device" not in actions
    assert "create_child" in actions  # dòng của chính hồ sơ này vẫn hiện


def _old_style_db(db_file):
    """DB tạo bằng phiên bản cũ: cùng bảng/index nhưng KHÔNG có AUTOINCREMENT."""
    from sqlalchemy.dialects import sqlite as sqlite_dialect
    from sqlalchemy.schema import CreateIndex, CreateTable

    from server.db.models import Base

    d = sqlite_dialect.dialect()
    conn = sqlite3.connect(str(db_file))
    for t in Base.metadata.sorted_tables:
        conn.execute(str(CreateTable(t).compile(dialect=d)).replace(" AUTOINCREMENT", ""))
        for idx in t.indexes:
            conn.execute(str(CreateIndex(idx).compile(dialect=d)))
    now = datetime.utcnow().isoformat(sep=" ")
    conn.execute(
        "INSERT INTO users (id, username, password_hash, role, is_active, created_at, failed_login_count) "
        "VALUES (1, 'pa', 'x', 'parent', 1, ?, 0)",
        (now,),
    )
    for i in (1, 2, 3):
        conn.execute(
            "INSERT INTO children (id, parent_id, name, created_at) VALUES (?, 1, ?, ?)", (i, f"Bé {i}", now)
        )
    conn.execute(
        "INSERT INTO audit_log (username, action, target, timestamp) VALUES ('pa', 'x', 'child:1', ?)", (now,)
    )
    conn.commit()
    conn.close()


def test_old_db_migrated_to_autoincrement_with_backup(tmp_path, monkeypatch):
    db_file = tmp_path / "ogk.db"
    _old_style_db(db_file)
    before = sqlite3.connect(str(db_file))
    indexes_before = {
        r[0] for r in before.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")
    }
    before.close()

    eng = _point_to(monkeypatch, db_file)
    from server.db.init_db import ensure_autoincrement

    migrated = ensure_autoincrement()
    eng.dispose()
    assert "children" in migrated and "audit_log" in migrated
    assert list(tmp_path.glob("ogk.pre-autoinc-*.db"))  # có bản sao lưu
    assert ensure_autoincrement() == []  # chạy lại: không làm gì

    conn = sqlite3.connect(str(db_file))
    try:
        for name, sql in conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'"):
            if name != "sqlite_sequence":
                assert "AUTOINCREMENT" in sql.upper(), name
        assert conn.execute("SELECT COUNT(*) FROM children").fetchone()[0] == 3  # dữ liệu còn đủ
        assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 1
        indexes_after = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='index' AND sql IS NOT NULL")
        }
        assert indexes_before <= indexes_after
        conn.execute("PRAGMA foreign_keys=ON")
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        # Xóa trẻ có id lớn nhất rồi thêm trẻ mới → id KHÔNG bị cấp lại
        conn.execute("DELETE FROM children WHERE id = 3")
        cur = conn.execute(
            "INSERT INTO children (parent_id, name, created_at) VALUES (1, 'Bé mới', ?)",
            (datetime.utcnow().isoformat(sep=" "),),
        )
        assert cur.lastrowid == 4
        conn.commit()
    finally:
        conn.close()
