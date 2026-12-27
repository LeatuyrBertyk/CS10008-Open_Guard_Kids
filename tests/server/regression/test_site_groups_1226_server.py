"""Ngày 26/12, phần server: bố mẹ tự xếp trang vào nhóm (`domain_categories`) và chỗ tra nhóm."""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

from server.db.models import AuditLog
from tests.server.regression.test_bughunt_2412_server import Family

ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture
def fam(client, temp_db):
    return Family(client, temp_db[0])


def test_groups_are_cleaned_saved_and_sent_signed_to_the_child(fam):
    from shared.policy_integrity import device_key, verify_policy

    before = fam.policy()["policy_version"]
    assert fam.policy()["domain_categories"] == {}
    r = fam.put(domain_categories={"https://www.Slither.io/play": "games", "vnexpress.net": "education"})
    assert r.status_code == 200, r.text
    assert r.json()["domain_categories"] == {"slither.io": "games", "vnexpress.net": "education"}
    got = fam.policy()
    assert got["domain_categories"] == r.json()["domain_categories"]
    assert got["policy_version"] == before + 1
    key = device_key(fam.device)
    assert verify_policy(got, key)[0]
    assert not verify_policy({**got, "domain_categories": {}}, key)[0]
    s = fam.session()
    log = s.query(AuditLog).filter(AuditLog.action == "update_policy").order_by(AuditLog.id.desc()).first()
    details = log.details if isinstance(log.details, dict) else json.loads(log.details)
    s.close()
    assert details["changes"]["domain_categories"]["old"] == {}
    # Lưu lại y như cũ: không tính là thay đổi. Không gửi trường này: giữ nguyên. Gửi {}: xóa
    fam.put(domain_categories=got["domain_categories"])
    fam.put(blocked_domains=[])
    assert fam.policy()["policy_version"] == before + 1
    assert fam.policy()["domain_categories"] == got["domain_categories"]
    assert fam.put(domain_categories={}).json()["domain_categories"] == {}


@pytest.mark.parametrize(
    "bad, says",
    [
        ({"youtube": "games"}, "không phải tên miền"),
        ({"youtube.com": "phim"}, "nhóm nội dung không tồn tại"),
        ({"youtube.com": ["games"]}, "nhóm nội dung không tồn tại"),
        ({" ": "games"}, "trống tên miền"),
        ({"youtube.com": "games", "www.youtube.com": "social"}, "hai nhóm khác nhau"),
        (["youtube.com"], "domain_categories phải là"),
        ({f"a{i}.com": "games" for i in range(201)}, "tối đa 200 trang"),
    ],
)
def test_wrong_groups_are_refused_and_nothing_changes(fam, bad, says):
    fam.put(domain_categories={"slither.io": "games"})
    r = fam.put(domain_categories=bad, max_minutes_per_day=1)
    assert r.status_code == 400 and says in r.json()["detail"]
    assert fam.policy()["domain_categories"] == {"slither.io": "games"}
    assert fam.policy()["weekday_max_minutes"] == 120


def test_lookup_needs_login_and_answers_from_the_table(fam):
    def ask(domain, h=fam.h):
        return fam.client.get("/api/policies/site-group", params={"domain": domain}, headers=h)

    assert ask("https://www.roblox.com/games").json() == {
        "domain": "roblox.com",
        "category": "games",
        "always_open": False,
    }
    assert ask("thcs-abc.edu.vn").json()["always_open"] is True
    assert ask("slither.io").json()["category"] == "unclassified"
    assert ask("khongphuhop-sim-01.example").json()["category"] == "inappropriate"
    assert ask("youtube").status_code == 400

    groups = fam.client.get("/api/policies/site-groups", headers=fam.h).json()["groups"]
    assert [g["key"] for g in groups][:2] == ["education", "entertainment"] and len(groups) == 6
    assert not any(".example" in d for g in groups if g["key"] == "inappropriate" for d in g["domains"])

    fam.client.cookies.clear()
    assert ask("roblox.com", h={}).status_code == 401
    assert fam.client.get("/api/policies/site-groups").status_code == 401


def test_old_database_gets_the_new_column(fam):
    """Luật của bản trước (cột trống) đọc ra {} và sửa được."""
    from server.db.models import Policy

    s = fam.session()
    s.query(Policy).update({Policy.domain_categories: None})
    s.commit()
    s.close()
    assert fam.policy()["domain_categories"] == {}
    assert fam.put(domain_categories={"slither.io": "games"}).status_code == 200


@pytest.mark.skipif(not shutil.which("node"), reason="cần Node.js")
def test_page_answer_matches_the_filter_on_the_child_machine(tmp_path, monkeypatch):
    """Trang Sửa luật tự tính câu trả lời (luật chưa lưu): phải khớp bộ lọc thật của máy con."""
    pytest.importorskip("dnslib")
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent.dns_proxy import FilteringResolver
    from shared.allowlist import is_domain_allowed
    from shared.classification import classify_domain
    from shared.domains import school_host

    p = {
        "blocked_domains": ["tiki.vn", "olm.vn"],
        "allowed_domains": ["facebook.com", "tiki.vn"],
        "blocked_categories": ["social", "games"],
        "domain_categories": {
            "slither.io": "games",
            "youtube.com": "social",
            "kids.youtube.com": "education",
        },
        "school_url": "https://www.azota.vn/lop",
    }
    sites = (
        "slither.io eu.slither.io youtube.com kids.youtube.com m.youtube.com roblox.com facebook.com zalo.me"
    )
    sites = (sites + " tiki.vn olm.vn azota.vn abc.azota.vn thcs-a.edu.vn google.com xslither.io").split()
    r = FilteringResolver(None, upstream_host="127.0.0.1")
    r.update_policy(
        p["blocked_domains"],
        p["allowed_domains"],
        blocked_categories=p["blocked_categories"],
        domain_categories=p["domain_categories"],
        school_domains=[school_host(p["school_url"])],
    )
    infos = [
        {"domain": d, "category": classify_domain(d), "always_open": is_domain_allowed(d)} for d in sites
    ]
    app = (ROOT / "server/static/app.js").read_text("utf-8")
    script = tmp_path / "t.js"
    script.write_text(
        re.search(r"^const OGK = \{.*?^\};", app, re.S | re.M).group(0)
        + f"\nconst p = {json.dumps(p)}, infos = {json.dumps(infos)};\n"
        + "console.log(JSON.stringify(infos.map(i => { const s = OGK.siteStatus(i, p); return [i.domain, s.cat, s.blocked]; })));",
        encoding="utf-8",
    )
    out = subprocess.run(["node", str(script)], capture_output=True, encoding="utf-8", timeout=30)
    want = [[d, r.site_info(d)["category"], r.site_info(d)["blocked"]] for d in sites]
    assert json.loads(out.stdout or "null") == want, out.stderr
    assert [w[2] for w in want].count(True) == 7
