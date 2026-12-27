"""Hồi quy các lỗi tìm thấy ở kiểm thử vòng 5 (03/12/2026): S1, N2, U1, D1."""

from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

from tests.server.regression.test_bugfix_regressions import _setup_child_device

ROOT = Path(__file__).resolve().parent.parent.parent.parent


# ==========================================
# S1: cookie phiên luôn Secure (HTTPS và loopback)
# ==========================================
def _req(url: str):
    from starlette.datastructures import URL

    return SimpleNamespace(url=URL(url))


def test_cookie_secure_for_https_and_loopback():
    from server.auth import cookie_secure_for

    assert cookie_secure_for(_req("https://192.168.1.5:8000/api/auth/login"))
    assert cookie_secure_for(_req("http://127.0.0.1:8765/api/auth/login"))
    assert cookie_secure_for(_req("http://localhost:8765/api/auth/login"))
    assert cookie_secure_for(_req("http://[::1]:8765/api/auth/login"))
    # HTTP thường qua mạng (chỉ chế độ dev): không Secure, nếu không trình duyệt bỏ cookie
    assert not cookie_secure_for(_req("http://192.168.1.5:8000/api/auth/login"))


# ==========================================
# N2: yêu cầu bố mẹ chưa trả lời kịp → hết hạn, con thấy phản hồi
# ==========================================
def _make_requests(client, temp_db):
    from server.db.models import Request as RequestModel

    h, cid, did, dh = _setup_child_device(client, temp_db)
    ids = {}
    for kind, body in (
        ("extra_time", {"request_type": "extra_time", "reason": "Làm nốt bài", "extra_minutes": 15}),
        (
            "report",
            {"request_type": "report_false_block", "reason": "Cô giao", "context": {"domain": "quizizz.com"}},
        ),
    ):
        r = client.post("/api/requests", json=body, headers=dh)
        assert r.status_code == 200, r.text
        ids[kind] = r.json()["id"]
    return h, ids, temp_db[0], RequestModel


def _age(Session, RequestModel, rid, delta):
    db = Session()
    try:
        req = db.get(RequestModel, rid)
        req.created_at = datetime.utcnow() - delta
        db.commit()
    finally:
        db.close()


def test_extra_time_from_yesterday_expires_with_reply(client, temp_db):
    h, ids, Session, RequestModel = _make_requests(client, temp_db)
    _age(Session, RequestModel, ids["extra_time"], timedelta(days=1, hours=1))
    _age(Session, RequestModel, ids["report"], timedelta(days=1, hours=1))

    items = {r["id"]: r for r in client.get("/api/requests?status=all", headers=h).json()["items"]}
    exp = items[ids["extra_time"]]
    assert exp["status"] == "expired" and "chưa trả lời kịp" in exp["parent_response"]
    # báo chặn nhầm vẫn còn ý nghĩa vài ngày → còn chờ
    assert items[ids["report"]]["status"] == "pending"
    pending = client.get("/api/requests", headers=h).json()["items"]
    assert [r["id"] for r in pending] == [ids["report"]]

    r = client.post(
        f"/api/requests/{ids['extra_time']}/respond",
        json={"approved": True, "response_message": "ok"},
        headers=h,
    )
    assert r.status_code == 400 and "hết hạn" in r.json()["detail"]


def test_report_expires_after_seven_days(client, temp_db):
    h, ids, Session, RequestModel = _make_requests(client, temp_db)
    _age(Session, RequestModel, ids["report"], timedelta(days=8))
    items = {r["id"]: r for r in client.get("/api/requests?status=all", headers=h).json()["items"]}
    assert items[ids["report"]]["status"] == "expired"
    assert items[ids["extra_time"]]["status"] == "pending"  # gửi hôm nay


def test_today_request_still_answerable(client, temp_db):
    h, ids, _S, _M = _make_requests(client, temp_db)
    r = client.post(
        f"/api/requests/{ids['extra_time']}/respond",
        json={"approved": True, "response_message": "Ừ", "grant_minutes": 15},
        headers=h,
    )
    assert r.status_code == 200, r.text


def test_expired_badges_in_templates():
    for name in ("requests.html", "child_detail.html", "child_view.html"):
        assert "expired" in (ROOT / "server" / "templates" / name).read_text(encoding="utf-8"), name


# ==========================================
# U1: máy chưa kết nối lần nào không hiện "lần cuối: ?"
# ==========================================
def test_never_connected_device_label():
    html = (ROOT / "server" / "templates" / "dashboard.html").read_text(encoding="utf-8")
    assert "chưa kết nối" in html and "lần cuối: ${OGK.formatDate(d.last_seen)}</span>" not in html


# ==========================================
# D1: bộ dữ liệu F2 theo nhóm của phụ lục đề bài
# ==========================================
def test_f2_dataset_follows_appendix():
    import importlib.util

    data = ROOT / "docs" / "testdata"

    def load(n):
        return [
            x.strip()
            for x in (data / n).read_text(encoding="utf-8").splitlines()
            if x.strip() and x[0] != "#"
        ]

    block = load("f2_should_block.txt")
    assert len(block) == 50 and len(load("f2_education.txt")) == 20
    assert len(load("f2_entertainment.txt")) == 10 and len(load("f2_games.txt")) == 7
    from shared.classification import is_doh_endpoint

    assert sum(is_doh_endpoint(d) for d in block) >= 5
    sims = [d for d in block if d.endswith(".example")]
    assert len(sims) >= 10 and all(d.startswith("khongphuhop-sim-") for d in sims)  # tên trung tính

    spec = importlib.util.spec_from_file_location("eval_f2", ROOT / "scripts" / "eval_f2.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    res = mod.evaluate()
    assert res["block_rate"] >= 0.95 and not res["false_positives"]
    assert not res["ent_blocked"] and not res["games_wrong"]
