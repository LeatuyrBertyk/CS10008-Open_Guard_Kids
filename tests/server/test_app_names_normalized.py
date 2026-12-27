"""G1: ô "Ứng dụng bị chặn" và "Ứng dụng được phép" chuẩn hóa tên giống nhau
(chữ thường, bỏ .exe, bỏ trùng — như agent), và luật cũ lưu "steam.exe" không bị
tính là "thay đổi" khi phụ huynh lưu lại form."""

from tests.server.regression.test_bugfix_regressions import _setup_child_device


def test_blocked_and_allowed_apps_same_normalization(client, temp_db):
    h, _cid, did, _ = _setup_child_device(client, temp_db)
    r = client.put(
        f"/api/policies/{did}",
        json={"blocked_apps": ["Steam.EXE", "steam", " Roblox "], "allowed_apps": ["WinWord.exe", "winword"]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["blocked_apps"] == ["steam", "roblox"]
    assert r.json()["allowed_apps"] == ["winword"]


def test_legacy_exe_names_not_a_phantom_change(client, temp_db):
    from server.db.models import Policy

    h, _cid, did, _ = _setup_child_device(client, temp_db)
    db = temp_db[0]()
    try:
        pol = db.query(Policy).filter(Policy.device_id == did).one()
        pol.blocked_apps = ["steam.exe"]  # dữ liệu lưu từ bản trước G1
        db.commit()
        version = pol.version
    finally:
        db.close()

    r = client.put(f"/api/policies/{did}", json={"blocked_apps": ["steam.exe"]}, headers=h)
    assert r.status_code == 200
    assert r.json()["policy_version"] == version  # không tăng phiên bản, không ghi nhật ký giả
    assert r.json()["blocked_apps"] == ["steam"]
