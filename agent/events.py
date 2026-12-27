"""Hàng đợi sự kiện của agent (spec F3) + kênh cảnh báo hệ thống.

Sự kiện theo lược đồ ĐÓNG: type ∈ EVENT_TYPES, subject (tên ứng dụng hoặc
tên miền đăng ký eTLD+1), duration_sec, ts (UTC ISO-8601), client_event_id
(khóa chống trùng). Ghi vào SQLite cục bộ trước, đồng bộ theo lô định kỳ
— mất mạng thì đệm lại, có mạng thì gửi tiếp (spec §2.3).

Cảnh báo hệ thống (lùi đồng hồ, policy bị sửa, fail-closed, ...) KHÔNG
thuộc lược đồ sự kiện → gửi qua POST /api/events/alerts, server ghi vào
nhật ký kiểm toán để phụ huynh và trẻ cùng thấy (NT5).
"""

import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional
from uuid import uuid4

from agent.local_cache import LocalCache
from shared.constants import (
    ALERT_TYPES,
    DOMAIN_QUERY_DEDUP_SECONDS,
    EVENT_APP_START,
    EVENT_APP_STOP,
    EVENT_BLOCKED_APP,
    EVENT_BLOCKED_DOMAIN,
    EVENT_DOMAIN_QUERY,
    EVENT_FLUSH_INTERVAL_SECONDS,
    EVENT_LOCKED,
    EVENT_QUOTA_WARNING,
    EVENT_TYPES,
)
from shared.domains import registrable_domain

logger = logging.getLogger("ogk.agent.events")

BLOCKED_DEDUP_SECONDS = 60
MAX_PENDING_ALERTS = 50


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EventQueue:
    """Ghi sự kiện cục bộ + flush lên server định kỳ."""

    def __init__(self, cache: LocalCache, client=None):
        self.cache = cache
        self.client = client
        self._stop_event = threading.Event()
        self._flush_thread: Optional[threading.Thread] = None
        self._dedup: dict = {}
        self._dedup_lock = threading.Lock()
        self._alert_lock = threading.Lock()

    # ==========================================
    # Lifecycle
    # ==========================================
    def start(self):
        if self._flush_thread and self._flush_thread.is_alive():
            return
        self._stop_event.clear()
        self._flush_thread = threading.Thread(target=self._flush_loop, daemon=True, name="event-flush")
        self._flush_thread.start()

    def stop(self):
        self._stop_event.set()
        if self._flush_thread:
            self._flush_thread.join(timeout=5)

    # ==========================================
    # Ghi sự kiện
    # ==========================================
    def _seen_recently(self, key: tuple, window: float) -> bool:
        now = time.monotonic()
        with self._dedup_lock:
            last = self._dedup.get(key)
            if last is not None and now - last < window:
                return True
            self._dedup[key] = now
            if len(self._dedup) > 5000:
                cutoff = now - max(window, DOMAIN_QUERY_DEDUP_SECONDS)
                self._dedup = {k: v for k, v in self._dedup.items() if v >= cutoff}
            return False

    def record(
        self, type: str, subject: Optional[str] = None, duration_sec: int = 0, ts: Optional[datetime] = None
    ) -> Optional[int]:
        """Ghi 1 sự kiện. Trả id cục bộ (None nếu bị loại vì trùng/không hợp lệ)."""
        if type not in EVENT_TYPES:
            logger.debug(f"Bỏ qua loại sự kiện ngoài lược đồ: {type}")
            return None
        ts = ts or datetime.now(timezone.utc)
        if ts.tzinfo is None:
            ts = ts.astimezone(timezone.utc)
        subject = (str(subject).strip()[:255] if subject else None) or None
        cid = f"{int(ts.timestamp() * 1000)}-{uuid4().hex[:12]}"
        return self.cache.save_event(
            type=type,
            ts=ts,
            subject=subject,
            duration_sec=max(0, int(duration_sec or 0)),
            client_event_id=cid,
        )

    def app_start(self, app: str):
        return self.record(EVENT_APP_START, app)

    def app_stop(self, app: str, duration_sec: int, ts: Optional[datetime] = None):
        return self.record(EVENT_APP_STOP, app, duration_sec, ts=ts)

    def blocked_app(self, app: str):
        if self._seen_recently(("ba", app), BLOCKED_DEDUP_SECONDS):
            return None
        self.cache.add_blocked("app", app)
        return self.record(EVENT_BLOCKED_APP, app)

    def domain_query(self, domain: str):
        """NT2: chỉ tên miền đăng ký (eTLD+1), khử trùng 10 phút/tên miền."""
        reg = registrable_domain(domain)
        if not reg or self._seen_recently(("dq", reg), DOMAIN_QUERY_DEDUP_SECONDS):
            return None
        self.cache.add_domain(reg)
        return self.record(EVENT_DOMAIN_QUERY, reg)

    def blocked_domain(self, domain: str):
        reg = registrable_domain(domain)
        if not reg or self._seen_recently(("bd", reg), BLOCKED_DEDUP_SECONDS):
            return None
        self.cache.add_blocked("web", reg)
        return self.record(EVENT_BLOCKED_DOMAIN, reg)

    def quota_warning(self, remaining_minutes: int):
        return self.record(EVENT_QUOTA_WARNING, f"{remaining_minutes}m", remaining_minutes * 60)

    def locked(self, reason: str):
        return self.record(EVENT_LOCKED, reason)

    # Tên cũ (giữ tương thích)
    record_app_blocked = blocked_app
    record_web_blocked = blocked_domain
    record_web_visit = domain_query

    # ==========================================
    # Cảnh báo hệ thống → nhật ký kiểm toán server
    # ==========================================
    def alert(self, alert_type: str, details: Optional[dict] = None) -> None:
        if alert_type not in ALERT_TYPES:
            return
        item = {"id": uuid4().hex[:12], "type": alert_type, "details": details or {}, "ts": utc_now_iso()}
        self.cache.update_state("pending_alerts", lambda p: ((p or []) + [item])[-MAX_PENDING_ALERTS:])
        threading.Thread(target=self._flush_alerts, daemon=True).start()

    def _flush_alerts(self):
        if self.client is None or not self._alert_lock.acquire(blocking=False):
            return
        try:
            self._flush_alerts_locked()
        finally:
            self._alert_lock.release()

    def _flush_alerts_locked(self):
        for a in self.cache.get_state("pending_alerts", []) or []:
            try:
                self.client.push_alert(a["type"], a.get("details"), a.get("ts"))
            except Exception as e:
                logger.debug(f"Chưa gửi được cảnh báo {a['type']}: {e}")
                break
            # Bỏ đúng cảnh báo vừa gửi: cảnh báo mới thêm trong lúc gửi vẫn được giữ, kể cả
            # khi hàng chờ đang đầy (đầy thì phần tử đầu bị đẩy ra, không đếm theo vị trí được)
            self.cache.update_state("pending_alerts", lambda p, sent=a: [x for x in (p or []) if x != sent])

    # ==========================================
    # Đồng bộ lô
    # ==========================================
    def _flush_loop(self):
        while not self._stop_event.is_set():
            try:
                self._flush_once()
                self._flush_alerts()
            except Exception as e:
                logger.error(f"Lỗi flush events: {e}")
            self._stop_event.wait(EVENT_FLUSH_INTERVAL_SECONDS)

    def _flush_once(self) -> int:
        if self.client is None:
            return 0
        sent_total = 0
        for _ in range(20):  # tối đa 20 lô / lần (đuổi kịp sau khi offline lâu)
            pending = self.cache.get_pending_events()
            if not pending:
                break
            batch = [
                {
                    "type": e["type"],
                    "subject": e["subject"],
                    "duration_sec": e["duration_sec"],
                    "ts": e["ts"],
                    "client_event_id": e["client_event_id"],
                }
                for e in pending
            ]
            try:
                result = self.client.push_events(batch)
            except Exception as e:
                logger.warning(f"Không flush được events (sẽ thử lại): {e}")
                break
            # accepted + duplicates + rejected đều là "đã xử lý" → bỏ khỏi hàng đợi
            self.cache.mark_sent([e["id"] for e in pending])
            self.cache.delete_sent_events()
            sent_total += len(pending)
            logger.info(f"Đồng bộ {len(pending)} sự kiện: {result}")
        return sent_total

    def flush_now(self, timeout: Optional[float] = None):
        """Gửi nốt trước khi dừng. Quá `timeout` giây thì thôi chờ: phần chưa gửi vẫn nằm
        trong cache, lần chạy sau gửi tiếp (server bỏ bản trùng theo client_event_id)."""

        def send():
            try:
                self._flush_once()
                self._flush_alerts()
            except Exception as e:
                logger.error(f"Flush trước khi thoát lỗi: {e}")

        t = threading.Thread(target=send, daemon=True, name="event-flush-last")
        t.start()
        t.join(timeout)
