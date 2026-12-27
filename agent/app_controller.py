"""Theo dõi + chặn ứng dụng (spec F2, F3).

Theo dõi (NT2 — chỉ TÊN tiến trình + thời lượng):
- app_start: lần đầu một tiến trình của người dùng lên tiền cảnh
- app_stop : khi tiến trình thoát / agent dừng / sang ngày mới, và mỗi phút
             một lần khi ứng dụng còn mở (chốt từng phần), kèm duration_sec =
             số giây ở TIỀN CẢNH khi người dùng có thao tác kể từ lần chốt trước

Chặn (theo thứ tự): danh sách tên, SHA-256 tệp thực thi (đổi tên vẫn bị
nhận diện), nhóm nội dung (vd "Trò chơi"), hết NGÂN SÁCH NHÓM trong ngày
(spec F1: bộ đếm riêng từng nhóm = tổng giây tiền cảnh của ứng dụng thuộc
nhóm và của trang web thuộc nhóm, độc lập với hạn mức tổng; hết thì bộ lọc
DNS chặn luôn trang của nhóm), CHẾ ĐỘ DANH SÁCH CHO PHÉP (spec F2: chỉ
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
from datetime import date, datetime, timedelta, timezone
from typing import Callable, Dict, List, Optional, Set

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

from agent import clock, notifications
from agent.activity import visible_window_pids
from agent.app_hashes import ExecutableHashCache, process_executable_path
from agent.call_apps import CallApps
from agent.uninstaller import UninstallerMatcher
from shared.allowlist import (
    ALLOWED_PROCESSES,
    EMERGENCY_CALL_APPS,
    call_app_owner,
    is_emergency_browser,
    is_emergency_call_app,
    is_process_allowed,
    is_windows_component,
)
from shared.classification import CAT_UNCLASSIFIED, CATEGORY_LABELS_VI, classify_app, is_browser
from shared.constants import APP_KILL_GRACE_PERIOD, APP_SCAN_INTERVAL

logger = logging.getLogger("ogk.agent.app_controller")

_SERVICE_ACCOUNTS = ("SYSTEM", "LOCAL SERVICE", "NETWORK SERVICE")
# Ứng dụng mở lâu: chốt thời lượng (app_stop) mỗi phút, cùng nhịp với số phút dùng máy.
# Chốt 5 phút một lần thì trang của bố mẹ luôn ít hơn bảng của con tới 5 phút (25/12)
APP_CHECKPOINT_SECONDS = 60
_SERVICE_PREFIXES = ("NT AUTHORITY\\", "WINDOW MANAGER\\", "FONT DRIVER HOST\\", "NT SERVICE\\")


def _norm(name: str) -> str:
    name = (name or "").lower().strip()
    return name[:-4] if name.endswith(".exe") else name


def is_ogk_binary(exe: Optional[str]) -> bool:
    """Chương trình của chính OGK trong thư mục cài (Program Files/OGK, chỉ
    Administrators ghi được): khay OGK.exe --tray, cửa sổ ghép đôi OGK-GhepDoi.exe.

    Khay ở bản cài do khóa Run (HKLM) chạy lúc đăng nhập → tiến trình cha là
    explorer, không phải service. Không nhận ra ở đây thì lúc KHÓA MÁY, khay (có
    cửa sổ đếm ngược / màn khóa) bị đóng như ứng dụng thường → trẻ không thấy màn
    khóa lẫn thông báo, tới khi watchdog chạy lại khay. So ĐƯỜNG DẪN đầy đủ, không
    so tên: game đổi tên thành OGK.exe nằm ngoài thư mục cài không được miễn."""
    from agent import paths

    if not exe or not paths.is_frozen():
        return False
    try:
        return _canon_path(exe) in {_canon_path(x) for x in (paths.agent_exe(), paths.enroll_exe())}
    except Exception:
        return False


def _canon_path(p) -> str:
    r"""Dạng so sánh được của 1 đường dẫn Windows: bỏ tiền tố \\?\, mở tên ngắn 8.3 /
    junction (realpath), không phân biệt hoa thường. psutil có thể trả đường dẫn khác
    dạng với paths.app_dir() dù cùng một tệp."""
    s = str(p)
    if s.startswith("\\\\?\\") and not s.upper().startswith("\\\\?\\UNC\\"):
        s = s[4:]
    try:
        s = os.path.realpath(s)
    except (OSError, ValueError):
        s = os.path.abspath(s)
    return os.path.normcase(s)


def _minutes_map(raw, key=str) -> Dict[str, int]:
    """{tên: phút} từ luật (bỏ mục sai kiểu, số âm → 0)."""
    out: Dict[str, int] = {}
    for k, v in (raw or {}).items():
        try:
            name = key(str(k))
            if name:
                out[name] = max(0, int(v))
        except (TypeError, ValueError):
            continue
    return out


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
        self._category_base: Dict[str, int] = {}  # phút bố mẹ đặt (chưa gồm phút cộng thêm)
        self._category_extra: Dict[str, int] = {}  # phút bố mẹ cộng thêm hôm nay cho từng nhóm
        self._category_used: Dict[str, float] = {}  # phút đã dùng hôm nay theo nhóm
        # 2.2: ngân sách RIÊNG từng ứng dụng {tên chuẩn hóa: phút/ngày}, bộ đếm độc lập với nhóm
        self._app_budgets: Dict[str, int] = {}
        self._app_extra: Dict[str, int] = {}  # phút bố mẹ cộng thêm hôm nay cho từng ứng dụng
        self._app_base: Dict[str, int] = {}  # phút bố mẹ đặt (chưa gồm phút cộng thêm)
        self._granted: tuple = (None, {}, {})  # (ngày được duyệt, {ứng dụng: phút}, {nhóm: phút})
        self._app_used: Dict[str, float] = {}
        self._budget_warned: Set[str] = set()  # đã báo "còn 5 phút" hôm nay (khóa "app:x"/"cat:y")
        self.on_budget_warning: Optional[Callable[[str, str], None]] = None  # (tiêu đề, nội dung)
        # Trang web tính vào nhóm nào, và báo bộ lọc DNS nhóm nào vừa hết / vừa có thêm giờ
        self.site_group: Callable[[str], Optional[str]] = lambda site: None
        self.on_spent_groups: Optional[Callable[[Dict[str, str]], None]] = None
        self._spent_groups: Dict[str, str] = {}
        self._front_site: tuple = ("", None)  # (trang con đang xem, nhóm được tính phút)
        self._rule_owner: Optional[str] = None
        self._rule_updated_at: Optional[str] = None
        self._hash_cache = ExecutableHashCache()
        # Bộ gỡ cài đặt của OGK không bao giờ bị đóng (danh mục cấm #2, agent/uninstaller.py)
        self.uninstaller = UninstallerMatcher()
        self.call_apps = CallApps()  # Zalo thật: khóa máy vẫn nghe được cuộc gọi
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
        app_budgets: Optional[Dict[str, int]] = None,
        app_extra_minutes: Optional[Dict[str, int]] = None,
        extra_date: Optional[str] = None,
        category_extra_minutes: Optional[Dict[str, int]] = None,
    ):
        self._blocked_apps = [n for n in (_norm(a) for a in (blocked_apps or [])) if n]
        self._blocked_hashes = {
            str(k).lower(): str(v).lower() for k, v in (blocked_app_hashes or {}).items() if v
        }
        self._blocked_categories = set(blocked_categories or [])
        self._allowlist_mode = bool(allowlist_mode)
        self._allowed_apps = {n for n in (_norm(a) for a in (allowed_apps or [])) if n}
        self._allowed_hashes = {_norm(k): str(v).lower() for k, v in (allowed_app_hashes or {}).items() if v}
        # Giới hạn riêng hiệu lực hôm nay = phút bố mẹ đặt + phút bố mẹ vừa cộng thêm khi con
        # "xin thêm giờ cho ứng dụng X / nhóm Y" (server ký kèm luật, hết hạn qua ngày)
        self._category_base = _minutes_map(category_budgets)
        self._app_base = _minutes_map(app_budgets, key=_norm)
        self._granted = (
            extra_date,
            _minutes_map(app_extra_minutes, key=_norm),
            _minutes_map(category_extra_minutes),
        )
        self._recompute_budgets()
        self._refresh_category_used()
        self._rule_owner = updated_by
        self._rule_updated_at = updated_at
        logger.info(
            f"Luật ứng dụng: {len(self._blocked_apps)} tên, {len(self._blocked_hashes)} SHA-256, "
            f"nhóm {sorted(self._blocked_categories)}, ngân sách {self._category_budgets}, "
            f"ngân sách từng app {self._app_budgets}, "
            f"danh sách cho phép={'BẬT' if self._allowlist_mode else 'tắt'} "
            f"({len(self._allowed_apps)} tên, {len(self._allowed_hashes)} SHA-256)"
        )

    def _recompute_budgets(self) -> None:
        """Gọi khi nhận luật và khi sang ngày: phút cộng thêm chỉ dùng cho đúng ngày
        bố mẹ duyệt, kể cả khi máy đang offline."""
        day, app_extra, cat_extra = self._granted
        if day and str(day) != clock.today_str():
            app_extra, cat_extra = {}, {}
        self._app_extra = {a: m for a, m in app_extra.items() if a in self._app_base and m > 0}
        self._app_budgets = {a: b + self._app_extra.get(a, 0) for a, b in self._app_base.items()}
        self._category_extra = {c: m for c, m in cat_extra.items() if c in self._category_base and m > 0}
        self._category_budgets = {
            c: b + self._category_extra.get(c, 0) for c, b in self._category_base.items()
        }

    # ==========================================
    # Ngân sách theo nhóm (spec F1 — NÊN CÓ)
    # ==========================================
    def _refresh_category_used(self) -> None:
        """Phút tiền cảnh hôm nay theo nhóm và theo từng ứng dụng có ngân sách
        (cùng 1 nguồn: bộ đếm hôm nay của cache — 2 bộ đếm độc lập)."""
        if not (self._category_budgets or self._app_budgets) or self.cache is None:
            self._category_used, self._app_used = {}, {}
            self._tell_spent_groups()
            return
        try:
            today = self.cache.get_today_activity() or {}
        except Exception:
            return
        apps, web = today.get("apps", {}), today.get("web", {})
        used: Dict[str, float] = {}
        app_used: Dict[str, float] = {}
        for app, secs in apps.items():
            minutes = float(secs or 0) / 60.0
            cat = classify_app(app)
            if cat in self._category_budgets:
                used[cat] = used.get(cat, 0.0) + minutes
            key = _norm(app)
            if key in self._app_budgets:
                app_used[key] = app_used.get(key, 0.0) + minutes
        for cat, secs in web.items():
            if cat in self._category_budgets:
                used[cat] = used.get(cat, 0.0) + secs / 60.0
        # Phút xem trang đã tính vào nhóm của trang: không tính lần nữa cho trình duyệt
        if CAT_UNCLASSIFIED in used:
            used[CAT_UNCLASSIFIED] = max(0.0, used[CAT_UNCLASSIFIED] - sum(web.values()) / 60.0)
        self._category_used = used
        self._app_used = app_used
        self._warn_budgets()
        self._tell_spent_groups()

    def _tell_spent_groups(self) -> None:
        """Nhóm vừa hết giờ → bộ lọc DNS chặn trang của nhóm; được cho thêm giờ / sang ngày
        mới → mở lại."""
        spent = {c: text for c in self._category_budgets if (text := self._category_spent_reason(c))}
        if spent == self._spent_groups or self.on_spent_groups is None:
            return
        new, self._spent_groups = set(spent) - set(self._spent_groups), spent
        self.on_spent_groups(spent)
        site, group = self._front_site
        if group in new and not self._is_locked:
            # Báo ngay: phần video đã tải sẵn còn chạy tiếp một lúc mà trình duyệt chưa hỏi DNS
            notifications.add(
                kind="web_blocked",
                subject=site,
                reason=spent[group],
                rule_owner=self._rule_owner,
                rule_updated_at=self._rule_updated_at,
                budget_category=group,
            )

    BUDGET_WARN_MINUTES = 5

    def _warn_budgets(self) -> None:
        """Báo trẻ trước 5 phút khi 1 ứng dụng / 1 nhóm sắp hết thời gian riêng (mỗi mục
        1 lần/ngày; được bố mẹ cho thêm giờ thì báo lại khi sắp hết phần thêm đó)."""
        if self.on_budget_warning is None:
            return
        items = [
            (f"app:{a}", f"ứng dụng '{a}'", b, self._app_used.get(a, 0.0))
            for a, b in self._app_budgets.items()
        ]
        items += [
            (f"cat:{c}", f"nhóm '{CATEGORY_LABELS_VI.get(c, c)}'", b, self._category_used.get(c, 0.0))
            for c, b in self._category_budgets.items()
        ]
        for key, label, budget, used in items:
            if budget - used > self.BUDGET_WARN_MINUTES:
                self._budget_warned.discard(key)
                continue
            if key in self._budget_warned or budget <= self.BUDGET_WARN_MINUTES:
                continue
            if budget - self.BUDGET_WARN_MINUTES <= used < budget:
                self._budget_warned.add(key)
                try:
                    self.on_budget_warning(
                        "Sắp hết giờ",
                        f"Còn khoảng {int(budget - used + 0.5)} phút cho {label} hôm nay — em lưu bài nhé.",
                    )
                except Exception:
                    logger.debug("Không gửi được cảnh báo ngân sách", exc_info=True)

    def app_status(self) -> List[dict]:
        """[{app, used_minutes, budget_minutes[, extra_minutes]}] cho khay / trạng thái
        (budget_minutes đã gồm phút bố mẹ cộng thêm hôm nay = extra_minutes)."""
        out = []
        for a, b in sorted(self._app_budgets.items()):
            item = {"app": a, "used_minutes": int(self._app_used.get(a, 0.0)), "budget_minutes": b}
            if self._app_extra.get(a):
                item["extra_minutes"] = self._app_extra[a]
            out.append(item)
        return out

    def app_budget_exhausted(self, name: str) -> bool:
        """Ứng dụng đang bị đóng vì HẾT GIỜ RIÊNG (không vì danh sách chặn / khóa máy):
        cửa sổ báo cho con nút "Xin thêm giờ cho …" thay cho "bị chặn nhầm"."""
        name = _norm(name)
        budget = self._app_budgets.get(name)
        return (
            budget is not None
            and not self._is_locked
            and name not in self._blocked_apps
            and self._app_used.get(name, 0.0) >= budget
        )

    def _category_spent_reason(self, cat: str) -> Optional[str]:
        """Câu báo cho con khi nhóm đã hết giờ hôm nay, None nếu nhóm còn giờ / không giới hạn."""
        budget = self._category_budgets.get(cat)
        if budget is None or self._category_used.get(cat, 0.0) < budget:
            return None
        return (
            f"Đã dùng hết {budget} phút cho nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' hôm nay "
            f"— ứng dụng, trang web của nhóm khác vẫn dùng được"
        )

    def _spent_category(self, reason: str) -> Optional[str]:
        """Nhóm hết giờ đã làm ứng dụng bị đóng với lý do này: cửa sổ báo cho con nút
        "Xin thêm giờ cho nhóm …" thay cho "bị chặn nhầm"."""
        return next((c for c in self._category_budgets if self._category_spent_reason(c) == reason), None)

    def category_status(self) -> List[dict]:
        """[{category, label, used_minutes, budget_minutes[, extra_minutes]}] cho khay / trạng thái
        (budget_minutes đã gồm phút bố mẹ cộng thêm hôm nay = extra_minutes)."""
        out = []
        for c, b in sorted(self._category_budgets.items()):
            item = {
                "category": c,
                "label": CATEGORY_LABELS_VI.get(c, c),
                "used_minutes": int(self._category_used.get(c, 0.0)),
                "budget_minutes": b,
            }
            if self._category_extra.get(c):
                item["extra_minutes"] = self._category_extra[c]
            out.append(item)
        return out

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
        # Bản cài: khay OGK.exe / OGK-GhepDoi.exe trong thư mục cài (xem is_ogk_binary)
        info = getattr(proc, "info", None) or {}
        try:
            exe = info.get("exe") if "exe" in info else proc.exe()
        except Exception:
            exe = None
        if is_ogk_binary(exe):
            return True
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
        calls = self._call_app(name, pid, exe)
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
            if self._emergency_call(name, pid, exe):
                return None, False  # NT6: khóa máy không cắt đường gọi điện (Phone Link)
            if not calls:
                return self._lock_reason or "Máy đang bị khóa", True
            # Zalo thật: để chạy cho cuộc gọi tới, trừ khi luật của bố mẹ ở dưới chặn nó
        if calls:
            name = call_app_owner(name)  # cửa sổ gọi (ZaloCall) theo luật đặt cho Zalo
        if name in self._blocked_apps:
            return f"Ứng dụng '{name}' nằm trong danh sách bố mẹ chặn", False
        if self._blocked_hashes:
            exe_path = exe or process_executable_path(name, pid)
            digest = self._hash_cache.get_or_compute(exe_path) if exe_path else None
            if digest and digest in self._blocked_hashes.values():
                return f"Ứng dụng '{name}' bị chặn (nhận diện theo mã băm tệp, dù đã đổi tên)", False
        app_budget = self._app_budgets.get(name)
        if app_budget is not None and self._app_used.get(name, 0.0) >= app_budget:
            return (
                f"Ứng dụng '{name}' đã dùng hết {app_budget} phút hôm nay — ứng dụng khác vẫn dùng được"
            ), False
        cat = classify_app(name)
        if cat in self._blocked_categories:
            return f"Ứng dụng thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' mà bố mẹ chặn", False
        spent = self._category_spent_reason(cat)
        if spent:
            return spent, False
        if (
            self._allowlist_mode
            and not self._allowlisted(name, pid, exe)
            and not (calls and name in self._allowed_apps)
            and not self._emergency_call(name, pid, exe)
        ):
            return f"Ứng dụng '{name}' chưa có trong danh sách bố mẹ cho phép", True
        return None, False

    @staticmethod
    def _emergency_call(name: str, pid: Optional[int], exe: Optional[str]) -> bool:
        """Phone Link thật (xem shared.allowlist.is_emergency_call_app)."""
        if name not in EMERGENCY_CALL_APPS:
            return False
        if exe is None and pid is not None:
            exe = process_executable_path(name, pid)
        return is_emergency_call_app(name, exe)

    def _call_app(self, name: str, pid: Optional[int], exe: Optional[str]) -> bool:
        """Zalo thật (agent/call_apps.py). Đang kiểm chữ ký (vài giây đầu) thì chưa đóng vội."""
        if call_app_owner(name) is None:
            return False
        if exe is None and pid is not None:
            exe = process_executable_path(name, pid)
        return self.call_apps.genuine(name, exe) is not False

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
            # Phần giờ còn giữ thuộc NGÀY CŨ: ghi vào giây cuối của ngày đó
            now = clock.local_now()
            passed = now - now.replace(hour=0, minute=0, second=0, microsecond=0)
            slept_days = (now.date() - date.fromisoformat(self._day)).days - 1  # máy ngủ qua nhiều ngày
            passed += timedelta(days=max(0, slept_days), seconds=1)
            self._flush_all_tracked(ts=datetime.now(timezone.utc) - passed)
            self._day = today
            self._budget_warned = set()
            self._recompute_budgets()

        self._refresh_category_used()
        sample = self.probe.sample() if self.probe else {}
        fg_pid = sample.get("foreground_pid")
        active = self.is_user_active(sample)
        self._front_site = ("", None)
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
                    if active and is_browser(name):
                        self._track_site(sample.get("foreground_site") or "", elapsed)
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue

        for pid in [p for p in self._tracked if p not in alive]:
            self._finish(pid)
        # Ứng dụng đã rời cửa sổ trước nhưng vẫn chạy (Discord thu xuống khay): vẫn
        # chốt phần giờ đã dùng, không giữ tới lúc tiến trình thoát (máy ảo 17/12)
        now = time.monotonic()
        for t in self._tracked.values():
            self._checkpoint(t, now)
        for pid in [p for p in self._kill_failed if p not in alive]:
            self._kill_failed.pop(pid, None)

    def _track_foreground(self, pid: int, name: str, seconds: float):
        t = self._tracked.get(pid)
        now = time.monotonic()
        if t is None:
            t = self._tracked[pid] = {"name": name, "fg_seconds": 0.0, "since": now}
            self.event_queue.app_start(name)
        t["fg_seconds"] += seconds
        self._checkpoint(t, now)
        if self.cache is not None and seconds > 0:
            try:
                self.cache.add_app_seconds(name, seconds)
            except Exception:
                pass

    def _track_site(self, site: str, seconds: float) -> None:
        """Con đang xem trang `site`: cộng phút vào nhóm của trang."""
        group = self.site_group(site) if site else None
        self._front_site = (site, group)
        if group and self.cache is not None:
            self.cache.add_web_seconds(group, seconds)

    def _checkpoint(self, t: dict, now: float) -> None:
        """Mỗi APP_CHECKPOINT_SECONDS gửi phần giờ đã dùng của ứng dụng còn chạy
        (app_stop từng phần; server cộng duration_sec nên không đếm trùng)."""
        if now - t.get("since", now) < APP_CHECKPOINT_SECONDS:
            return
        t["since"] = now
        if t["fg_seconds"] >= 1:
            secs = int(t["fg_seconds"])
            self.event_queue.app_stop(t["name"], secs)
            t["fg_seconds"] -= secs

    def _finish(self, pid: int, ts: Optional[datetime] = None):
        t = self._tracked.pop(pid, None)
        if t:
            self.event_queue.app_stop(t["name"], int(t["fg_seconds"]), **({"ts": ts} if ts else {}))

    def _flush_all_tracked(self, ts: Optional[datetime] = None):
        for pid in list(self._tracked):
            self._finish(pid, ts)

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
                budget_app=name if self.app_budget_exhausted(name) else None,
                budget_category=self._spent_category(reason),
            )
            if self.on_block_attempt:
                try:
                    self.on_block_attempt(name, reason)
                except Exception:
                    pass
            self._finish(proc.pid)  # chốt phần giờ đã dùng (≤ 5 phút cuối) trước khi đóng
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
