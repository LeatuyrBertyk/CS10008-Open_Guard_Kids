"""NT2 + F3: yêu cầu 'chặn nhầm' không được lưu URL đầy đủ hay đường dẫn tệp.

Lỗi tìm thấy khi chạy kế hoạch test (docs/TEST_PLAN.md, NT2-b/F3-2): ngữ cảnh
`domain` được lưu nguyên văn (kể cả path + query) và lọt vào `subject` của sự
kiện `unlock_request`.
"""

from server.db.models import Event
from server.db.models import Request as RequestModel
from shared.domains import normalize_domain, registrable_domain
from tests.server.test_f2_app_hashes import _setup


def test_false_block_context_is_reduced_to_domain(client, temp_db):
    info = _setup(temp_db[1])
    device = {"Authorization": f"Bearer {info['token']}"}
    r = client.post(
        "/api/requests",
        headers=device,
        json={
            "request_type": "report_false_block",
            "reason": "Trang học bị chặn nhầm",
            "context": {
                "domain": "https://www.lop5.bbc.co.uk/bai-hoc/12?token=BI_MAT#x",
                "app": r"C:\Users\BeBin\Downloads\game.exe",
                "keystrokes": "abc",
            },
        },
    )
    assert r.status_code == 200, r.text

    db = temp_db[0]()
    try:
        req = db.query(RequestModel).one()
        assert req.context == {"domain": "lop5.bbc.co.uk", "app": "game.exe"}
        ev = db.query(Event).filter(Event.type == "unlock_request").one()
        assert ev.subject == "bbc.co.uk"
    finally:
        db.close()


def test_normalize_domain_strips_url_parts():
    assert normalize_domain("https://user:pw@WWW.Example.com:8443/a?b=c#d") == "example.com"
    assert normalize_domain("example.com?x=1") == "example.com"
    assert normalize_domain("example.com#frag") == "example.com"
    assert registrable_domain("http://a.b.vnexpress.net/x") == "vnexpress.net"
