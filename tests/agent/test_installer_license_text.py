"""Bộ cài: tệp điều kiện sử dụng (DIEU_KHOAN.txt) phải đúng CRLF.

Lỗi cũ: thay "\\n" → "\\r\\n" rồi write_text ở chế độ văn bản → trên Windows thành
"\\r\\r\\n", ô điều khoản của Inno Setup hiện các dòng dính liền nhau.
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_license_file_has_clean_crlf(tmp_path):
    spec = importlib.util.spec_from_file_location("prepare_build", ROOT / "packaging" / "prepare_build.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    out = tmp_path / "DIEU_KHOAN.txt"
    mod.make_license(out)
    raw = out.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # BOM: Inno Setup đọc đúng tiếng Việt
    assert b"\r\r" not in raw
    assert raw.count(b"\n") == raw.count(b"\r\n") > 10
    text = raw.decode("utf-8-sig")
    assert "ĐIỀU KIỆN SỬ DỤNG" in text and "Trước khi cài:" in text
