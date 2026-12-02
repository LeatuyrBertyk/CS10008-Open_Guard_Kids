"""Theo dõi + chặn ứng dụng (spec F2, F3).

Theo dõi (NT2 — chỉ TÊN tiến trình + thời lượng):
- app_start: lần đầu một tiến trình của người dùng lên tiền cảnh
- app_stop : khi tiến trình thoát / agent dừng / sang ngày mới, kèm
             duration_sec = số giây ở TIỀN CẢNH khi người dùng có thao tác

Chặn (theo thứ tự): danh sách tên, SHA-256 tệp thực thi (đổi tên vẫn bị
nhận diện), nhóm nội dung (vd "Trò chơi"), hết NGÂN SÁCH NHÓM trong ngày
(spec F1: bộ đếm riêng từng nhóm = tổng giây tiền cảnh của ứng dụng thuộc
nhóm, độc lập với hạn mức tổng), CHẾ ĐỘ DANH SÁCH CHO PHÉP (spec F2: chỉ
ứng dụng trong allowed_apps / allowed_app_hashes được chạy). Khi máy bị
khóa: dừng mọi ứng dụng của người dùng TRỪ danh sách miễn chặn (NT6).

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

from agent import clock, notifications
from agent.app_hashes import ExecutableHashCache, process_executable_path
from agent.uninstaller import UninstallerMatcher
from shared.allowlist import (
    ALLOWED_PROCESSES,
    is_emergency_browser,
    is_process_allowed,
    is_windows_component,
)
from shared.classification import CATEGORY_LABELS_VI, classify_app
from shared.constants import APP_KILL_GRACE_PERIOD, APP_SCAN_INTERVAL

logger = logging.getLogger("ogk.agent.app_controller")

_SERVICE_ACCOUNTS = ("SYSTEM", "LOCAL SERVICE", "NETWORK SERVICE")
_SERVICE_PREFIXES = ("NT AUTHORITY\\", "WINDOW MANAGER\\", "FONT DRIVER HOST\\", "NT SERVICE\\")


def _norm(name: str) -> str:
    name = (name or "").lower().strip()
    return name[:-4] if name.endswith(".exe") else name


def visible_window_pids() -> Optional[Set[int]]:
    """PID sở hữu ít nhất một cửa sổ đang hiển thị (không bị ẩn/cloaked).

    Chỉ đọc PID của cửa sổ — KHÔNG đọc tiêu đề hay nội dung (NT2). Tiến trình
    console (cmd, game console) được Windows báo là chủ cửa sổ console của nó.
    Trả None nếu không xác định được (không phải Windows / lỗi API).
    """
    if os.name != "nt":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        dwm = ctypes.windll.dwmapi
        pids: Set[int] = set()

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def _cb(hwnd, _lparam):
            if user32.IsWindowVisible(hwnd):
                cloaked = wintypes.DWORD(0)
                dwm.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), ctypes.sizeof(cloaked))
                if not cloaked.value:  # 14 = DWMWA_CLOAKED (cửa sổ UWP chạy nền)
                    pid = wintypes.DWORD()
                    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                    pids.add(int(pid.value))
            return True

        user32.EnumWindows(_cb, 0)
        return pids
    except Exception:
        return None


def _server_is_local() -> bool:
    """Server OGK chạy trên chính máy này (demo / chế độ dev)."""
    try:
        from urllib.parse import urlparse

        from agent import config as agent_config

        host = (urlparse(agent_config.get("server_url") or "").hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def _flush_dns_cache_async() -> None:
    """Xóa bộ đệm DNS của Windows khi bắt đầu khóa: trình duyệt mở lúc khóa
    không dùng lại được địa chỉ đã phân giải trước đó của trang bị chặn."""
    from agent.conn_reset import flush_dns_cache_async

    flush_dns_cache_async()


class AppController:
    def __init__(
        self,
        event_queue,
        on_block_attempt: Optional[Callable[[str, str], None]] = None,
        probe=None,
        cache=None,
        is_user_active: Optional[Callable[[dict], bool]] = None,
    ):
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
        self._allowlist_mode = False
        self._allowed_apps: Set[str] = set()
        self._allowed_hashes: Dict[str, str] = {}
        self._category_budgets: Dict[str, int] = {}
        self._category_used: Dict[str, float] = {}  # phút đã dùng hôm nay theo nhóm
        self._rule_owner: Optional[str] = None
        self._rule_updated_at: Optional[str] = None
        self._hash_cache = ExecutableHashCache()
        # Bộ gỡ cài đặt của OGK không bao giờ bị đóng (danh mục cấm #2, agent/uninstaller.py)
        self.uninstaller = UninstallerMatcher()
        self._is_locked = False
        self._locked_since: Optional[float] = None  # time.time() lúc bắt đầu khóa
        self._lock_reason = ""
        self._protected: Set[int] = set()
        self._dev_protected: Set[int] = set()  # server OGK cục bộ + terminal của nó (demo 1 máy)
        self._kill_failed: Dict[int, float] = {}  # pid -> create_time: không dừng được, khỏi thử lại
        self.window_pids: Callable[[], Optional[Set[int]]] = visible_window_pids
        self._tracked: Dict[int, dict] = {}  # pid -> {name, fg_seconds}
        self._last_scan_mono: Optional[float] = None
        self._day = clock.today_str()

    # ==========================================
    # Policy
    # ==========================================
    def update_policy(
        self,
        blocked_apps: List[str],
        blocked_app_hashes: Optional[Dict[str, str]] = None,
        blocked_categories: Optional[List[str]] = None,
        updated_by: Optional[str] = None,
        updated_at: Optional[str] = None,
        allowlist_mode: bool = False,
        allowed_apps: Optional[List[str]] = None,
        allowed_app_hashes: Optional[Dict[str, str]] = None,
        category_budgets: Optional[Dict[str, int]] = None,
    ):
        self._blocked_apps = [n for n in (_norm(a) for a in (blocked_apps or [])) if n]
        self._blocked_hashes = {
            str(k).lower(): str(v).lower() for k, v in (blocked_app_hashes or {}).items() if v
        }
        self._blocked_categories = set(blocked_categories or [])
        self._allowlist_mode = bool(allowlist_mode)
        self._allowed_apps = {n for n in (_norm(a) for a in (allowed_apps or [])) if n}
        self._allowed_hashes = {_norm(k): str(v).lower() for k, v in (allowed_app_hashes or {}).items() if v}
        budgets = {}
        for k, v in (category_budgets or {}).items():
            try:
                budgets[str(k)] = max(0, int(v))
            except (TypeError, ValueError):
                continue
        self._category_budgets = budgets
        self._refresh_category_used()
        self._rule_owner = updated_by
        self._rule_updated_at = updated_at
        logger.info(
            f"Luật ứng dụng: {len(self._blocked_apps)} tên, {len(self._blocked_hashes)} SHA-256, "
            f"nhóm {sorted(self._blocked_categories)}, ngân sách {self._category_budgets}, "
            f"danh sách cho phép={'BẬT' if self._allowlist_mode else 'tắt'} "
            f"({len(self._allowed_apps)} tên, {len(self._allowed_hashes)} SHA-256)"
        )

    # ==========================================
    # Ngân sách theo nhóm (spec F1 — NÊN CÓ)
    # ==========================================
    def _refresh_category_used(self) -> None:
        """Phút tiền cảnh hôm nay theo nhóm (từ bộ đếm từng ứng dụng của cache)."""
        if not self._category_budgets or self.cache is None:
            self._category_used = {}
            return
        try:
            apps = (self.cache.get_today_activity() or {}).get("apps", {})
        except Exception:
            return
        used: Dict[str, float] = {}
        for app, secs in apps.items():
            cat = classify_app(app)
            if cat in self._category_budgets:
                used[cat] = used.get(cat, 0.0) + float(secs or 0) / 60.0
        self._category_used = used

    def category_status(self) -> List[dict]:
        """[{category, label, used_minutes, budget_minutes}] cho khay / trạng thái."""
        return [
            {
                "category": c,
                "label": CATEGORY_LABELS_VI.get(c, c),
                "used_minutes": int(self._category_used.get(c, 0.0)),
                "budget_minutes": b,
            }
            for c, b in sorted(self._category_budgets.items())
        ]

    def _allowlisted(self, name: str, pid: Optional[int], exe: Optional[str]) -> bool:
        """Chế độ danh sách cho phép: tên có trong allowed_apps (và khớp mã băm nếu
        tên đó có mã băm ghim), hoặc tệp có mã băm nằm trong allowed_app_hashes."""
        digest = None
        if self._allowed_hashes:
            exe_path = exe or process_executable_path(name, pid)
            digest = self._hash_cache.get_or_compute(exe_path) if exe_path else None
            if digest and digest in self._allowed_hashes.values():
                return True
        if name in self._allowed_apps:
            pinned = self._allowed_hashes.get(name)
            return pinned is None or digest == pinned
        return False

    def set_locked(self, locked: bool, reason: str = ""):
        locked = bool(locked)
        if locked and not self._is_locked:
            self._locked_since = time.time()
            _flush_dns_cache_async()
        elif not locked:
            self._locked_since = None
        self._is_locked = locked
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

    def _refresh_dev_protected(self) -> None:
        """Demo 1 máy: server OGK (uvicorn server.main) chạy ở máy của trẻ.
        Khóa máy mà đóng luôn server thì phụ huynh không mở khóa được nữa → bảo vệ
        tiến trình server và các tiến trình cha (terminal / VS Code chứa nó).
        Chỉ áp dụng khi agent trỏ tới server 127.0.0.1 (không có ở cài đặt thật)."""
        pids: Set[int] = set()
        if psutil and _server_is_local():
            for p in psutil.process_iter(["name", "pid"]):
                try:
                    if _norm(p.info.get("name") or "") not in ("python", "pythonw", "py", "uvicorn"):
                        continue
                    cmd = " ".join(p.cmdline()).lower()
                    if "server.main" in cmd:
                        pids.add(p.pid)
                        pids.update(a.pid for a in p.parents())
                except Exception:
                    continue
        self._dev_protected = pids

    def _is_protected(self, proc) -> bool:
        pid = proc.info.get("pid") if hasattr(proc, "info") else proc.pid
        if pid in self._protected or pid in self._dev_protected or pid in (0, 4):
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
    def block_reason(
        self,
        process_name: str,
        pid: Optional[int] = None,
        exe: Optional[str] = None,
        create_time: Optional[float] = None,
    ) -> Optional[str]:
        """Lý do chặn (tiếng Việt, NT4) hoặc None nếu được chạy."""
        return self.block_decision(process_name, pid, exe, create_time)[0]

    def block_decision(
        self,
        process_name: str,
        pid: Optional[int] = None,
        exe: Optional[str] = None,
        create_time: Optional[float] = None,
    ):
        """(lý do | None, mềm). 'Mềm' = chặn vì KHÓA MÁY hoặc CHẾ ĐỘ DANH SÁCH CHO
        PHÉP: chỉ đóng ứng dụng trẻ đang dùng (có cửa sổ), không đụng tiến trình
        nền / driver / thành phần Windows. 'Cứng' = phụ huynh chặn đích danh
        (tên, mã băm, nhóm, ngân sách): đóng mọi tiến trình khớp."""
        name = _norm(process_name)
        # Danh mục cấm #2: người có quyền quản trị luôn gỡ được OGK — kể cả lúc khóa
        # máy / chế độ danh sách cho phép / chặn theo nhóm. Nhận diện bằng SHA-256
        # của bộ gỡ thật (đổi tên ứng dụng khác thành unins000.exe không qua được).
        if exe and self.uninstaller.matches(exe):
            return None, False
        if name in ALLOWED_PROCESSES and exe is None and pid is not None:
            exe = process_executable_path(name, pid)
        # Miễn chặn chỉ khi tệp nằm trong thư mục hệ thống (chống đổi tên game
        # thành svchost.exe / explorer.exe để thoát luật, kể cả lúc khóa máy)
        if is_process_allowed(process_name, exe):
            return None, False
        if self._is_locked:
            # NT6: trình duyệt cài cho cả máy, MỞ SAU khi khóa, được chạy để vào
            # trang trường học / khẩn cấp (DNS lúc khóa chỉ phân giải danh sách
            # miễn chặn). Mở trước khi khóa thì vẫn bị dừng (kết nối cũ có thể
            # còn xem tiếp video...).
            if (
                create_time is not None
                and self._locked_since is not None
                and create_time >= self._locked_since - 1
                and is_emergency_browser(process_name, exe)
            ):
                return None, False
            return self._lock_reason or "Máy đang bị khóa", True
        if name in self._blocked_apps:
            return f"Ứng dụng '{name}' nằm trong danh sách bố mẹ chặn", False
        if self._blocked_hashes:
            exe_path = exe or process_executable_path(name, pid)
            digest = self._hash_cache.get_or_compute(exe_path) if exe_path else None
            if digest and digest in self._blocked_hashes.values():
                return f"Ứng dụng '{name}' bị chặn (nhận diện theo mã băm tệp, dù đã đổi tên)", False
        cat = classify_app(name)
        if cat in self._blocked_categories:
            return f"Ứng dụng thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' mà bố mẹ chặn", False
        budget = self._category_budgets.get(cat)
        if budget is not None and self._category_used.get(cat, 0.0) >= budget:
            return (
                f"Đã dùng hết {budget} phút cho nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' hôm nay "
                f"— ứng dụng nhóm khác vẫn dùng được"
            ), False
        if self._allowlist_mode and not self._allowlisted(name, pid, exe):
            return f"Ứng dụng '{name}' chưa có trong danh sách bố mẹ cho phép", True
        return None, False

    @staticmethod
    def soft_target(name: str, pid: int, exe: Optional[str], windows: Optional[Set[int]]) -> bool:
        """Có đóng tiến trình này khi KHÓA MÁY / CHẾ ĐỘ DANH SÁCH CHO PHÉP không?

        Không: thành phần Windows / driver trong %SystemRoot% (ShellHost, âm thanh
        Realtek trong DriverStore...); tiến trình nền không có cửa sổ (driver
        touchpad, WebView2 của Widgets, bộ gõ Unikey, ứng dụng thu nhỏ xuống khay
        — mở cửa sổ ra là bị đóng ở lần quét sau). Đóng các tiến trình này vừa
        không giúp gì việc khóa máy vừa làm hỏng touchpad/âm thanh/bộ gõ, và chúng
        tự chạy lại → vòng lặp đóng mãi."""
        if is_windows_component(name, exe):
            return False
        if windows is not None and pid not in windows:
            return False
        return True

    def _should_block(self, process_name: str, pid: Optional[int] = None, exe: Optional[str] = None) -> bool:
        return self.block_reason(process_name, pid, exe) is not None

    # ==========================================
    # Quét
    # ==========================================
    def _scan_once(self):
        mono = time.monotonic()
        elapsed = min(max(mono - (self._last_scan_mono or mono), 0.0), APP_SCAN_INTERVAL * 3)
        self._last_scan_mono = mono
        today = clock.today_str()
        if today != self._day:
            self._flush_all_tracked()
            self._day = today

        self._refresh_category_used()
        sample = self.probe.sample() if self.probe else {}
        fg_pid = sample.get("foreground_pid")
        active = self.is_user_active(sample)
        alive: Set[int] = set()
        windows = self.window_pids() if (self._is_locked or self._allowlist_mode) else None
        self._refresh_dev_protected()

        for proc in psutil.process_iter(["name", "pid", "exe", "create_time"]):
            try:
                name = proc.info["name"]
                pid = proc.info["pid"]
                if not name or self._is_protected(proc):
                    continue
                alive.add(pid)
                exe = proc.info.get("exe")
                ctime = proc.info.get("create_time")
                reason, soft = self.block_decision(name, pid, exe, ctime)
                if reason and soft and not self.soft_target(name, pid, exe, windows):
                    reason = None
                if reason and pid in self._kill_failed and self._kill_failed[pid] == ctime:
                    reason = None  # đã thử dừng nhưng không có quyền — không thử lại mỗi 2 giây
                if reason and self._is_user_process(proc):
                    if self._block_process(proc, _norm(name), reason):
                        alive.discard(pid)
                        continue
                    self._kill_failed[pid] = ctime
                if pid == fg_pid and not is_process_allowed(name, exe):
                    self._track_foreground(pid, _norm(name), elapsed if active else 0.0)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        for pid in [p for p in self._tracked if p not in alive]:
            self._finish(pid)
        for pid in [p for p in self._kill_failed if p not in alive]:
            self._kill_failed.pop(pid, None)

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

    def _block_process(self, proc, name: str, reason: str) -> bool:
        """True nếu đã dừng được (hoặc tiến trình đã tự thoát)."""
        try:
            logger.info(f"Dừng ứng dụng: {name} (pid={proc.pid}) — {reason}")
            self.event_queue.blocked_app(name)
            notifications.add(
                kind="app_blocked",
                subject=name,
                reason=reason,
                rule_owner=self._rule_owner,
                rule_updated_at=self._rule_updated_at,
                locked=self._is_locked,
            )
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
            return True
        except psutil.NoSuchProcess:
            return True
        except Exception as e:
            logger.error(f"Không dừng được {name}: {e} (bỏ qua tiến trình này)")
            return False
