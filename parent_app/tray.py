"""Biểu tượng khay + thông báo của ứng dụng OGK Phụ huynh.

Luồng chính chạy Tk (cửa sổ "Ghép máy của con", hộp thoại); pystray chạy tách
(run_detached) như khay của máy con. Mọi việc từ luồng khác (menu pystray,
thông báo từ request của server) đi qua hàng đợi `q` → luồng Tk xử lý.
"""

import json
import logging
import os
import queue
import shutil
import subprocess
import threading
import time
import webbrowser
from typing import Optional

from parent_app import paths, runner
from shared.win_tray import clip_notification, log_ui_error, promote_tray_icon

logger = logging.getLogger("ogk.parent")

GREEN = "#2f9e44"  # khác màu khiên xanh dương của máy con → dễ phân biệt khi chạy cả hai
IP_CHECK_SECONDS = 60


def create_icon_image(color: str = GREEN):
    from PIL import Image, ImageDraw

    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(32, 4), (58, 14), (54, 42), (32, 60), (10, 42), (6, 14)], fill=color)
    d.text((19, 24), "OGK", fill="white")
    return img


# ==========================================
# Cửa sổ app (Edge --app) — không thêm thư viện webview
# ==========================================
def find_edge() -> Optional[str]:
    cands = []
    for env in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
        base = os.environ.get(env)
        if base:
            cands.append(os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return shutil.which("msedge")


def open_app_window(path: str = "/") -> Optional["subprocess.Popen"]:
    """Mở dashboard trong cửa sổ riêng (không thanh địa chỉ). Hồ sơ Edge riêng
    (webview/) giữ phiên đăng nhập, tách khỏi trình duyệt thường của bố mẹ.
    Trả tiến trình Edge (để biết khi cửa sổ đóng) hoặc None."""
    url = runner.local_url(path)
    edge = find_edge()
    if edge:
        try:
            paths.webview_dir().mkdir(parents=True, exist_ok=True)
            return subprocess.Popen(
                [
                    edge,
                    f"--app={url}",
                    f"--user-data-dir={paths.webview_dir()}",
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--window-size=1280,860",
                ],
                close_fds=True,
            )
        except OSError as e:
            logger.warning(f"Không mở được Edge ({e}) — dùng trình duyệt mặc định")
    webbrowser.open(url)
    return None


def has_parent_account() -> bool:
    """Đã có tài khoản phụ huynh chưa (lần đầu → mở trang đăng ký)."""
    from server.db.models import User
    from server.db.session import SessionLocal

    db = SessionLocal()
    try:
        return db.query(User).filter(User.role.in_(("parent", "admin"))).first() is not None
    finally:
        db.close()


def _active_devices(db) -> list:
    from server.db.models import Device

    return db.query(Device).filter(Device.is_active.is_(True)).all()


def device_count() -> int:
    """Số máy của con đang ghép (bỏ máy đã gỡ)."""
    from server.db.session import SessionLocal

    db = SessionLocal()
    try:
        return len(_active_devices(db))
    finally:
        db.close()


def online_count() -> int:
    """Số máy đang trực tuyến — cùng tiêu chí last_seen với dashboard.

    Đọc từ DB (phiên riêng) thay vì ws_manager._connections: dict đó do luồng
    asyncio của server sửa, duyệt từ luồng Tk có thể lỗi "dictionary changed size".
    """
    try:
        from server.db.session import SessionLocal
        from server.services.report_service import is_online

        db = SessionLocal()
        try:
            return sum(1 for d in _active_devices(db) if is_online(d))
        finally:
            db.close()
    except Exception:
        return 0


# ==========================================
# Theo dõi IP: đổi IP = máy con mất kết nối (máy con lưu https://<IP>:8000)
# ==========================================
def load_state() -> dict:
    try:
        return json.loads(paths.state_file().read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(state: dict) -> None:
    try:
        paths.state_file().write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError as e:
        logger.warning(f"Không ghi được {paths.state_file()}: {e}")


def check_ip_change(current: list, state: dict) -> Optional[str]:
    """Trả câu cảnh báo nếu địa chỉ mà máy con đang dùng không còn (mạng khác / router cấp
    IP mới). `current`: địa chỉ ra mạng đứng đầu; rỗng khi đang mất mạng.

    Nhớ MỘT địa chỉ, ở state['server_ip']: card ảo (VirtualBox, Hyper-V) giữ nguyên IP của
    nó khi đổi mạng, nên "còn chung một địa chỉ nào đó" không có nghĩa là máy con còn vào được."""
    old = state.get("server_ip")
    if not current or old in current:
        return None
    state["server_ip"] = current[0]
    if not old:
        return None
    return (
        f"Địa chỉ của máy này đổi từ {old} sang {current[0]}. "
        "Máy của con đã ghép với địa chỉ cũ nên sẽ mất kết nối — hãy đặt IP cố định "
        "cho máy này trên router, hoặc ghép lại máy của con (menu OGK > Ghép máy của con)."
    )


class ParentTray:
    def __init__(self, server: "runner.ServerThread", fingerprint: str):
        self.server = server
        self.fingerprint = fingerprint
        self.q: "queue.Queue" = queue.Queue()
        self.root = None
        self.icon = None
        self.info_win = None
        self._stop = threading.Event()
        self._last_close_hint = -1e9

    # ---------- vòng đời ----------
    def run(self) -> int:
        import tkinter as tk

        import pystray
        from pystray import MenuItem as Item

        from server.services import parent_notify

        self.root = tk.Tk()
        self.root.withdraw()
        self.root.title("OGK Phụ huynh")
        if paths.is_frozen():
            try:
                import sys

                self.root.iconbitmap(default=sys.executable)
            except Exception:
                pass
        menu = pystray.Menu(
            Item("Mở bảng điều khiển", lambda *_: self.q.put(("open", "/")), default=True),
            Item("Yêu cầu của con", lambda *_: self.q.put(("open", "/requests"))),
            Item("Ghép máy của con", lambda *_: self.q.put(("info",))),
            Item("Mở thư mục dữ liệu", lambda *_: self.q.put(("data_dir",))),
            Item("Tắt xác thực hai lớp (mất điện thoại)", lambda *_: self.q.put(("totp_reset",))),
            pystray.Menu.SEPARATOR,
            Item("Tắt OGK Phụ huynh (dừng máy chủ)", lambda *_: self.q.put(("quit_ask",))),
        )
        self.icon = pystray.Icon("ogk_parent", create_icon_image(), "OGK Phụ huynh — máy chủ đang chạy", menu)
        self.icon.run_detached()
        time.sleep(0.3)
        self.icon.visible = True
        parent_notify.add_listener(self._on_server_event)
        threading.Thread(target=self._ip_loop, daemon=True, name="parent-ip").start()
        threading.Thread(target=self._promote_icon_loop, daemon=True, name="parent-promote").start()
        self.root.after(200, self._drain)
        self.root.after(800, self._first_open)
        try:
            self.root.mainloop()
        finally:
            self._stop.set()
            parent_notify.remove_listener(self._on_server_event)
            try:
                self.icon.stop()
            except Exception:
                pass
        return 0

    def _first_open(self):
        try:
            first = not has_parent_account()
        except Exception:
            logger.exception("Không đọc được DB")
            first = False
        if first:
            self.toast("Chào mừng!", "Tạo tài khoản phụ huynh trong cửa sổ vừa mở.")
            self.open_window("/register")
        else:
            self.toast("OGK Phụ huynh đang chạy", "Bấm đúp biểu tượng khiên xanh lá để mở bảng điều khiển.")
            if os.environ.get("OGK_PARENT_OPEN_WINDOW", "1") == "1":
                self.open_window("/")

    # ---------- cửa sổ app ----------
    WINDOW_MIN_SECONDS = 4  # Edge thoát sớm hơn = chỉ chuyển URL cho cửa sổ đang mở
    CLOSE_HINT_EVERY = 30 * 60

    def open_window(self, path: str = "/"):
        proc = open_app_window(path)
        if proc is not None:
            threading.Thread(target=self._watch_window, args=(proc,), daemon=True, name="parent-win").start()

    def _watch_window(self, proc):
        """Đóng cửa sổ KHÔNG tắt máy chủ (máy của con vẫn cần kết nối) → nói rõ
        cho bố mẹ biết, kèm cách tắt hẳn."""
        t0 = time.monotonic()
        try:
            proc.wait()
        except Exception:
            return
        if time.monotonic() - t0 < self.WINDOW_MIN_SECONDS or self._stop.is_set():
            return
        now = time.monotonic()
        if now - self._last_close_hint < self.CLOSE_HINT_EVERY:
            return
        self._last_close_hint = now
        self.q.put(
            (
                "toast",
                "Máy chủ OGK vẫn đang chạy",
                "Đã đóng cửa sổ, nhưng máy chủ vẫn chạy để máy của con kết nối được. "
                "Muốn tắt hẳn: chuột phải biểu tượng khiên xanh lá → Tắt OGK Phụ huynh.",
            )
        )

    def _promote_icon_loop(self):
        """Windows 11 giấu biểu tượng mới vào mục "^" → bố mẹ không thấy khay để
        mở lại / tắt app. Ghim ra thanh tác vụ (chỉ bản cài)."""
        import sys

        if not paths.is_frozen():
            return
        for _ in range(6):
            if self._stop.wait(10):
                return
            try:
                if promote_tray_icon(sys.executable):
                    logger.info("Đã ghim biểu tượng khay ra thanh tác vụ")
                    return
            except Exception as e:
                logger.debug(f"Không ghim được biểu tượng khay: {e}")

    def toast(self, title: str, message: str):
        try:
            title, message = clip_notification(title, message)
            self.icon.notify(message, title)
        except Exception as e:
            logger.debug(f"Không hiện được thông báo: {e}")

    # ---------- sự kiện từ server (luồng request) ----------
    def _on_server_event(self, event: dict):
        # Tiêu đề có tên của con: chỉ ghi loại sự kiện vào nhật ký
        logger.info(f"Thông báo: {event.get('request_type') or event.get('alert_type') or event.get('kind')}")
        self.q.put(("toast", event.get("title", "OGK"), event.get("message", "")))

    def _ip_loop(self):
        from server.certs import lan_ip, lan_ips

        state = load_state()
        while not self._stop.is_set():
            try:
                # không có đường ra mạng thì lan_ips() chỉ còn card ảo: coi như đang mất mạng
                warn = check_ip_change(lan_ips() if lan_ip() else [], state)
                save_state(state)
                if warn and device_count() > 0:
                    logger.warning(warn)
                    self.q.put(("toast", "Địa chỉ máy chủ đã đổi", warn))
            except Exception:
                logger.debug("Kiểm tra IP lỗi", exc_info=True)
            if self._stop.wait(IP_CHECK_SECONDS):
                return

    # ---------- luồng Tk ----------
    def _drain(self):
        while True:
            try:
                msg = self.q.get_nowait()
            except queue.Empty:
                break
            try:
                self._handle(msg)
            except Exception as e:
                # Một cửa sổ hỏng không được làm dừng vòng này (mất thông báo tới khi mở lại ứng dụng)
                log_ui_error(logger, str(msg[0]), e)
        if self.server.is_alive() or self._stop.is_set():
            self.root.after(200, self._drain)
        else:
            self._server_died()

    def _handle(self, msg):
        kind = msg[0]
        if kind == "open":
            self.open_window(msg[1])
        elif kind == "toast":
            self.toast(msg[1], msg[2])
        elif kind == "info":
            self._show_info()
        elif kind == "data_dir":
            try:
                os.startfile(str(paths.data_dir()))  # type: ignore[attr-defined]
            except Exception:
                pass
        elif kind == "quit_ask":
            from tkinter import messagebox

            if self._ask(
                messagebox.askyesno,
                "Tắt OGK Phụ huynh",
                "Tắt sẽ DỪNG máy chủ OGK trên máy này: bảng điều khiển (cửa sổ app và trang web) "
                "không vào được nữa cho tới khi mở lại.\n\n"
                "Máy của con vẫn áp dụng luật đã lưu, nhưng không nhận được lệnh mới "
                "và yêu cầu của con sẽ chờ tới khi mở lại ứng dụng.\n\nVẫn tắt?",
                icon="warning",
            ):
                self.quit()
        elif kind == "quit":
            self.quit()
        elif kind == "totp_reset":
            from parent_app.recovery_dialog import TotpResetDialog

            TotpResetDialog(self.root)

    def _ask(self, fn, title, message, **kw):
        """Hộp thoại mở từ menu khay: cửa sổ cha ẩn luôn-trên-cùng → không bị che
        sau trình duyệt / cửa sổ khác (bố mẹ bấm "Tắt" mà không thấy hộp hỏi)."""
        import tkinter as tk

        parent = tk.Toplevel(self.root)
        parent.withdraw()
        parent.attributes("-topmost", True)
        try:
            return fn(title, message, parent=parent, **kw)
        finally:
            parent.destroy()

    def _show_info(self):
        from parent_app.info_window import InfoWindow

        if self.info_win is not None and self.info_win.alive():
            self.info_win.focus()
            return
        self.info_win = InfoWindow(self.root, self.fingerprint, on_open=self.open_window)

    def _server_died(self):
        from tkinter import messagebox

        logger.error(f"Máy chủ đã dừng: {self.server.error}")
        self._ask(
            messagebox.showerror,
            "OGK Phụ huynh",
            f"Máy chủ OGK đã dừng bất thường.\n\n{self.server.error or ''}\n\n"
            f"Nhật ký: {paths.logs_dir() / 'server.log'}",
        )
        self.quit()

    def quit(self):
        self._stop.set()
        try:
            self.icon.visible = False
            self.icon.stop()
        except Exception:
            pass
        self.server.stop()
        self.root.quit()
