"""SQLite local cache - lưu sự kiện khi mất mạng.

Khi Agent không gọi được server (mất mạng, server down), sự kiện
được ghi vào SQLite local. Khi mạng trở lại, sẽ flush lên server.

Dùng SQLite (không phải JSON file) vì:
- Ghi nhanh, không block main thread
- An toàn khi bị tắt đột ngột
- Dễ query: lấy N sự kiện cũ nhất
"""

import json
import logging
import sqlite3
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional


def _local_now():
    from agent import clock

    return clock.local_now()


from shared.constants import (
    AGENT_LOCAL_DB,
    EVENT_FLUSH_BATCH_SIZE,
    EVENT_TYPES,
    MAX_LOCAL_EVENTS,
)

logger = logging.getLogger("ogk.agent.cache")


def default_db_path() -> Path:
    from agent.config import data_dir

    return data_dir() / Path(AGENT_LOCAL_DB).name


# Tương thích tên cũ
DB_PATH = None

# Bản cũ dùng tên loại sự kiện khác → ánh xạ sang tập đóng của spec F3
_LEGACY_TYPES = {
    "app_end": "app_stop",
    "app_blocked": "blocked_app",
    "web_visit": "domain_query",
    "web_blocked": "blocked_domain",
    "force_locked": "locked",
}


class LocalCache:
    """Cache local cho events và state."""

    def __init__(self, db_path: Optional[Path] = None):
        """Khởi tạo cache.

        Args:
            db_path: đường dẫn file .db, mặc định dùng AGENT_LOCAL_DB
        """
        self.db_path = Path(db_path) if db_path else default_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._init_db()

    def _init_db(self):
        """Tạo bảng nếu chưa có."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                cols = [r[1] for r in conn.execute("PRAGMA table_info(pending_events)")]
                if cols and "event_type" in cols:
                    self._migrate_legacy(conn)
                # Lược đồ sự kiện spec F3 (server bổ sung device_id/child_id/policy_id)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS pending_events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        type TEXT NOT NULL,
                        subject TEXT,
                        duration_sec INTEGER DEFAULT 0,
                        ts TEXT NOT NULL,
                        client_event_id TEXT,
                        sent INTEGER DEFAULT 0
                    )
                """)
                conn.execute("""
                    CREATE INDEX IF NOT EXISTS idx_pending_sent
                    ON pending_events(sent, id)
                """)
                conn.execute("""
                    CREATE TABLE IF NOT EXISTS app_state (
                        key TEXT PRIMARY KEY,
                        value TEXT
                    )
                """)
                conn.commit()
            finally:
                conn.close()

    @staticmethod
    def _migrate_legacy(conn: sqlite3.Connection) -> None:
        """Chuyển hàng đợi lược đồ cũ (event_type/app_name/domain) sang lược đồ spec."""
        rows = conn.execute(
            "SELECT event_type, app_name, domain, duration_seconds, timestamp, "
            "client_event_id FROM pending_events WHERE sent = 0"
        ).fetchall()
        conn.execute("ALTER TABLE pending_events RENAME TO pending_events_legacy")
        conn.execute("""CREATE TABLE pending_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT, type TEXT NOT NULL, subject TEXT,
            duration_sec INTEGER DEFAULT 0, ts TEXT NOT NULL, client_event_id TEXT,
            sent INTEGER DEFAULT 0)""")
        for et, app, dom, dur, ts, cid in rows:
            et = _LEGACY_TYPES.get(et, et)
            if et not in EVENT_TYPES:
                continue  # cảnh báo hệ thống cũ không thuộc lược đồ sự kiện
            conn.execute(
                "INSERT INTO pending_events (type, subject, duration_sec, ts, client_event_id) "
                "VALUES (?, ?, ?, ?, ?)",
                (et, dom or app or None, dur or 0, ts, cid),
            )
        conn.execute("DROP TABLE pending_events_legacy")

    # ==========================================
    # Events
    # ==========================================
    def save_event(
        self,
        type: str,
        ts: datetime,
        subject: Optional[str] = None,
        duration_sec: int = 0,
        client_event_id: Optional[str] = None,
    ) -> int:
        """Lưu 1 sự kiện (lược đồ spec F3) vào hàng đợi cục bộ."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                # Nếu quá nhiều event chưa gửi, xóa bớt cũ nhất
                self._cleanup_if_needed(conn)

                cur = conn.execute(
                    """INSERT INTO pending_events (type, subject, duration_sec, ts, client_event_id)
                       VALUES (?, ?, ?, ?, ?)""",
                    (type, subject, int(duration_sec or 0), ts.isoformat(), client_event_id),
                )
                conn.commit()
                return cur.lastrowid
            finally:
                conn.close()

    def get_pending_events(self, limit: int = EVENT_FLUSH_BATCH_SIZE) -> List[Dict[str, Any]]:
        """Lấy các sự kiện chưa gửi (cũ nhất trước)."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                conn.row_factory = sqlite3.Row
                rows = conn.execute(
                    """SELECT * FROM pending_events
                       WHERE sent = 0
                       ORDER BY id ASC
                       LIMIT ?""",
                    (limit,),
                ).fetchall()
                return [dict(r) for r in rows]
            finally:
                conn.close()

    def mark_sent(self, ids: List[int]):
        """Đánh dấu các event đã gửi thành công lên server."""
        if not ids:
            return
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                placeholders = ",".join("?" * len(ids))
                conn.execute(
                    f"UPDATE pending_events SET sent = 1 WHERE id IN ({placeholders})",
                    ids,
                )
                conn.commit()
            finally:
                conn.close()

    def delete_sent_events(self):
        """Xóa các event đã gửi để giảm dung lượng DB."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                conn.execute("DELETE FROM pending_events WHERE sent = 1")
                conn.commit()
            finally:
                conn.close()

    def purge_all(self) -> int:
        """Xóa TOÀN BỘ dữ liệu cục bộ (spec F3: 'Xóa toàn bộ dữ liệu').

        Xóa: mọi pending_events + toàn bộ app_state, NGOẠI TRỪ các khóa
        định danh thiết bị (device_id, my_key) — agent phải giữ lại để
        vẫn reconnect/gọi được server.

        Returns:
            Số sự kiện đã xóa.
        """
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                cur = conn.execute("DELETE FROM pending_events")
                conn.execute("DELETE FROM app_state WHERE key NOT IN ('device_id', 'my_key')")
                conn.commit()
                return int(cur.rowcount)
            finally:
                conn.close()

    def _cleanup_if_needed(self, conn: sqlite3.Connection):
        """Nếu số event chưa gửi vượt quá MAX_LOCAL_EVENTS, xóa bớt cũ nhất."""
        count = conn.execute("SELECT COUNT(*) FROM pending_events WHERE sent = 0").fetchone()[0]
        if count >= MAX_LOCAL_EVENTS:
            # Xóa 10% cũ nhất
            to_delete = MAX_LOCAL_EVENTS // 10
            conn.execute(
                """DELETE FROM pending_events WHERE id IN (
                    SELECT id FROM pending_events WHERE sent = 0 ORDER BY id ASC LIMIT ?
                )""",
                (to_delete,),
            )
            logger.warning(f"Local cache đầy, đã xóa {to_delete} event cũ nhất")

    def count_pending(self) -> int:
        """Đếm số event chưa gửi."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                return conn.execute("SELECT COUNT(*) FROM pending_events WHERE sent = 0").fetchone()[0]
            finally:
                conn.close()

    # ==========================================
    # State (key-value)
    # ==========================================
    def set_state(self, key: str, value: Any):
        """Lưu state (key-value), value sẽ được JSON serialize."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                conn.execute(
                    """INSERT OR REPLACE INTO app_state (key, value) VALUES (?, ?)""",
                    (key, json.dumps(value)),
                )
                conn.commit()
            finally:
                conn.close()

    def get_state(self, key: str, default: Any = None) -> Any:
        """Đọc state."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                row = conn.execute("SELECT value FROM app_state WHERE key = ?", (key,)).fetchone()
                if row is None:
                    return default
                return json.loads(row[0])
            except Exception:
                return default
            finally:
                conn.close()

    # ==========================================
    # Screen time
    # ==========================================
    @staticmethod
    def _today_str() -> str:
        from agent import clock  # giờ tin cậy (không theo múi giờ Windows)

        return clock.today_str()

    def _usage_state(self) -> dict:
        return self.get_state("usage_today", {"date": "", "minutes": 0}) or {"date": "", "minutes": 0}

    def _monotonic_day(self, state_date: str) -> str:
        """Ngày 'logic' không bao giờ lùi (chống chỉnh đồng hồ, spec F1).

        Lùi đồng hồ về hôm trước không reset quota về 0: nếu ngày hiện tại
        (wall-clock) sớm hơn ngày đã lưu, giữ ngày đã lưu.
        """
        today = self._today_str()
        # Chuỗi 'YYYY-MM-DD' so bằng lexicographic tương đương so ngày
        return today if today > state_date else state_date

    def get_usage_date(self) -> str:
        """Ngày (giờ máy trẻ, YYYY-MM-DD) mà bộ đếm phút hiện tại thuộc về."""
        self.get_usage_today()
        return self._usage_state().get("date") or self._today_str()

    # ==========================================
    # Hoạt động hôm nay (cho tab "Hôm nay em đã dùng gì", tính cục bộ)
    # ==========================================
    def add_app_seconds(self, app: str, seconds: float) -> None:
        if not app or seconds <= 0:
            return
        st = self._today_activity()
        st["apps"][app] = round(st["apps"].get(app, 0) + seconds, 1)
        self.set_state("today_activity", st)

    def add_blocked(self, kind: str, subject: str) -> None:
        st = self._today_activity()
        st["blocked"] = int(st.get("blocked", 0)) + 1
        recent = st.setdefault("recent_blocked", [])
        recent.append({"kind": kind, "subject": subject, "at": _local_now().strftime("%H:%M")})
        st["recent_blocked"] = recent[-10:]
        self.set_state("today_activity", st)

    def add_domain(self, domain: str) -> None:
        if not domain:
            return
        st = self._today_activity()
        st["domains"][domain] = int(st["domains"].get(domain, 0)) + 1
        self.set_state("today_activity", st)

    def get_today_activity(self) -> dict:
        return self._today_activity()

    def _today_activity(self) -> dict:
        st = self.get_state("today_activity") or {}
        day = self._monotonic_day(st.get("date", "")) if st.get("date") else self._today_str()
        if st.get("date") != day:
            st = {"date": day, "apps": {}, "domains": {}, "blocked": 0, "recent_blocked": []}
        st.setdefault("apps", {})
        st.setdefault("domains", {})
        return st

    def get_usage_today(self) -> int:
        """Lấy số phút đã dùng hôm nay (tính từ lần reset gần nhất).

        Chống chỉnh đồng hồ: nếu wall-clock lùi về ngày trước, quota KHÔNG
        được reset về 0 (giữ ngày watermark đã lưu).
        """
        state = self._usage_state()
        state_date = state.get("date", "")
        if state_date == "":
            # Chưa có dữ liệu: khởi tạo theo ngày hiện tại
            today = self._today_str()
            self.set_state("usage_today", {"date": today, "minutes": 0})
            return 0
        # Nếu ngày hiện tại SÁNG hơn ngày đã lưu → ngày mới thật, reset
        today = self._today_str()
        if today > state_date:
            self.set_state("usage_today", {"date": today, "minutes": 0})
            return 0
        # Bằng hoặc (lùi) sớm hơn ngày đã lưu → giữ số phút
        return int(state.get("minutes", 0))

    def add_usage_minutes(self, minutes: int):
        """Cộng thêm số phút đã dùng (đảm bảo ngày watermark không lùi)."""
        state = self._usage_state()
        state_date = state.get("date", "")
        if state_date == "":
            state = {"date": self._today_str(), "minutes": 0}
        else:
            state["date"] = self._monotonic_day(state_date)
        state["minutes"] = int(state.get("minutes", 0)) + minutes
        self.set_state("usage_today", state)
