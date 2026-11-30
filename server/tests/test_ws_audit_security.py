"""Test bảo mật: WebSocket xác thực (audit #15) + cách ly audit log (audit #16).

#15 (spec F5): /ws/agent/{device_id} phải yêu cầu device token (?token=)
    hợp lệ VÀ khớp device_id trong path; sai → từ chối (1008).
#16 (spec F5): /api/audit phải chỉ trả log thuộc RIÊNG phụ huynh đang
    đăng nhập (tránh IDOR); admin được xem tất cả.
"""

import bcrypt
from sqlalchemy.orm import sessionmaker


def _dev_token(device):
    from server.auth import create_device_access_token
    return create_device_access_token(device)


def _mk_parent_and_device(engine, username, child_name, dev_hostname, token):
    """Tạo 1 phụ huynh + child + device (token cho trước) + policy.

    Trả về dict có parent_id, child_id, device_id, token.
    """
    from datetime import datetime
    from server.config import BCRYPT_ROUNDS
    from server.db.models import User, Child, Device, Policy, EnrollCode

    Session = sessionmaker(bind=engine)
    db = Session()
    try:
        parent = User(
            username=username,
            password_hash=bcrypt.hashpw(
                username.encode("utf-8"), bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
            role="parent",
        )
        db.add(parent)
        db.commit()
        db.refresh(parent)

        child = Child(parent_id=parent.id, name=child_name)
        db.add(child)
        db.commit()
        db.refresh(child)

        device = Device(
            child_id=child.id,
            hostname=dev_hostname,
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        token = _dev_token(device)

        policy = Policy(
            device_id=device.id,
            max_minutes_per_day=60,
            blocked_apps=[],
            blocked_domains=[],
            allowed_domains=[],
            schedule={},
        )
        db.add(policy)
        db.commit()
        return {
            "parent_id": parent.id,
            "child_id": child.id,
            "device_id": device.id,
            "policy_id": policy.id,
            "token": token,
            "username": username,
        }
    finally:
        db.close()


def _login(client, username, password=None):
    from server.db.models import User
    from server.db.session import get_db
    resp = client.post(
        "/api/auth/login",
        data={"username": username, "password": password or username},
    )
    assert resp.status_code == 200, f"login {username} failed: {resp.status_code}"
    return resp.json()["access_token"]


# ==========================================
# #15: WebSocket xác thực
# ==========================================
def test_ws_rejects_missing_token(client, temp_db):
    """Kết nối /ws/agent/N không kèm token → server close 1008 (unauthorized)."""
    from starlette.websockets import WebSocketDisconnect
    a = _mk_parent_and_device(temp_db[1], "pa", "ChildA", "PC-A", "tokenA")
    from fastapi.testclient import TestClient
    from server.main import app

    try:
        with TestClient(app).websocket_connect(f"/ws/agent/{a['device_id']}") as ws:
            ws.receive_json()  # không được nhận 'hello'
        raise AssertionError("server không từ chối kết nối thiếu token")
    except WebSocketDisconnect as e:
        assert e.code == 1008, f"đóng với code {e.code}, đợi 1008"


def test_ws_rejects_mismatched_token(client, temp_db):
    """Token của device A nhưng kết nối /ws/agent/B → server close 1008."""
    from starlette.websockets import WebSocketDisconnect
    a = _mk_parent_and_device(temp_db[1], "pa", "ChildA", "PC-A", "tokenA")
    b = _mk_parent_and_device(temp_db[1], "pb", "ChildB", "PC-B", "tokenB")
    from fastapi.testclient import TestClient
    from server.main import app

    try:
        with TestClient(app).websocket_connect(
            f"/ws/agent/{b['device_id']}?token={a['token']}"
        ) as ws:
            ws.receive_json()
        raise AssertionError("server không từ chối token không khớp device_id")
    except WebSocketDisconnect as e:
        assert e.code == 1008, f"đóng với code {e.code}, đợi 1008"


def test_ws_accepts_valid_token(client, temp_db):
    """Token khớp device_id → được accept + nhận 'hello'."""
    a = _mk_parent_and_device(temp_db[1], "pa", "ChildA", "PC-A", "tokenA")
    from fastapi.testclient import TestClient
    from server.main import app

    with TestClient(app).websocket_connect(
        f"/ws/agent/{a['device_id']}?token={a['token']}"
    ) as ws:
        hello = ws.receive_json()
        assert hello.get("type") == "hello"
        assert hello.get("device_id") == a["device_id"]


# ==========================================
# #16: /api/audit cách ly theo phụ huynh (chống IDOR)
# ==========================================
def test_ws_accepts_bearer_header(client, temp_db):
    """Agent gửi token qua header Authorization (không đặt trong URL → không lộ vào log)."""
    from starlette.websockets import WebSocketDisconnect
    a = _mk_parent_and_device(temp_db[1], "pa", "ChildA", "PC-A", "tokenA")
    from fastapi.testclient import TestClient
    from server.main import app

    with TestClient(app).websocket_connect(
        f"/ws/agent/{a['device_id']}", headers={"Authorization": f"Bearer {a['token']}"}
    ) as ws:
        assert ws.receive_json().get("type") == "hello"
    try:
        with TestClient(app).websocket_connect(
            f"/ws/agent/{a['device_id']}", headers={"Authorization": "Bearer sai"}
        ) as ws:
            ws.receive_json()
        raise AssertionError("server không từ chối header token sai")
    except WebSocketDisconnect as e:
        assert e.code == 1008


def test_audit_isolated_to_own_child(client, temp_db):
    """Parent A không thấy audit log của Parent B (chống IDOR, spec F5)."""
    from server.services.audit_service import log_action
    from sqlalchemy.orm import sessionmaker

    a = _mk_parent_and_device(temp_db[1], "parenta", "ChildA", "PC-A", "tokenA")
    b = _mk_parent_and_device(temp_db[1], "parentb", "ChildB", "PC-B", "tokenB")

    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        # Log thuộc device của A
        log_action(
            db, username="parenta", action="update_policy",
            target=f"device:{a['device_id']}", user_id=a["parent_id"],
        )
        # Log thuộc device của B
        log_action(
            db, username="parentb", action="update_policy",
            target=f"device:{b['device_id']}", user_id=b["parent_id"],
        )
        db.commit()
    finally:
        db.close()

    token_a = _login(client, "parenta")
    resp = client.get(
        "/api/audit", headers={"Authorization": f"Bearer {token_a}"}
    )
    assert resp.status_code == 200
    items = resp.json()["items"]
    # Chỉ thấy log của device A, không thấy của B
    targets = [i.get("target") for i in items]
    assert f"device:{a['device_id']}" in targets
    assert f"device:{b['device_id']}" not in targets


def test_audit_admin_sees_all(client, temp_db):
    """Admin xem được tất cả audit log (bypass)."""
    from server.services.audit_service import log_action
    from sqlalchemy.orm import sessionmaker
    from server.db.models import User
    import bcrypt
    from server.config import BCRYPT_ROUNDS

    a = _mk_parent_and_device(temp_db[1], "parenta", "ChildA", "PC-A", "tokenA")

    Session = sessionmaker(bind=temp_db[1])
    db = Session()
    try:
        admin = User(
            username="boss",
            password_hash=bcrypt.hashpw(
                b"boss1234", bcrypt.gensalt(rounds=BCRYPT_ROUNDS)
            ).decode("utf-8"),
            role="admin",
        )
        db.add(admin)
        db.commit()
        db.refresh(admin)
        log_action(
            db, username="parenta", action="update_policy",
            target=f"device:{a['device_id']}", user_id=a["parent_id"],
        )
        log_action(
            db, username="system", action="device_enroll",
            target=f"device:{a['device_id']}",
        )
        db.commit()
    finally:
        db.close()

    token = _login(client, "boss", password="boss1234")
    resp = client.get("/api/audit", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    data = resp.json()
    # Admin thấy >= 2 log (của parent + system), không bị filter
    assert data["page_info"]["total"] >= 2
