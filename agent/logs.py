"""Nhật ký của agent: tệp xoay vòng (không lớn mãi), có ngày, xóa được cùng dữ liệu.

agent.log có tên trang và ứng dụng con đã dùng ("CHẶN: …", "Dừng ứng dụng: …") nên
lệnh "Xóa toàn bộ dữ liệu của con" phải xóa cả tệp này (spec F3).
"""

import logging
import re
from datetime import datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional

MAX_BYTES = 2_000_000
BACKUP_COUNT = 3
LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
DATE_FORMAT = "%Y-%m-%d %H:%M:%S"
_STAMP = re.compile(r"\d{4}-\d\d-\d\d \d\d:\d\d:\d\d")


def file_handler(path) -> RotatingFileHandler:
    return RotatingFileHandler(path, maxBytes=MAX_BYTES, backupCount=BACKUP_COUNT, encoding="utf-8")


def _recent_part(text: str, limit: str) -> str:
    """Bỏ phần đầu nhật ký cũ hơn `limit`. Dòng không có ngày (traceback) đi theo dòng trên nó."""
    stale, pos = False, 0
    for line in text.splitlines(keepends=True):
        if _STAMP.match(line):
            if line[:19] >= limit:
                return text[pos:] if stale else text
            stale = True
        pos += len(line)
    return "" if stale else text


def purge_before(cutoff: datetime, logger: Optional[logging.Logger] = None) -> None:
    """F3: nhật ký cũng chỉ giữ trong thời hạn lưu trữ, không chỉ giới hạn dung lượng."""
    limit = cutoff.strftime(DATE_FORMAT)
    for h in list((logger or logging.getLogger()).handlers):
        if not isinstance(h, RotatingFileHandler):
            continue
        h.acquire()
        try:
            for i in range(1, h.backupCount + 1):
                old = Path(f"{h.baseFilename}.{i}")
                if old.exists():
                    text = old.read_text(encoding="utf-8", errors="replace")
                    kept = _recent_part(text, limit)
                    if not kept:
                        old.unlink()
                    elif kept != text:
                        old.write_text(kept, encoding="utf-8")
            if h.stream is not None:
                h.flush()
                text = Path(h.baseFilename).read_text(encoding="utf-8", errors="replace")
                kept = _recent_part(text, limit)
                if kept != text:  # tệp đang mở: ghi lại qua chính handler
                    h.stream.seek(0)
                    h.stream.truncate()
                    h.stream.write(kept)
                    h.flush()
        except OSError:
            pass
        finally:
            h.release()


def clear_log_files(logger: Optional[logging.Logger] = None) -> None:
    """Làm rỗng tệp đang ghi (Windows không cho xóa tệp đang mở) và xóa các bản cũ."""
    for h in list((logger or logging.getLogger()).handlers):
        if not isinstance(h, RotatingFileHandler):
            continue
        h.acquire()
        try:
            if h.stream is not None:
                h.stream.seek(0)
                h.stream.truncate()
            for i in range(1, h.backupCount + 1):
                Path(f"{h.baseFilename}.{i}").unlink(missing_ok=True)
        except OSError:
            pass
        finally:
            h.release()
