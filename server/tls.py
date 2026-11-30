"""TLS cho server (spec F5: kênh truyền TLS 1.2+).

uvicorn.run() KHÔNG có tham số `ssl_minimum_version` (truyền vào sẽ làm
server crash khi khởi động). Ép TLS 1.2+ bằng cách sửa SSLContext mà uvicorn
tạo ra:
- uvicorn >= 0.30: tham số `ssl_context_factory` (hàm ở module riêng này để
  tiến trình con của chế độ --reload import lại được);
- uvicorn cũ hơn: vá `uvicorn.config.create_ssl_context` trong tiến trình
  hiện tại (khi đó phải tắt reload).
"""

import inspect
import ssl

MIN_TLS = ssl.TLSVersion.TLSv1_2
CIPHERS = "TLSv1.2:!eNULL:!aNULL"


def harden(ctx: ssl.SSLContext) -> ssl.SSLContext:
    if ctx.minimum_version < MIN_TLS:
        ctx.minimum_version = MIN_TLS
    return ctx


def tls12_context_factory(config, default_factory) -> ssl.SSLContext:
    """Dùng cho uvicorn `ssl_context_factory`."""
    return harden(default_factory())


def uvicorn_ssl_kwargs(certfile: str, keyfile: str) -> tuple[dict, bool]:
    """(kwargs cho uvicorn.run, reload_allowed)."""
    import uvicorn

    kwargs = {"ssl_certfile": certfile, "ssl_keyfile": keyfile, "ssl_ciphers": CIPHERS}
    if "ssl_context_factory" in inspect.signature(uvicorn.run).parameters:
        kwargs["ssl_context_factory"] = tls12_context_factory
        return kwargs, True
    import uvicorn.config as uc

    original = uc.create_ssl_context

    def patched(*args, **kw):
        return harden(original(*args, **kw))

    uc.create_ssl_context = patched
    return kwargs, False  # bản vá chỉ có hiệu lực trong tiến trình này


def transport_problem() -> "str | None":
    """Spec F5: kênh truyền phải là TLS 1.2+. Ở chế độ production, chạy HTTP
    trần là lỗi cấu hình — trừ khi TLS do thành phần khác đảm nhận
    (OGK_TLS_EXTERNAL=true: reverse proxy / uvicorn --ssl-*) hoặc người vận
    hành chủ động chấp nhận rủi ro trong phòng lab (OGK_ALLOW_INSECURE_HTTP=true).
    """
    import os

    from server.config import USE_HTTPS, is_production

    flag = lambda k: os.environ.get(k, "").strip().lower() == "true"  # noqa: E731
    if not is_production() or USE_HTTPS or flag("OGK_TLS_EXTERNAL") or flag("OGK_ALLOW_INSECURE_HTTP"):
        return None
    return (
        "OGK_ENV=production nhưng chưa bật HTTPS (spec F5: TLS 1.2+). Bật OGK_USE_HTTPS=true "
        "(python scripts/gen_cert.py), hoặc OGK_TLS_EXTERNAL=true nếu TLS do reverse proxy đảm nhận. "
        "Chỉ trong phòng lab mới đặt OGK_ALLOW_INSECURE_HTTP=true."
    )
