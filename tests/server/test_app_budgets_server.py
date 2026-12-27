"""2.2: server lưu, kiểm tra, ký và ghi nhật ký giới hạn riêng từng ứng dụng."""

from shared.policy_integrity import device_key, verify_policy
from tests.server.test_allowlist_budgets_server import _put
from tests.server.test_f2_app_hashes import _admin_token, _setup


def test_app_budgets_roundtrip_signed_and_normalized(client, temp_db):
    info = _setup(temp_db[1])
    token = _admin_token(client)
    r = _put(
        client,
        token,
        info["device_id"],
        {"app_budgets": {"RobloxPlayerBeta.exe": 60, "steam": "45", "minecraft": ""}},
    )
    assert r.status_code == 200, r.text
    p = r.json()
    p.pop("realtime_sent", None)
    assert p["app_budgets"] == {"robloxplayerbeta": 60, "steam": 45}  # chuẩn hóa, bỏ mục trống
    ok, why = verify_policy(p, device_key(info["device_id"]))
    assert ok, why
    assert not verify_policy({**p, "app_budgets": {"robloxplayerbeta": 600}}, device_key(info["device_id"]))[
        0
    ]


def test_app_budgets_invalid_rejected(client, temp_db):
    info = _setup(temp_db[1])
    token = _admin_token(client)
    too_many = {f"game{i}": 10 for i in range(51)}
    for body in (
        {"app_budgets": {"steam": 1441}},
        {"app_budgets": {"steam": -1}},
        {"app_budgets": {"steam": "mot gio"}},
        {"app_budgets": {"youtube.com": 30}},  # tên miền ở ô ứng dụng
        {"app_budgets": ["steam"]},
        {"app_budgets": too_many},
    ):
        r = _put(client, token, info["device_id"], body)
        assert r.status_code == 400, (body, r.status_code, r.text)


def test_app_budgets_audit_old_new(client, temp_db):
    from server.db.models import AuditLog

    info = _setup(temp_db[1])
    token = _admin_token(client)
    assert _put(client, token, info["device_id"], {"app_budgets": {"steam": 60}}).status_code == 200
    r = _put(client, token, info["device_id"], {"app_budgets": {"steam": 30}})
    assert r.status_code == 200
    v = r.json()["policy_version"]
    # Gửi lại y hệt (khác chữ hoa/.exe) → không đổi gì, không tăng phiên bản
    r = _put(client, token, info["device_id"], {"app_budgets": {"Steam.exe": 30}})
    assert r.status_code == 200 and r.json()["policy_version"] == v
    db = temp_db[0]()
    try:
        rows = db.query(AuditLog).filter(AuditLog.action == "update_policy").order_by(AuditLog.id).all()
        changes = [(x.details or {}).get("changes") for x in rows]
    finally:
        db.close()
    last = [c for c in changes if c and "app_budgets" in c][-1]
    assert last["app_budgets"] == {"old": {"steam": 60}, "new": {"steam": 30}}
