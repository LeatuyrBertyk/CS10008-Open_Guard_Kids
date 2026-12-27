"""Trang web của trường trên màn hình khóa (02/12/2026).

Bố mẹ nhập địa chỉ trang trường ở trang luật (`policies.school_url`, AES-GCM).
Màn khóa có nút "Mở trang web của trường"; tên miền đó được bộ lọc DNS cho qua
cả khi máy khóa (NT6), kể cả trường không dùng .edu.vn (vd azota.vn).
"""

import pytest

from agent.dns_proxy import ALLOW, BLOCK, FilteringResolver
from shared import policy_integrity
from shared.domains import clean_school_url, school_host
from tests.server.regression.test_bugfix_regressions import _setup_child_device


# ==========================================
# Chuẩn hóa địa chỉ (shared/domains.py)
# ==========================================
@pytest.mark.parametrize(
    "raw,want",
    [
        ("thcs-abc.hcm.edu.vn", "https://thcs-abc.hcm.edu.vn"),
        ("  https://Azota.VN/lop/6a  ", "https://azota.vn/lop/6a"),
        ("http://truong.edu.vn:8080/", "http://truong.edu.vn:8080/"),
        ("", ""),
        ("   ", ""),
        (None, ""),
    ],
)
def test_clean_school_url_ok(raw, want):
    assert clean_school_url(raw) == want


@pytest.mark.parametrize(
    "raw",
    [
        "javascript:alert(1)",
        "ftp://truong.edu.vn",
        "file:///C:/Windows/System32/cmd.exe",
        "--load-extension=C:\\x",
        "http://1.2.3.4",
        "http://[::1]/",
        "abc",
        "https://u:p@truong.edu.vn",
        "https://truong edu.vn",
        "https://-abc.vn",
        "https://" + "a" * 300 + ".vn",
    ],
)
def test_clean_school_url_rejects(raw):
    with pytest.raises(ValueError):
        clean_school_url(raw)


def test_school_host():
    assert school_host("https://www.azota.vn/abc?x=1") == "azota.vn"
    assert school_host("thcs-abc.hcm.edu.vn") == "thcs-abc.hcm.edu.vn"
    assert school_host("javascript:alert(1)") == ""
    assert school_host(None) == ""


# ==========================================
# Server: lưu, ký, nhật ký, mã hóa
# ==========================================
def test_school_url_saved_signed_audited_and_encrypted(client, temp_db):
    from sqlalchemy import text

    h, _cid, did, _ = _setup_child_device(client, temp_db)
    v0 = client.get(f"/api/devices/{did}/policy").json()["policy_version"]

    r = client.put(f"/api/policies/{did}", json={"school_url": "www.thcs-abc.hcm.edu.vn/tkb"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["school_url"] == "https://www.thcs-abc.hcm.edu.vn/tkb"
    assert r.json()["policy_version"] == v0 + 1

    p = client.get(f"/api/devices/{did}/policy").json()
    assert p["school_url"] == "https://www.thcs-abc.hcm.edu.vn/tkb"
    assert policy_integrity.verify_policy(p)[0]  # nằm trong phần được ký (F4)

    audit = client.get("/api/audit", headers=h).json()
    items = audit if isinstance(audit, list) else audit.get("items", audit.get("logs", []))
    changes = [i["details"]["changes"] for i in items if i.get("action") == "update_policy"]
    assert changes and changes[0]["school_url"] == {"old": None, "new": "https://www.thcs-abc.hcm.edu.vn/tkb"}

    with temp_db[1].connect() as conn:
        raw = conn.execute(text("SELECT school_url FROM policies WHERE device_id=:d"), {"d": did}).scalar()
    assert raw.startswith("enc:v1:") and "thcs-abc" not in raw  # cho biết con học trường nào → AES-GCM

    # Lưu lại cùng giá trị: không tăng phiên bản; chuỗi rỗng = xóa
    v1 = p["policy_version"]
    r = client.put(
        f"/api/policies/{did}", json={"school_url": "https://www.thcs-abc.hcm.edu.vn/tkb"}, headers=h
    )
    assert r.json()["policy_version"] == v1
    r = client.put(f"/api/policies/{did}", json={"school_url": ""}, headers=h)
    assert r.status_code == 200 and r.json()["school_url"] is None
    assert r.json()["policy_version"] == v1 + 1


@pytest.mark.parametrize("bad", ["javascript:alert(1)", "--load-extension=x", "http://1.2.3.4", "abc"])
def test_school_url_invalid_rejected_400(client, temp_db, bad):
    h, _cid, did, _ = _setup_child_device(client, temp_db)
    r = client.put(f"/api/policies/{did}", json={"school_url": bad}, headers=h)
    assert r.status_code == 400
    assert "trang web của trường" in r.json()["detail"]
    assert client.get(f"/api/devices/{did}/policy").json()["school_url"] is None


# ==========================================
# Agent: DNS cho qua tên miền trường lúc khóa
# ==========================================
def test_school_domain_resolves_while_locked():
    r = FilteringResolver(None, upstream_host="127.0.0.1")
    r.update_policy(blocked_domains=[], school_domains=[school_host("https://www.azota.vn/lop")])
    r.set_locked(True, "Máy đang bị khóa")
    assert r.decide("azota.vn")[0] == ALLOW
    assert r.decide("cdn.azota.vn")[0] == ALLOW
    assert r.decide("youtube.com")[0] == BLOCK
    assert r.decide("notazota.vn")[0] == BLOCK


def test_service_passes_school_domain_to_dns():
    """AgentCore._apply_policy gửi trang trường riêng: chỉ nó được mở lúc khóa (M11, 26/12)."""
    from unittest.mock import MagicMock

    from agent.service import AgentCore

    calls = {}

    class FakeDNS:
        def update_policy(self, blocked, allowed, **k):
            calls.update(k, allowed=allowed)

    core = object.__new__(AgentCore)
    core.agent_config = MagicMock()
    core.agent_config.get_policy_key.return_value = "khoa-thu"
    core.agent_config.get.return_value = None
    core.cache = MagicMock()
    core.cache.get_state.return_value = None
    core.screentime = MagicMock()
    core.app_controller = MagicMock()
    core.logger = MagicMock()
    core.dns_proxy = FakeDNS()
    core._sync_lock = lambda: None

    base = {
        "device_id": 1,
        "policy_version": 2,
        "allowed_domains": ["khanacademy.org"],
        "blocked_domains": [],
    }
    signed = policy_integrity.sign_policy({**base, "school_url": "https://www.olm.vn/lop-6"}, key="khoa-thu")
    assert core._apply_policy(signed) is True
    assert calls["allowed"] == ["khanacademy.org"]
    assert calls["school_domains"] == ["olm.vn"]

    # Không cài trang trường
    assert core._apply_policy(policy_integrity.sign_policy({**base, "school_url": None}, key="khoa-thu"))
    assert calls["allowed"] == ["khanacademy.org"]
    assert calls["school_domains"] == []


# ==========================================
# Trình duyệt khẩn cấp: không nhận tham số dòng lệnh giả làm địa chỉ
# ==========================================
def test_emergency_browser_only_http_urls(monkeypatch, tmp_path):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import tray_ui
    from shared import allowlist

    edge = tmp_path / "Microsoft" / "Edge"
    edge.mkdir(parents=True)
    (edge / "msedge.exe").write_bytes(b"")
    monkeypatch.setattr(allowlist, "trusted_browser_dirs", lambda: [str(edge)])
    launched = []
    import subprocess

    monkeypatch.setattr(subprocess, "Popen", lambda args, **k: launched.append(args))

    for bad in ("--load-extension=C:\\x", "file:///C:/Windows", "javascript:alert(1)"):
        assert tray_ui.launch_emergency_browser(bad) is False
    assert launched == []
    assert tray_ui.launch_emergency_browser("https://azota.vn") is True
    assert tray_ui.launch_emergency_browser("about:blank") is True
    assert tray_ui.launch_emergency_browser(None) is True
    assert [a[1:] for a in launched] == [["https://azota.vn"], ["about:blank"], []]
