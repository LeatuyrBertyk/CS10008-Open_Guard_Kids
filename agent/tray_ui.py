"""Tray UI — giao diện của TRẺ (chạy trong phiên người dùng).

- NT1: biểu tượng LUÔN hiện ở khay + thông báo khi khởi động. Không có chế
  độ ẩn: nếu không hiển thị được biểu tượng, báo service (agent tự dừng — F5).
- NT4: mỗi lần chặn hiện popup nêu LÝ DO + AI đặt luật, kèm nút "Con nghĩ
  bị chặn nhầm".
- F1: cảnh báo 10/5/1 phút trước khi hết giờ / tới giờ nghỉ.
- NT6: màn hình khóa luôn hiện số khẩn cấp 111 / 113 / 114 / 115; trang
  trường học và cổng khẩn cấp vẫn mở được.
- NT5: "Hôm nay em đã dùng gì", báo cáo 7 ngày (cùng dữ liệu bố mẹ thấy)
  và nhật ký bố mẹ thay đổi luật.

Mọi thao tác Tk chạy trên luồng chính; luồng nền chỉ gọi LocalServer rồi
đẩy kết quả vào hàng đợi.
"""

import ctypes
import logging
import queue
import socket
import threading
import time
from collections import deque
from datetime import datetime, timedelta
from typing import Callable, Optional
from urllib.parse import quote

import requests

from agent.browser_site import BrowserSiteReader
from agent.call_apps import CallApps
from shared.allowlist import call_app_owner
from shared.classification import CATEGORIES, CATEGORY_LABELS_VI, category_members
from shared.constants import CHILD_REPORT_DAYS, LOCAL_IPC_HOST, LOCAL_IPC_PORT
from shared.schedule import compact_schedule

logger = logging.getLogger("ogk.agent.tray")

try:
    import pystray
    from PIL import Image, ImageDraw
    from pystray import MenuItem as Item

    HAS_PYSTRAY = True
except ImportError:  # pragma: no cover
    HAS_PYSTRAY = False

try:
    import tkinter as tk
    from tkinter import messagebox, ttk

    HAS_TK = True
except ImportError:  # pragma: no cover
    HAS_TK = False

POLL_SECONDS = 2
ACTIVITY_SECONDS = 15
ICON_CHECK_SECONDS = 10
ICON_GIVE_UP_SECONDS = 300  # thanh tác vụ từ chối biểu tượng lâu hơn mức này → agent dừng (F5)
SERVICE_LOST_SECONDS = 30
FALSE_BLOCK_PREFILL_MINUTES = 10  # lần chặn cũ hơn thì không đoán đó là thứ con muốn báo
DATA_REFRESH_SECONDS = 10  # tab "Hôm nay" / "Những ngày qua" đang mở: hỏi lại số liệu
TOAST_GAP_SECONDS = 6  # thông báo sau đè mất thông báo trước nếu hiện sát nhau
# Cảnh báo sắp hết giờ tự đóng sau 45 giây (biểu tượng khay vẫn đổi màu cam/đỏ)
WARNING_AUTOCLOSE_MS = 45_000

# Bảng màu Fluent, khớp giao diện web (server/static/style.css)
BLUE, GREEN, ORANGE, RED, GREY = "#0f6cbd", "#107c10", "#bc4b09", "#c50f1f", "#616161"

# Các tab của bảng thông tin (InfoWindow); menu khay mở thẳng theo chỉ số này
TAB_NOW, TAB_TASKS, TAB_TODAY, TAB_WEEK, TAB_HISTORY, TAB_ABOUT = range(6)
TAB_TITLES = (
    "Bây giờ",
    "Nhiệm vụ",
    "Hôm nay em đã dùng gì",
    "Những ngày qua",
    "Bố mẹ đã thay đổi gì",
    "Phần mềm này làm gì?",
)

ACTION_VI = {
    "update_policy": "thay đổi luật dùng máy",
    "respond_request": "trả lời yêu cầu của con",
    "lock_device": "khóa máy từ xa",
    "unlock_device": "mở khóa máy",
    "add_time": "cộng thêm giờ",
    "device_enroll": "ghép đôi máy này",
    "device_reenroll": "ghép lại máy này",
    "remove_device": "gỡ máy này",
    "delete_all_data": "xóa toàn bộ dữ liệu",
    "create_child_viewer": "tạo tài khoản xem cho con",
    "update_child": "sửa hồ sơ của con",
    "clock_tamper": "phát hiện đồng hồ máy bị chỉnh lùi",
    "policy_tampered": "phát hiện luật trên máy bị sửa",
    "offline_fail_closed": "khóa máy vì mất liên lạc quá lâu",
    "local_data_deleted": "đã xóa dữ liệu trên máy",
    "tray_unavailable": "biểu tượng phần mềm không hiển thị được",
    "tray_restarted": "biểu tượng phần mềm bị tắt và đã tự chạy lại",
    "child_account_admin": "tài khoản dùng máy có quyền quản trị",
    "agent_uninstalled": "phần mềm OGK bị gỡ khỏi máy",
    "create_task": "giao nhiệm vụ",
    "cancel_task": "hủy nhiệm vụ",
    "create_child": "thêm hồ sơ của con",
    "create_enroll_code": "tạo mã ghép đôi",
    "retention_purge": "tự xóa dữ liệu cũ (quá hạn lưu)",
    "totp_enabled": "bật xác thực hai lớp cho tài khoản",
    "totp_disabled": "tắt xác thực hai lớp cho tài khoản",
    "totp_reset_local": "tắt xác thực hai lớp trên máy chủ",
    "register": "tạo tài khoản phụ huynh",
    "change_password": "đổi mật khẩu",
}
REQUEST_VI = {
    "extra_time": "xin thêm giờ",
    "report_false_block": "báo bị chặn nhầm",
    "unlock": "xin mở khóa máy",
    "task_done": "báo làm xong nhiệm vụ",
}
REQUEST_STATUS_VI = {
    "pending": "bố mẹ chưa trả lời",
    "approved": "đồng ý",
    "rejected": "chưa đồng ý",
    "expired": "hết hạn",
}
FIELD_VI = {
    "max_minutes_per_day": "giờ ngày thường",
    "weekend_max_minutes_per_day": "giờ cuối tuần",
    "blocked_apps": "ứng dụng bị chặn",
    "blocked_domains": "trang web bị chặn",
    "allowed_domains": "trang web luôn cho phép",
    "domain_categories": "trang web bố mẹ tự xếp nhóm",
    "school_url": "trang web của trường",
    "schedule": "lịch dùng máy",
    "bedtime_start": "giờ đi ngủ",
    "bedtime_end": "giờ thức dậy",
    "blocked_categories": "nhóm nội dung bị chặn",
    "safesearch_enabled": "tìm kiếm an toàn",
    "blocked_app_hashes": "ứng dụng bị chặn theo tệp",
    "allowed_app_hashes": "ứng dụng được phép theo tệp",
    "app_allowlist_mode": "chỉ dùng ứng dụng được phép",
    "allowed_apps": "ứng dụng được phép",
    "category_budgets": "thời gian riêng cho từng nhóm",
    "app_budgets": "thời gian riêng cho từng ứng dụng",
    "quota_exempt_categories": "nhóm không tính vào giờ dùng máy",
    "name": "tên",
    "birth_year": "năm sinh",
}


# ==========================================
# Kênh tới service
# ==========================================
class TrayClient:
    def __init__(self, base: Optional[str] = None, token: Optional[str] = None):
        from agent.local_server import token_path

        self.base = base or f"http://{LOCAL_IPC_HOST}:{LOCAL_IPC_PORT}"
        if token is None:
            p = token_path()
            token = p.read_text().strip() if p.exists() else ""
        self.token = token

    def _h(self):
        return {"Authorization": "Bearer " + self.token}

    def get(self, path: str, default=None, timeout: float = 3):
        try:
            r = requests.get(self.base + path, headers=self._h(), timeout=timeout)
            return (
                r.json()
                if r.status_code == 200
                else (default if default is not None else {"error": r.status_code})
            )
        except Exception as e:
            return default if default is not None else {"error": str(e)}

    def post(self, path: str, body: dict, timeout: float = 15) -> dict:
        try:
            r = requests.post(self.base + path, json=body, headers=self._h(), timeout=timeout)
            return r.json()
        except requests.ReadTimeout:
            return {
                "ok": False,
                "error": "Gửi lâu hơn bình thường, có thể đã tới bố mẹ rồi. Con chờ vài phút, "
                "chưa thấy trả lời thì bấm gửi lại nhé.",
            }
        except Exception as e:
            return {"ok": False, "error": f"Không nói chuyện được với phần mềm ({e})"}

    # Tên cũ
    def get_state(self):
        return self.get("/state")

    def get_usage_stats(self, days: int = 7):
        return self.get(f"/usage-stats?days={days}")

    def get_audit_log(self, page: int = 1, page_size: int = 20):
        return self.get("/audit-log")

    def get_block_notifications(self):
        return self.get("/notifications", {"items": []}).get("items", [])


# ==========================================
# Biểu tượng
# ==========================================
def create_icon_image(color: str = BLUE):
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(32, 4), (58, 14), (54, 42), (32, 60), (10, 42), (6, 14)], fill=color)
    d.text((19, 24), "OGK", fill="white")
    return img


# NT1: ghim biểu tượng khay (dùng chung với ứng dụng OGK Phụ huynh)
from shared.win_tray import clip_notification, log_ui_error, promote_tray_icon  # noqa: E402,F401


def quota_breakdown(st: dict) -> str:
    """'Đã dùng X trên Y (Z ngày thường + N phút bố mẹ cho thêm hôm nay).'

    Tách phần bố mẹ cho thêm hôm nay ra: bố mẹ hạ hạn mức mà số phút còn lại
    vẫn nhiều thì con (và bố mẹ) hiểu vì sao (thử máy ảo 17/12)."""
    used, limit = int(st.get("usage_minutes_today") or 0), int(st.get("limit_today") or 0)
    policy = st.get("current_policy") or {}
    # granted_today: phút cộng thêm CÒN hiệu lực (luật của hôm qua thì đã hết, B4)
    granted = int(st.get("granted_today", policy.get("granted_minutes_today")) or 0)
    day = "cuối tuần" if st.get("is_weekend") else "ngày thường"
    head = f"Đã dùng {_fmt_minutes(used)} trên {_fmt_minutes(limit)}"
    if 0 < granted <= limit:
        return f"{head} ({_fmt_minutes(limit - granted)} {day} + {_fmt_minutes(granted)} bố mẹ cho thêm hôm nay)."
    return f"{head} ({day})."


def weekend_minutes(policy: dict) -> int:
    """Hạn mức cuối tuần để hiện; để trống = như ngày thường, còn 0 là KHÔNG được dùng."""
    m = policy.get("weekend_max_minutes")
    return int((policy.get("weekday_max_minutes") if m is None else m) or 0)


def _fmt_minutes(m) -> str:
    if 0 < float(m or 0) < 1:
        return "< 1 phút"
    m = int(round(float(m or 0)))
    if m < 60:
        return f"{m} phút"
    return f"{m // 60} giờ" + (f" {m % 60} phút" if m % 60 else "")


def _has_taskbar() -> bool:
    return bool(ctypes.windll.user32.FindWindowW("Shell_TrayWnd", None))


# ==========================================
# Ứng dụng khay
# ==========================================
class TrayUI:
    def __init__(self, client: Optional[TrayClient] = None, on_quit: Optional[Callable[[], None]] = None):
        self.client = client or TrayClient()
        self.on_quit = on_quit
        self.q: "queue.Queue" = queue.Queue()
        self.root = None
        self.icon = None
        self.state: dict = {}
        self._stop = threading.Event()
        self._seen_warning = None
        self._seen_notices: Optional[set] = None  # None: khay vừa mở, chưa hỏi service lần nào
        self._toasts: deque = deque()  # thông báo chờ hiện: Windows chỉ hiện một cái mỗi lúc
        self._last_toast = 0.0
        self._shown_notifications: set = set()
        self._overlay = None
        self._countdown = None  # cửa sổ đếm ngược trước khi bị khóa từ xa
        self._info = None
        self._popup_open = False
        self._last_color = None
        self._last_contact = 0.0  # time.monotonic() lần cuối hỏi được service
        self._offline = False
        self._dialogs: dict = {}  # key → Toplevel đang mở (mỗi loại một cửa sổ)
        self._sites = BrowserSiteReader()  # trang web đang mở, để tính phút cho nhóm của trang

    # ---------- vòng đời ----------
    def run(self) -> int:
        """Chạy UI (chặn tới khi thoát). Trả 0 nếu ổn, 2 nếu KHÔNG hiển thị được biểu tượng."""
        if not HAS_TK or not HAS_PYSTRAY:
            self._report_unavailable("Thiếu tkinter hoặc pystray/Pillow")
            return 2
        try:
            self.root = tk.Tk()
            self.root.withdraw()
            self.root.title("OGK Parental Control")
            from agent.paths import apply_window_icon

            apply_window_icon(self.root)  # mọi cửa sổ con (Toplevel) dùng chung biểu tượng
        except Exception as e:
            self._report_unavailable(f"Không mở được giao diện: {e}")
            return 2
        try:
            self.icon = pystray.Icon(
                "ogk_agent",
                create_icon_image(BLUE),
                "OGK Parental Control — bố mẹ đang hỗ trợ con dùng máy",
                self._menu(),
            )
            self.icon.run_detached()
            time.sleep(0.5)
            self.icon.visible = True
        except Exception as e:
            self._report_unavailable(f"Không hiển thị được biểu tượng khay: {e}")
            return 2
        self.client.post("/tray-status", {"available": True}, timeout=3)
        self._show_startup_notification()
        threading.Thread(target=self._keep_icon_loop, daemon=True, name="tray-icon").start()
        threading.Thread(target=self._promote_icon_loop, daemon=True, name="tray-promote").start()
        threading.Thread(target=self._poll_loop, daemon=True, name="tray-poll").start()
        self.root.after(200, self._drain)
        try:
            self.root.mainloop()
        finally:
            self._stop.set()
            self._sites.stop()
            try:
                self.icon.stop()
            except Exception:
                pass
        return 0

    def _icon_shown(self) -> bool:
        """Thanh tác vụ có đang giữ biểu tượng không. pystray bỏ qua kết quả của Shell_NotifyIcon
        nên icon.visible luôn True; lệnh sửa (không đổi gì) chỉ thành công khi biểu tượng có thật."""
        from pystray._util import win32

        data = win32.NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(win32.NOTIFYICONDATAW), hWnd=self.icon._hwnd, hID=id(self.icon)
        )
        return bool(win32.Shell_NotifyIcon(win32.NIM_MODIFY, data))

    def _keep_icon_loop(self):
        """NT1/F5: lúc vừa đăng nhập Explorer còn bận, hay từ chối biểu tượng → thêm lại mỗi 10
        giây; quá 5 phút vẫn không được thì báo service để agent tự dừng. Không có thanh tác vụ
        (Explorer bị tắt) thì không tính giờ: nếu tính, con tắt Explorer là thoát được."""
        missing_since = None
        while not self._stop.is_set():
            try:
                if self._icon_shown():
                    if missing_since is not None:
                        logger.info("Biểu tượng khay đã hiện lại")
                        self._show_startup_notification()  # thông báo trước mất theo biểu tượng
                    missing_since = None
                elif not _has_taskbar():
                    missing_since = None  # Explorer mở lại thì pystray tự thêm biểu tượng
                else:
                    if missing_since is None:
                        missing_since = time.monotonic()
                        logger.warning("Thanh tác vụ chưa nhận biểu tượng khay — thêm lại")
                    elif time.monotonic() - missing_since >= ICON_GIVE_UP_SECONDS:
                        self._report_unavailable("Thanh tác vụ không nhận biểu tượng khay")
                        self.stop()
                        return
                    self.icon.visible = False
                    self.icon.visible = True
            except Exception as e:
                logger.debug(f"Không kiểm được biểu tượng khay: {e}")
            self._stop.wait(ICON_CHECK_SECONDS)

    def _promote_icon_loop(self):
        """Explorer chỉ ghi mục NotifyIconSettings sau khi biểu tượng hiện lần
        đầu → thử vài lần trong 1 phút đầu. Chỉ bản cài (OGK.exe), không ghim
        python.exe khi chạy từ mã nguồn."""
        import sys

        from agent.paths import is_frozen

        if not is_frozen():
            return
        for _ in range(6):
            if self._stop.wait(10):
                return
            try:
                if promote_tray_icon(sys.executable):
                    logger.info("Đã ghim biểu tượng khay ra thanh tác vụ (NT1)")
                    return
            except Exception as e:
                logger.debug(f"Không ghim được biểu tượng khay: {e}")

    def stop(self):
        self._stop.set()
        if self.root is not None:
            self.q.put(("quit",))

    def _report_unavailable(self, why: str):
        logger.error(f"KHÔNG hiển thị được biểu tượng khay: {why}")
        self.client.post("/tray-status", {"available": False, "error": why}, timeout=3)

    def _menu(self):
        return pystray.Menu(
            Item("Mở bảng thông tin", lambda *_: self.q.put(("info", TAB_NOW)), default=True),
            Item("Hôm nay em đã dùng gì", lambda *_: self.q.put(("info", TAB_TODAY))),
            Item("Xin thêm giờ", lambda *_: self.q.put(("extra",))),
            Item("Nhiệm vụ bố mẹ giao", lambda *_: self.q.put(("info", TAB_TASKS))),
            Item("Con nghĩ bị chặn nhầm", lambda *_: self.q.put(("false_block", None))),
            Item("Phần mềm này làm gì?", lambda *_: self.q.put(("info", TAB_ABOUT))),
        )

    def _show_startup_notification(self):
        try:
            self.icon.notify(
                "Phần mềm quản lý của bố mẹ đang chạy. Bấm vào biểu tượng khiên để "
                "xem thời gian còn lại và luật đang áp dụng.",
                "OGK đã khởi động",
            )
        except Exception:
            pass

    # ---------- luồng nền ----------
    def _poll_loop(self):
        from agent import activity

        last_act = 0.0
        locked = False
        site = ""
        self._last_contact = time.monotonic()
        while not self._stop.is_set():
            try:
                # Đang khóa: báo cửa sổ mỗi 2 giây để service đóng ngay ứng dụng vừa mở.
                # Con chuyển sang trang khác: báo ngay để phút không tính nhầm nhóm
                now_site = self._sites.current(activity.foreground_pid())
                every = POLL_SECONDS if locked else ACTIVITY_SECONDS
                if now_site != site or time.time() - last_act >= every:
                    last_act, site = time.time(), now_site
                    self.client.post(
                        "/activity", {**activity.local_sample(), "foreground_site": site}, timeout=3
                    )
                st = self.client.get("/state", {})
                locked = bool(st.get("is_locked")) if isinstance(st, dict) else False
                if isinstance(st, dict) and "category_budgets" in st:
                    self._sites.watch(bool(st["category_budgets"]) and not locked)
                self._track_service(st, time.monotonic())
                notes = self.client.get("/notifications", {"items": []}).get("items", [])
                unread = [
                    n for n in notes if not n.get("read") and n.get("id") not in self._shown_notifications
                ]
                if unread:
                    self.q.put(("block", unread[-1]))
                    self.client.post("/notifications/read", {"ids": [n.get("id") for n in unread]}, timeout=3)
            except Exception as e:  # luồng này dừng là khay đứng ở trạng thái cũ mãi
                log_ui_error(logger, "hỏi trạng thái", e)
            self._stop.wait(POLL_SECONDS)

    def _track_service(self, st, now: float) -> None:
        """Trạng thái mới → vẽ lại; quá 30 giây không hỏi được service → báo một lần."""
        if isinstance(st, dict) and st and "error" not in st:
            self._last_contact, self._offline = now, False
            self.q.put(("state", st))
        elif not self._offline and now - self._last_contact >= SERVICE_LOST_SECONDS:
            self._offline = True
            self.q.put(("offline",))

    def _on_offline(self) -> None:
        """Service dừng: nói thật trên biểu tượng thay vì giữ "Còn 30 phút" mãi. KHÔNG gỡ
        màn khóa ở đây — nếu không, làm service dừng là một cách mở khóa."""
        if self.icon is None:
            return
        self.icon.title = "OGK mất liên lạc với phần mềm quản lý trên máy này — con báo bố mẹ nhé"
        self.icon.icon = create_icon_image(GREY)
        self._last_color = GREY

    def _drain(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle(msg)
            except Exception as e:
                # Một cửa sổ hỏng không được làm dừng vòng này: dừng là khay còn chạy
                # nhưng "đứng", màn khóa không bao giờ hiện nữa
                log_ui_error(logger, str(msg[0]), e)
        if not self._stop.is_set():
            self.root.after(200, self._drain)

    @staticmethod
    def _safely(where: str, fn: Callable, *args) -> None:
        """Chạy một phần của giao diện; phần này lỗi thì các phần sau vẫn chạy."""
        try:
            fn(*args)
        except Exception as e:
            log_ui_error(logger, where, e)

    def _toast(self, title: str, message: str) -> None:
        title, message = clip_notification(title, message)
        self.icon.notify(message, title)

    def _handle(self, msg):
        kind = msg[0]
        if kind == "quit":
            self.root.quit()
        elif kind == "state":
            self._on_state(msg[1])
        elif kind == "offline":
            self._on_offline()
        elif kind == "block":
            self._shown_notifications.add(msg[1].get("id"))
            if not self._machine_only_block(msg[1]):
                self._show_block_popup(msg[1])
        elif kind == "info":
            self._open_info(msg[1])
        elif kind == "extra":
            self._ask_extra_time()
        elif kind == "false_block":
            self._ask_false_block(msg[1])

    def _machine_only_block(self, n: dict) -> bool:
        """Màn khóa đang phủ kín thì con không gõ được địa chỉ nào: trang bị chặn lúc này là do
        tab cũ hay ứng dụng chạy nền tự gọi, và màn khóa đã ghi lý do."""
        lock = self._overlay
        return n.get("type") == "web_blocked" and lock is not None and not lock.browsing()

    def _collect_notices(self, notices) -> None:
        """Thông báo mới của service → hàng chờ, không bỏ cái nào."""
        if not isinstance(notices, list):
            return
        first, seen = self._seen_notices is None, self._seen_notices or set()
        for n in notices:
            if n.get("id") in seen or (first and time.time() * 1000 - n["id"] >= 60_000):
                continue
            self._toasts.append(n)
        self._seen_notices = {n["id"] for n in notices}

    def _show_next_toast(self) -> None:
        if self._toasts and time.monotonic() - self._last_toast >= TOAST_GAP_SECONDS:
            self._last_toast = time.monotonic()
            n = self._toasts.popleft()
            self._toast(n.get("title") or "Thông báo từ bố mẹ", n.get("message") or "")

    # ---------- trạng thái ----------
    def _on_state(self, st: dict):
        self.state = st
        remaining = int(st.get("remaining_minutes") or 0)
        locked = bool(st.get("is_locked"))
        pending = st.get("pending_lock")
        unlimited = bool(st.get("quota_override"))  # bố mẹ đã mở khóa hết giờ cho hôm nay
        color = RED if (locked or pending) else (ORANGE if remaining <= 10 and not unlimited else BLUE)
        if self.icon is not None:
            if locked:
                title = "Máy đang tạm khóa"
            elif pending:
                title = f"Máy sẽ khóa sau {pending.get('seconds_left', 0)} giây — con lưu bài nhé"
            elif unlimited:
                title = "Bố mẹ cho dùng tới hết hôm nay"
            else:
                title = f"Còn {_fmt_minutes(remaining)} hôm nay"
            title += " — OGK"
            try:
                self.icon.title = title[:120]
                if color != self._last_color:
                    self.icon.icon = create_icon_image(color)
                    self._last_color = color
            except Exception:
                pass

        w = st.get("quota_warning") or {}
        if w.get("id") and w.get("id") != self._seen_warning:
            first = self._seen_warning is None
            self._seen_warning = w["id"]
            if not first or (time.time() * 1000 - w["id"]) < 60_000:
                self._safely("cảnh báo sắp hết giờ", self._show_warning, w)
        self._collect_notices(st.get("recent_notices"))
        self._safely("thông báo từ bố mẹ", self._show_next_toast)
        self._safely("đếm ngược", self._update_countdown, pending)
        self._safely("màn khóa", self._update_overlay, locked, st)
        if self._info is not None:
            self._safely("bảng thông tin", self._info.refresh_now, st)

    # ---------- popup ----------
    def _focus_existing(self, key: str, kind: Optional[str] = None) -> bool:
        """Hộp thoại cùng loại đang mở → đưa lên trước thay vì mở thêm cái mới.
        `kind`: các form xin (thêm giờ / chặn nhầm / xong nhiệm vụ / mở khóa) dùng
        chung ô "ask" — chỉ đưa lên khi đúng form đó, form khác thì sẽ bị thay."""
        win = self._dialogs.get(key)
        try:
            if win is not None and win.winfo_exists():
                if kind is not None and getattr(win, "_ogk_kind", None) != kind:
                    return False
                win.deiconify()
                win.lift()
                win.focus_force()
                return True
        except Exception:
            pass
        return False

    def _dialog(
        self,
        title: str,
        color: str = BLUE,
        width: int = 460,
        key: Optional[str] = None,
        kind: Optional[str] = None,
    ):
        """Mỗi ô (key) chỉ có MỘT cửa sổ: mở cái mới thì đóng cái cũ cùng ô,
        để popup không chồng chất lên nhau."""
        if key:
            old = self._dialogs.pop(key, None)
            try:
                if old is not None and old.winfo_exists():
                    old.destroy()
            except Exception:
                pass
        win = tk.Toplevel(self.root)
        win._ogk_kind = kind
        if key:
            self._dialogs[key] = win
        win.title(title)
        win.configure(bg="white")
        win.attributes("-topmost", True)
        win.resizable(False, False)
        head = tk.Frame(win, bg=color)
        head.pack(fill="x")
        tk.Label(
            head,
            text=title,
            bg=color,
            fg="white",
            font=("Segoe UI", 13, "bold"),
            padx=16,
            pady=10,
            anchor="w",
        ).pack(fill="x")
        body = tk.Frame(win, bg="white", padx=18, pady=12)
        body.pack(fill="both", expand=True)
        # KHÔNG đặt chiều cao ở đây: lúc này phần thân còn trống. Đặt cố định
        # (lỗi cũ) làm hộp thoại chỉ cao bằng dải tiêu đề → mất ô nhập, nút
        # "Gửi bố mẹ", số giây đếm ngược. Để Tk tự co giãn theo nội dung, chỉ
        # đặt VỊ TRÍ sau khi người gọi đã thêm xong nội dung (after_idle).
        win.minsize(width, 1)
        win.after_idle(lambda: self._place_dialog(win, width))
        return win, body

    @staticmethod
    def _place_dialog(win, width: int):
        """Góc phải dưới màn hình, chừa chỗ cho thanh tác vụ."""
        try:
            if not win.winfo_exists():
                return
            win.update_idletasks()
            w = max(width, win.winfo_reqwidth())
            h = win.winfo_reqheight()
            x = max(0, win.winfo_screenwidth() - w - 30)
            y = max(20, win.winfo_screenheight() - h - 80)
            win.geometry(f"+{x}+{y}")
        except Exception:
            pass

    @staticmethod
    def _label(parent, text, size=11, bold=False, fg="#242424", wrap=420, **kw):
        lb = tk.Label(
            parent,
            text=text,
            bg=parent["bg"],
            fg=fg,
            justify="left",
            anchor="w",
            wraplength=wrap,
            font=("Segoe UI", size, "bold" if bold else "normal"),
            **kw,
        )
        lb.pack(fill="x", pady=2)
        return lb

    @staticmethod
    def _button(parent, text, cmd, color=BLUE):
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=color,
            fg="white",
            activebackground=color,
            relief="flat",
            font=("Segoe UI", 10, "bold"),
            padx=12,
            pady=5,
            cursor="hand2",
        )
        b.pack(side="left", padx=(0, 8))
        return b

    def _show_block_popup(self, n: dict):
        is_app = n.get("type") == "app_blocked"
        win, body = self._dialog(
            n.get("title") or ("Ứng dụng đã bị dừng" if is_app else "Trang web bị chặn"), RED, key="block"
        )
        self._label(body, n.get("subject", ""), size=12, bold=True)
        self._label(body, f"Lý do: {n.get('reason', '')}")
        self._label(body, n.get("who", "Luật do bố mẹ đặt"), size=9, fg=GREY)
        self._label(
            body, "Đây không phải lỗi mạng hay lỗi máy — phần mềm của bố mẹ đã chặn.", size=9, fg=GREY
        )
        row = tk.Frame(body, bg="white")
        row.pack(fill="x", pady=(10, 0))
        app, category = n.get("budget_app"), n.get("budget_category")
        if app or category:
            # Hết giờ RIÊNG của ứng dụng / nhóm: "bị chặn nhầm" không giúp được gì (bố mẹ
            # đồng ý cũng không cộng giờ — máy ảo 17/12) → xin thêm giờ cho đúng thứ đã hết
            self._button(
                row,
                f"Xin thêm giờ cho {app or _group_name(category)}",
                lambda: (win.destroy(), self._ask_extra_time(app, category)),
                BLUE,
            )
        else:
            self._button(
                row, "Con nghĩ bị chặn nhầm", lambda: (win.destroy(), self._ask_false_block(n)), ORANGE
            )
        self._button(row, "Con hiểu rồi", win.destroy, GREY)
        win.after(30_000, lambda: win.winfo_exists() and win.destroy())

    def _show_warning(self, w: dict):
        rem = int(w.get("remaining_minutes") or 0)
        win, body = self._dialog(
            "Sắp hết giờ dùng máy" if w.get("kind") == "quota" else "Sắp đến giờ nghỉ", ORANGE, key="warning"
        )
        self._label(body, f"Còn {rem} phút", size=20, bold=True, fg=ORANGE)
        self._label(body, w.get("message", ""))
        if w.get("kind") == "quota":
            note = "Khi hết giờ, con còn 60 giây để lưu bài trước khi máy khóa."
        else:
            # Khóa theo lịch không có 60 giây ân hạn: đề bài yêu cầu khóa trong 5 giây
            at = w.get("lock_at")
            note = f"Đúng {at} máy khóa ngay" if at else "Đến giờ nghỉ máy khóa ngay"
            note += ", con lưu bài trước giờ đó nhé."
        self._label(body, note, size=9, fg=GREY)
        row = tk.Frame(body, bg="white")
        row.pack(fill="x", pady=(10, 0))
        self._button(row, "Xin thêm giờ", lambda: (win.destroy(), self._ask_extra_time()), BLUE)
        self._button(row, "Con biết rồi", win.destroy, GREY)
        win.after(WARNING_AUTOCLOSE_MS, lambda: win.winfo_exists() and win.destroy())

    def _ask_extra_time(self, app: Optional[str] = None, category: Optional[str] = None):
        """app / category: xin thêm giờ cho RIÊNG ứng dụng hoặc nhóm vừa hết giờ riêng
        (không cộng vào cả ngày)."""
        what = app or (_group_name(category) if category else "")
        kind = f"extra:{what}" if what else "extra"
        if self._focus_existing("ask", kind):
            return
        win, body = self._dialog(
            f"Xin bố mẹ thêm giờ cho {what}" if what else "Xin bố mẹ thêm giờ", BLUE, key="ask", kind=kind
        )
        if app:
            self._label(body, f"Ứng dụng '{app}' đã hết giờ riêng của hôm nay.", size=9, fg=GREY)
        elif category:
            self._label(
                body,
                f"Các ứng dụng và trang web thuộc {what} dùng chung một số phút, hôm nay đã hết.",
                size=9,
                fg=GREY,
            )
        self._label(body, "Con muốn thêm bao nhiêu phút?")
        minutes = tk.IntVar(value=15)
        row = tk.Frame(body, bg="white")
        row.pack(fill="x")
        for m in (15, 30, 60):
            tk.Radiobutton(
                row, text=f"{m} phút", variable=minutes, value=m, bg="white", font=("Segoe UI", 10)
            ).pack(side="left", padx=4)
        self._label(body, "Con cần thêm giờ để làm gì?")
        txt = tk.Entry(body, font=("Segoe UI", 11))
        txt.pack(fill="x", pady=4)
        txt.focus_set()
        status = self._label(body, "", size=9, fg=GREY)

        def send():
            reason = txt.get().strip()
            if not reason:
                status.config(text="Con viết lý do ngắn gọn nhé.", fg=RED)
                return
            status.config(text="Đang gửi...", fg=GREY)
            payload = {"reason": reason, "extra_minutes": minutes.get()}
            if app:
                payload["app"] = app
            elif category:
                payload["category"] = category
            self._send_async(win, status, "/request-extra-time", payload)

        btns = tk.Frame(body, bg="white")
        btns.pack(fill="x", pady=(8, 0))
        self._button(btns, "Gửi bố mẹ", send, BLUE)
        self._button(btns, "Thôi", win.destroy, GREY)

    def _ask_task_done(self, task: dict):
        """Con báo đã làm xong nhiệm vụ → bố mẹ duyệt thì được thưởng giờ (F1)."""
        kind = f"task:{task.get('id')}"
        if self._focus_existing("ask", kind):
            return
        win, body = self._dialog("Con đã làm xong nhiệm vụ", GREEN, key="ask", kind=kind)
        self._label(body, task.get("title") or "", bold=True)
        self._label(body, f"Bố mẹ đồng ý thì con được thêm {task.get('reward_minutes')} phút hôm nay.")
        self._label(body, "Con muốn nhắn gì thêm cho bố mẹ không? (không bắt buộc)", size=9, fg=GREY)
        txt = tk.Entry(body, font=("Segoe UI", 11))
        txt.pack(fill="x", pady=4)
        status = self._label(body, "", size=9, fg=GREY)

        def send():
            status.config(text="Đang gửi...", fg=GREY)
            self._send_async(
                win, status, "/task-done", {"task_id": task.get("id"), "note": txt.get().strip()}
            )

        btns = tk.Frame(body, bg="white")
        btns.pack(fill="x", pady=(8, 0))
        self._button(btns, "Báo bố mẹ", send, GREEN)
        self._button(btns, "Thôi", win.destroy, GREY)

    def _ask_unlock(self):
        """'Xin bố mẹ chưa khóa' (đang đếm ngược) / 'Xin mở khóa' (đã khóa từ xa)."""
        if self._focus_existing("ask", "unlock"):
            return
        pending = bool((self.state or {}).get("pending_lock"))
        win, body = self._dialog(
            "Xin bố mẹ chưa khóa máy" if pending else "Xin bố mẹ mở khóa máy", BLUE, key="ask", kind="unlock"
        )
        self._label(body, "Con cần dùng máy để làm gì? (bố mẹ sẽ đọc)")
        txt = tk.Entry(body, font=("Segoe UI", 11))
        txt.pack(fill="x", pady=4)
        txt.focus_set()
        if pending:
            self._label(
                body,
                "Đồng hồ vẫn tiếp tục đếm. Con vẫn nên lưu bài trong lúc chờ bố mẹ trả lời.",
                size=9,
                fg=GREY,
            )
        status = self._label(body, "", size=9, fg=GREY)

        def send():
            reason = txt.get().strip()
            if not reason:
                status.config(text="Con viết lý do ngắn gọn nhé.", fg=RED)
                return
            status.config(text="Đang gửi...", fg=GREY)
            self._send_async(win, status, "/request-unlock", {"reason": reason})

        btns = tk.Frame(body, bg="white")
        btns.pack(fill="x", pady=(8, 0))
        self._button(btns, "Gửi bố mẹ", send, BLUE)
        self._button(btns, "Thôi", win.destroy, GREY)

    def _ask_site_group(self):
        """Con tra trước một trang thuộc nhóm nào, thay vì chỉ biết sau khi bị chặn (NT4)."""
        if self._focus_existing("groups"):
            return
        win, body = self._dialog("Trang web thuộc nhóm nào?", BLUE, width=560, key="groups")
        self._label(body, "Con gõ tên trang web, ví dụ youtube.com")
        row = tk.Frame(body, bg="white")
        row.pack(fill="x", pady=4)
        entry = tk.Entry(row, font=("Segoe UI", 11))
        result = self._label(body, "", wrap=520)

        def look(_event=None):
            r = self.client.get(
                "/site-info?domain=" + quote(entry.get().strip()),
                {"ok": False, "error": "Chưa hỏi được phần mềm trên máy. Con thử lại sau ít phút nhé."},
            )
            if not r.get("ok"):
                result.config(text=r.get("error") or "Chưa tra được trang này.", fg=GREY)
                return
            now = f"Đang bị chặn: {r.get('reason')}." if r.get("blocked") else "Con đang vào được trang này."
            result.config(
                text=f"{r['domain']} thuộc nhóm {r['label']}. {now}", fg=RED if r.get("blocked") else GREEN
            )

        self._button(row, "Xem nhóm", look, BLUE).pack_configure(side="right", padx=(8, 0))
        entry.pack(side="left", fill="x", expand=True, ipady=4)
        entry.bind("<Return>", look)
        entry.focus_set()

        self._label(body, "Hoặc chọn một nhóm để xem nhóm đó có những gì:", wrap=520)
        names = [CATEGORY_LABELS_VI[c] for c in CATEGORIES]
        pick = ttk.Combobox(body, values=names, state="readonly", font=("Segoe UI", 10))
        pick.pack(fill="x", pady=4)
        frame = tk.Frame(body, bg="white")
        frame.pack(fill="both", expand=True)
        text = tk.Text(
            frame,
            height=10,
            width=60,
            wrap="word",
            font=("Segoe UI", 10),
            relief="flat",
            bg="#f7f7f7",
            padx=10,
            pady=8,
            state="disabled",
        )
        sb = ttk.Scrollbar(frame, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        text.pack(side="left", fill="both", expand=True)

        def show(_event=None):
            own = ((self.state or {}).get("current_policy") or {}).get("domain_categories") or {}
            text.config(state="normal")
            text.delete("1.0", "end")
            text.insert("end", _category_text(CATEGORIES[max(0, pick.current())], own))
            text.config(state="disabled")

        pick.bind("<<ComboboxSelected>>", show)
        pick.current(0)
        show()
        btns = tk.Frame(body, bg="white")
        btns.pack(fill="x", pady=(10, 0))
        self._button(btns, "Đóng", win.destroy, GREY)

    @staticmethod
    def _just_blocked(n: dict) -> bool:
        """Lần chặn này đủ mới để đoán là thứ con đang muốn báo? Hết giờ riêng của ứng dụng / nhóm
        thì không phải bị chặn nhầm (bố mẹ đồng ý cũng không cộng giờ)."""
        if n.get("budget_app") or n.get("budget_category"):
            return False
        try:
            age = datetime.now() - datetime.fromisoformat(str(n.get("timestamp")))
        except ValueError:
            return False
        return timedelta(0) <= age <= timedelta(minutes=FALSE_BLOCK_PREFILL_MINUTES)

    def _ask_false_block(self, n: Optional[dict]):
        if n is None:
            # Nút chung (menu / bảng thông tin): form đang mở thì đưa lên trước.
            # Bấm từ một popup chặn cụ thể (n có trang/ứng dụng) thì mở form mới cho đúng trang đó.
            if self._focus_existing("ask", "false_block"):
                return
            notes = self.client.get("/notifications", {"items": []}).get("items", [])
            n = notes[-1] if notes and self._just_blocked(notes[-1]) else {}
        win, body = self._dialog("Con nghĩ bị chặn nhầm", BLUE, key="ask", kind="false_block")
        subject = n.get("subject") or ""
        self._label(body, "Trang web hoặc ứng dụng nào bị chặn nhầm?")
        ent_subject = tk.Entry(body, font=("Segoe UI", 11))
        ent_subject.insert(0, subject)
        ent_subject.pack(fill="x", pady=4)
        if subject and n.get("reason"):
            self._label(body, f"Lý do chặn: {n['reason']}", size=9, fg=GREY)
        self._label(body, "Vì sao con cần dùng nó? (bố mẹ sẽ đọc)")
        txt = tk.Entry(body, font=("Segoe UI", 11))
        txt.pack(fill="x", pady=4)
        status = self._label(body, "", size=9, fg=GREY)

        def send():
            reason = txt.get().strip()
            subj = ent_subject.get().strip()
            if not reason or not subj:
                status.config(text="Con điền đủ thông tin nhé.", fg=RED)
                return
            # Con đổi tên thì loại và lý do của lần chặn kia không còn đúng nữa: để agent xét lại
            # là trang hay ứng dụng (dán địa chỉ trang vào thì chỉ tên miền được gửi đi)
            same = subj == subject
            payload = {
                "subject": subj,
                "kind": n.get("type") if same else None,
                "block_reason": n.get("reason") if same else None,
                "reason": reason,
            }
            status.config(text="Đang gửi...", fg=GREY)
            self._send_async(win, status, "/report-false-block", payload)

        btns = tk.Frame(body, bg="white")
        btns.pack(fill="x", pady=(8, 0))
        self._button(btns, "Gửi bố mẹ", send, BLUE)
        self._button(btns, "Thôi", win.destroy, GREY)

    def _send_async(self, win, status, path: str, body: dict):
        """Gửi ở luồng nền, rồi báo KẾT QUẢ THẬT cho trẻ (NT4: không giả vờ)."""
        box: dict = {}
        threading.Thread(
            # agent chờ server tối đa ~30 giây; chờ ít hơn thì báo lỗi khi yêu cầu vẫn đang đi
            target=lambda: box.setdefault("r", self.client.post(path, body, timeout=45)),
            daemon=True,
        ).start()

        def check():
            if not win.winfo_exists():
                return
            done = box.get("r")
            if done is None:
                win.after(200, check)
            elif done.get("ok"):
                status.config(text=done.get("message", "Đã gửi."), fg=GREEN)
                win.after(2500, lambda: win.winfo_exists() and win.destroy())
            else:
                status.config(text=done.get("error", "Chưa gửi được."), fg=RED)

        win.after(200, check)

    # ---------- đếm ngược trước khi khóa từ xa ----------
    def _update_countdown(self, pending: Optional[dict]):
        if pending:
            if self._countdown is not None and self._countdown.pending_id != pending.get("id"):
                self._countdown.close()
                self._countdown = None
            if self._countdown is None:
                self._countdown = LockCountdown(self, pending)
            else:
                self._countdown.sync(pending)
        elif self._countdown is not None:
            # Hết đếm ngược (máy đã khóa → màn hình khóa hiện) hoặc bố mẹ đã hủy
            self._countdown.close()
            self._countdown = None

    # ---------- màn hình khóa ----------
    def _update_overlay(self, locked: bool, st: dict):
        if locked and self._overlay is None:
            before = list(self.root.winfo_children())
            try:
                self._overlay = LockOverlay(self, st)
            except Exception:
                # Dựng dở dang: bỏ cửa sổ hỏng (3 giây sau thử lại), nếu không nó
                # nằm phủ màn hình cả khi máy đã mở khóa
                for win in self.root.winfo_children():
                    if win not in before:
                        win.destroy()
                raise
        elif locked and self._overlay is not None:
            self._overlay.update(st)
        elif not locked and self._overlay is not None:
            self._overlay.close()
            self._overlay = None
            # Windows chỉ hiện một thông báo khay mỗi lúc: bố mẹ vừa nhắn thì không chen câu này
            if not self._toasts and time.monotonic() - self._last_toast >= TOAST_GAP_SECONDS:
                self._toasts.append({"title": "OGK", "message": "Máy đã mở khóa. Chúc con dùng máy vui!"})
                self._safely("thông báo mở khóa", self._show_next_toast)

    # ---------- bảng thông tin ----------
    def _open_info(self, tab: int = 0):
        if self._info is None or not self._info.alive():
            self._info = InfoWindow(self)
        self._info.show(tab)


class LockCountdown:
    """Cửa sổ báo trước khi bố mẹ khóa máy từ xa: đếm ngược để con lưu bài,
    nút "Xin bố mẹ chưa khóa". Luôn nổi trên cùng; đóng được nhưng đếm ngược
    vẫn chạy (biểu tượng khay chuyển đỏ, cửa sổ hiện lại ở 10 giây cuối)."""

    def __init__(self, app: "TrayUI", pending: dict):
        self.app = app
        self.pending_id = pending.get("id")
        self._deadline = time.monotonic() + int(pending.get("seconds_left") or 0)
        self._reshown = False
        quota = pending.get("kind") == "quota"
        self.win, body = app._dialog("Máy sắp bị khóa", RED, key="countdown")
        if quota:
            app._label(body, "Con đã dùng hết thời gian dùng máy hôm nay.", bold=True)
        else:
            by = pending.get("by")
            app._label(body, "Bố mẹ vừa khóa máy từ xa" + (f" (tài khoản '{by}')." if by else "."), bold=True)
        self.count = app._label(body, "", size=26, bold=True, fg=RED)
        app._label(
            body,
            "Con lưu bài và đóng các ứng dụng lại nhé. Khi hết thời gian, máy sẽ khóa "
            "và các ứng dụng đang mở sẽ bị đóng.",
        )
        row = tk.Frame(body, bg="white")
        if quota:
            app._label(body, "Nếu con cần thêm thời gian, hãy xin bố mẹ thêm giờ.", size=9, fg=GREY)
            row.pack(fill="x", pady=(10, 0))
            app._button(row, "Xin thêm giờ", app._ask_extra_time, BLUE)
        else:
            app._label(body, "Nếu con đang làm việc quan trọng, hãy xin bố mẹ chưa khóa.", size=9, fg=GREY)
            row.pack(fill="x", pady=(10, 0))
            app._button(row, "Xin bố mẹ chưa khóa", app._ask_unlock, BLUE)
        app._button(row, "Con lưu xong rồi", self._hide, GREY)
        self.win.protocol("WM_DELETE_WINDOW", self._hide)
        self.mini = None  # thanh nhỏ "Máy khóa sau N giây" khi con thu cửa sổ lại
        self.mini_count = None
        self._tick()

    def sync(self, pending: dict):
        # Lấy lại số giây từ agent (nguồn chuẩn), tránh lệch dần
        self._deadline = time.monotonic() + int(pending.get("seconds_left") or 0)

    def _left(self) -> int:
        return max(0, int(round(self._deadline - time.monotonic())))

    def _tick(self):
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        left = self._left()
        self.count.config(text=f"{left} giây")
        if self.mini_count is not None:
            try:
                self.mini_count.config(text=f"Máy khóa sau {left} giây")
            except Exception:
                pass
        if left <= 10 and not self._reshown and self.win.state() == "withdrawn":
            self._reshown = True
            self._show_full()
        self.win.after(500, self._tick)

    def _hide(self):
        """Thu cửa sổ lớn thành thanh nhỏ ở góc trên bên phải: con vẫn luôn
        thấy còn bao nhiêu giây (không phải mở biểu tượng khay đang bị ẩn)."""
        try:
            self.win.withdraw()
        except Exception:
            pass
        if self.mini is not None:
            return
        try:
            m = tk.Toplevel(self.app.root)
            m.overrideredirect(True)  # không có nút đóng: đếm ngược luôn hiện
            m.attributes("-topmost", True)
            m.configure(bg=RED)
            self.mini_count = tk.Label(
                m,
                text=f"Máy khóa sau {self._left()} giây",
                bg=RED,
                fg="white",
                font=("Segoe UI", 11, "bold"),
                padx=12,
                pady=6,
            )
            self.mini_count.pack(side="left")
            tk.Button(
                m,
                text="Xem",
                command=self._show_full,
                bg="white",
                fg=RED,
                relief="flat",
                font=("Segoe UI", 9, "bold"),
                padx=8,
                cursor="hand2",
            ).pack(side="left", padx=(0, 8), pady=4)
            m.update_idletasks()
            m.geometry(f"+{m.winfo_screenwidth() - m.winfo_reqwidth() - 20}+20")
            self.mini = m
        except Exception:
            self.mini = None
            self.mini_count = None

    def _close_mini(self):
        try:
            if self.mini is not None:
                self.mini.destroy()
        except Exception:
            pass
        self.mini = None
        self.mini_count = None

    def _show_full(self):
        self._close_mini()
        try:
            self.win.deiconify()
            self.win.attributes("-topmost", True)
            self.win.lift()
        except Exception:
            pass

    def close(self):
        self._close_mini()
        try:
            self.win.destroy()
        except Exception:
            pass


def launch_emergency_browser(url=None) -> bool:
    """Mở trình duyệt cài cho cả máy (đúng bản agent cho phép chạy khi khóa).

    Chỉ nhận http(s)://… hoặc about:blank: địa chỉ khác (vd '--load-extension=…',
    'file:///…') có thể bị trình duyệt hiểu là tham số dòng lệnh → từ chối."""
    import os
    import subprocess

    from shared.allowlist import trusted_browser_dirs

    if url is not None and url != "about:blank" and not str(url).lower().startswith(("http://", "https://")):
        return False

    names = {"edge": "msedge.exe", "chrome": "chrome.exe", "mozilla": "firefox.exe"}
    for d in trusted_browser_dirs():
        exe = next((os.path.join(d, n) for k, n in names.items() if k in d.lower()), None)
        if exe and os.path.isfile(exe):
            try:
                subprocess.Popen([exe] + ([url] if url else []))
                return True
            except Exception:
                continue
    return False


# Phone Link (Liên kết điện thoại): mở qua ID ứng dụng Store, dự phòng giao thức ms-phone:
PHONE_LINK_TARGETS = (
    r"shell:AppsFolder\Microsoft.YourPhone_8wekyb3d8bbwe!App",
    "ms-phone:",
)


def launch_phone_link() -> bool:
    """NT6: mở Phone Link để gọi điện qua điện thoại đã ghép. Chỉ mở đúng ứng dụng
    này (đích cố định, không nhận tham số từ ngoài)."""
    import os

    for target in PHONE_LINK_TARGETS:
        try:
            os.startfile(target)  # type: ignore[attr-defined]
            return True
        except Exception:
            continue
    return False


HOTLINE_SITE = "tongdai111.vn"


def site_answers(host: str, port: int = 443, timeout: float = 4) -> bool:
    """Máy chủ của trang có nhận kết nối không (không tải nội dung gì)."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _foreground_pid() -> Optional[int]:
    # Cùng cách đo với bộ đếm giờ: Store app ra đúng tiến trình thật, không ra khung
    # ApplicationFrameHost (Phone Link / Store app được nhận diện đúng ở màn khóa)
    from agent.activity import foreground_pid

    return foreground_pid()


def _hwnd(win) -> int:
    """Cửa sổ ngoài cùng (của Windows) chứa cửa sổ Tk này."""
    return ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id()


def _put_on_top(hwnd: int) -> None:
    """Đặt một cửa sổ lên trên cùng, không lấy bàn phím của cửa sổ đang dùng."""
    topmost, keep_place_no_focus = ctypes.c_void_p(-1), 0x0001 | 0x0002 | 0x0010
    ctypes.windll.user32.SetWindowPos(ctypes.c_void_p(hwnd), topmost, 0, 0, 0, 0, keep_place_no_focus)


def _work_area(win) -> tuple:
    """(trái, trên, phải, dưới) của màn hình chính, không tính thanh tác vụ."""
    try:
        import ctypes
        from ctypes import wintypes

        r = wintypes.RECT()
        get_work_area = 0x30  # SPI_GETWORKAREA: chỉ đọc
        if ctypes.windll.user32.SystemParametersInfoW(get_work_area, 0, ctypes.byref(r), 0):
            return r.left, r.top, r.right, r.bottom
    except Exception:
        pass
    return 0, 0, win.winfo_screenwidth(), win.winfo_screenheight() - 48


def _force_foreground(win) -> None:
    """Đưa cửa sổ Tk lên trước. Windows chặn SetForegroundWindow từ tiến trình
    nền, nên gắn tạm hàng đợi nhập của luồng đang ở trước (AttachThreadInput) —
    không gửi hay đọc phím nào."""
    try:
        import ctypes

        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        fg = user32.GetForegroundWindow()
        fg_thread = user32.GetWindowThreadProcessId(fg, None)
        me = kernel32.GetCurrentThreadId()
        attached = bool(fg_thread and fg_thread != me and user32.AttachThreadInput(me, fg_thread, True))
        try:
            user32.BringWindowToTop(hwnd)
            user32.SetForegroundWindow(hwnd)
        finally:
            if attached:
                user32.AttachThreadInput(me, fg_thread, False)
        win.focus_force()
    except Exception:
        try:
            win.focus_force()
        except Exception:
            pass


class LockOverlay:
    """Màn hình khóa toàn màn hình — luôn có số khẩn cấp (NT6)."""

    def __init__(self, app: TrayUI, st: dict):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("Máy đang tạm khóa")
        self.win.configure(bg="#141414")
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", lambda: None)
        box = self.box = tk.Frame(self.win, bg="#141414")
        self._show_part(box)
        tk.Label(box, text="Máy đang tạm khóa", fg="white", bg="#141414", font=("Segoe UI", 30, "bold")).pack(
            pady=(0, 8)
        )
        self.reason = tk.Label(
            box, text="", fg="#faa06b", bg="#141414", font=("Segoe UI", 15), wraplength=820, justify="center"
        )
        self.reason.pack(pady=4)
        self.sub = tk.Label(
            box, text="", fg="#d6d6d6", bg="#141414", font=("Segoe UI", 11), wraplength=820, justify="center"
        )
        self.sub.pack(pady=4)
        em = tk.Frame(box, bg="#292929", padx=24, pady=14)
        em.pack(pady=18)
        tk.Label(
            em,
            text="Nếu con cần giúp đỡ khẩn cấp, hãy gọi:",
            fg="white",
            bg="#292929",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        for c in st.get("emergency_contacts") or []:
            tk.Label(
                em,
                text=f"  {c['number']}  —  {c['label']}",
                fg="#9fd89f",
                bg="#292929",
                font=("Segoe UI", 12),
            ).pack(anchor="w")
        tk.Label(
            em,
            text="Khi máy khóa, con vẫn xem được luật, nhiệm vụ và yêu cầu đã gửi trong bảng OGK; vẫn mở "
            "được trang Tổng đài 111, trang web của trường (bố mẹ cài), các trang trường học (.edu.vn) "
            "và cơ quan nhà nước (.gov.vn). Nếu Zalo đang mở, con vẫn nghe được cuộc gọi Zalo tới. "
            "Các trang web và ứng dụng khác bị chặn.",
            fg="#d6d6d6",
            bg="#292929",
            font=("Segoe UI", 10),
            wraplength=760,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))
        erow = tk.Frame(em, bg="#292929")
        erow.pack(anchor="w", pady=(8, 0))
        self.hotline_btn = app._button(erow, self.HOTLINE_LABEL, self._open_hotline, ORANGE)
        self._asking_hotline = False
        # NT6: gọi điện từ máy tính = Phone Link (nối với điện thoại); không bị khóa máy đóng
        app._button(erow, "Gọi điện (Phone Link)", self._open_phone, ORANGE)
        # Bảng có sẵn trên máy, không mở trang /me: trình duyệt sẽ báo chứng chỉ tự ký của
        # máy bố mẹ là không an toàn, rồi còn đòi đăng nhập (máy ảo 25/12)
        app._button(
            erow, "Mở bảng OGK của em", lambda: self._lower_then(lambda: app._open_info(TAB_NOW)), GREY
        )
        # Trang web của trường (bố mẹ nhập ở trang luật); chưa nhập → trình duyệt trống
        self.school_btn = app._button(erow, "Mở trang web của trường", self._open_school, GREEN)
        row = tk.Frame(box, bg="#141414")
        row.pack(pady=6)
        self.ask_btn = app._button(row, "Xin bố mẹ thêm giờ", self._ask, BLUE)
        app._button(
            row, "Hôm nay em đã dùng gì", lambda: self._lower_then(lambda: app._open_info(TAB_TODAY)), GREY
        )
        # Danh mục cấm #2: khóa máy không ngăn người có quyền quản trị gỡ OGK.
        # Windows hỏi mật khẩu Administrator (UAC) — trẻ dùng tài khoản Standard
        # không gỡ được, bố mẹ thì gỡ được ngay cả khi máy đang khóa.
        from agent.uninstaller import UninstallerMatcher

        self._uninstaller = UninstallerMatcher()
        if self._uninstaller.available():
            urow = tk.Frame(box, bg="#141414")
            urow.pack(pady=(14, 0))
            tk.Button(
                urow,
                text="Gỡ cài đặt OGK (cần mật khẩu quản trị của bố mẹ)",
                command=self._start_uninstall,
                fg="#adadad",
                bg="#141414",
                activebackground="#292929",
                activeforeground="white",
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Segoe UI", 9, "underline"),
            ).pack()
        self._build_strip()
        self._compact_until = 0.0  # đang thu nhỏ để con dùng trình duyệt khẩn cấp / bộ gỡ
        self._grace_until = 0.0  # vài giây cho trình duyệt kịp mở cửa sổ
        self._compact_for = ""  # "browser" | "uninstall"
        self._uninstall_until = 0.0  # chờ người lớn nhập mật khẩu UAC
        self._uninstaller_seen = 0.0
        self._call_apps = CallApps()  # nhận ra cửa sổ cuộc gọi Zalo thật
        self._window_owner = {}  # pid -> (tên, đường dẫn) của các cửa sổ đang hiện
        self._lowered_until = 0.0  # đang nhường chỗ cho hộp thoại của OGK
        self.update(st)
        self.win.after(self.GUARD_MS, self._guard)

    # ---------- dải nhỏ khi con dùng trình duyệt / Phone Link hoặc đang gỡ OGK ----------
    STRIP_TEXT = {
        "browser": "Lúc này con mở được trang của trường, các trang .edu.vn, .gov.vn và Tổng đài 111. "
        "Trang khác không vào được là do máy đang khóa, không phải lỗi mạng.",
        "phone": "Con đang dùng Phone Link để gọi điện.",
        "uninstall": "Người lớn đang gỡ cài đặt OGK.",
    }

    def _build_strip(self):
        self.strip = tk.Frame(self.win, bg="#141414")
        said = tk.Frame(self.strip, bg="#141414")
        said.pack(side="left", padx=(0, 24))

        def line(text, fg, size, weight="normal"):
            font = ("Segoe UI", size, weight)
            lb = tk.Label(said, text=text, fg=fg, bg="#141414", font=font, justify="left")
            lb.pack(anchor="w")
            return lb

        self.strip_title = line("Máy đang tạm khóa", "white", 13, "bold")
        self.strip_text = line("", "#d6d6d6", 10)
        self.strip_help = line(
            "Cần giúp khẩn cấp, con gọi: 111 (bảo vệ trẻ em) · 113 (công an) · 114 (cứu hỏa) · 115 (cấp cứu)",
            "#9fd89f",
            10,
        )
        self.back_btn = self.app._button(self.strip, "Quay lại màn khóa", self._fullscreen, GREY)

    def _show_part(self, part):
        """Hiện màn khóa đầy đủ hoặc dải nhỏ. Thu cửa sổ mà giữ nguyên nội dung thì dải nhỏ chỉ
        còn vài dòng ở giữa, mất tiêu đề và lý do khóa (ảnh máy ảo 25/12)."""
        for w in (self.box, getattr(self, "strip", None)):
            if w is not None and w is not part:
                w.place_forget()
        part.place(relx=0.5, rely=0.45 if part is self.box else 0.5, anchor="center")

    def browsing(self) -> bool:
        """Con đang dùng trình duyệt trong lúc khóa (màn khóa đã thu nhỏ)."""
        return self._compact_for == "browser" and time.monotonic() < self._compact_until

    # Không giành focus khỏi: công cụ trợ năng (NT6), màn hình khóa/đăng nhập
    # của Windows, hộp UAC. Cửa sổ của chính OGK (hộp xin thêm giờ...) cũng không.
    GUARD_MS = 700
    _KEEP_FOREGROUND = {
        "osk",
        "narrator",
        "magnify",
        "tabtip",
        "atbroker",
        "utilman",
        "lockapp",
        "logonui",
        "consent",
    }

    def _guard(self):
        """Alt+Tab / Win+Tab sang cửa sổ khác → kéo màn khóa lên lại ngay.

        Không chặn phím, không đọc phím (NT2): chỉ xem tiến trình nào đang ở
        cửa sổ trước rồi đưa màn khóa lên trên. Ứng dụng bị khóa vẫn bị agent
        đóng ở lần quét kế tiếp; bước này chỉ để trẻ không thao tác "mù" sau màn khóa.
        """
        try:
            if not self.win.winfo_exists():
                return
        except Exception:
            return
        self.app._safely("cuộc gọi Zalo", self._keep_calls_on_top)
        try:
            now = time.monotonic()
            compact = now < self._compact_until
            kind = self._foreground_kind()
            if kind == "uninstaller":
                # Bộ gỡ của OGK (đã qua UAC) đang ở trước: nhường chỗ cho nó
                self._uninstaller_seen = now
                if not compact or self._compact_for != "uninstall":
                    self._compact("uninstall")
                self.win.after(self.GUARD_MS, self._guard)
                return
            if (
                compact
                and self._compact_for == "uninstall"
                and now >= self._uninstall_until
                and now - self._uninstaller_seen > self.UNINSTALL_IDLE
            ):
                # Bấm "Gỡ cài đặt" rồi hủy UAC / đóng bộ gỡ → phủ lại toàn màn hình
                self._fullscreen()
                compact = False
            # Lúc thu nhỏ CHỈ được dùng trình duyệt khẩn cấp / Phone Link: chuyển sang bất kỳ
            # cửa sổ nào khác (File Explorer, Settings, Task Manager, desktop...)
            # → màn khóa phủ toàn màn hình lại ngay (chống lợi dụng nút trình duyệt)
            if (
                kind == "foreign" or (kind in ("browser", "phone") and not compact)
            ) and now >= self._grace_until:
                if compact:
                    self._fullscreen()
                self.win.attributes("-topmost", True)
                self.win.lift()
                _force_foreground(self.win)
                self._keep_calls_on_top()  # đang gọi: cửa sổ cuộc gọi vẫn ở trên màn khóa
        except Exception:
            pass
        self.win.after(self.GUARD_MS, self._guard)

    MIN_CALL_WINDOW = (120, 60)  # bỏ qua cửa sổ phụ 1×1 điểm ảnh mà nhiều chương trình tạo

    def _keep_calls_on_top(self):
        """Có cuộc gọi Zalo lúc máy khóa: đặt cửa sổ cuộc gọi (Trả lời / Từ chối) lên trên màn
        khóa. Màn khóa vẫn phủ kín màn hình, nên con chỉ dùng được đúng cuộc gọi đó; cửa sổ
        chat của Zalo nằm bên dưới (agent/call_apps.py)."""
        from agent.activity import visible_windows

        windows = visible_windows()
        if not windows:
            return
        order = [w.hwnd for w in windows]
        me = _hwnd(self.win)
        place = order.index(me) if me in order else len(order)
        self._window_owner = {w.pid: self._owner_of(w.pid) for w in windows}
        min_w, min_h = self.MIN_CALL_WINDOW
        big = [w for w in windows if w.width >= min_w and w.height >= min_h]
        calls = [w.hwnd for w in big if self._call_apps.is_call_window(*self._window_owner[w.pid])]
        chat_above = any(
            order.index(w.hwnd) < place
            and w.hwnd not in calls
            and call_app_owner(self._window_owner[w.pid][0])
            for w in big
        )
        if chat_above and time.monotonic() >= self._lowered_until:
            self.win.attributes("-topmost", True)  # khung tin nhắn mới của Zalo hiện đè lên
            self.win.lift()
            place = -1
        if any(order.index(h) > place for h in calls):
            for h in reversed(calls):  # giữ nguyên thứ tự chồng giữa các cửa sổ của cuộc gọi
                _put_on_top(h)

    def _owner_of(self, pid: int) -> tuple:
        """(tên tiến trình, đường dẫn) của chủ cửa sổ; nhớ lại tới khi cửa sổ biến mất."""
        if pid in self._window_owner:
            return self._window_owner[pid]
        try:
            import psutil

            proc = psutil.Process(pid)
            name = proc.name()
            return name, (proc.exe() if call_app_owner(name) else None)
        except Exception:
            return "", None

    def _foreground_kind(self) -> str:
        """'ok' (OGK / trợ năng / UAC / chưa rõ), 'browser' (trình duyệt khẩn cấp
        cài cho cả máy), 'phone' (Phone Link), 'call' (cửa sổ cuộc gọi Zalo),
        'uninstaller' (bộ gỡ cài đặt của OGK) hoặc 'foreign'."""
        import os

        pid = _foreground_pid()
        if not pid or pid == os.getpid():
            return "ok"
        try:
            import psutil

            proc = psutil.Process(pid)
            name = proc.name().lower()
            try:
                exe = proc.exe()
            except Exception:
                exe = None
        except Exception:
            return "foreign"
        base = name[:-4] if name.endswith(".exe") else name
        if base in self._KEEP_FOREGROUND:
            return "ok"
        from agent.uninstaller import UNINSTALLER_NAMES_RE

        if UNINSTALLER_NAMES_RE.match(name):
            # Đọc được exe → so SHA-256 với bộ gỡ thật. KHÔNG đọc được → tiến trình
            # đã nâng quyền admin (của tài khoản khác) mà trẻ không tự tạo được:
            # tin vào tên. Bản giả do trẻ chạy luôn đọc được exe → bị so mã băm.
            matcher = getattr(self, "_uninstaller", None)
            if exe is None or (matcher is not None and matcher.matches(exe)):
                return "uninstaller"
        from shared.allowlist import is_emergency_browser, is_emergency_call_app

        if is_emergency_call_app(name, exe):
            return "phone"
        if self._call_apps.is_call_window(name, exe):
            return "call"
        return "browser" if is_emergency_browser(name, exe) else "foreign"

    @staticmethod
    def _remote_locked(st: dict) -> bool:
        return "remote" in (st.get("lock_reasons") or [])

    def _ask(self):
        # Bố mẹ khóa từ xa → xin mở khóa; hết giờ / lịch → xin thêm giờ
        fn = self.app._ask_unlock if self._remote_locked(self.app.state or {}) else self.app._ask_extra_time
        self._lower_then(fn)

    def _lower_then(self, fn):
        """Mở hộp thoại của OGK phía trên màn khóa. Không tạm dừng việc canh màn
        khóa: hộp thoại cùng tiến trình OGK nên không bị coi là cửa sổ lạ, còn
        Alt+Tab sang ứng dụng khác vẫn bị kéo màn khóa lên lại."""
        self._lowered_until = time.monotonic() + 60
        self.win.attributes("-topmost", False)
        fn()
        self.win.after(60_000, self._raise_again)

    def _raise_again(self):
        """Màn khóa trở lại trên cùng, nhưng bảng thông tin / hộp thoại OGK con đang đọc dở
        vẫn nằm trên nó."""
        if not self.win.winfo_exists():
            return
        self.win.attributes("-topmost", True)
        info = self.app._info
        for w in [info.win if info is not None else None, *self.app._dialogs.values()]:
            try:
                if w is not None and w.winfo_exists():
                    w.attributes("-topmost", True)
                    w.lift()
            except tk.TclError:
                pass

    COMPACT_SECONDS = 10 * 60
    BROWSER_START_GRACE = 6  # giây chờ trình duyệt hiện cửa sổ
    UNINSTALL_WAIT = 90  # giây chờ người lớn nhập mật khẩu quản trị (UAC)
    UNINSTALL_IDLE = 8  # bộ gỡ đã đóng / không còn ở trước bao lâu thì phủ lại

    def _start_uninstall(self):
        """Chạy bộ gỡ của OGK. Windows hỏi mật khẩu Administrator (UAC); đúng mật
        khẩu thì bộ gỡ hiện lên trên màn khóa đã thu nhỏ."""
        import os

        from agent.uninstaller import find_uninstaller

        path = find_uninstaller()
        if path is None:
            return
        try:
            os.startfile(str(path))  # type: ignore[attr-defined]  # ShellExecute → UAC
        except OSError as e:
            logger.info(f"Không chạy được bộ gỡ (có thể đã hủy UAC): {e}")
            return
        self._uninstall_until = time.monotonic() + self.UNINSTALL_WAIT
        self._compact("uninstall")

    def _open_web(self, url):
        """NT6: mở trình duyệt khi máy khóa. Agent chỉ cho trình duyệt cài cho cả
        máy (Program Files) MỞ SAU lúc khóa chạy, và DNS lúc khóa chỉ phân giải
        tên miền miễn chặn — nên chỉ vào được trang trường học / khẩn cấp."""
        if not launch_emergency_browser(url):
            messagebox.showwarning(
                "Không mở được trình duyệt",
                "Không tìm thấy Microsoft Edge / Chrome / Firefox cài cho cả máy. "
                "Con hãy gọi 111 hoặc nhờ người lớn giúp nhé.",
                parent=self.win,
            )
            return
        self._compact()

    HOTLINE_LABEL = "Mở trang Tổng đài 111"
    HOTLINE_WAIT = 8  # giây: tính cả lúc hỏi DNS

    def _open_hotline(self):
        """Trang của Tổng đài 111 có lúc ngừng hẳn (ngày 25/12). Hỏi trước, để con đang cần
        giúp không gặp trang báo lỗi của trình duyệt mà được chỉ cách gọi ngay."""
        if self._asking_hotline:
            return
        self._asking_hotline = True
        self.hotline_btn.config(text="Đang mở...")
        found: dict = {}
        threading.Thread(
            target=lambda: found.setdefault("ok", site_answers(HOTLINE_SITE)), daemon=True, name="hotline"
        ).start()
        give_up = time.monotonic() + self.HOTLINE_WAIT

        def check():
            if not self.win.winfo_exists():
                return
            if "ok" not in found and time.monotonic() < give_up:
                self.win.after(150, check)
                return
            self._asking_hotline = False
            self.hotline_btn.config(text=self.HOTLINE_LABEL)
            if found.get("ok"):
                self._open_web(f"https://{HOTLINE_SITE}")
            else:
                self._lower_then(self._show_hotline_down)

        self.win.after(150, check)

    def _show_hotline_down(self):
        win, body = self.app._dialog("Con gọi số 111 nhé", ORANGE, key="hotline")
        self.app._label(body, "Trang web của Tổng đài 111 đang không vào được.", bold=True)
        self.app._label(
            body,
            "Con dùng điện thoại gọi thẳng số 111: miễn phí, có người nghe cả ngày lẫn đêm. "
            "Không có điện thoại thì con nhờ người lớn gần nhất gọi giúp.",
        )
        row = tk.Frame(body, bg="white")
        row.pack(fill="x", pady=(10, 0))
        self.app._button(row, "Gọi điện (Phone Link)", lambda: (win.destroy(), self._open_phone()), ORANGE)
        self.app._button(
            row, "Vẫn mở trang", lambda: (win.destroy(), self._open_web(f"https://{HOTLINE_SITE}")), GREY
        )
        self.app._button(row, "Đóng", win.destroy, GREY)

    def _open_phone(self):
        """NT6: mở Phone Link (Liên kết điện thoại) để gọi điện qua điện thoại đã
        ghép với máy. Khi màn khóa thu nhỏ, chỉ trình duyệt khẩn cấp và Phone Link
        được ở trước; agent không đóng Phone Link lúc khóa máy."""
        if not launch_phone_link():
            messagebox.showwarning(
                "Không mở được Phone Link",
                "Máy chưa có ứng dụng Phone Link (Liên kết điện thoại). "
                "Con hãy dùng điện thoại gọi 111 / 113 / 114 / 115 hoặc nhờ người lớn giúp nhé.",
                parent=self.win,
            )
            return
        self._compact("phone")

    def _open_school(self):
        """Trang trường bố mẹ cài (tên miền đó được DNS cho qua cả lúc khóa);
        chưa cài thì mở trình duyệt trống để con tự gõ trang .edu.vn."""
        self._open_web((self.app.state or {}).get("school_url") or "about:blank")

    def _compact(self, purpose: str = "browser"):
        """Thu màn khóa thành dải nhỏ (tối đa 10 phút) để con dùng trình duyệt khẩn cấp /
        người lớn dùng bộ gỡ. Rời sang cửa sổ khác là màn khóa phủ lại ngay.

        Với trình duyệt, dải nằm sát trên thanh tác vụ: nằm trên cùng thì che mất thanh địa
        chỉ, con không gõ được địa chỉ trang trường (máy ảo 25/12)."""
        self._compact_for = purpose
        self._compact_until = time.monotonic() + self.COMPACT_SECONDS
        self._grace_until = time.monotonic() + self.BROWSER_START_GRACE
        try:
            self.win.attributes("-fullscreen", False)
            if self.win.state() == "iconic":
                self.win.deiconify()
            left, top, right, bottom = _work_area(self.win)
            w = right - left
            room = w - self.back_btn.winfo_reqwidth() - 72
            self.strip_text.config(text=self.STRIP_TEXT.get(purpose, ""))
            for lb in (self.strip_title, self.strip_text, self.strip_help):
                lb.config(wraplength=room)
            self._show_part(self.strip)
            self.win.update_idletasks()
            h = self.strip.winfo_reqheight() + 12
            # Đặt -topmost TRƯỚC: đặt ngay sau geometry thì Tk bỏ mất lệnh dời chỗ
            self.win.attributes("-topmost", True)
            self.win.geometry(f"{w}x{h}+{left}+{top}")
            self.win.update_idletasks()
            if purpose == "browser":
                title_bar = max(0, self.win.winfo_rooty() - self.win.winfo_y())
                self.win.geometry(f"{w}x{h}+{left}+{bottom - h - title_bar}")
        except Exception:
            return
        self.win.after(self.COMPACT_SECONDS * 1000, self._compact_expired)

    def _compact_expired(self):
        if time.monotonic() >= self._compact_until - 1:
            self._fullscreen()

    def _fullscreen(self):
        self._compact_until = 0.0
        self._compact_for = ""
        try:
            if self.win.winfo_exists():
                self._show_part(self.box)
                if self.win.state() == "iconic":  # con bấm nút thu nhỏ của dải
                    self.win.deiconify()
                self.win.attributes("-fullscreen", True)
                self.win.attributes("-topmost", True)
        except Exception:
            pass

    def update(self, st: dict):
        self.reason.config(text=st.get("lock_text") or "Máy đang tạm khóa")
        why = st.get("lock_text")
        self.strip_title.config(text=f"Máy đang tạm khóa. {why}" if why else "Máy đang tạm khóa")
        self.ask_btn.config(text="Xin bố mẹ mở khóa" if self._remote_locked(st) else "Xin bố mẹ thêm giờ")
        if getattr(self, "school_btn", None) is not None:
            self.school_btn.config(
                text="Mở trang web của trường"
                if st.get("school_url")
                else "Mở trình duyệt (trang trường .edu.vn)"
            )
        parts = [
            f"Hôm nay con đã dùng {_fmt_minutes(st.get('usage_minutes_today'))} "
            f"/ {_fmt_minutes(st.get('limit_today'))}."
        ]
        # Khóa vì giờ ngủ thì lý do đã hiện ở dòng trên (lock_text), không nhắc lại
        if st.get("schedule_reason") and st["schedule_reason"] not in (st.get("lock_text") or ""):
            parts.append(st["schedule_reason"])
        if st.get("rule_owner"):
            parts.append(f"Luật do phụ huynh '{st['rule_owner']}' đặt.")
        self.sub.config(text=" ".join(parts))

    def close(self):
        try:
            self.win.destroy()
            if self.app._info is not None and self.app._info.alive():
                self.app._info.win.attributes("-topmost", False)
        except Exception:
            pass


class InfoWindow:
    """Bảng thông tin cho trẻ: ngôn ngữ đơn giản + hình trực quan (NT5)."""

    def __init__(self, app: TrayUI):
        self.app = app
        self.win = tk.Toplevel(app.root)
        self.win.title("OGK — Bố mẹ đang hỗ trợ con dùng máy")
        self.win.geometry("760x620")
        self.win.minsize(720, 440)  # đủ rộng cho 6 tiêu đề tab
        self.win.configure(bg="white")
        head = tk.Frame(self.win, bg=BLUE)
        head.pack(fill="x")
        tk.Label(
            head,
            text="Bảng thông tin của con",
            bg=BLUE,
            fg="white",
            font=("Segoe UI", 15, "bold"),
            padx=16,
            pady=10,
            anchor="w",
        ).pack(fill="x")
        # Thanh nút đặt ở ĐÁY TRƯỚC khung tab: cửa sổ nhỏ / màn hình phóng to
        # 125–150% thì phần bị co là khung tab (cuộn được), không phải các nút.
        btns = tk.Frame(self.win, bg="white", padx=12, pady=8)
        btns.pack(side="bottom", fill="x")
        tk.Frame(self.win, bg="#e0e0e0", height=1).pack(side="bottom", fill="x")
        app._button(btns, "Xin thêm giờ", app._ask_extra_time, BLUE)
        app._button(btns, "Con nghĩ bị chặn nhầm", lambda: app._ask_false_block(None), ORANGE)
        app._button(btns, "Trang web thuộc nhóm nào?", app._ask_site_group, GREY)

        self.nb = ttk.Notebook(self.win)
        self.nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tabs, self._canvases = [], []
        for title in TAB_TITLES:
            outer, inner, canvas = self._scroll_tab()
            self.nb.add(outer, text=title)
            self.tabs.append(inner)
            self._canvases.append(canvas)
        self._sig = None
        self._data, self._data_at = None, 0.0  # số liệu đang hiện ở tab "Hôm nay" / "Những ngày qua"
        self._days = tk.IntVar(self.win, value=CHILD_REPORT_DAYS[0])
        self.nb.bind("<<NotebookTabChanged>>", lambda e: self.render())

    def _scroll_tab(self):
        """Khung tab cuộn được (thanh cuộn + con lăn chuột): nội dung dài không bị khuất."""
        outer = tk.Frame(self.nb, bg="white")
        canvas = tk.Canvas(outer, bg="white", highlightthickness=0)
        sb = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        inner = tk.Frame(canvas, bg="white", padx=14, pady=10)
        item = canvas.create_window((0, 0), window=inner, anchor="nw")
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(item, width=e.width))
        canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        canvas.pack(side="left", fill="both", expand=True)

        def wheel(e):
            canvas.yview_scroll(-1 * int(e.delta / 120), "units")

        # Chỉ bắt con lăn khi chuột ở trên khung này (không ảnh hưởng hộp thoại khác)
        canvas.bind("<Enter>", lambda e: canvas.bind_all("<MouseWheel>", wheel))
        canvas.bind("<Leave>", lambda e: canvas.unbind_all("<MouseWheel>"))
        return outer, inner, canvas

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except Exception:
            return False

    def show(self, tab: int = TAB_NOW):
        self.win.deiconify()
        self.win.lift()
        self.nb.select(tab)
        self.render()

    def refresh_now(self, st: dict):
        """Gọi mỗi 2 giây: chỉ vẽ lại khi dữ liệu đổi, giữ nguyên vị trí cuộn."""
        if not self.alive():
            return
        self._update_task_tab_title(st)
        if self.nb.index("current") in (TAB_TODAY, TAB_WEEK):
            self._refresh_data()
            return
        if self.nb.index("current") not in (TAB_NOW, TAB_TASKS):
            return
        sig = self._signature(st)
        if sig != self._sig:
            self.render(keep_scroll=True)

    def _load(self) -> dict:
        """Số liệu của tab đang mở (hỏi service trên máy này)."""
        today = self.nb.index("current") == TAB_TODAY
        return self.app.client.get("/today" if today else f"/usage-stats?days={self._days.get()}", {})

    def _refresh_data(self) -> None:
        """Tab đang mở tự cập nhật như trang của bố mẹ; trước đây con phải bấm sang tab
        khác rồi quay lại mới thấy số mới."""
        now = time.monotonic()
        if now - self._data_at < DATA_REFRESH_SECONDS:
            return
        self._data_at = now
        data = self._load()
        if data and data != self._data:
            self.render(keep_scroll=True)

    @staticmethod
    def _signature(st: dict) -> str:
        import json

        try:
            return json.dumps(st or {}, sort_keys=True, default=str)
        except Exception:
            return repr(st)

    @staticmethod
    def open_tasks(st: dict) -> list:
        return [t for t in (st or {}).get("tasks") or [] if t.get("status") == "open"]

    def _update_task_tab_title(self, st: dict):
        n = len(self.open_tasks(st))
        self.nb.tab(TAB_TASKS, text=f"Nhiệm vụ ({n})" if n else TAB_TITLES[TAB_TASKS])

    def _clear(self, f):
        for w in f.winfo_children():
            w.destroy()

    def render(self, keep_scroll: bool = False):
        if not self.alive():
            return
        i = self.nb.index("current")
        f, canvas = self.tabs[i], self._canvases[i]
        top = canvas.yview()[0] if keep_scroll else 0.0
        self._sig = self._signature(self.app.state)
        self._update_task_tab_title(self.app.state)
        self._clear(f)
        [self._now, self._tasks, self._today, self._week, self._history, self._about][i](f)
        f.update_idletasks()
        canvas.configure(scrollregion=canvas.bbox("all"))
        canvas.yview_moveto(top)

    def _l(self, f, text, **kw):
        return TrayUI._label(f, text, wrap=640, **kw)

    def _now(self, f):
        st = self.app.state or {}
        used, limit = int(st.get("usage_minutes_today") or 0), int(st.get("limit_today") or 0)
        rem = max(0, limit - used)
        unlimited = bool(st.get("quota_override"))
        color = RED if st.get("is_locked") else (ORANGE if rem <= 10 and not unlimited else BLUE)
        self._l(
            f,
            "Máy đang tạm khóa"
            if st.get("is_locked")
            else "Bố mẹ cho con dùng tới hết hôm nay"
            if unlimited
            else f"Con còn {_fmt_minutes(rem)} hôm nay",
            size=18,
            bold=True,
            fg=color,
        )
        if st.get("is_locked"):
            self._l(f, st.get("lock_text", ""), fg=RED)
        bar = tk.Canvas(f, height=22, bg="#e0e0e0", highlightthickness=0)
        bar.pack(fill="x", pady=6)
        bar.update_idletasks()
        w = max(bar.winfo_width(), 560)
        frac = min(1.0, used / limit) if limit else 1.0
        bar.create_rectangle(0, 0, int(w * frac), 22, fill=color, width=0)
        self._l(f, quota_breakdown(st), fg=GREY, size=10)
        # Nhiệm vụ đang giao: nhắc ngay đầu tab (chi tiết ở tab "Nhiệm vụ")
        open_tasks = self.open_tasks(st)
        if open_tasks:
            box = tk.Frame(f, bg="#f1faf1", padx=10, pady=6)
            box.pack(fill="x", pady=(4, 6))
            b = self.app._button(box, "Xem nhiệm vụ", lambda: self.nb.select(TAB_TASKS), GREEN)
            b.pack_configure(side="right", padx=0)  # xếp nút trước để chữ dài không đẩy nút ra ngoài
            tk.Label(
                box,
                text=f"Bố mẹ giao {len(open_tasks)} nhiệm vụ — làm xong được thưởng thêm giờ.",
                bg="#f1faf1",
                fg="#0e700e",
                font=("Segoe UI", 10, "bold"),
                anchor="w",
                justify="left",
                wraplength=420,
            ).pack(side="left", fill="x", expand=True)
        mub = st.get("minutes_until_schedule_block")
        if mub and mub < 24 * 60:
            self._l(f, f"Theo lịch, còn {_fmt_minutes(mub)} nữa là đến giờ nghỉ.", fg=GREY, size=10)
        p = st.get("current_policy") or {}
        self._l(f, "Luật bố mẹ đặt cho con:", bold=True)
        cats = (
            ", ".join(CATEGORY_LABELS_VI.get(c, c) for c in p.get("blocked_categories") or []) or "không có"
        )
        lines = [
            f"• Ngày thường: {_fmt_minutes(p.get('weekday_max_minutes') or p.get('max_minutes_per_day') or 0)}"
            f" — Cuối tuần: {_fmt_minutes(weekend_minutes(p))}",
            "• Giờ đi ngủ: "
            + (
                f"{p['bedtime_start']} – {p['bedtime_end']}"
                if p.get("bedtime_start") and p.get("bedtime_end")
                else "không đặt"
            ),
            f"• Nhóm nội dung bị chặn: {cats}",
            f"• Ứng dụng bị chặn: {', '.join(p.get('blocked_apps') or []) or 'không có'}",
            *(
                [f"• Ứng dụng bị chặn theo tệp (đổi tên vẫn nhận ra): {', '.join(p['blocked_app_hashes'])}"]
                if p.get("blocked_app_hashes")
                else []
            ),
            f"• Trang web bị chặn thêm: {', '.join(p.get('blocked_domains') or []) or 'không có'}",
            f"• Tìm kiếm an toàn: {'bật' if p.get('safesearch_enabled') else 'tắt'}",
        ]
        if p.get("domain_categories"):
            lines.append(f"• Trang bố mẹ tự xếp nhóm: {_site_group_text(p['domain_categories'])}")
        if p.get("school_url"):
            lines.append(f"• Trang web của trường (mở được cả khi máy khóa): {p['school_url']}")
        if p.get("app_allowlist_mode"):
            lines.append(
                "• Chỉ dùng được ứng dụng bố mẹ cho phép: "
                + (
                    ", ".join(
                        dict.fromkeys([*(p.get("allowed_apps") or []), *(p.get("allowed_app_hashes") or {})])
                    )
                    or "(chưa có)"
                )
            )
        ex = p.get("quota_exempt_categories") or []
        if ex:
            lines.append(
                "• Không tính vào giờ dùng máy: " + ", ".join(CATEGORY_LABELS_VI.get(c, c) for c in ex)
            )
        for ln in lines:
            self._l(f, ln, size=10)
        for title, budgets, what in (
            (
                "Thời gian riêng cho từng nhóm hôm nay (tính cả ứng dụng và trang web):",
                st.get("category_budgets") or [],
                "nhóm",
            ),
            ("Thời gian riêng cho từng ứng dụng hôm nay:", st.get("app_budgets") or [], "ứng dụng"),
        ):
            if not budgets:
                continue
            self._l(f, title, bold=True)
            for b in budgets:
                left = max(0, int(b.get("budget_minutes") or 0) - int(b.get("used_minutes") or 0))
                self._l(
                    f,
                    f"• {b.get('label') or b.get('app')}: đã dùng {_fmt_minutes(b.get('used_minutes'))} / "
                    f"{_fmt_minutes(b.get('budget_minutes'))}"
                    + (f" (bố mẹ cho thêm {b['extra_minutes']} phút)" if b.get("extra_minutes") else "")
                    + (f" — hết giờ {what} này" if left == 0 else f" — còn {_fmt_minutes(left)}"),
                    size=10,
                    fg=RED if left == 0 else "#242424",
                )
        if p.get("updated_by"):
            self._l(
                f,
                f"Luật do phụ huynh '{p['updated_by']}' cập nhật lúc {_local_time(p.get('updated_at'))}.",
                size=9,
                fg=GREY,
            )

    def _tasks(self, f):
        """Tab 'Nhiệm vụ' (F1): việc bố mẹ giao, con báo xong để được thưởng giờ."""
        st = self.app.state or {}
        tasks = st.get("tasks") or []
        self._l(f, "Nhiệm vụ bố mẹ giao", size=16, bold=True, fg=GREEN)
        self._l(
            f,
            "Làm xong thì bấm “Con làm xong rồi”. Bố mẹ đồng ý thì con được cộng thêm giờ cho hôm nay.",
            fg=GREY,
            size=10,
        )
        if not tasks:
            self._l(f, "Hiện chưa có nhiệm vụ nào.", size=11)
            return
        groups = (
            ("open", "Đang giao", "#242424"),
            ("submitted", "Đã báo xong — chờ bố mẹ duyệt", ORANGE),
            ("done", "Đã xong, đã được thưởng", GREY),
        )
        for status, heading, color in groups:
            rows = [t for t in tasks if t.get("status") == status]
            if not rows:
                continue
            self._l(f, f"{heading} ({len(rows)})", bold=True, fg=color)
            for t in rows:
                row = tk.Frame(f, bg="white")
                row.pack(fill="x", pady=2)
                if status == "open":
                    b = self.app._button(
                        row, "Con làm xong rồi", lambda t=t: self.app._ask_task_done(t), GREEN
                    )
                    b.pack_configure(side="right", padx=(8, 0))
                tk.Label(
                    row,
                    text=f"• {t.get('title')}  (+{t.get('reward_minutes')} phút)",
                    bg="white",
                    fg=color if status != "open" else "#242424",
                    font=("Segoe UI", 11 if status == "open" else 10),
                    anchor="w",
                    justify="left",
                    wraplength=480,
                ).pack(side="left", fill="x", expand=True)

    def _bars(self, f, rows, value_key, unit_fmt, color=BLUE, max_rows=8, keep_zero=False):
        rows = [r for r in rows if keep_zero or r.get(value_key)][:max_rows]
        if not rows or not any(r.get(value_key) for r in rows):
            self._l(f, "(chưa có dữ liệu)", fg=GREY, size=10)
            return
        c = tk.Canvas(f, height=26 * len(rows) + 4, bg="white", highlightthickness=0)
        c.pack(fill="x", pady=4)
        top = max(float(r[value_key]) for r in rows) or 1
        for i, r in enumerate(rows):
            y = 4 + i * 26
            c.create_text(
                0, y + 10, text=str(r.get("name") or r.get("date", ""))[:22], anchor="w", font=("Segoe UI", 9)
            )
            wbar = int(300 * float(r[value_key]) / top)
            c.create_rectangle(170, y + 2, 170 + max(wbar, 2), y + 18, fill=color, width=0)
            c.create_text(178 + wbar, y + 10, text=unit_fmt(r[value_key]), anchor="w", font=("Segoe UI", 9))

    def _today(self, f):
        t = self._data = self.app.client.get("/today", {})
        self._data_at = time.monotonic()
        used = int(t.get("usage_minutes") or 0)
        apps = t.get("apps") or []
        self._l(f, f"Hôm nay em đã dùng máy {_fmt_minutes(used)}.", size=14, bold=True)
        if apps:
            self._l(f, f"Em dùng nhiều nhất là {apps[0]['name']} ({_fmt_minutes(apps[0]['minutes'])}).")
        self._l(f, "Ứng dụng em đã dùng:", bold=True)
        self._bars(f, apps, "minutes", _fmt_minutes, max_rows=10)
        self._l(f, "Trang web em đã vào (số lần, mỗi 10 phút tính 1 lần):", bold=True)
        self._bars(f, t.get("domains") or [], "visits", lambda v: f"{v} lần", GREEN, 10)
        blocked = int(t.get("blocked_count") or 0)
        self._l(
            f,
            f"Hôm nay có {blocked} lần phần mềm chặn ứng dụng/trang web."
            if blocked
            else "Hôm nay chưa có gì bị chặn. Giỏi lắm!",
            fg=RED if blocked else GREEN,
        )
        for b in (t.get("recent_blocked") or [])[-3:]:
            self._l(f, f"  {b.get('at')} — {b.get('subject')}", size=9, fg=GREY)
        self._l(
            f,
            "Đây là số liệu của máy này, tự cập nhật. Bố mẹ xem đúng các số này ở trang của bố mẹ "
            "(mục “Hôm nay”), chậm hơn khoảng 1–2 phút.",
            size=9,
            fg=GREY,
        )

    def _week(self, f):
        days = self._days.get()
        self._day_choice(f)
        s = self._data = self.app.client.get(f"/usage-stats?days={days}", {})
        self._data_at = time.monotonic()
        if s.get("offline"):
            self._l(
                f, "Chưa tải được báo cáo từ máy chủ của bố mẹ — đang hiện số liệu hôm nay.", size=9, fg=GREY
            )
        elif s.get("computed_at"):  # bản lưu trên máy: mất mạng thì có thể đã cũ
            self._l(f, f"Số liệu tải lúc {_local_time(s['computed_at'])}.", size=9, fg=GREY)
        self._l(
            f,
            f"{days} ngày qua: {_fmt_minutes(s.get('total_minutes'))} — bị chặn {s.get('blocked_count', 0)} lần.",
            bold=True,
        )
        daily = [
            {"name": f"{d['date'][8:10]}/{d['date'][5:7]}", "minutes": d["minutes"]}
            for d in (s.get("daily") or [])[-days:]
        ]
        self._l(f, "Mỗi ngày:", size=10)
        self._bars(f, daily, "minutes", _fmt_minutes, BLUE, days, keep_zero=True)
        weekly = [
            {"name": f"Tuần từ {w['week_start'][8:10]}/{w['week_start'][5:7]}", "minutes": w["minutes"]}
            for w in s.get("weekly") or []
        ]
        self._l(f, "Mỗi tuần:", size=10)
        self._bars(f, weekly, "minutes", _fmt_minutes, BLUE, len(weekly), keep_zero=True)
        self._l(f, "Ứng dụng dùng nhiều nhất:", size=10)
        self._bars(f, s.get("top_apps") or [], "minutes", _fmt_minutes, ORANGE, 10)
        self._l(f, "Trang web vào nhiều nhất (số lần, mỗi 10 phút tính 1 lần):", size=10)
        self._bars(f, s.get("top_domains") or [], "visits", lambda v: f"{v} lần", GREEN, 10)
        self._l(f, "Bị chặn nhiều nhất:", size=10)
        self._bars(f, s.get("top_blocked") or [], "count", lambda v: f"{v} lần", RED, 10)
        self._l(f, "Yêu cầu em đã gửi:", size=10)
        for r in s.get("requests") or []:
            self._l(f, "• " + _request_line(r), size=9)
        if not s.get("requests"):
            self._l(f, "(chưa có yêu cầu nào)", fg=GREY, size=10)
        self._l(f, "(Bố mẹ xem đúng các số liệu này — không hơn.)", size=9, fg=GREY)

    def _day_choice(self, f):
        """Chọn khoảng 7 / 14 / 30 ngày, như trang báo cáo của bố mẹ (NT5)."""
        row = tk.Frame(f, bg="white")
        row.pack(anchor="w")
        for d in CHILD_REPORT_DAYS:
            tk.Radiobutton(
                row,
                text=f"{d} ngày",
                value=d,
                variable=self._days,
                command=lambda: self.win.after_idle(self.render),
                bg="white",
                activebackground="white",
                font=("Segoe UI", 10),
            ).pack(side="left", padx=(0, 10))

    def _history(self, f):
        a = self.app.client.get("/audit-log", {})
        items = a.get("items") or []
        self._l(f, "Mọi thay đổi bố mẹ làm đều được ghi lại ở đây (minh bạch hai chiều).", size=10, fg=GREY)
        if not items:
            self._l(f, "(chưa có thay đổi nào)", fg=GREY)
        box = tk.Text(f, font=("Segoe UI", 10), wrap="word", height=22, relief="flat", bg="#fafafa")
        box.pack(fill="both", expand=True)
        for e in items[:30]:
            ts = _local_time(e.get("timestamp"))
            who = e.get("username") or ""
            who = (
                "Phần mềm trên máy"
                if who.startswith("agent:")
                else ("Hệ thống" if who in ("", "system") else who)
            )
            line = f"[{ts}] {who}: {ACTION_VI.get(e.get('action'), e.get('action'))}"
            if e.get("target_label"):
                line += f" ({e['target_label']})"
            d = e.get("details") or {}
            changes = d.get("changes") or {}
            if isinstance(changes, dict) and changes:
                parts = []
                for k, v in changes.items():
                    if not (isinstance(v, dict) and "old" in v):
                        continue
                    if k == "schedule":
                        if compact_schedule(v.get("old") or {}) != compact_schedule(v.get("new") or {}):
                            parts.append(f"{FIELD_VI[k]}: đã đổi")
                    elif k in ("blocked_app_hashes", "allowed_app_hashes"):
                        parts.append(f"{FIELD_VI[k]}: {_hash_changes(v.get('old'), v.get('new'))}")
                    else:
                        parts.append(
                            f"{FIELD_VI.get(k, k)}: {_short(v.get('old'), k)} → {_short(v.get('new'), k)}"
                        )
                if parts:
                    line += "\n      " + "; ".join(parts)
            elif e.get("action") == "respond_request" and "approved" in d:
                what = REQUEST_VI.get(d.get("type"), "yêu cầu")
                extra = (
                    f" (+{d['grant_minutes']} phút)" if d.get("approved") and d.get("grant_minutes") else ""
                )
                line += f"\n      {'Đồng ý' if d.get('approved') else 'Chưa đồng ý'}: con {what}{extra}"
            elif e.get("action") == "create_task" and d.get("title"):
                line += f"\n      “{d['title']}” — thưởng {d.get('reward_minutes')} phút"
            elif e.get("action") == "add_time":
                line += f"\n      +{d.get('minutes') or 15} phút cho hôm nay"
            box.insert("end", line + "\n")
        box.config(state="disabled")

    def _about(self, f):
        self._l(f, "Phần mềm này làm gì?", size=13, bold=True)
        for ln in [
            "• Đếm thời gian con dùng máy (không tính lúc con không chạm máy quá 5 phút hoặc khóa màn hình).",
            "• Ghi TÊN ứng dụng và TÊN trang web con mở, cùng thời lượng.",
            "• Chặn ứng dụng/trang web theo luật bố mẹ đặt, và luôn nói rõ lý do.",
            "• Khi bố mẹ đặt số phút cho một nhóm: xem trình duyệt đang mở trang nào để tính phút cho nhóm "
            "của trang đó. Chỉ lấy TÊN trang; bố mẹ không nhận thêm gì ngoài tên trang web như ở trên.",
            "• Đặt DNS của máy về bộ lọc của OGK, và tắt QUIC + DNS mã hóa trong Edge/Chrome "
            "(nên trình duyệt ghi 'do tổ chức của bạn quản lý') để bộ lọc web chặn được ngay. "
            "Gỡ OGK là mọi thứ trở lại như cũ.",
        ]:
            self._l(f, ln, size=10)
        self._l(f, "Phần mềm KHÔNG làm:", size=12, bold=True)
        for ln in [
            "• Không đọc tin nhắn, email, tài liệu của con.",
            "• Không ghi địa chỉ trang đầy đủ, tiêu đề cửa sổ, phím con gõ, không chụp màn hình.",
            "• Không gửi dữ liệu cho ai ngoài máy chủ của bố mẹ.",
            "• Không chạy ẩn: biểu tượng khiên luôn ở khay; nếu không hiện được, phần mềm tự dừng.",
        ]:
            self._l(f, ln, size=10)
        self._l(
            f,
            "Con luôn có thể gọi 111 (Tổng đài bảo vệ trẻ em, miễn phí) nếu cần giúp đỡ.",
            size=10,
            bold=True,
            fg=GREEN,
        )
        from shared.version import VERSION

        self._l(
            f, f"Phiên bản OGK {VERSION}. Bố mẹ có thể gỡ phần mềm trong Settings > Apps.", size=9, fg=GREY
        )


def _local_time(iso) -> str:
    """Server lưu giờ UTC (không kèm múi giờ) → giờ trên máy của con, 'dd/mm HH:MM'."""
    from datetime import datetime, timezone

    try:
        dt = datetime.fromisoformat(str(iso).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return str(iso or "?")[:16].replace("T", " ")
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone().strftime("%d/%m %H:%M")


def _hash_changes(old, new) -> str:
    """Thay đổi của {tên ứng dụng: SHA-256}: con đọc TÊN, không đọc chuỗi mã."""
    old, new = (v if isinstance(v, dict) else {} for v in (old, new))
    parts = []
    for label, names in (
        ("thêm", [a for a in new if a not in old]),
        ("bỏ", [a for a in old if a not in new]),
        ("đổi tệp của", [a for a in new if a in old and new[a] != old[a]]),
    ):
        if names:
            parts.append(f"{label} {', '.join(names)}")
    return "; ".join(parts) or "(không đổi)"


def _request_line(r: dict) -> str:
    """Một yêu cầu trong báo cáo → một dòng dễ hiểu, giống trang web của em."""
    when = _local_time(r.get("created_at"))
    if r.get("by_parent"):
        return f"{when}: bố mẹ cộng thêm {r.get('grant_minutes')} phút"
    what = REQUEST_VI.get(r.get("request_type"), "gửi yêu cầu")
    if r.get("request_type") in ("extra_time", "task_done"):
        target = f" cho {r['grant_for']}" if r.get("grant_for") else ""
        what += f" ({r.get('extra_minutes')} phút{target})"
    line = f"{when}: {what} → {REQUEST_STATUS_VI.get(r.get('status'), r.get('status'))}"
    return line + (f". Bố mẹ nhắn: “{r['parent_response']}”" if r.get("parent_response") else "")


def _group_name(category: str) -> str:
    return f"nhóm {CATEGORY_LABELS_VI.get(category, category)}"


def _category_text(category: str, own: dict) -> str:
    """Nội dung một nhóm cho con đọc: lời giải thích, trang bố mẹ xếp, trang và ứng dụng có sẵn."""
    m = category_members(category, own)
    parts = [m["note"]] if m["note"] else []
    for title, names in (
        ("Bố mẹ xếp vào nhóm này", [d for d, c in own.items() if c == category]),
        ("Trang web", m["domains"]),
        ("Ứng dụng", m["apps"]),
    ):
        if names:
            parts.append(f"{title}: {', '.join(names)}")
    return "\n\n".join(parts)


def _site_group_text(own: dict) -> str:
    """{"slither.io": "games"} → "slither.io → Trò chơi"."""
    return ", ".join(f"{d} → {CATEGORY_LABELS_VI.get(c, c)}" for d, c in own.items())


def _short(v, field: str = "") -> str:
    """Giá trị cũ/mới trong nhật ký → chữ dễ hiểu cho trẻ (không in khóa tiếng Anh)."""
    if field in ("blocked_categories", "quota_exempt_categories") and isinstance(v, list):
        v = [CATEGORY_LABELS_VI.get(c, c) for c in v]
    if field == "category_budgets" and isinstance(v, dict):
        return ", ".join(f"{CATEGORY_LABELS_VI.get(c, c)} {m} phút" for c, m in v.items()) or "(không)"
    if field == "domain_categories" and isinstance(v, dict):
        return _site_group_text(v) or "(không)"
    if field == "app_budgets" and isinstance(v, dict):
        return ", ".join(f"{a} {m} phút" for a, m in v.items()) or "(không)"
    if isinstance(v, bool):
        return "bật" if v else "tắt"
    if isinstance(v, list):
        return ", ".join(map(str, v[:4])) + ("…" if len(v) > 4 else "") if v else "(trống)"
    if isinstance(v, dict):
        return "(lịch tuần)" if field == "schedule" else ("(đã đổi)" if v else "(trống)")
    if v in (None, ""):
        return "(trống)"
    return f"{v} phút" if "minutes" in field and isinstance(v, int) else str(v)


# Tương thích tên cũ
TrayApp = TrayUI
