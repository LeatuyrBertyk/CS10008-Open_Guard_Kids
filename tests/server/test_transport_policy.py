"""Spec F5 — kênh truyền TLS 1.2+: production không được chạy HTTP trần;
agent không ghép đôi qua http:// tới máy khác (trừ --allow-http cho lab)."""

import pytest

from server import tls


@pytest.fixture
def prod(monkeypatch):
    monkeypatch.setenv("OGK_ENV", "production")
    for k in ("OGK_TLS_EXTERNAL", "OGK_ALLOW_INSECURE_HTTP"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr("server.config.USE_HTTPS", False)
    return monkeypatch


def test_production_without_tls_refused(prod):
    assert tls.transport_problem()


@pytest.mark.parametrize("var", ["OGK_TLS_EXTERNAL", "OGK_ALLOW_INSECURE_HTTP"])
def test_explicit_overrides(prod, var):
    prod.setenv(var, "true")
    assert tls.transport_problem() is None


def test_https_or_dev_ok(prod):
    prod.setattr("server.config.USE_HTTPS", True)
    assert tls.transport_problem() is None
    prod.setattr("server.config.USE_HTTPS", False)
    prod.setenv("OGK_ENV", "development")
    assert tls.transport_problem() is None


def test_agent_refuses_plain_http_to_remote_server(tmp_path, monkeypatch):
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path))
    from agent import enroll

    assert enroll._insecure_remote("http://192.168.1.10:8000")
    assert not enroll._insecure_remote("http://127.0.0.1:8000")
    assert not enroll._insecure_remote("https://192.168.1.10:8443")
    assert enroll.run_enrollment("ABCDEFGH", "http://192.168.1.10:8000", None, True) == 4
