"""Theo dõi + chặn ứng dụng (spec F2, F3).

Theo dõi (NT2 — chỉ TÊN tiến trình + thời lượng):
- app_start: lần đầu một tiến trình của người dùng lên tiền cảnh
- app_stop : khi tiến trình thoát / agent dừng / sang ngày mới, kèm
             duration_sec = số giây ở TIỀN CẢNH khi người dùng có thao tác

Chặn (theo thứ tự): danh sách tên, SHA-256 tệp thực thi (đổi tên vẫn bị
nhận diện), nhóm nội dung (vd "Trò chơi"). Khi máy bị khóa: dừng mọi ứng
dụng của người dùng TRỪ danh sách miễn chặn (NT6).

An toàn (NT6) — KHÔNG BAO GIỜ dừng:
- tiến trình hệ thống / dịch vụ (SYSTEM, LOCAL/NETWORK SERVICE) và allowlist
- chính agent, tiến trình cha (cửa sổ console khi chạy dev) và tiến trình con
NT4: trước khi dừng, ghi thông báo kèm LÝ DO + AI đặt luật cho Tray UI.
"""

import logging
import os
import threading
import time
from typing import Callable, Dict, List, Optional, Set

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

from shared.allowlist import is_process_allowed
from shared.classification import CATEGORY_LABELS_VI, classify_app
from shared.constants import APP_KILL_GRACE_PERIOD, APP_SCAN_INTERVAL
from agent.app_hashes import ExecutableHashCache, process_executable_path
from agent import notifications

logger = logging.getLogger("ogk.agent.app_controller")

_SERVICE_ACCOUNTS = ("SYSTEM", "LOCAL SERVICE", "NETWORK SERVICE")
_SERVICE_PREFIXES = ("NT AUTHORITY\\", "WINDOW MANAGER\\", "FONT DRIVER HOST\\", "NT SERVICE\\")


def _norm(name: str) -> str:
    name = (name or "").lower().strip()
    return name[:-4] if name.endswith(".exe") else name


class AppController:

    def __init__(self, event_queue, on_block_attempt: Optional[Callable[[str, str], None]] = None,
                 probe=None, cache=None, is_user_active: Optional[Callable[[dict], bool]] = None):
        self.event_queue = event_queue
        self.on_block_attempt = on_block_attempt
        self.probe = probe
        self.cache = cache if cache is not None else getattr(event_queue, "cache", None)
        self.is_user_active = is_user_active or (lambda s: True)
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._blocked_apps: List[str] = []
        self._blocked_hashes: Dict[str, str] = {}
        self._blocked_categories: Set[str] = set()
        self._rule_owner: Optional[str] = None
        self._rule_updated_at: Optional[str] = None
        self._hash_cache = ExecutableHashCache()
        self._is_locked = False
        self._lock_reason = ""
        self._protected: Set[int] = set()
        self._tracked: Dict[int, dict] = {}  # pid -> {name, fg_seconds}
        self._last_scan_mono: Optional[float] = None
        self._day = time.strftime("%Y-%m-%d")

    # ==========================================
    # Policy
    # ==========================================
    def update_policy(self, blocked_apps: List[str], blocked_app_hashes: Optional[Dict[str, str]] = None,
                      blocked_categories: Optional[List[str]] = None, updated_by: Optional[str] = None,
                      updated_at: Optional[str] = None):
        self._blocked_apps = [n for n in (_norm(a) for a in (blocked_apps or [])) if n]
        self._blocked_hashes = {str(k).lower(): str(v).lower()
                                for k, v in (blocked_app_hashes or {}).items() if v}
        self._blocked_categories = set(blocked_categories or [])
        self._rule_owner = updated_by
        self._rule_updated_at = updated_at
        logger.info(f"Luật ứng dụng: {len(self._blocked_apps)} tên, {len(self._blocked_hashes)} SHA-256, "
                    f"nhóm {sorted(self._blocked_categories)}")

    def set_locked(self, locked: bool, reason: str = ""):
        self._is_locked = bool(locked)
        self._lock_reason = reason or ""

    # ==========================================
    # Thread
    # ==========================================
    def start(self):
        if not psutil:
            logger.warning("psutil chưa cài, AppController không hoạt động")
            return
        if self._thread and self._thread.is_alive():
            return
        self._protected = self._compute_protected()
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True, name="app-controller")
        self._thread.start()

    def stop(self):
        self._stop_event.set()
        if self._thread:
            self._thread.join(timeout=5)
        self._flush_all_tracked()

    def _loop(self):
        while not self._stop_event.is_set():
            try:
                self._scan_once()
            except Exception as e:
                logger.error(f"Lỗi quét tiến trình: {e}")
            self._stop_event.wait(APP_SCAN_INTERVAL)

    # ==========================================
    # Bảo vệ tiến trình
    # ==========================================
    @staticmethod
    def _compute_protected() -> Set[int]:
        pids = {os.getpid()}
        if not psutil:
            return pids
        try:
            me = psutil.Process(os.getpid())
            pids.update(p.pid for p in me.parents())
            pids.update(p.pid for p in me.children(recursive=True))
        except Exception:
            pass
        return pids

    def _is_protected(self, proc) -> bool:
        pid = proc.info.get("pid") if hasattr(proc, "info") else proc.pid
        if pid in self._protected or pid in (0, 4):
            return True
        try:
            if proc.ppid() == os.getpid():
                return True
        except Exception:
            pass
        # Tray UI / service của chính OGK chạy bằng python ở tiến trình riêng
        name = _norm(proc.info.get("name") if hasattr(proc, "info") else proc.name())
        if name in ("python", "pythonw", "py", "pyw"):
            try:
                cmd = " ".join(proc.cmdline()).lower()
                if "agent.main" in cmd or "agent.service" in cmd or "agent.tray" in cmd:
                    return True
            except Exception:
                return True  # không đọc được → an toàn: không đụng tới
        return False

    @staticmethod
    def _is_user_process(proc) -> bool:
        """Chỉ đụng tới tiến trình của tài khoản người dùng (không dịch vụ hệ thống)."""
        try:
            user = (proc.username() or "").upper()
        except Exception:
            return False
        if not user:
            return False
        if user.startswith(_SERVICE_PREFIXES):
            return False
        return user.split("\\")[-1] not in _SERVICE_ACCOUNTS

    # ==========================================
    # Quyết định chặn (thuần, dễ test)
    # ==========================================
    def block_reason(self, process_name: str, pid: Optional[int] = None,
                     exe: Optional[str] = None) -> Optional[str]:
        """Lý do chặn (tiếng Việt, NT4) hoặc None nếu được chạy."""
        if is_process_allowed(process_name):
            return None
        name = _norm(process_name)
        if self._is_locked:
            return self._lock_reason or "Máy đang bị khóa"
        if name in self._blocked_apps:
            return f"Ứng dụng '{name}' nằm trong danh sách bố mẹ chặn"
        if self._blocked_hashes:
            exe_path = exe or process_executable_path(name, pid)
            digest = self._hash_cache.get_or_compute(exe_path) if exe_path else None
            if digest and digest in self._blocked_hashes.values():
                return f"Ứng dụng '{name}' bị chặn (nhận diện theo mã băm tệp, dù đã đổi tên)"
        cat = classify_app(name)
        if cat in self._blocked_categories:
            return f"Ứng dụng thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' mà bố mẹ chặn"
        return None

    def _should_block(self, process_name: str, pid: Optional[int] = None, exe: Optional[str] = None) -> bool:
        return self.block_reason(process_name, pid, exe) is not None

    # ==========================================
    # Quét
    # ==========================================
    def _scan_once(self):
        mono = time.monotonic()
        elapsed = min(max(mono - (self._last_scan_mono or mono), 0.0), APP_SCAN_INTERVAL * 3)
        self._last_scan_mono = mono
        today = time.strftime("%Y-%m-%d")
        if today != self._day:
            self._flush_all_tracked()
            self._day = today

        sample = self.probe.sample() if self.probe else {}
        fg_pid = sample.get("foreground_pid")
        active = self.is_user_active(sample)
        alive: Set[int] = set()

        for proc in psutil.process_iter(["name", "pid", "exe"]):
            try:
                name = proc.info["name"]
                pid = proc.info["pid"]
                if not name or self._is_protected(proc):
                    continue
                alive.add(pid)
                reason = self.block_reason(name, pid, proc.info.get("exe"))
                if reason and self._is_user_process(proc):
                    self._block_process(proc, _norm(name), reason)
                    alive.discard(pid)
                    continue
                if pid == fg_pid and not is_process_allowed(name):
                    self._track_foreground(pid, _norm(name), elapsed if active else 0.0)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        for pid in [p for p in self._tracked if p not in alive]:
            self._finish(pid)

    def _track_foreground(self, pid: int, name: str, seconds: float):
        t = self._tracked.get(pid)
        if t is None:
            t = self._tracked[pid] = {"name": name, "fg_seconds": 0.0}
            self.event_queue.app_start(name)
        t["fg_seconds"] += seconds
        if self.cache is not None and seconds > 0:
            try:
                self.cache.add_app_seconds(name, seconds)
            except Exception:
                pass

    def _finish(self, pid: int):
        t = self._tracked.pop(pid, None)
        if t:
            self.event_queue.app_stop(t["name"], int(t["fg_seconds"]))

    def _flush_all_tracked(self):
        for pid in list(self._tracked):
            self._finish(pid)

    def _block_process(self, proc, name: str, reason: str):
        try:
            logger.info(f"Dừng ứng dụng: {name} (pid={proc.pid}) — {reason}")
            self.event_queue.blocked_app(name)
            notifications.add(kind="app_blocked", subject=name, reason=reason,
                              rule_owner=self._rule_owner, rule_updated_at=self._rule_updated_at,
                              locked=self._is_locked)
            if self.on_block_attempt:
                try:
                    self.on_block_attempt(name, reason)
                except Exception:
                    pass
            self._tracked.pop(proc.pid, None)
            proc.terminate()
            try:
                proc.wait(timeout=APP_KILL_GRACE_PERIOD)
            except psutil.TimeoutExpired:
                proc.kill()
        except psutil.NoSuchProcess:
            pass
        except Exception as e:
            logger.error(f"Không dừng được {name}: {e}")
