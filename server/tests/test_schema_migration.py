"""DB cũ (trước lược đồ F3/F5) phải được sao lưu và tạo lại khi server khởi động,
không để server chạy trên bảng thiếu cột (lỗi 'no such column: events.ts')."""

import sqlite3

from sqlalchemy import create_engine, inspect


def _point_to(monkeypatch, db_file):
    from server import config
    from server.db import session as db_session
    from sqlalchemy.orm import sessionmaker
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", connect_args={"check_same_thread": False})
    monkeypatch.setattr(config, "DB_PATH", db_file)
    monkeypatch.setattr(db_session, "engine", eng)
    monkeypatch.setattr(db_session, "SessionLocal", sessionmaker(bind=eng))
    return eng


def test_legacy_db_is_backed_up_and_recreated(tmp_path, monkeypatch):
    db_file = tmp_path / "ogk.db"
    conn = sqlite3.connect(str(db_file))
    conn.execute("CREATE TABLE events (id INTEGER PRIMARY KEY, event_type TEXT, timestamp TEXT)")
    conn.execute("INSERT INTO events (event_type, timestamp) VALUES ('app_start', '2025-01-01')")
    conn.commit()
    conn.close()

    eng = _point_to(monkeypatch, db_file)
    from server.db.init_db import ensure_schema
    assert ensure_schema() is True

    backups = list(tmp_path.glob("ogk.legacy-*.db"))
    assert len(backups) == 1
    old = sqlite3.connect(str(backups[0]))
    assert old.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 1  # dữ liệu cũ còn trong bản sao lưu
    old.close()
    cols = {c["name"] for c in inspect(eng).get_columns("events")}
    assert {"ts", "type", "subject", "duration_sec", "client_event_id"} <= cols
    eng.dispose()


def test_compatible_db_untouched_and_missing_column_added(tmp_path, monkeypatch):
    db_file = tmp_path / "ogk.db"
    eng = _point_to(monkeypatch, db_file)
    from server.db.init_db import ensure_schema
    assert ensure_schema() is False          # DB mới
    with eng.begin() as c:
        c.exec_driver_sql("ALTER TABLE children DROP COLUMN birth_year")
    assert ensure_schema() is False          # tương thích → chỉ thêm cột, không sao lưu
    assert not list(tmp_path.glob("ogk.legacy-*.db"))
    assert "birth_year" in {c["name"] for c in inspect(eng).get_columns("children")}
    eng.dispose()
