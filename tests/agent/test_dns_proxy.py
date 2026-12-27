"""Test cho DNS proxy resolver logic."""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def test_blocked_domain():
    """Domain trong blacklist bị chặn."""
    from unittest.mock import MagicMock

    from agent.dns_proxy import FilteringResolver
    from agent.events import EventQueue

    mock_queue = MagicMock(spec=EventQueue)
    resolver = FilteringResolver(mock_queue)
    resolver.update_policy(blocked_domains=["facebook.com", "tiktok.com"])

    assert resolver._is_blocked("facebook.com") is True
    assert resolver._is_blocked("tiktok.com") is True
    assert resolver._is_blocked("subdomain.facebook.com") is True


def test_allowed_domain():
    """Domain trong allowlist mặc định KHÔNG bị chặn."""
    from unittest.mock import MagicMock

    from agent.dns_proxy import FilteringResolver
    from agent.events import EventQueue

    mock_queue = MagicMock(spec=EventQueue)
    resolver = FilteringResolver(mock_queue)
    resolver.update_policy(blocked_domains=["facebook.com"])

    # 111 và gov.vn được phép
    assert resolver._is_blocked("tongdai111.vn") is False
    assert resolver._is_blocked("cantho.gov.vn") is False
    assert resolver._is_blocked("school.edu.vn") is False


def test_locked_mode_blocks_everything():
    """Khi khóa máy, chỉ allowlist hoạt động."""
    from unittest.mock import MagicMock

    from agent.dns_proxy import FilteringResolver
    from agent.events import EventQueue

    mock_queue = MagicMock(spec=EventQueue)
    resolver = FilteringResolver(mock_queue)
    resolver.update_policy(blocked_domains=["facebook.com"])
    resolver.set_locked(True)

    # Mọi thứ đều bị chặn, TRỪ allowlist
    assert resolver._is_blocked("facebook.com") is True
    assert resolver._is_blocked("google.com") is True  # không có trong allowlist
    assert resolver._is_blocked("tongdai111.vn") is False  # có trong allowlist


def test_extra_allowed_domains():
    """Domain được thêm vào allowed_domains từ policy."""
    from unittest.mock import MagicMock

    from agent.dns_proxy import FilteringResolver
    from agent.events import EventQueue

    mock_queue = MagicMock(spec=EventQueue)
    resolver = FilteringResolver(mock_queue)
    resolver.update_policy(
        blocked_domains=["all-social.com"],
        allowed_domains=["wikipedia.org"],
    )

    assert resolver._is_blocked("wikipedia.org") is False
    assert resolver._is_blocked("all-social.com") is True


def test_parent_allowlist_does_not_disable_safesearch():
    """Lỗi tìm thấy theo kế hoạch test F2-6: cho phép youtube.com/google.com
    (vì nhóm Giải trí bị chặn) từng làm SafeSearch bị bỏ qua."""
    from agent.dns_proxy import SAFESEARCH, FilteringResolver
    from shared.classification import default_blocked_categories

    r = FilteringResolver(event_queue=None)
    r.update_policy(
        [], ["youtube.com", "google.com"], blocked_categories=default_blocked_categories(9), safesearch=True
    )
    for q in ("www.youtube.com", "m.youtube.com", "www.google.com", "www.bing.com", "duckduckgo.com"):
        assert r.decide(q)[0] == SAFESEARCH, q
    r.update_policy([], ["youtube.com"], safesearch=False)
    assert r.decide("www.youtube.com")[0] == "allow"
