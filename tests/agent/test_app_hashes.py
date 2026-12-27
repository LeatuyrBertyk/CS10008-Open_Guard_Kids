"""Test F2 (BẮT BUỘC): nhận diện app qua SHA-256 của tệp thực thi.

Tiêu chí spec: "Đổi tên notepad.exe thành game.exe vẫn bị nhận diện đúng"
=> chặn dựa trên mã băm nội dung tệp, không chỉ tên tiến trình.
"""

import hashlib
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.app_hashes import ExecutableHashCache, sha256_file


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def test_sha256_file_correct(tmp_path):
    """Băm đúng nội dung tệp (không phụ thuộc tên tệp)."""
    p = tmp_path / "notepad.exe"
    p.write_bytes(b"WINNT-EXE-CONTENT")
    assert sha256_file(str(p)) == _sha(b"WINNT-EXE-CONTENT")


def test_sha256_file_missing_returns_none(tmp_path):
    assert sha256_file(str(tmp_path / "nope.exe")) is None


def test_hash_cache_reuses_when_unchanged(tmp_path):
    p = tmp_path / "game.exe"
    p.write_bytes(b"GAME-BINARY")
    digest = _sha(b"GAME-BINARY")

    cache = ExecutableHashCache()
    # Lần 1: băm (chưa có trong cache)
    assert cache.get_or_compute(str(p)) == digest
    # Lần 2: dùng cache (giá trị như nhau)
    assert cache.get_or_compute(str(p)) == digest


def test_hash_cache_recomputes_after_content_change(tmp_path):
    p = tmp_path / "game.exe"
    p.write_bytes(b"V1")
    cache = ExecutableHashCache()
    assert cache.get_or_compute(str(p)) == _sha(b"V1")

    # Nội dung đổi (KHÁC SIZE -> mtime/size khác chắc chắn) => băm lại
    p.write_bytes(b"V2-CHANGED-CONTENT")
    assert cache.get_or_compute(str(p)) == _sha(b"V2-CHANGED-CONTENT")


def test_renamed_file_still_matches_blocklist(tmp_path):
    """Trái tim của spec F2: đổi tên tệp nhưng nội dung (hash) giữ nguyên.

    'game.exe' (tên đổi) có cùng SHA-256 với 'notepad.exe' (tên gốc)
    -> vẫn bị nhận diện là app bị cấm.
    """
    from agent.app_controller import AppController
    from agent.client import ServerClient
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    # Tạo 2 tệp CÙNG nội dung, KHÁC tên (mô phỏng đổi tên)
    original = tmp_path / "notepad.exe"
    original.write_bytes(b"NOTEPAD-REAL-BINARY")
    renamed = tmp_path / "game.exe"
    renamed.write_bytes(b"NOTEPAD-REAL-BINARY")  # cùng nội dung -> cùng hash
    notepad_hash = _sha(b"NOTEPAD-REAL-BINARY")

    # Một tệp KHÁC (nội dung khác -> hash khác, không nằm trong blocklist)
    calc = tmp_path / "calculator.exe"
    calc.write_bytes(b"CALC-OTHER-BINARY")

    cache = LocalCache(db_path=tmp_path / "ctl.db")
    controller = AppController(EventQueue(cache, ServerClient()))
    controller.update_policy(
        blocked_apps=["notepad"],
        blocked_app_hashes={"notepad": notepad_hash},
    )

    # 'game.exe' (tên đổi) trỏ tới tệp có hash của notepad -> BỊ CHẶN (spec F2)
    assert controller._should_block("game", None, str(renamed)) is True
    # 'calculator' trỏ tới tệp khác (hash không nằm trong blocklist) -> không chặn
    assert controller._should_block("calculator", None, str(calc)) is False


def test_lock_blocks_non_allowlist_regardless_of_hash(tmp_path):
    """Khi máy bị khóa, mọi app không allowlist bị chặn (hash không quan trọng)."""
    from agent.app_controller import AppController
    from agent.client import ServerClient
    from agent.events import EventQueue
    from agent.local_cache import LocalCache

    cache = LocalCache(db_path=tmp_path / "ctl2.db")
    controller = AppController(EventQueue(cache, ServerClient()))
    controller.update_policy([], {})
    controller.set_locked(True)

    assert controller._should_block("anything", None, None) is True
    # allowlist vẫn được miễn (NT6: khẩn cấp)
    from shared.allowlist import ALLOWED_PROCESSES

    if ALLOWED_PROCESSES:
        allowed = next(iter(ALLOWED_PROCESSES))
        assert controller._should_block(allowed, None, None) is False
