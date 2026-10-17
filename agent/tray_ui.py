"""Tray UI - giao diện cho trẻ ở khay hệ thống.

Tuân thủ nguyên tắc NT1 (con phải biết phần mềm đang chạy):
- Luôn có biểu tượng ở khay đồng hồ
- Click chuột phải → menu
- Click menu → mở cửa sổ chi tiết

Cửa sổ chi tiết cho con thấy:
- Thời gian còn lại hôm nay
- Lý do bị chặn (nếu có)
- Nút "Xin thêm giờ"
- Nút "Con nghĩ trang này bị chặn nhầm"
- Thông tin minh bạch (bố mẹ đặt luật này, lúc nào)
- NT5: Báo cáo sử dụng (top app, top web) + lịch sử thay đổi luật
"""

import threading
import time
import logging
import webbrowser
import requests
from pathlib import Path
from typing import Optional

from shared.constants import LOCAL_IPC_HOST, LOCAL_IPC_PORT, LOCAL_TOKEN_FILE
from agent.local_cache import LocalCache

logger = logging.getLogger("ogk.agent.tray")

# Cố gắng import pystray + PIL (cho icon)
try:
    import pystray
    from pystray import MenuItem as Item
    from PIL import Image, ImageDraw
    HAS_PYSTRAY = True
except ImportError:
    HAS_PYSTRAY = False
    logger.warning("pystray/Pillow chưa cài, Tray UI sẽ ở chế độ console")

# Cố gắng import tkinter (cho cửa sổ popup)
try:
    import tkinter as tk
    from tkinter import messagebox, simpledialog
    HAS_TK = True
except ImportError:
    HAS_TK = False
    logger.warning("tkinter chưa có, sẽ không có cửa sổ popup")


PROJECT_ROOT = Path(__file__).resolve().parent.parent
TOKEN_PATH = PROJECT_ROOT / LOCAL_TOKEN_FILE


# ==========================================
# Icon cho khay hệ thống
# ==========================================
def create_icon_image(color: str = "blue") -> "Image.Image":
    """Tạo ảnh icon đơn giản cho khay."""
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Vẽ hình khiên (đơn giản)
    color_map = {
        "blue": (44, 123, 229, 255),
        "green": (0, 185, 107, 255),
        "yellow": (245, 166, 35, 255),
        "red": (231, 76, 60, 255),
    }
    c = color_map.get(color, color_map["blue"])
    draw.ellipse([8, 8, 56, 56], fill=c)
    draw.text((20, 18), "OGK", fill="white")
    return img


# ==========================================
# Cửa sổ thông tin cho con
# ==========================================
class InfoWindow:
    """Cửa sổ hiển thị thông tin cho con."""

    def __init__(self, client, on_request_extra_time, on_report_false_block):
        """
        Args:
            client: HTTP client gọi local server
            on_request_extra_time: callback khi con bấm "Xin thêm giờ"
            on_report_false_block: callback khi con báo chặn nhầm
        """
        self.client = client
        self.on_request_extra_time = on_request_extra_time
        self.on_report_false_block = on_report_false_block
        self.root: Optional[tk.Tk] = None

    def show(self):
        """Hiển thị cửa sổ (tạo mới nếu chưa có)."""
        if not HAS_TK:
            print("[TRAY] tkinter không có, không thể hiện cửa sổ")
            return

        if self.root is not None:
            # Đã có cửa sổ, đưa lên trên
            self.root.lift()
            self.root.focus_force()
            self.refresh()
            return

        self.root = tk.Tk()
        self.root.title("OGK - Phụ huynh đang hỗ trợ bạn")
        self.root.geometry("560x560")
        self.root.resizable(False, False)

        # Cố gắng đặt icon
        try:
            self.root.iconphoto(False, tk.PhotoImage(data=self._icon_photo()))
        except Exception:
            pass

        # Header
        header = tk.Frame(self.root, bg="#2c7be5", height=70)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header, text="🛡️ OGK Parental Control",
            font=("Arial", 16, "bold"), bg="#2c7be5", fg="white"
        ).pack(pady=8)
        tk.Label(
            header, text="Bố mẹ đang hỗ trợ bạn dùng máy an toàn",
            font=("Arial", 10), bg="#2c7be5", fg="white"
        ).pack()

        # Tab container (NT5: báo cáo + lịch sử)
        self.notebook = tk.ttk.Notebook(self.root) if hasattr(tk, 'ttk') else None
        # Tkinter mặc định không có ttk trên mọi platform, dùng 3 frame giả lập
        self.tab_frame = tk.Frame(self.root)
        self.tab_frame.pack(fill="both", expand=True)

        # Tab buttons
        tab_btns = tk.Frame(self.tab_frame)
        tab_btns.pack(fill="x")
        self.current_tab = tk.StringVar(value="current")
        for text, value in [("⏱️ Hiện tại", "current"), ("📊 Báo cáo của con", "report"), ("📋 Lịch sử", "history")]:
            rb = tk.Radiobutton(
                tab_btns, text=text, variable=self.current_tab, value=value,
                command=self._switch_tab, indicatoron=0,
                font=("Arial", 10, "bold"), padx=10, pady=5,
            )
            rb.pack(side="left", padx=2, pady=4)

        # Body frame
        self.body = tk.Frame(self.tab_frame, padx=15, pady=10)
        self.body.pack(fill="both", expand=True)

        # === Tab 1: Hiện tại ===
        self.tab_current = tk.Frame(self.body)
        self.time_label = tk.Label(
            self.tab_current, text="⏱️ Đang tải...", font=("Arial", 14)
        )
        self.time_label.pack(pady=10)
        self.status_label = tk.Label(self.tab_current, text="", font=("Arial", 11), fg="#666")
        self.status_label.pack(pady=5)
        self.policy_text = tk.Text(self.tab_current, height=8, font=("Consolas", 10), state="disabled")
        self.policy_text.pack(fill="x", pady=10)
        # Block notifications gần đây (NT4)
        self.block_notif_label = tk.Label(
            self.tab_current, text="", font=("Arial", 9), fg="#c0392b", wraplength=520, justify="left"
        )
        self.block_notif_label.pack(pady=5, fill="x")

        # === Tab 2: Báo cáo (NT5) ===
        self.tab_report = tk.Frame(self.body)
        self.report_text = tk.Text(self.tab_report, font=("Consolas", 10), state="disabled")
        self.report_text.pack(fill="both", expand=True)

        # === Tab 3: Lịch sử thay đổi luật (NT5) ===
        self.tab_history = tk.Frame(self.body)
        self.history_text = tk.Text(self.tab_history, font=("Consolas", 10), state="disabled")
        self.history_text.pack(fill="both", expand=True)

        self._switch_tab()  # hiển thị tab mặc định

        # Buttons
        btn_frame = tk.Frame(self.body)
        btn_frame.pack(pady=10)
        tk.Button(
            btn_frame, text="⏰ Xin thêm giờ", command=self._on_extra_time,
            bg="#f5a623", fg="white", font=("Arial", 11, "bold"),
            padx=15, pady=6, relief="flat"
        ).pack(side="left", padx=5)
        tk.Button(
            btn_frame, text="🚫 Bị chặn nhầm?", command=self._on_false_block,
            bg="#2c7be5", fg="white", font=("Arial", 11, "bold"),
            padx=15, pady=6, relief="flat"
        ).pack(side="left", padx=5)

        # Footer
        tk.Label(
            self.body, text="(Bố mẹ sẽ nhận được thông báo và phản hồi sớm nhất)",
            font=("Arial", 9), fg="#888"
        ).pack(pady=2)

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.refresh()
        self.root.mainloop()

    def _switch_tab(self):
        """Chuyển tab."""
        for tab in (self.tab_current, self.tab_report, self.tab_history):
            tab.pack_forget()
        which = self.current_tab.get()
        if which == "current":
            self.tab_current.pack(fill="both", expand=True)
            self.refresh()
        elif which == "report":
            self.tab_report.pack(fill="both", expand=True)
            self._load_report()
        elif which == "history":
            self.tab_history.pack(fill="both", expand=True)
            self._load_history()

    def _load_report(self):
        """NT5: Tải báo cáo sử dụng của con (7 ngày)."""
        try:
            data = self.client.get_usage_stats(days=7)
            if "error" in data:
                self._set_text(self.report_text, f"⚠️ Không tải được báo cáo: {data['error']}")
                return
            text = "📊 BÁO CÁO 7 NGÀY GẦN NHẤT\n"
            text += "=" * 50 + "\n\n"
            text += f"⏱️ Tổng thời gian dùng: {data.get('total_minutes', 0)} phút\n"
            text += f"🚫 Số lần bị chặn: {data.get('blocked_count', 0)}\n\n"
            text += "📱 Top ứng dụng:\n"
            for app in data.get("top_apps", []):
                text += f"  • {app['name']}: {app['minutes']} phút\n"
            if not data.get("top_apps"):
                text += "  (chưa có dữ liệu)\n"
            text += "\n🌐 Top website:\n"
            for d in data.get("top_domains", []):
                text += f"  • {d['name']}: {d['visits']} lượt\n"
            if not data.get("top_domains"):
                text += "  (chưa có dữ liệu)\n"
            self._set_text(self.report_text, text)
        except Exception as e:
            self._set_text(self.report_text, f"⚠️ Lỗi: {e}")

    def _load_history(self):
        """NT5: Tải lịch sử thay đổi luật của bố mẹ."""
        try:
            data = self.client.get_audit_log(page=1, page_size=30)
            if "error" in data:
                self._set_text(self.history_text, f"⚠️ Không tải được: {data['error']}")
                return
            items = data.get("items", [])
            text = "📋 NHẬT KÝ THAY ĐỔI LUẬT\n"
            text += "(Minh bạch 2 chiều - bạn xem được mọi thay đổi bố mẹ thực hiện)\n"
            text += "=" * 50 + "\n\n"
            if not items:
                text += "(chưa có thay đổi nào)\n"
            for entry in items:
                ts = entry.get("timestamp", "")[:19]
                actor = entry.get("actor", "?")
                action = entry.get("action", "?")
                target = entry.get("target", "")
                text += f"[{ts}] {actor} → {action}"
                if target:
                    text += f" ({target})"
                text += "\n"
            self._set_text(self.history_text, text)
        except Exception as e:
            self._set_text(self.history_text, f"⚠️ Lỗi: {e}")

    @staticmethod
    def _set_text(text_widget, text: str):
        """Đặt text cho widget Text."""
        text_widget.config(state="normal")
        text_widget.delete("1.0", "end")
        text_widget.insert("1.0", text)
        text_widget.config(state="disabled")

    def _icon_photo(self) -> bytes:
        """Tạo ảnh PNG nhỏ làm icon cửa sổ."""
        import io
        img = create_icon_image("blue")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()

    def refresh(self):
        """Làm mới thông tin từ local server."""
        if not self.root:
            return
        try:
            state = self.client.get_state()
            if "error" in state:
                self.time_label.config(text="⚠️ Không kết nối được service")
                return

            used = state.get("usage_minutes_today", 0)
            max_min = state.get("max_minutes_per_day", 0)
            remaining = max(0, max_min - used)
            is_locked = state.get("is_locked", False)
            policy = state.get("current_policy", {})

            # Màu sắc theo thời gian còn lại
            color = "#2c7be5"
            if remaining <= 0:
                color = "#e74c3c"
            elif remaining < 30:
                color = "#f5a623"
            elif remaining < 60:
                color = "#f5a623"

            self.time_label.config(
                text=f"⏱️ Còn lại hôm nay: {remaining} phút",
                fg=color,
            )
            self.status_label.config(
                text=f"Đã dùng: {used} / {max_min} phút"
                + ("  •  🔒 MÁY ĐÃ BỊ KHÓA" if is_locked else "")
            )

            # Policy info
            info = f"""📋 Luật hiện tại (đặt bởi bố mẹ):
• Ứng dụng bị chặn: {', '.join(policy.get('blocked_apps', [])) or '(không)'}
• Website bị chặn: {', '.join(policy.get('blocked_domains', [])) or '(không)'}
• Giờ đi ngủ: {policy.get('bedtime_start', '?')} - {policy.get('bedtime_end', '?')}
• Tối đa/ngày: {policy.get('max_minutes_per_day', '?')} phút
"""
            self._set_text(self.policy_text, info)

            # NT4: Hiển thị thông báo chặn gần đây (kèm lý do)
            notifs = self.client.get_block_notifications()
            unread = [n for n in notifs if not n.get("read", False)][:2]
            if unread:
                lines = ["⚠️ Hoạt động vừa bị chặn:"]
                for n in unread:
                    lines.append(f"  • {n.get('reason', n.get('app_name', ''))}")
                self.block_notif_label.config(text="\n".join(lines))
            else:
                self.block_notif_label.config(text="")
        except Exception as e:
            logger.error(f"Lỗi refresh: {e}")

    def _show_startup_notification(self):
        """NT1: Hiển thị balloon notification khi user mở máy."""
        if HAS_PYSTRAY and self.icon:
            try:
                self.icon.notify(
                    "🛡️ OGK Parental Control đang chạy\n"
                    "Bố mẹ đang hỗ trợ bạn dùng máy an toàn. "
                    "Click vào biểu tượng để xem chi tiết.",
                    "OGK đã khởi động"
                )
            except Exception as e:
                logger.debug(f"Không hiển thị được notification: {e}")

    def _on_extra_time(self):
        """Con bấm 'Xin thêm giờ'."""
        if HAS_TK:
            reason = simpledialog.askstring(
                "Xin thêm giờ",
                "Bạn cần thêm bao nhiêu phút và vì lý do gì?",
                parent=self.root,
            )
        else:
            reason = "Con xin thêm giờ"

        if not reason:
            return

        try:
            self.on_request_extra_time({"reason": reason, "extra_minutes": 30})
            if HAS_TK:
                messagebox.showinfo(
                    "Đã gửi",
                    "Đã gửi yêu cầu xin thêm giờ đến bố mẹ.\nVui lòng chờ phản hồi.",
                    parent=self.root,
                )
        except Exception as e:
            if HAS_TK:
                messagebox.showerror("Lỗi", str(e), parent=self.root)

    def _on_false_block(self):
        """Con báo chặn nhầm."""
        if HAS_TK:
            reason = simpledialog.askstring(
                "Bị chặn nhầm",
                "Bạn nghĩ trang/app nào bị chặn nhầm?",
                parent=self.root,
            )
        else:
            reason = "Con nghĩ bị chặn nhầm"

        if not reason:
            return

        try:
            self.on_report_false_block({"reason": reason})
            if HAS_TK:
                messagebox.showinfo(
                    "Đã gửi",
                    "Đã gửi báo cáo đến bố mẹ.\nHọ sẽ xem xét và phản hồi.",
                    parent=self.root,
                )
        except Exception as e:
            if HAS_TK:
                messagebox.showerror("Lỗi", str(e), parent=self.root)

    def _on_close(self):
        """Đóng cửa sổ (chỉ ẩn, không thoát chương trình)."""
        if self.root:
            self.root.destroy()
            self.root = None


# ==========================================
# HTTP client gọi local server
# ==========================================
class TrayClient:
    """Client gọi LocalServer (chạy trong service)."""

    def __init__(self):
        if TOKEN_PATH.exists():
            self.token = TOKEN_PATH.read_text().strip()
        else:
            self.token = ""
        self.base = f"http://{LOCAL_IPC_HOST}:{LOCAL_IPC_PORT}"

    def get_state(self) -> dict:
        """Lấy trạng thái hiện tại từ service."""
        try:
            r = requests.get(
                f"{self.base}/state",
                headers={"Authorization": "Bearer " + self.token},
                timeout=2,
            )
            return r.json() if r.status_code == 200 else {"error": "no_service"}
        except Exception as e:
            return {"error": str(e)}

    def send_request(self, request_type: str, body: dict) -> dict:
        """Gửi yêu cầu từ con (xin thêm giờ / bị chặn nhầm)."""
        path = "/request-extra-time" if request_type == "extra_time" else "/report-false-block"
        try:
            r = requests.post(
                f"{self.base}{path}",
                json=body,
                headers={"Authorization": "Bearer " + self.token},
                timeout=5,
            )
            return r.json() if r.status_code == 200 else {"error": "failed"}
        except Exception as e:
            return {"error": str(e)}

    def get_usage_stats(self, days: int = 7) -> dict:
        """NT5: Con xem báo cáo sử dụng của mình."""
        try:
            r = requests.get(
                f"{self.base}/usage-stats?days={days}",
                headers={"Authorization": "Bearer " + self.token},
                timeout=5,
            )
            return r.json() if r.status_code == 200 else {"error": "failed"}
        except Exception as e:
            return {"error": str(e)}

    def get_audit_log(self, page: int = 1, page_size: int = 20) -> dict:
        """NT5: Con xem nhật ký thay đổi luật của phụ huynh."""
        try:
            r = requests.get(
                f"{self.base}/audit-log?page={page}&page_size={page_size}",
                headers={"Authorization": "Bearer " + self.token},
                timeout=5,
            )
            return r.json() if r.status_code == 200 else {"error": "failed"}
        except Exception as e:
            return {"error": str(e)}

    def get_block_notifications(self) -> list:
        """NT4: Đọc các thông báo chặn gần đây (kèm lý do)."""
        try:
            r = requests.get(
                f"{self.base}/block-notifications",
                headers={"Authorization": "Bearer " + self.token},
                timeout=2,
            )
            return r.json().get("items", []) if r.status_code == 200 else []
        except Exception:
            return []


# ==========================================
# Tray icon (pystray)
# ==========================================
class TrayApp:
    """Ứng dụng khay hệ thống."""

    def __init__(self, on_request_extra_time, on_report_false_block):
        self.tray_client = TrayClient()
        self.info_window = InfoWindow(
            self.tray_client,
            on_request_extra_time,
            on_report_false_block,
        )
        self.icon: Optional[pystray.Icon] = None

    def start(self):
        """Khởi động tray icon."""
        if not HAS_PYSTRAY:
            logger.warning("Không có pystray, chạy ở chế độ console")
            return

        menu = pystray.Menu(
            Item("📊 Mở bảng thông tin", self._show_info, default=True),
            Item("⏰ Xin thêm giờ", self._request_time),
            Item("🚫 Bị chặn nhầm?", self._report_block),
            pystray.Menu.SEPARATOR,
            Item("❌ Thoát", self._quit),
        )

        self.icon = pystray.Icon(
            "ogk_agent",
            create_icon_image("blue"),
            "OGK Parental Control (đang chạy)",
            menu,
        )
        self.icon.run_detached()
        logger.info("Tray icon started")

    def stop(self):
        """Dừng tray icon."""
        if self.icon:
            try:
                self.icon.stop()
            except Exception:
                pass

    def notify(self, title: str, message: str):
        """Hiển thị thông báo (balloon notification)."""
        if self.icon:
            try:
                self.icon.notify(message, title)
            except Exception:
                pass

    def _show_info(self, icon, item):
        """Mở cửa sổ thông tin."""
        threading.Thread(target=self.info_window.show, daemon=True).start()

    def _request_time(self, icon, item):
        """Menu item: Xin thêm giờ."""
        self.info_window._on_extra_time()

    def _report_block(self, icon, item):
        """Menu item: Bị chặn nhầm."""
        self.info_window._on_false_block()

    def _quit(self, icon, item):
        """Menu item: Thoát."""
        self.stop()
