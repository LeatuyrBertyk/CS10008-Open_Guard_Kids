"""Khởi tạo database: tạo bảng, migration nhẹ, admin + dữ liệu demo.

Chạy:
    python -m server.db.init_db            # tạo bảng + admin + demo
    python -m server.db.init_db --no-demo  # không tạo dữ liệu demo

Mật khẩu admin lấy từ biến môi trường OGK_ADMIN_PASSWORD; nếu không đặt,
script SINH NGẪU NHIÊN và in ra MỘT LẦN (không có mật khẩu viết cứng).
"""

import secrets
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from server import config as server_config  # noqa: E402
from server.config import (  # noqa: E402
    DEFAULT_ADMIN_FULLNAME,
    DEFAULT_ADMIN_PASSWORD,
    DEFAULT_ADMIN_USERNAME,
    print_config,
)
from server.db import session as db_session  # noqa: E402
from server.db.models import Child, EnrollCode, User  # noqa: E402
from server.db.session import Base  # noqa: E402


# Đọc lúc gọi (không chốt lúc import) để test/đổi cấu hình dùng đúng DB
def _db_path() -> Path:
    return Path(server_config.DB_PATH)


def _engine():
    return db_session.engine


def SessionLocal():
    return db_session.SessionLocal()


from server.auth import hash_password  # noqa: E402

_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _random_password() -> str:
    return secrets.token_urlsafe(12)  # 16 ký tự, > 10 ký tự tối thiểu


def _legacy_incompatible(conn: sqlite3.Connection) -> str:
    """Lý do DB cũ không tương thích (rỗng nếu OK)."""

    def cols(table):
        return [r[1] for r in conn.execute(f"PRAGMA table_info({table})").fetchall()]

    dev = cols("devices")
    if dev and "token_hash" in dev:
        return "bảng devices dùng token dài hạn cũ (F5: chuyển sang access 15 phút + refresh)"
    ev = cols("events")
    if ev and "ts" not in ev:
        return "bảng events chưa theo lược đồ spec F3 (ts, type, subject, ...)"
    return ""


def migrate_or_reset() -> bool:
    """Nếu DB cũ không tương thích: sao lưu rồi tạo mới (trả True)."""
    db_path = _db_path()
    if not db_path.exists():
        return False
    conn = sqlite3.connect(str(db_path))
    try:
        reason = _legacy_incompatible(conn)
    finally:
        conn.close()
    if not reason:
        return False
    backup = db_path.with_name(f"{db_path.stem}.legacy-{datetime.now():%Y%m%d-%H%M%S}.db")
    _engine().dispose()
    # WAL: gộp nhật ký vào file chính trước khi chuyển (sao lưu đầy đủ)
    try:
        c = sqlite3.connect(str(db_path))
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.close()
    except sqlite3.Error:
        pass
    shutil.move(str(db_path), str(backup))
    for suffix in ("-wal", "-shm"):
        side = Path(str(db_path) + suffix)
        if side.exists():
            side.unlink()
    print(f"      (migration) DB cũ không tương thích: {reason}")
    print(f"      (migration) đã sao lưu sang {backup.name} và tạo DB mới — cần ghép đôi lại agent")
    return True


def add_missing_columns() -> None:
    engine = _engine()
    conn = sqlite3.connect(str(_db_path()))
    try:
        for table in Base.metadata.tables.values():
            existing = {r[1] for r in conn.execute(f"PRAGMA table_info({table.name})").fetchall()}
            if not existing:
                continue
            for col in table.columns:
                if col.name in existing:
                    continue
                coltype = col.type.compile(dialect=engine.dialect)
                default = ""
                if not col.nullable:
                    d = col.default.arg if col.default is not None and not callable(col.default.arg) else None
                    if d is None:
                        d = 0 if "INT" in coltype.upper() or "BOOL" in coltype.upper() else "''"
                    default = f" NOT NULL DEFAULT {int(d) if isinstance(d, bool) else d}"
                conn.execute(f"ALTER TABLE {table.name} ADD COLUMN {col.name} {coltype}{default}")
                print(f"      (migration) thêm cột {table.name}.{col.name}")
        conn.commit()
    finally:
        conn.close()


def encrypt_legacy_audit_details() -> int:
    """Mã hóa AES-GCM các dòng audit_log.details còn dạng JSON rõ (DB trước bản sửa L13).

    Nhật ký từng chép tên máy, tên nhiệm vụ, tên con (cũ → mới) ở dạng rõ trong khi
    cột gốc đã mã hóa (F5). Chạy mỗi lần khởi động, chỉ đụng dòng chưa có tiền tố
    "enc:v1:" nên chạy lại không sao. Trả về số dòng đã mã hóa."""
    import json

    from server.crypto_fields import encrypt_str, is_encrypted

    conn = sqlite3.connect(str(_db_path()))
    try:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='audit_log'").fetchone():
            return 0
        rows = conn.execute(
            "SELECT id, details FROM audit_log WHERE details IS NOT NULL AND details NOT LIKE 'enc:v1:%'"
        ).fetchall()
        done = 0
        for row_id, raw in rows:
            if is_encrypted(raw):
                continue
            try:
                value = json.loads(raw) if isinstance(raw, (str, bytes)) else raw
            except ValueError:
                value = raw  # không phải JSON: giữ nguyên chuỗi, vẫn mã hóa
            new = None if value is None else encrypt_str(json.dumps(value, ensure_ascii=False))
            conn.execute("UPDATE audit_log SET details = ? WHERE id = ?", (new, row_id))
            done += 1
        conn.commit()
        if done:
            print(f"      (migration) mã hóa AES-GCM {done} dòng audit_log.details cũ")
        return done
    finally:
        conn.close()


def ensure_schema() -> bool:
    """Đảm bảo lược đồ DB khớp phiên bản mã (gọi cả khi server khởi động).

    DB cũ không tương thích → sao lưu (*.legacy-*.db) rồi tạo mới; DB tương
    thích → thêm cột còn thiếu (create_all không thêm cột). True = đã tạo mới."""
    _db_path().parent.mkdir(parents=True, exist_ok=True)
    reset = migrate_or_reset()
    Base.metadata.create_all(bind=_engine())
    add_missing_columns()
    ensure_autoincrement()
    encrypt_legacy_audit_details()
    return reset


def _backup_copy(tag: str) -> Path:
    """Sao lưu nguyên file DB (gộp WAL trước) thành <tên>.<tag>-<thời gian>.db."""
    db_path = _db_path()
    try:
        c = sqlite3.connect(str(db_path))
        c.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        c.close()
    except sqlite3.Error:
        pass
    backup = db_path.with_name(f"{db_path.stem}.{tag}-{datetime.now():%Y%m%d-%H%M%S}.db")
    shutil.copy2(str(db_path), str(backup))
    return backup


def ensure_autoincrement() -> list:
    """Chuyển các bảng tạo từ phiên bản cũ (thiếu AUTOINCREMENT) sang AUTOINCREMENT.

    Không có AUTOINCREMENT, SQLite cấp lại id lớn nhất vừa bị xóa → hồ sơ trẻ /
    máy mới "thừa kế" nhật ký của hồ sơ đã xóa. SQLite không cho ALTER để thêm
    AUTOINCREMENT nên làm theo quy trình dựng lại bảng chính thức của SQLite
    (https://www.sqlite.org/lang_altertable.html#otheralter): tắt khóa ngoại →
    tạo bảng mới → chép dữ liệu → xóa bảng cũ → đổi tên → tạo lại index →
    kiểm tra khóa ngoại → commit; lỗi thì rollback. Có sao lưu trước khi làm.
    Trả về danh sách bảng đã chuyển.
    """
    import re

    from sqlalchemy.dialects import sqlite as sqlite_dialect
    from sqlalchemy.schema import CreateIndex, CreateTable

    db_path = _db_path()
    if not db_path.exists():
        return []
    conn = sqlite3.connect(str(db_path))
    try:
        existing = dict(conn.execute("SELECT name, sql FROM sqlite_master WHERE type='table'").fetchall())
    finally:
        conn.close()
    todo = [
        t
        for t in Base.metadata.sorted_tables
        if t.name in existing and "AUTOINCREMENT" not in (existing[t.name] or "").upper()
    ]
    if not todo:
        return []

    _engine().dispose()
    backup = _backup_copy("pre-autoinc")
    dialect = sqlite_dialect.dialect()
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys=OFF")
        fk_before = set(conn.execute("PRAGMA foreign_key_check").fetchall())
        conn.execute("BEGIN")
        try:
            for t in todo:
                old_cols = {r[1] for r in conn.execute(f'PRAGMA table_info("{t.name}")').fetchall()}
                cols = ", ".join(f'"{c.name}"' for c in t.columns if c.name in old_cols)
                tmp = f"{t.name}__autoinc"
                ddl = str(CreateTable(t).compile(dialect=dialect)).strip()
                ddl, n = re.subn(
                    rf'^CREATE TABLE ("?){re.escape(t.name)}\1 \(', f'CREATE TABLE "{tmp}" (', ddl, count=1
                )
                if n != 1:
                    raise RuntimeError(f"không đọc được câu lệnh tạo bảng {t.name}")
                conn.execute(ddl)
                conn.execute(f'INSERT INTO "{tmp}" ({cols}) SELECT {cols} FROM "{t.name}"')
                conn.execute(f'DROP TABLE "{t.name}"')
                conn.execute(f'ALTER TABLE "{tmp}" RENAME TO "{t.name}"')
                for idx in t.indexes:
                    conn.execute(str(CreateIndex(idx).compile(dialect=dialect)))
            fk_after = set(conn.execute("PRAGMA foreign_key_check").fetchall())
            if fk_after - fk_before:
                raise RuntimeError(f"vi phạm khóa ngoại sau khi chuyển: {sorted(fk_after - fk_before)[:5]}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    finally:
        conn.execute("PRAGMA foreign_keys=ON")
        conn.close()
    print(
        f"      (migration) bật AUTOINCREMENT cho {len(todo)} bảng (id đã xóa không bị cấp lại); "
        f"sao lưu: {backup.name}"
    )
    return [t.name for t in todo]


def create_all_tables() -> None:
    print("[1/3] Tạo bảng...")
    ensure_schema()
    print(f"      OK - database: {_db_path()}")


def create_default_admin() -> None:
    print("[2/3] Tạo user admin...")
    db = SessionLocal()
    try:
        if db.query(User).filter(User.username == DEFAULT_ADMIN_USERNAME).first():
            print(f"      Bỏ qua - user '{DEFAULT_ADMIN_USERNAME}' đã tồn tại")
            return
        password = DEFAULT_ADMIN_PASSWORD or _random_password()
        db.add(
            User(
                username=DEFAULT_ADMIN_USERNAME,
                password_hash=hash_password(password),
                full_name=DEFAULT_ADMIN_FULLNAME,
                role="admin",
                is_active=True,
            )
        )
        db.commit()
        shown = password if not DEFAULT_ADMIN_PASSWORD else "(lấy từ OGK_ADMIN_PASSWORD)"
        print(f"      OK - admin: {DEFAULT_ADMIN_USERNAME} / {shown}")
        if not DEFAULT_ADMIN_PASSWORD:
            print("      ⚠️  Ghi lại mật khẩu này — sẽ không hiển thị lại.")
    finally:
        db.close()


def create_demo_data() -> None:
    """Phụ huynh demo + 1 trẻ 6–11 tuổi + 1 mã ghép đôi (hạn 10 phút).

    KHÔNG tạo thiết bị giả: thiết bị chỉ có được qua ghép đôi thật
    (python -m agent.enroll --code <MÃ>), đúng luồng đồng ý §2.3.
    """
    print("[3/3] Tạo dữ liệu demo...")
    db = SessionLocal()
    try:
        if db.query(User).filter(User.username == "phuhuynh").first():
            print("      Bỏ qua - đã có phụ huynh demo")
            return
        import os

        pw = os.environ.get("OGK_DEMO_PASSWORD") or _random_password()
        parent = User(
            username="phuhuynh",
            password_hash=hash_password(pw),
            full_name="Phụ huynh demo",
            role="parent",
            is_active=True,
        )
        db.add(parent)
        db.commit()
        db.refresh(parent)
        child = Child(parent_id=parent.id, name="An (demo)", birth_year=datetime.utcnow().year - 9)
        db.add(child)
        db.commit()
        db.refresh(child)
        now = datetime.utcnow()
        code = "".join(secrets.choice(_ALPHABET) for _ in range(8))
        db.add(
            EnrollCode(
                code=code,
                parent_id=parent.id,
                child_id=child.id,
                created_at=now,
                expires_at=now + timedelta(minutes=10),
            )
        )
        db.commit()
        print(
            f"      OK - phụ huynh demo: phuhuynh / {pw if not os.environ.get('OGK_DEMO_PASSWORD') else '(OGK_DEMO_PASSWORD)'}"
        )
        print(f"      OK - trẻ: {child.name} (9 tuổi)")
        print(f"      OK - mã ghép đôi: {code} (hạn 10 phút; tạo mã mới trên dashboard)")
    finally:
        db.close()


def main() -> None:
    print()
    print_config()
    print()
    create_all_tables()
    create_default_admin()
    if "--no-demo" not in sys.argv:
        create_demo_data()
    print()
    print("=" * 60)
    print("Khởi tạo database HOÀN TẤT!  Chạy server: python -m server.main")
    print("=" * 60)


if __name__ == "__main__":
    main()
