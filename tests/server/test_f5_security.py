"""Spec F5: scrypt, phiên phía server + cookie HttpOnly/SameSite + CSRF,
khóa tài khoản khi nhập sai, vai trò child-view chỉ đọc, chống IDOR,
mã hóa AES-GCM trường nhạy cảm, khóa ký policy riêng từng thiết bị."""

from datetime import datetime

from sqlalchemy import text


def _mk_user(TestingSession, username="pa", password="matkhau-dai-123", role="parent", child_id=None):
    from server.auth import hash_password
    from server.db.models import User

    db = TestingSession()
    try:
        u = User(username=username, password_hash=hash_password(password), role=role, child_id=child_id)
        db.add(u)
        db.commit()
        return u.id
    finally:
        db.close()


def _mk_child(TestingSession, parent_id, name="Bé An"):
    from server.db.models import Child

    db = TestingSession()
    try:
        c = Child(parent_id=parent_id, name=name, birth_year=datetime.utcnow().year - 9)
        db.add(c)
        db.commit()
        return c.id
    finally:
        db.close()


def test_scrypt_hash_and_strength():
    import pytest
    from fastapi import HTTPException

    from server.auth import hash_password, validate_password_strength, verify_password

    h = hash_password("matkhau-dai-123")
    assert h.startswith("scrypt$") and verify_password("matkhau-dai-123", h)
    assert not verify_password("sai", h)
    with pytest.raises(HTTPException):
        validate_password_strength("ngan")


def test_session_cookie_flags_and_csrf(client, temp_db):
    _mk_user(temp_db[0])
    r = client.post("/api/auth/login", data={"username": "pa", "password": "matkhau-dai-123"})
    assert r.status_code == 200
    cookies = r.headers.get_list("set-cookie")
    sess = next(c for c in cookies if c.startswith("ogk_session="))
    assert "HttpOnly" in sess and "samesite=lax" in sess.lower()
    csrf = r.json()["csrf_token"]
    # Cookie phiên + thiếu header CSRF → 403 cho thao tác ghi
    assert client.post("/api/children", json={"name": "X"}).status_code == 403
    assert (
        client.post("/api/children", json={"name": "X"}, headers={"X-CSRF-Token": "sai"}).status_code == 403
    )
    ok = client.post("/api/children", json={"name": "X"}, headers={"X-CSRF-Token": csrf})
    assert ok.status_code == 200
    # Đọc (GET) không cần CSRF
    assert client.get("/api/auth/me").status_code == 200
    # Đăng xuất thu hồi phiên phía server
    assert client.post("/api/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_login_lockout_after_failures(client, temp_db, monkeypatch):
    # Tách riêng cơ chế khóa tài khoản khỏi rate-limit theo IP (5/phút)
    from server.rate_limiter import limiter

    monkeypatch.setattr(limiter, "enabled", False)
    _mk_user(temp_db[0])
    for _ in range(5):
        assert (
            client.post("/api/auth/login", data={"username": "pa", "password": "sai-mat-khau"}).status_code
            == 401
        )
    r = client.post("/api/auth/login", data={"username": "pa", "password": "matkhau-dai-123"})
    assert r.status_code == 423


def test_child_view_read_only_and_idor(client, temp_db):
    S = temp_db[0]
    pa = _mk_user(S, "pa")
    other = _mk_user(S, "pb")
    child = _mk_child(S, pa)
    other_child = _mk_child(S, other, "Con nhà khác")
    _mk_user(S, "be-an", role="child_view", child_id=child)

    tok = client.post("/api/auth/login", data={"username": "be-an", "password": "matkhau-dai-123"}).json()[
        "access_token"
    ]
    h = {"Authorization": f"Bearer {tok}"}
    assert client.get(f"/api/children/{child}", headers=h).status_code == 200
    assert client.get(f"/api/children/{other_child}", headers=h).status_code in (403, 404)
    assert client.patch(f"/api/children/{child}", json={"name": "Y"}, headers=h).status_code == 403
    assert client.post("/api/children", json={"name": "Z"}, headers=h).status_code == 403

    tok_pa = client.post("/api/auth/login", data={"username": "pa", "password": "matkhau-dai-123"}).json()[
        "access_token"
    ]
    hp = {"Authorization": f"Bearer {tok_pa}"}
    # IDOR: phụ huynh A không xem / xóa được con của phụ huynh B
    assert client.get(f"/api/children/{other_child}", headers=hp).status_code in (403, 404)
    assert client.post(f"/api/children/{other_child}/delete-data", headers=hp).status_code in (403, 404)


def test_sensitive_fields_encrypted_at_rest(temp_db):
    S, engine = temp_db
    pa = _mk_user(S)
    _mk_child(S, pa, name="Nguyễn Văn An")
    with engine.connect() as conn:
        raw = conn.execute(text("SELECT name FROM children")).scalar()
    # Không so chuỗi ngắn như "An": bản mã base64 ngẫu nhiên đôi khi chứa đúng 2 ký tự đó
    assert raw.startswith("enc:v1:") and "Nguyễn Văn An" not in raw and "Nguy" not in raw
    from server.db.models import Child

    db = S()
    try:
        assert db.query(Child).first().name == "Nguyễn Văn An"
    finally:
        db.close()


def test_per_device_policy_key():
    from shared.policy_integrity import device_key, sign_policy, verify_policy

    p1 = sign_policy({"device_id": 1, "max_minutes_per_day": 60})
    assert verify_policy(p1, key=device_key(1))[0]
    # Khóa của thiết bị 2 không xác minh được policy của thiết bị 1
    assert not verify_policy(p1, key=device_key(2))[0]
    assert device_key(1) != device_key(2)


def test_no_hardcoded_secrets_in_source():
    """Không có khóa/mật khẩu mặc định viết cứng (spec F5)."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    bad = []
    for path in (
        list((root / "server").rglob("*.py"))
        + list((root / "shared").rglob("*.py"))
        + list((root / "agent").rglob("*.py"))
    ):
        if "tests" in path.parts:
            continue
        src = path.read_text(encoding="utf-8")
        for needle in ("admin123", "change-me", "CHANGE_ME", "super-secret", "dev-secret"):
            if needle in src:
                bad.append(f"{path.name}: {needle}")
    assert bad == []
