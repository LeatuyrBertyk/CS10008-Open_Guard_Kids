"""Module App Controller - chặn ứng dụng bị cấm.

Cách hoạt động:
- Mỗi APP_SCAN_INTERVAL giây, quét danh sách process đang chạy
- Lấy tên process (chrome.exe, steam.exe, ...)
- So sánh với policy.blocked_apps
- Nếu match → kiểm tra allowlist (cho phép gọi khẩn cấp)
- Nếu không có trong allowlist → kết thúc process
- Ghi event app_blocked

Tuân thủ nguyên tắc NT4 (giải thích) và NT6 (an toàn):
- KHÔNG chặn process trong allowlist (vd svchost, msmpeng)
- Trước khi kill, hiển thị thông báo cho con biết lý do
"""

import threading
import time
import logging
from typing import Optional, Callable, List, Dict

try:
    import psutil
except ImportError:
    psutil = None

from shared.constants import APP_SCAN_INTERVAL, APP_KILL_GRACE_PERIOD
from shared.allowlist import is_process_allowed
from agent.events import EventQueue
from agent.app_hashes import ExecutableHashCache, process_executable_path

logger = logging.getLogger("ogk.agent.app_controller")


class AppController:
    """Chặn ứng dụng theo policy (tên tiến trình HOẶC SHA-256 tệp thực thi)."""

    def __init__(
        self,
        event_queue: EventQueue,
        on_block_attempt: Optional[Callable[[str], None]] = None,
    ):
        """
        Args:
            event_queue: EventQueue để ghi sự kiện
            on_block_attempt: callback khi phát hiện app bị chặn,
                              dùng để hiển thị thông báo trên Tray UI
        """
        self.event_queue = event_queue
        self.on_block_attempt = on_block_attempt
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._blocked_apps: List[str] = []  # danh sách từ policy
        self._blocked_hashes: Dict[str, str] = {}  # name -> sha256 (spec F2)
        self._hash_cache = ExecutableHashCache()
        self._is_locked = False  # khi True, chặn tất cả app không thiết yếu

    def update_policy(self, blocked_apps: List[str], blocked_app_hashes: Optional[Dict[str, str]] = None):
        """Cập nhật danh sách app bị chặn từ policy.

        blocked_app_hashes: dict {tên_app: sha256hex} (spec F2 - nhận diện
        app dù đổi tên tệp thực thi).
        """
        # Normalize: lowercase, bỏ .exe
        normalized = []
        for app in blocked_apps:
            app = app.lower().strip()
            if app.endswith(".exe"):
                app = app[:-4]
            if app:
                normalized.append(app)
        self._blocked_apps = normalized
        self._blocked_hashes = {
            str(k).lower(): str(v).lower()
            for k, v in (blocked_app_hashes or {}).items()
            if v
        }
        logger.info(f"Blocked apps updated: {normalized} "
                    f"({len(self._blocked_hashes)} hash băm SHA-256)")

    def set_locked(self, locked: bool):
        """Đặt trạng thái khóa máy (chặn mọi app không thiết yếu)."""
        self._is_locked = locked
        logger.info(f"AppController lock state: {locked}")

    def start(self):
        """Khởi động thread quét."""
        if not psutil:
            logger.warning("psutil chưa cài, AppController không hoạt động")
            return
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()
        logger.info("AppController started")

    def stop(self):
        """Dừng thread."""
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        logger.info("AppController stopped")

    def _loop(self):
        """Vòng lặp chính: mỗi APP_SCAN_INTERVAL quét 1 lần."""
        while not self._stop_event.is_set():
            try:
                self._scan_once()
            except Exception as e:
                logger.error(f"Lỗi scan: {e}")
            self._stop_event.wait(APP_SCAN_INTERVAL)

    def _scan_once(self):
        """Quét 1 lần, kill các app vi phạm (tên HOẶC hash tệp thực thi)."""
        for proc in psutil.process_iter(["name", "pid", "exe"]):
            try:
                name = proc.info["name"]
                if not name:
                    continue
                if self._should_block(name, proc.info.get("pid"), proc.info.get("exe")):
                    self._block_process(proc, name)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

    def _should_block(self, process_name: str, pid: Optional[int] = None,
                      exe: Optional[str] = None) -> bool:
        """Kiểm tra process có nên bị chặn không (tên HOẶC SHA-256)."""
        # Luôn cho phép các process trong allowlist
        if is_process_allowed(process_name):
            return False

        name = process_name.lower().strip()
        if name.endswith(".exe"):
            name = name[:-4]

        # Nếu đang lock máy, chặn mọi app không thiết yếu
        if self._is_locked:
            # Chỉ cho phép process thiết yếu (allowlist đã xử lý ở trên)
            return True

        # Tên khớp danh sách chặn
        if name in self._blocked_apps:
            return True

        # SHA-256 khớp (spec F2: đổi tên tệp vẫn bị nhận diện)
        if self._blocked_hashes:
            exe_path = exe or process_executable_path(name, pid)
            if exe_path:
                digest = self._hash_cache.get_or_compute(exe_path)
                if digest and digest in self._blocked_hashes.values():
                    return True

        return False

    def _block_process(self, proc, name: str):
        """Kết thúc 1 process vi phạm (NT4: thông báo lý do trước khi kill)."""
        try:
            logger.info(f"Killing process: {name} (pid={proc.pid})")

            # NT4: Xác định lý do chặn để giải thích cho con
            if self._is_locked:
                reason = "Máy đang bị khóa (hết giờ/giờ đi ngủ)"
            else:
                reason = f"Ứng dụng nằm trong danh sách bố mẹ cấm: {name}"

            # Ghi sự kiện
            self.event_queue.record_app_blocked(name)

            # NT4: Ghi notification để Tray UI hiển thị balloon cho con
            try:
                self._write_block_notification(name, reason)
            except Exception as e:
                logger.debug(f"Không ghi được block notification: {e}")

            # Thông báo cho Tray UI qua callback
            if self.on_block_attempt:
                try:
                    self.on_block_attempt(name)
                except Exception:
                    pass

            # Terminate (SIGTERM) - cho phép cleanup
            proc.terminate()
            try:
                proc.wait(timeout=APP_KILL_GRACE_PERIOD)
            except psutil.TimeoutExpired:
                proc.kill()
        except psutil.NoSuchProcess:
            pass
        except Exception as e:
            logger.error(f"Không thể kill {name}: {e}")

    def _write_block_notification(self, app_name: str, reason: str):
        """NT4: Ghi notification vào file cache để Tray UI đọc và hiển thị."""
        from datetime import datetime
        import json
        from pathlib import Path

        # File này nằm cùng thư mục với local_cache
        try:
            from agent.config import load_config
            config = load_config()
            cache_dir = Path(config.get("cache_dir", "data"))
            cache_dir.mkdir(parents=True, exist_ok=True)
            notif_file = cache_dir / "block_notifications.jsonl"

            entry = {
                "type": "app_blocked",
                "app_name": app_name,
                "reason": reason,
                "timestamp": datetime.utcnow().isoformat(),
                "read": False,
            }
            with open(notif_file, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")

            # Giữ tối đa 100 dòng
            try:
                lines = notif_file.read_text(encoding="utf-8").strip().split("\n")
                if len(lines) > 100:
                    notif_file.write_text(
                        "\n".join(lines[-100:]) + "\n",
                        encoding="utf-8",
                    )
            except Exception:
                pass
        except Exception as e:
            logger.debug(f"Lỗi ghi block notification: {e}")
