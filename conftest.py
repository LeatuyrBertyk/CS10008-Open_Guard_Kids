"""Fixture gốc cho toàn bộ test (server + agent).

Cách ly kho khóa bí mật: mỗi test dùng thư mục .secrets tạm, không đụng
khóa thật của máy dev và không phụ thuộc thứ tự test.
"""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def _isolated_secrets(monkeypatch, tmp_path):
    monkeypatch.setenv("OGK_SECRETS_DIR", str(tmp_path / "secrets"))
    monkeypatch.setenv("OGK_AGENT_DATA_DIR", str(tmp_path / "agent_data"))
    for var in ("OGK_POLICY_SIGNING_KEY", "OGK_DATA_KEY", "OGK_JWT_SECRET"):
        monkeypatch.delenv(var, raising=False)
    from shared import secrets_store

    secrets_store.clear_cache()
    try:
        from server import crypto_fields

        crypto_fields.reset_cipher()
    except Exception:
        pass
    yield
    secrets_store.clear_cache()
