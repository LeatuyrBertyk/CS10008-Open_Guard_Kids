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

import logging
import queue
import threading
import time
from typing import Callable, Optional

import requests

from shared.classification import CATEGORY_LABELS_VI
from shared.constants import LOCAL_IPC_HOST, LOCAL_IPC_PORT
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
# Cảnh báo sắp hết giờ tự đóng sau 45 giây (biểu tượng khay vẫn đổi màu cam/đỏ)
WARNING_AUTOCLOSE_MS = 45_000

BLUE, GREEN, ORANGE, RED, GREY = "#2c7be5", "#00a36c", "#f5a623", "#e74c3c", "#6b7280"

# Các tab của bảng thông tin (InfoWindow); menu khay mở thẳng theo chỉ số này
TAB_NOW, TAB_TASKS, TAB_TODAY, TAB_WEEK, TAB_HISTORY, TAB_ABOUT = range(6)
TAB_TITLES = (
    "Bây giờ",
    "Nhiệm vụ",
    "Hôm nay em đã dùng gì",
    "7 ngày qua",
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
FIELD_VI = {
    "max_minutes_per_day": "giờ ngày thường",
    "weekend_max_minutes_per_day": "giờ cuối tuần",
    "blocked_apps": "ứng dụng bị chặn",
    "blocked_domains": "trang web bị chặn",
    "allowed_domains": "trang web luôn cho phép",
    "schedule": "lịch dùng máy",
    "bedtime_start": "giờ đi ngủ",
    "bedtime_end": "giờ thức dậy",
    "blocked_categories": "nhóm nội dung bị chặn",
    "safesearch_enabled": "tìm kiếm an toàn",
    "blocked_app_hashes": "mã nhận diện ứng dụng",
    "allowed_app_hashes": "mã nhận diện ứng dụng được phép",
    "app_allowlist_mode": "chỉ dùng ứng dụng được phép",
    "allowed_apps": "ứng dụng được phép",
    "category_budgets": "thời gian riêng cho từng nhóm",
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
from shared.win_tray import promote_tray_icon  # noqa: E402,F401


def _fmt_minutes(m) -> str:
    m = int(round(float(m or 0)))
    if m < 60:
        return f"{m} phút"
    return f"{m // 60} giờ" + (f" {m % 60} phút" if m % 60 else "")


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
        self._seen_notice = None
        self._shown_notifications: set = set()
        self._overlay = None
        self._countdown = None  # cửa sổ đếm ngược trước khi bị khóa từ xa
        self._info = None
        self._popup_open = False
        self._last_color = None
        self._dialogs: dict = {}  # key → Toplevel đang mở (mỗi loại một cửa sổ)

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
        threading.Thread(target=self._promote_icon_loop, daemon=True, name="tray-promote").start()
        threading.Thread(target=self._poll_loop, daemon=True, name="tray-poll").start()
        self.root.after(200, self._drain)
        try:
            self.root.mainloop()
        finally:
            self._stop.set()
            try:
                self.icon.stop()
            except Exception:
                pass
        return 0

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
        while not self._stop.is_set():
            if time.time() - last_act >= ACTIVITY_SECONDS:
                last_act = time.time()
                self.client.post("/activity", activity.local_sample(), timeout=3)
            st = self.client.get("/state", {})
            if st and "error" not in st:
                self.q.put(("state", st))
            notes = self.client.get("/notifications", {"items": []}).get("items", [])
            unread = [n for n in notes if not n.get("read") and n.get("id") not in self._shown_notifications]
            if unread:
                self.q.put(("block", unread[-1]))
                self.client.post("/notifications/read", {"ids": [n.get("id") for n in unread]}, timeout=3)
            self._stop.wait(POLL_SECONDS)

    def _drain(self):
        try:
            while True:
                msg = self.q.get_nowait()
                self._handle(msg)
        except queue.Empty:
            pass
        if not self._stop.is_set():
            self.root.after(200, self._drain)

    def _handle(self, msg):
        kind = msg[0]
        if kind == "quit":
            self.root.quit()
        elif kind == "state":
            self._on_state(msg[1])
        elif kind == "block":
            self._shown_notifications.add(msg[1].get("id"))
            self._show_block_popup(msg[1])
        elif kind == "info":
            self._open_info(msg[1])
        elif kind == "extra":
            self._ask_extra_time()
        elif kind == "false_block":
            self._ask_false_block(msg[1])

    # ---------- trạng thái ----------
    def _on_state(self, st: dict):
        self.state = st
        remaining = int(st.get("remaining_minutes") or 0)
        locked = bool(st.get("is_locked"))
        pending = st.get("pending_lock")
        color = RED if (locked or pending) else (ORANGE if remaining <= 10 else BLUE)
        if self.icon is not None:
            if locked:
                title = "Máy đang tạm khóa"
            elif pending:
                title = f"Máy sẽ khóa sau {pending.get('seconds_left', 0)} giây — con lưu bài nhé"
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
                self._show_warning(w)
        n = st.get("last_notification") or {}
        if n.get("id") and n.get("id") != self._seen_notice:
            first = self._seen_notice is None
            self._seen_notice = n["id"]
            if not first or (time.time() * 1000 - n["id"]) < 60_000:
                try:
                    self.icon.notify(n.get("message", ""), n.get("title", "Thông báo từ bố mẹ"))
                except Exception:
                    pass
        self._update_countdown(st.get("pending_lock"))
        self._update_overlay(locked, st)
        if self._info is not None:
            self._info.refresh_now(st)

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
    def _label(parent, text, size=11, bold=False, fg="#1f2937", wrap=420, **kw):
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
        self._button(row, "Con nghĩ bị chặn nhầm", lambda: (win.destroy(), self._ask_false_block(n)), ORANGE)
        self._button(row, "Con hiểu rồi", win.destroy, GREY)
        win.after(30_000, lambda: win.winfo_exists() and win.destroy())

    def _show_warning(self, w: dict):
        rem = int(w.get("remaining_minutes") or 0)
        win, body = self._dialog(
            "Sắp hết giờ dùng máy" if w.get("kind") == "quota" else "Sắp đến giờ nghỉ", ORANGE, key="warning"
        )
        self._label(body, f"Còn {rem} phút", size=20, bold=True, fg=ORANGE)
        self._label(body, w.get("message", ""))
        self._label(body, "Khi hết giờ, con còn 60 giây để lưu bài trước khi máy khóa.", size=9, fg=GREY)
        row = tk.Frame(body, bg="white")
        row.pack(fill="x", pady=(10, 0))
        self._button(row, "Xin thêm giờ", lambda: (win.destroy(), self._ask_extra_time()), BLUE)
        self._button(row, "Con biết rồi", win.destroy, GREY)
        win.after(WARNING_AUTOCLOSE_MS, lambda: win.winfo_exists() and win.destroy())

    def _ask_extra_time(self):
        if self._focus_existing("ask", "extra"):
            return
        win, body = self._dialog("Xin bố mẹ thêm giờ", BLUE, key="ask", kind="extra")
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
            self._send_async(
                win, status, "/request-extra-time", {"reason": reason, "extra_minutes": minutes.get()}
            )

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

    def _ask_false_block(self, n: Optional[dict]):
        if n is None:
            # Nút chung (menu / bảng thông tin): form đang mở thì đưa lên trước.
            # Bấm từ một popup chặn cụ thể (n có trang/ứng dụng) thì mở form mới cho đúng trang đó.
            if self._focus_existing("ask", "false_block"):
                return
            notes = self.client.get("/notifications", {"items": []}).get("items", [])
            n = notes[-1] if notes else {}
        win, body = self._dialog("Con nghĩ bị chặn nhầm", BLUE, key="ask", kind="false_block")
        subject = n.get("subject") or ""
        if subject:
            self._label(body, f"Bị chặn: {subject}", bold=True)
            self._label(body, f"Lý do: {n.get('reason', '')}", size=9, fg=GREY)
        else:
            self._label(body, "Trang web / ứng dụng nào bị chặn nhầm?")
        ent_subject = None
        if not subject:
            ent_subject = tk.Entry(body, font=("Segoe UI", 11))
            ent_subject.pack(fill="x", pady=4)
        self._label(body, "Vì sao con cần dùng nó? (bố mẹ sẽ đọc)")
        txt = tk.Entry(body, font=("Segoe UI", 11))
        txt.pack(fill="x", pady=4)
        status = self._label(body, "", size=9, fg=GREY)

        def send():
            reason = txt.get().strip()
            subj = subject or (ent_subject.get().strip() if ent_subject else "")
            if not reason or not subj:
                status.config(text="Con điền đủ thông tin nhé.", fg=RED)
                return
            payload = {
                "subject": subj,
                "kind": n.get("type"),
                "block_reason": n.get("reason"),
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
            target=lambda: box.setdefault("r", self.client.post(path, body)), daemon=True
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
            self._overlay = LockOverlay(self, st)
        elif locked and self._overlay is not None:
            self._overlay.update(st)
        elif not locked and self._overlay is not None:
            self._overlay.close()
            self._overlay = None
            try:
                self.icon.notify("Máy đã mở khóa. Chúc con dùng máy vui!", "OGK")
            except Exception:
                pass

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
                self.mini_count.config(text=f"🔒 Máy khóa sau {left} giây")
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
                text=f"🔒 Máy khóa sau {self._left()} giây",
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
    """Mở trình duyệt cài cho cả máy (đúng bản agent cho phép chạy khi khóa)."""
    import os
    import subprocess

    from shared.allowlist import trusted_browser_dirs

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


def _foreground_pid() -> Optional[int]:
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = ctypes.windll.user32.GetForegroundWindow()
        if not hwnd:
            return None
        pid = wintypes.DWORD()
        ctypes.windll.user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value) or None
    except Exception:
        return None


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
        self.win.configure(bg="#111827")
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-topmost", True)
        self.win.protocol("WM_DELETE_WINDOW", lambda: None)
        box = tk.Frame(self.win, bg="#111827")
        box.place(relx=0.5, rely=0.45, anchor="center")
        tk.Label(box, text="Máy đang tạm khóa", fg="white", bg="#111827", font=("Segoe UI", 30, "bold")).pack(
            pady=(0, 8)
        )
        self.reason = tk.Label(
            box, text="", fg="#fbbf24", bg="#111827", font=("Segoe UI", 15), wraplength=820, justify="center"
        )
        self.reason.pack(pady=4)
        self.sub = tk.Label(
            box, text="", fg="#d1d5db", bg="#111827", font=("Segoe UI", 11), wraplength=820, justify="center"
        )
        self.sub.pack(pady=4)
        em = tk.Frame(box, bg="#1f2937", padx=24, pady=14)
        em.pack(pady=18)
        tk.Label(
            em,
            text="Nếu con cần giúp đỡ khẩn cấp, hãy gọi:",
            fg="white",
            bg="#1f2937",
            font=("Segoe UI", 12, "bold"),
        ).pack(anchor="w")
        for c in st.get("emergency_contacts") or []:
            tk.Label(
                em,
                text=f"  {c['number']}  —  {c['label']}",
                fg="#a7f3d0",
                bg="#1f2937",
                font=("Segoe UI", 12),
            ).pack(anchor="w")
        tk.Label(
            em,
            text="Khi máy khóa, con vẫn mở được trang OGK của em (xem luật, nhiệm vụ, yêu cầu đã gửi), "
            "Tổng đài 111, trang trường học (.edu.vn) và cơ quan nhà nước (.gov.vn). "
            "Các trang web và ứng dụng khác bị chặn.",
            fg="#d1d5db",
            bg="#1f2937",
            font=("Segoe UI", 10),
            wraplength=760,
            justify="left",
        ).pack(anchor="w", pady=(6, 0))
        erow = tk.Frame(em, bg="#1f2937")
        erow.pack(anchor="w", pady=(8, 0))
        app._button(erow, "Mở trang Tổng đài 111", lambda: self._open_web("https://tongdai111.vn"), ORANGE)
        app._button(
            erow,
            "Mở trang OGK của em",
            lambda: self._open_web((self.app.state or {}).get("child_portal_url")),
            GREY,
        )
        row = tk.Frame(box, bg="#111827")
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
            urow = tk.Frame(box, bg="#111827")
            urow.pack(pady=(14, 0))
            tk.Button(
                urow,
                text="Gỡ cài đặt OGK (cần mật khẩu quản trị của bố mẹ)",
                command=self._start_uninstall,
                fg="#9ca3af",
                bg="#111827",
                activebackground="#1f2937",
                activeforeground="white",
                relief="flat",
                bd=0,
                cursor="hand2",
                font=("Segoe UI", 9, "underline"),
            ).pack()
        self._compact_until = 0.0  # đang thu nhỏ để con dùng trình duyệt khẩn cấp / bộ gỡ
        self._grace_until = 0.0  # vài giây cho trình duyệt kịp mở cửa sổ
        self._compact_for = ""  # "browser" | "uninstall"
        self._uninstall_until = 0.0  # chờ người lớn nhập mật khẩu UAC
        self._uninstaller_seen = 0.0
        self.update(st)
        self.win.after(self.GUARD_MS, self._guard)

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
            # Lúc thu nhỏ CHỈ được dùng trình duyệt khẩn cấp: chuyển sang bất kỳ
            # cửa sổ nào khác (File Explorer, Settings, Task Manager, desktop...)
            # → màn khóa phủ toàn màn hình lại ngay (chống lợi dụng nút trình duyệt)
            if (kind == "foreign" or (kind == "browser" and not compact)) and now >= self._grace_until:
                if compact:
                    self._fullscreen()
                self.win.attributes("-topmost", True)
                self.win.lift()
                _force_foreground(self.win)
        except Exception:
            pass
        self.win.after(self.GUARD_MS, self._guard)

    def _foreground_kind(self) -> str:
        """'ok' (OGK / trợ năng / UAC / chưa rõ), 'browser' (trình duyệt khẩn cấp
        cài cho cả máy), 'uninstaller' (bộ gỡ cài đặt của OGK) hoặc 'foreign'."""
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
        from shared.allowlist import is_emergency_browser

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
        self.win.attributes("-topmost", False)
        fn()
        self.win.after(60_000, lambda: self.win.winfo_exists() and self.win.attributes("-topmost", True))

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

    def _compact(self, purpose: str = "browser"):
        """Thu màn khóa thành dải nhỏ trên cùng màn hình (tối đa 10 phút) để con
        dùng trình duyệt khẩn cấp / người lớn dùng bộ gỡ. Rời sang cửa sổ khác là
        màn khóa phủ lại ngay."""
        self._compact_for = purpose
        self._compact_until = time.monotonic() + self.COMPACT_SECONDS
        self._grace_until = time.monotonic() + self.BROWSER_START_GRACE
        try:
            self.win.attributes("-fullscreen", False)
            w = self.win.winfo_screenwidth()
            self.win.geometry(f"{w}x150+0+0")
            self.win.attributes("-topmost", True)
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
                self.win.attributes("-fullscreen", True)
                self.win.attributes("-topmost", True)
        except Exception:
            pass

    def update(self, st: dict):
        self.reason.config(text=st.get("lock_text") or "Máy đang tạm khóa")
        self.ask_btn.config(text="Xin bố mẹ mở khóa" if self._remote_locked(st) else "Xin bố mẹ thêm giờ")
        parts = [
            f"Hôm nay con đã dùng {_fmt_minutes(st.get('usage_minutes_today'))} "
            f"/ {_fmt_minutes(st.get('limit_today'))}."
        ]
        if st.get("schedule_reason"):
            parts.append(st["schedule_reason"])
        if st.get("rule_owner"):
            parts.append(f"Luật do phụ huynh '{st['rule_owner']}' đặt.")
        self.sub.config(text=" ".join(parts))

    def close(self):
        try:
            self.win.destroy()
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
        tk.Frame(self.win, bg="#e5e7eb", height=1).pack(side="bottom", fill="x")
        app._button(btns, "Xin thêm giờ", app._ask_extra_time, BLUE)
        app._button(btns, "Con nghĩ bị chặn nhầm", lambda: app._ask_false_block(None), ORANGE)

        self.nb = ttk.Notebook(self.win)
        self.nb.pack(fill="both", expand=True, padx=8, pady=8)
        self.tabs, self._canvases = [], []
        for title in TAB_TITLES:
            outer, inner, canvas = self._scroll_tab()
            self.nb.add(outer, text=title)
            self.tabs.append(inner)
            self._canvases.append(canvas)
        self._sig = None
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
        if self.nb.index("current") not in (TAB_NOW, TAB_TASKS):
            return
        sig = self._signature(st)
        if sig != self._sig:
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
        color = RED if st.get("is_locked") else (ORANGE if rem <= 10 else BLUE)
        self._l(
            f,
            "Máy đang tạm khóa" if st.get("is_locked") else f"Con còn {_fmt_minutes(rem)} hôm nay",
            size=18,
            bold=True,
            fg=color,
        )
        if st.get("is_locked"):
            self._l(f, st.get("lock_text", ""), fg=RED)
        bar = tk.Canvas(f, height=22, bg="#e5e7eb", highlightthickness=0)
        bar.pack(fill="x", pady=6)
        bar.update_idletasks()
        w = max(bar.winfo_width(), 560)
        frac = min(1.0, used / limit) if limit else 1.0
        bar.create_rectangle(0, 0, int(w * frac), 22, fill=color, width=0)
        self._l(
            f,
            f"Đã dùng {_fmt_minutes(used)} trên {_fmt_minutes(limit)} "
            f"({'cuối tuần' if st.get('is_weekend') else 'ngày thường'}).",
            fg=GREY,
            size=10,
        )
        # Nhiệm vụ đang giao: nhắc ngay đầu tab (chi tiết ở tab "Nhiệm vụ")
        open_tasks = self.open_tasks(st)
        if open_tasks:
            box = tk.Frame(f, bg="#e8f7f0", padx=10, pady=6)
            box.pack(fill="x", pady=(4, 6))
            b = self.app._button(box, "Xem nhiệm vụ", lambda: self.nb.select(TAB_TASKS), GREEN)
            b.pack_configure(side="right", padx=0)  # xếp nút trước để chữ dài không đẩy nút ra ngoài
            tk.Label(
                box,
                text=f"Bố mẹ giao {len(open_tasks)} nhiệm vụ — làm xong được thưởng thêm giờ.",
                bg="#e8f7f0",
                fg="#065f46",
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
            f" — Cuối tuần: {_fmt_minutes(p.get('weekend_max_minutes') or p.get('weekday_max_minutes') or 0)}",
            "• Giờ đi ngủ: "
            + (
                f"{p['bedtime_start']} – {p['bedtime_end']}"
                if p.get("bedtime_start") and p.get("bedtime_end")
                else "không đặt"
            ),
            f"• Nhóm nội dung bị chặn: {cats}",
            f"• Ứng dụng bị chặn: {', '.join(p.get('blocked_apps') or []) or 'không có'}",
            f"• Trang web bị chặn thêm: {', '.join(p.get('blocked_domains') or []) or 'không có'}",
            f"• Tìm kiếm an toàn: {'bật' if p.get('safesearch_enabled') else 'tắt'}",
        ]
        if p.get("app_allowlist_mode"):
            lines.append(
                "• Chỉ dùng được ứng dụng bố mẹ cho phép: "
                + (", ".join(p.get("allowed_apps") or []) or "(chưa có)")
            )
        ex = p.get("quota_exempt_categories") or []
        if ex:
            lines.append(
                "• Không tính vào giờ dùng máy: " + ", ".join(CATEGORY_LABELS_VI.get(c, c) for c in ex)
            )
        for ln in lines:
            self._l(f, ln, size=10)
        budgets = st.get("category_budgets") or []
        if budgets:
            self._l(f, "Thời gian riêng cho từng nhóm hôm nay:", bold=True)
            for b in budgets:
                left = max(0, int(b.get("budget_minutes") or 0) - int(b.get("used_minutes") or 0))
                self._l(
                    f,
                    f"• {b.get('label')}: đã dùng {_fmt_minutes(b.get('used_minutes'))} / "
                    f"{_fmt_minutes(b.get('budget_minutes'))}"
                    + (" — hết giờ nhóm này" if left == 0 else f" — còn {_fmt_minutes(left)}"),
                    size=10,
                    fg=RED if left == 0 else "#1f2937",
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
            ("open", "Đang giao", "#1f2937"),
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
                    fg=color if status != "open" else "#1f2937",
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
        t = self.app.client.get("/today", {})
        used = int(t.get("usage_minutes") or 0)
        apps = t.get("apps") or []
        self._l(f, f"Hôm nay em đã dùng máy {_fmt_minutes(used)}.", size=14, bold=True)
        if apps:
            self._l(f, f"Em dùng nhiều nhất là {apps[0]['name']} ({_fmt_minutes(apps[0]['minutes'])}).")
        self._l(f, "Ứng dụng em đã dùng:", bold=True)
        self._bars(f, apps, "minutes", _fmt_minutes)
        self._l(f, "Trang web em đã vào (số lần):", bold=True)
        self._bars(f, t.get("domains") or [], "visits", lambda v: f"{v} lần", GREEN, 6)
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

    def _week(self, f):
        s = self.app.client.get("/usage-stats?days=7", {})
        if s.get("offline"):
            self._l(
                f, "Chưa tải được báo cáo từ máy chủ của bố mẹ — đang hiện số liệu hôm nay.", size=9, fg=GREY
            )
        self._l(
            f,
            f"7 ngày qua: {_fmt_minutes(s.get('total_minutes'))} — bị chặn {s.get('blocked_count', 0)} lần.",
            bold=True,
        )
        daily = [
            {"name": f"{d['date'][8:10]}/{d['date'][5:7]}", "minutes": d["minutes"]}
            for d in (s.get("daily") or [])[-7:]
        ]
        self._l(f, "Mỗi ngày:", size=10)
        self._bars(f, daily, "minutes", _fmt_minutes, BLUE, 7, keep_zero=True)
        self._l(f, "Ứng dụng dùng nhiều nhất:", size=10)
        self._bars(f, s.get("top_apps") or [], "minutes", _fmt_minutes, ORANGE, 5)
        self._l(f, "(Bố mẹ xem đúng các số liệu này — không hơn.)", size=9, fg=GREY)

    def _history(self, f):
        a = self.app.client.get("/audit-log", {})
        items = a.get("items") or []
        self._l(f, "Mọi thay đổi bố mẹ làm đều được ghi lại ở đây (minh bạch hai chiều).", size=10, fg=GREY)
        if not items:
            self._l(f, "(chưa có thay đổi nào)", fg=GREY)
        box = tk.Text(f, font=("Segoe UI", 10), wrap="word", height=22, relief="flat", bg="#f9fafb")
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
                    elif k not in ("blocked_app_hashes", "allowed_app_hashes"):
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


def _short(v, field: str = "") -> str:
    """Giá trị cũ/mới trong nhật ký → chữ dễ hiểu cho trẻ (không in khóa tiếng Anh)."""
    if field in ("blocked_categories", "quota_exempt_categories") and isinstance(v, list):
        v = [CATEGORY_LABELS_VI.get(c, c) for c in v]
    if field == "category_budgets" and isinstance(v, dict):
        return ", ".join(f"{CATEGORY_LABELS_VI.get(c, c)} {m} phút" for c, m in v.items()) or "(không)"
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
