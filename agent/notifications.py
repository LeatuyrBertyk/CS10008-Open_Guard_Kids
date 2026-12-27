"""Thông báo cho trẻ (NT4: mọi lần chặn đều nói rõ LÝ DO và AI đặt luật).

Ghi vào tệp JSONL trong thư mục dữ liệu agent; Tray UI đọc qua LocalServer
(/notifications) và hiện popup. Giữ tối đa 100 dòng; cùng một đối tượng
bị chặn liên tục chỉ ghi 1 lần mỗi 30 giây.
"""

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import List, Optional

_lock = threading.Lock()
_last: dict = {}
MAX_LINES = 100
DEDUP_SECONDS = 30


def local_time_text(iso: Optional[str]) -> str:
    """Giờ server (UTC, ISO) → giờ trên máy của con, dạng '00:40 02/12/2026'."""
    from datetime import timezone

    if not iso:
        return ""
    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(iso)[:16].replace("T", " ")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%H:%M %d/%m/%Y")


def _path() -> Path:
    from agent.config import data_dir

    return data_dir() / "block_notifications.jsonl"


def _read(path: Path) -> List[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def _write(path: Path, items: List[dict]) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        "".join(json.dumps(i, ensure_ascii=False) + "\n" for i in items[-MAX_LINES:]), encoding="utf-8"
    )
    tmp.replace(path)


def add(
    kind: str,
    subject: str,
    reason: str,
    rule_owner: Optional[str] = None,
    rule_updated_at: Optional[str] = None,
    locked: bool = False,
    title: Optional[str] = None,
    budget_app: Optional[str] = None,
    budget_category: Optional[str] = None,
) -> Optional[dict]:
    key = (kind, subject)
    now = time.monotonic()
    with _lock:
        if key in _last and now - _last[key] < DEDUP_SECONDS:
            return None
        _last[key] = now
        if rule_owner:
            who = f"Luật do phụ huynh '{rule_owner}' đặt"
            if rule_updated_at:
                who += f" (cập nhật lúc {local_time_text(rule_updated_at)})"
        else:
            who = "Luật do bố mẹ đặt"
        entry = {
            "id": int(time.time() * 1000),
            "type": kind,
            "subject": subject,
            "app_name": subject,  # tương thích bản cũ
            "title": title or ("Ứng dụng đã bị dừng" if kind == "app_blocked" else "Trang web bị chặn"),
            "reason": reason,
            "who": who,
            "locked": bool(locked),
            # đóng vì HẾT GIỜ RIÊNG của ứng dụng / của nhóm → khay mời "Xin thêm giờ cho …"
            "budget_app": budget_app or None,
            "budget_category": budget_category or None,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "read": False,
        }
        path = _path()
        items = _read(path)
        items.append(entry)
        _write(path, items)
        return entry


def list_recent(limit: int = 20) -> List[dict]:
    with _lock:
        return _read(_path())[-limit:]


def mark_read(ids: Optional[List[int]] = None) -> int:
    with _lock:
        path = _path()
        items = _read(path)
        n = 0
        for i in items:
            if not i.get("read") and (ids is None or i.get("id") in ids):
                i["read"] = True
                n += 1
        if n:
            _write(path, items)
        return n


def purge_before(cutoff: datetime) -> int:
    """F3: bỏ thông báo cũ hơn thời hạn lưu trữ. Trả số thông báo đã bỏ."""
    limit = cutoff.isoformat(timespec="seconds")
    with _lock:
        path = _path()
        items = _read(path)
        keep = [i for i in items if str(i.get("timestamp") or "") >= limit]
        if len(keep) != len(items):
            _write(path, keep)
        return len(items) - len(keep)


def clear() -> None:
    with _lock:
        try:
            _path().unlink()
        except FileNotFoundError:
            pass
        _last.clear()
