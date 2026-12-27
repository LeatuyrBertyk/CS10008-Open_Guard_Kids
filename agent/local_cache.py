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
from typing import Any, Callable, Dict, List, Optional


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
        # RLock: các hàm đọc–sửa–ghi giữ khóa suốt cả lượt (nhiều luồng cùng đếm: quét
        # ứng dụng, DNS, heartbeat, WebSocket — ghi xen kẽ là mất lượt đếm)
        self._lock = threading.RLock()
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
                try:
                    conn.execute("VACUUM")  # dòng đã xóa vẫn còn chữ trong tệp .db: dựng lại tệp
                except sqlite3.Error as e:
                    logger.warning(f"Chưa dọn được tệp bộ đệm sau khi xóa: {e}")
                return int(cur.rowcount)
            finally:
                conn.close()

    def purge_events_before(self, cutoff_utc) -> int:
        """F3: sự kiện chưa gửi được mà đã quá thời hạn lưu trữ (máy mất mạng rất lâu)."""
        with self._lock:
            conn = sqlite3.connect(str(self.db_path))
            try:
                cur = conn.execute(
                    "DELETE FROM pending_events WHERE ts < ?", (cutoff_utc.strftime("%Y-%m-%dT%H:%M:%S"),)
                )
                conn.commit()
                return int(cur.rowcount)
            finally:
                conn.close()

    def reset_for_new_pairing(self) -> None:
        """Máy vừa ghép sang một server khác (hoặc một hồ sơ máy khác): bỏ mọi thứ
        thuộc về lần ghép cũ — sự kiện chưa gửi, luật, mã lệnh đã làm (`done_commands`:
        server mới đếm mã lại từ 1 nên lệnh khóa của bố mẹ sẽ bị bỏ qua), phiên bản
        luật đã báo, nhiệm vụ, khóa từ xa đang chờ.

        Giữ bộ đếm hôm nay và đồng hồ tin cậy: ghép lại không phải cách để được tính
        giờ lại từ đầu."""
        keep = {k: self.get_state(k) for k in ("usage_today", "today_activity", "trusted_clock")}
        self.purge_all()
        for k, v in keep.items():
            if v is not None:
                self.set_state(k, v)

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

    def atomic(self):
        """`with cache.atomic():` — đọc–sửa–ghi nhiều state liền nhau, luồng khác không chen vào."""
        return self._lock

    def update_state(self, key: str, change: Callable[[Any], Any], default: Any = None) -> Any:
        """Đọc–sửa–ghi một state trong MỘT lượt khóa. Trả giá trị mới."""
        with self._lock:
            value = change(self.get_state(key, default))
            self.set_state(key, value)
            return value

    def add_once(self, key: str, item: Any, keep: int = 100) -> bool:
        """Thêm vào danh sách đã xử lý (giữ `keep` mục cuối). False nếu đã có: cùng một
        lệnh / câu trả lời tới qua cả WebSocket lẫn heartbeat chỉ được xử lý một lần."""
        with self._lock:
            done = self.get_state(key, []) or []
            if item in done:
                return False
            self.set_state(key, (done + [item])[-keep:])
            return True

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
        with self._lock:
            st = self._today_activity()
            st["apps"][app] = round(st["apps"].get(app, 0) + seconds, 1)
            self.set_state("today_activity", st)

    def add_web_seconds(self, category: str, seconds: float) -> None:
        """Số giây xem trang web của một nhóm: chỉ lưu tổng theo nhóm, không lưu trang nào."""
        if not category or seconds <= 0:
            return
        with self._lock:
            st = self._today_activity()
            web = st.setdefault("web", {})
            web[category] = round(web.get(category, 0) + seconds, 1)
            self.set_state("today_activity", st)

    def add_blocked(self, kind: str, subject: str) -> None:
        with self._lock:
            st = self._today_activity()
            st["blocked"] = int(st.get("blocked", 0)) + 1
            recent = st.setdefault("recent_blocked", [])
            recent.append({"kind": kind, "subject": subject, "at": _local_now().strftime("%H:%M")})
            st["recent_blocked"] = recent[-10:]
            self.set_state("today_activity", st)

    def add_domain(self, domain: str) -> None:
        if not domain:
            return
        with self._lock:
            st = self._today_activity()
            st["domains"][domain] = int(st["domains"].get(domain, 0)) + 1
            self.set_state("today_activity", st)

    def get_today_activity(self) -> dict:
        return self._today_activity()

    def _today_activity(self) -> dict:
        with self._lock:
            st = self.get_state("today_activity") or {}
            today = self._today_str()
            if st.get("date") and st["date"] > today and self._clock_synced():
                st = self._activity_back_to(today, st)
            day = self._monotonic_day(st.get("date", "")) if st.get("date") else today
            if st.get("date") != day:
                # Chưa có giờ server thì "ngày mới" có thể chỉ là đồng hồ Windows sai:
                # giữ lại ngày cũ để cộng trả nếu phải kéo ngày về
                if st.get("date") and not self._clock_synced():
                    self.set_state("prev_activity", st)
                st = {"date": day, "apps": {}, "domains": {}, "blocked": 0, "recent_blocked": []}
            st.setdefault("apps", {})
            st.setdefault("domains", {})
            st.setdefault("web", {})
            return st

    def _activity_back_to(self, today: str, future: dict) -> dict:
        """Như `_usage_back_to`, cho số giây từng ứng dụng và trang web của từng nhóm (hạn mức
        riêng dùng số này)."""
        prev = self.get_state("prev_activity") or {}
        st = dict(prev) if prev.get("date") == today else {}
        st["date"] = today
        for key in ("apps", "domains", "web"):
            total = dict(st.get(key) or {})
            for name, n in (future.get(key) or {}).items():
                total[name] = total.get(name, 0) + n if key == "domains" else round(total.get(name, 0) + n, 1)
            st[key] = total
        st["blocked"] = int(st.get("blocked", 0)) + int(future.get("blocked", 0))
        st["recent_blocked"] = ((st.get("recent_blocked") or []) + (future.get("recent_blocked") or []))[-10:]
        self.set_state("prev_activity", None)
        self.set_state("today_activity", st)
        return st

    def get_usage_today(self) -> int:
        """Lấy số phút đã dùng hôm nay (tính từ lần reset gần nhất).

        Chống chỉnh đồng hồ: nếu wall-clock lùi về ngày trước, quota KHÔNG
        được reset về 0 (giữ ngày watermark đã lưu).
        """
        return int(self._roll_usage_day().get("minutes", 0))

    def _roll_usage_day(self) -> dict:
        """Bộ đếm phút của ngày 'logic' hiện tại.

        - Chưa có dữ liệu → khởi tạo theo ngày hiện tại.
        - Ngày hiện tại SAU ngày đã lưu → ngày mới thật: cất số phút ngày cũ
          vào hàng chờ gửi (L18: máy offline qua nửa đêm không mất số phút)
          rồi đếm lại từ 0.
        - Bằng hoặc (lùi đồng hồ) sớm hơn → giữ nguyên, trừ khi hôm nay là ngày đã
          xác nhận với server: bộ đếm đang ở ngày tương lai là do đồng hồ Windows
          từng sai → kéo về hôm nay.
        """
        with self._lock:
            state = self._usage_state()
            state_date = state.get("date", "")
            today = self._today_str()
            if state_date > today and self._clock_synced():
                return self._usage_back_to(today, state)
            if state_date == "" or today > state_date:
                if state_date:
                    self._archive_usage_day(state_date, int(state.get("minutes", 0) or 0))
                state = {"date": today, "minutes": 0}
                self.set_state("usage_today", state)
            return state

    @staticmethod
    def _clock_synced() -> bool:
        from agent import clock

        return clock.synced()

    def _usage_back_to(self, today: str, state: dict) -> dict:
        """Kéo bộ đếm từ ngày tương lai về hôm nay mà KHÔNG cho thêm giờ (spec F1): cộng
        cả phần của hôm nay đã cất vào hàng chờ lẫn phần đếm dưới ngày sai."""
        pending = dict(self.get_state("unsent_usage_days", {}) or {})
        minutes = int(state.get("minutes", 0) or 0) + int(pending.get(today, 0) or 0)
        logger.warning(f"Bộ đếm đang ở ngày {state.get('date')}, kéo về {today}: {minutes} phút")
        self.set_state("unsent_usage_days", {d: m for d, m in pending.items() if d < today})
        state = {"date": today, "minutes": minutes}
        self.set_state("usage_today", state)
        return state

    def add_usage_minutes(self, minutes: int):
        """Cộng thêm số phút đã dùng (đảm bảo ngày watermark không lùi, và
        phút của hôm qua không bị cộng sang hôm nay)."""
        with self._lock:
            state = self._roll_usage_day()
            state["minutes"] = int(state.get("minutes", 0)) + minutes
            self.set_state("usage_today", state)

    # ==========================================
    # Số phút các ngày cũ chưa gửi được (L18)
    # ==========================================
    UNSENT_USAGE_MAX_DAYS = 14

    def _archive_usage_day(self, day: str, minutes: int) -> None:
        pending = dict(self.get_state("unsent_usage_days", {}) or {})
        pending[day] = max(0, int(minutes))
        keep = sorted(pending)[-self.UNSENT_USAGE_MAX_DAYS :]
        self.set_state("unsent_usage_days", {d: pending[d] for d in keep})

    def get_unsent_usage_days(self) -> list:
        """[{date, minutes}] của các ngày đã qua mà server có thể chưa có số cuối."""
        pending = self.get_state("unsent_usage_days", {}) or {}
        return [{"date": d, "minutes": int(pending[d])} for d in sorted(pending)]

    def ack_usage_days(self, days) -> None:
        """Server đã lưu các ngày này → bỏ khỏi hàng chờ."""
        drop = set(days or [])
        self.update_state(
            "unsent_usage_days", lambda p: {d: m for d, m in (p or {}).items() if d not in drop}
        )
