"""Hồi quy: bật HTTPS không được làm server crash (uvicorn.run không có
ssl_minimum_version) và phải ép TLS >= 1.2."""

import inspect
import ssl

import uvicorn

from server import tls


def test_kwargs_accepted_by_uvicorn_run():
    kwargs, _ = tls.uvicorn_ssl_kwargs("cert.pem", "key.pem")
    params = inspect.signature(uvicorn.run).parameters
    for k in kwargs:
        assert k in params, f"uvicorn.run không nhận tham số {k}"


def test_factory_forces_tls12():
    def default_factory():
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1
        return ctx

    ctx = tls.tls12_context_factory(None, default_factory)
    assert ctx.minimum_version == ssl.TLSVersion.TLSv1_2


def test_harden_keeps_stricter_minimum():
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    assert tls.harden(ctx).minimum_version == ssl.TLSVersion.TLSv1_3
