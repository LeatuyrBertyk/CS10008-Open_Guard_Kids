"""Khóa máy từ xa CÓ BÁO TRƯỚC (đếm ngược trước khi khóa).

Khi phụ huynh bấm "Khóa máy", trẻ được báo trước `grace` giây (mặc định
60 s, giống ân hạn khi hết hạn mức — spec F1) để lưu bài, và có thể bấm
"Xin bố mẹ chưa khóa". Hết đếm ngược thì máy khóa (lý do `remote`).

- Lệnh vẫn TỚI MÁY trong < 5 giây (spec F4); grace = 0 ("Khóa tức thì",
  dùng khi khẩn cấp) khóa ngay lập tức như trước.
- Đếm ngược theo đồng hồ đơn điệu (time.monotonic) → chỉnh đồng hồ hệ
  thống không kéo dài được thời gian.
- Xin chưa khóa KHÔNG tạm dừng đếm ngược: chỉ phụ huynh quyết định (duyệt
  yêu cầu hoặc bấm "Mở khóa" = hủy lệnh khóa). Nếu không, trẻ có thể gửi
  yêu cầu liên tục để hoãn khóa mãi.
- Nhận thêm lệnh khóa trong lúc đang đếm ngược KHÔNG kéo dài hạn cũ (chỉ
  rút ngắn, vd "Khóa tức thì").
- Agent khởi động lại giữa lúc đếm ngược → khóa luôn (an toàn: khởi động
  lại agent không phải là cách để thoát lệnh khóa).
"""

import logging
import threading
import time
from datetime import datetime, timedelta
from typing import Callable, Optional

from agent import lock_state
from shared.constants import REMOTE_LOCK_GRACE_MAX_SECONDS, REMOTE_LOCK_GRACE_SECONDS

logger = logging.getLogger("ogk.agent.remote_lock")

STATE_KEY = "pending_remote_lock"


def clamp_grace(value, default: int = REMOTE_LOCK_GRACE_SECONDS) -> int:
    try:
        g = int(value)
    except (TypeError, ValueError):
        g = default
    return max(0, min(REMOTE_LOCK_GRACE_MAX_SECONDS, g))


class RemoteLockCountdown:
    def __init__(self, cache, on_locked: Callable[[str], None], clock: Callable[[], float] = time.monotonic):
        """on_locked(by): gọi SAU khi đã thêm lý do khóa `remote` (để agent
        ghi sự kiện, thông báo cho trẻ và đồng bộ trạng thái khóa)."""
        self.cache = cache
        self.on_locked = on_locked
        self.clock = clock
        self._mu = threading.RLock()
        self._pending: Optional[dict] = None  # {id, by, detail, grace, deadline}

    # ---------- lệnh ----------
    def request(self, by: str, detail: str, grace) -> str:
        """Nhận lệnh khóa. Trả 'locked' | 'countdown' | 'already_locked'."""
        grace = clamp_grace(grace)
        with self._mu:
            if lock_state.REMOTE in lock_state.reasons(self.cache):
                return "already_locked"
            now = self.clock()
            if self._pending is not None:
                # Không kéo dài hạn đang có; chỉ rút ngắn
                if now + grace < self._pending["deadline"]:
                    self._pending["deadline"] = now + grace
                    self._persist()
                if grace == 0:
                    self._fire()
                    return "locked"
                return "countdown"
            if grace == 0:
                self._lock(by, detail)
                return "locked"
            self._pending = {
                "id": int(time.time() * 1000),
                "by": by,
                "detail": detail,
                "grace": grace,
                "deadline": now + grace,
            }
            self._persist()
            logger.info(f"Lệnh khóa từ '{by}': báo trước {grace}s rồi khóa")
            return "countdown"

    def cancel(self) -> bool:
        """Hủy đếm ngược (phụ huynh mở khóa / duyệt 'xin chưa khóa')."""
        with self._mu:
            if self._pending is None:
                return False
            self._pending = None
            self.cache.set_state(STATE_KEY, None)
            logger.info("Đã hủy lệnh khóa đang đếm ngược")
            return True

    def tick(self) -> bool:
        """Gọi định kỳ (~0,5 s). Trả True nếu vừa khóa máy."""
        with self._mu:
            if self._pending is not None and self.clock() >= self._pending["deadline"]:
                self._fire()
                return True
        return False

    def restore(self) -> bool:
        """Khi agent khởi động: còn lệnh khóa đang đếm ngược dở → khóa luôn."""
        saved = self.cache.get_state(STATE_KEY)
        if not saved:
            return False
        self.cache.set_state(STATE_KEY, None)
        logger.warning("Agent khởi động lại giữa lúc đếm ngược khóa máy → khóa ngay")
        self._lock(saved.get("by") or "bố mẹ", saved.get("detail") or "")
        return True

    # ---------- trạng thái cho Tray ----------
    def status(self) -> Optional[dict]:
        with self._mu:
            p = self._pending
            if p is None:
                return None
            left = max(0, int(round(p["deadline"] - self.clock())))
            return {"id": p["id"], "by": p["by"], "grace_seconds": p["grace"], "seconds_left": left}

    # ---------- nội bộ ----------
    def _persist(self):
        p = self._pending
        left = max(0.0, p["deadline"] - self.clock())
        self.cache.set_state(
            STATE_KEY,
            {
                "id": p["id"],
                "by": p["by"],
                "detail": p["detail"],
                "grace": p["grace"],
                "lock_at": (datetime.now() + timedelta(seconds=left)).isoformat(timespec="seconds"),
            },
        )

    def _fire(self):
        p, self._pending = self._pending, None
        self.cache.set_state(STATE_KEY, None)
        self._lock(p["by"], p["detail"])

    def _lock(self, by: str, detail: str):
        if lock_state.add(self.cache, lock_state.REMOTE, detail or f"Phụ huynh '{by}' đã khóa máy từ xa"):
            try:
                self.on_locked(by)
            except Exception as e:
                logger.error(f"on_locked lỗi: {e}")
