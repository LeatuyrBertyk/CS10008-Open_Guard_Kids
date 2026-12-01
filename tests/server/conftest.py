"""Pytest fixtures chung cho server tests.

Mỗi test tự tạo data riêng trong cùng 1 SQLite file tạm.
Đơn giản, đáng tin cậy, không cần del module.
"""

import socket
import sys
import threading
import time
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


@pytest.fixture(autouse=True)
def _reset_rate_limiter():
    """Mỗi test được bộ đếm rate-limit sạch (limiter dùng storage memory toàn cục).

    Không reset, các test gọi /enroll nhiều lần (giới hạn 3/hour)
    sẽ nhận 429 do đếm dồn tích giữa các test.

    Dùng reset NƠI CHỐ (in-place) vì slowapi giữ tham chiếu storage cũ
    trong strategy (FixedWindowRateLimiter) — gán _storage mới chỉ cách ly
    bộ đếm cũ, không làm sạch được.
    """
    from server.rate_limiter import limiter

    limiter.reset()  # gọi limiter._storage.reset() trên đúng storage đang dùng
    yield


@pytest.fixture
def temp_db(monkeypatch, tmp_path):
    """Tạo database file tạm thời cho mỗi test."""
    db_file = tmp_path / "test.db"
    test_db_url = f"sqlite:///{db_file}"

    # Patch URL trong cả config và session
    from server import config

    monkeypatch.setattr(config, "DATABASE_URL", test_db_url)
    monkeypatch.setattr(config, "DB_PATH", db_file)

    from server.db import session as db_session

    monkeypatch.setattr(db_session, "DATABASE_URL", test_db_url)

    # Tạo engine mới với file test
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker

    # Import models để register với Base
    from server.db import models  # noqa: F401
    from server.db.session import Base

    engine = create_engine(test_db_url, connect_args={"check_same_thread": False})

    # Giống engine thật (server/db/session.py): BẬT khóa ngoại. Thiếu dòng này
    # SQLite bỏ qua mọi ràng buộc FK → test không bắt được lỗi xóa dữ liệu
    # vi phạm khóa ngoại mà server thật gặp phải.
    from sqlalchemy import event

    @event.listens_for(engine, "connect")
    def _fk_on(dbapi_conn, _rec):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

    Base.metadata.drop_all(bind=engine)  # đảm bảo sạch
    Base.metadata.create_all(bind=engine)

    TestingSession = sessionmaker(bind=engine)

    # Patch SessionLocal và engine
    monkeypatch.setattr(db_session, "SessionLocal", TestingSession)
    monkeypatch.setattr(db_session, "engine", engine)

    yield TestingSession, engine

    engine.dispose()


@pytest.fixture
def client(temp_db):
    """Tạo FastAPI test client với DB tạm."""
    TestingSession, engine = temp_db

    from fastapi.testclient import TestClient

    from server.db import session as db_session
    from server.main import app

    def override_get_db():
        try:
            db = TestingSession()
            yield db
        finally:
            db.close()

    app.dependency_overrides[db_session.get_db] = override_get_db

    with TestClient(app) as c:
        yield c

    app.dependency_overrides.clear()


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live_server(temp_db, monkeypatch):
    import uvicorn

    from server.main import app
    from server.rate_limiter import limiter

    monkeypatch.setattr(limiter, "enabled", False)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    th = threading.Thread(target=server.run, daemon=True)
    th.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", temp_db
    server.should_exit = True
    th.join(timeout=5)
