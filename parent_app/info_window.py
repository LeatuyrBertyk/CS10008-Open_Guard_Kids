"""Cửa sổ "Ghép máy của con" (thông tin máy chủ): địa chỉ + SHA-256 kèm nút Chép.

Đây là hai giá trị nhập vào cửa sổ "Ghép đôi OGK" trên máy của con (cùng mã
ghép đôi tạo trên bảng điều khiển). Lấy trực tiếp từ chứng chỉ đang chạy → không
thể chép nhầm dấu vân tay cũ.
"""

import tkinter as tk
from typing import Callable

from parent_app import runner

BG = "#f6f8fb"


def server_urls() -> list:
    """Giống /api/server-info: ưu tiên OGK_PUBLIC_URL, không có thì dò IP LAN."""
    import os

    from server.certs import lan_ips

    public = (os.environ.get("OGK_PUBLIC_URL") or "").strip().rstrip("/")
    if public:
        return [public]
    return [f"https://{ip}:{runner.lan_port()}" for ip in lan_ips()] or [
        f"https://<IP máy này>:{runner.lan_port()}"
    ]


class InfoWindow:
    def __init__(self, root, fingerprint: str, on_open: Callable[[str], None]):
        self.root = root
        self.on_open = on_open
        self._after = None
        w = self.win = tk.Toplevel(root)
        w.title("OGK Phụ huynh — Ghép máy của con")
        w.configure(bg=BG)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)

        tk.Label(w, text="Ghép máy của con", font=("Segoe UI", 15, "bold"), bg=BG, fg="#1f2d3d").pack(
            anchor="w", padx=18, pady=(14, 2)
        )
        steps = (
            '1. Trên máy của con: cài OGK-Setup.exe, mở cửa sổ "Ghép đôi OGK".\n'
            '2. Trên bảng điều khiển: chọn hồ sơ của con → "Tạo mã ghép đôi".\n'
            "3. Nhập mã ghép đôi + hai giá trị dưới đây vào máy của con."
        )
        tk.Label(w, text=steps, justify="left", font=("Segoe UI", 10), bg=BG, fg="#425466").pack(
            anchor="w", padx=18, pady=(0, 8)
        )

        urls = server_urls()
        self._row("Địa chỉ máy chủ", urls[0])
        for extra in urls[1:]:
            self._row("Địa chỉ khác (nếu máy con ở mạng này)", extra)
        self._row("Dấu vân tay SHA-256", fingerprint, mono=True)

        self.status = tk.Label(w, text="", font=("Segoe UI", 10), bg=BG, fg="#2f9e44")
        self.status.pack(anchor="w", padx=18, pady=(8, 0))
        tk.Label(
            w,
            text=(
                "Máy của con phải cùng mạng (Wi-Fi/LAN) với máy này. Wi-Fi ở quán, trường học thường chặn\n"
                "các máy thấy nhau: hãy phát Wi-Fi từ điện thoại cho cả hai máy.\n"
                "Nên đặt IP cố định cho máy này trên router: đổi IP thì phải ghép lại máy của con."
            ),
            justify="left",
            font=("Segoe UI", 9),
            bg=BG,
            fg="#8492a6",
        ).pack(anchor="w", padx=18, pady=(4, 0))

        bar = tk.Frame(w, bg=BG)
        bar.pack(fill="x", padx=18, pady=14)
        tk.Button(
            bar,
            text="Mở bảng điều khiển để tạo mã",
            command=lambda: self.on_open("/dashboard"),
            bg="#2c7be5",
            fg="white",
            relief="flat",
            padx=12,
            pady=4,
        ).pack(side="left")
        tk.Button(bar, text="Đóng", command=self.close, relief="flat", padx=12, pady=4).pack(side="right")

        self._refresh()
        w.update_idletasks()
        x = (w.winfo_screenwidth() - w.winfo_reqwidth()) // 2
        y = (w.winfo_screenheight() - w.winfo_reqheight()) // 3
        w.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        self.focus()

    def _row(self, label: str, value: str, mono: bool = False):
        f = tk.Frame(self.win, bg=BG)
        f.pack(fill="x", padx=18, pady=3)
        tk.Label(f, text=label, font=("Segoe UI", 9, "bold"), bg=BG, fg="#425466").pack(anchor="w")
        line = tk.Frame(f, bg=BG)
        line.pack(fill="x")
        e = tk.Entry(
            line,
            font=("Consolas", 10) if mono else ("Segoe UI", 11),
            width=66 if mono else 40,
            relief="solid",
            bd=1,
            readonlybackground="white",
        )
        e.insert(0, value)
        e.configure(state="readonly")
        e.pack(side="left", ipady=3)
        btn = tk.Button(line, text="Chép", relief="flat", bg="#e3ebf6", padx=10)
        btn.configure(command=lambda: self._copy(value, btn))
        btn.pack(side="left", padx=(6, 0))

    def _copy(self, value: str, btn):
        self.win.clipboard_clear()
        self.win.clipboard_append(value)
        btn.configure(text="Đã chép ✓")
        self.win.after(1500, lambda: btn.winfo_exists() and btn.configure(text="Chép"))

    def _refresh(self):
        if not self.alive():
            return
        from parent_app.tray import device_count, online_count

        try:
            total = device_count()
        except Exception:
            total = 0
        self.status.configure(text=f"● Máy chủ đang chạy · {online_count()}/{total} máy của con đang kết nối")
        self._after = self.win.after(5000, self._refresh)

    def alive(self) -> bool:
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def focus(self):
        self.win.deiconify()
        self.win.lift()
        self.win.attributes("-topmost", True)
        self.win.after(300, lambda: self.alive() and self.win.attributes("-topmost", False))
        self.win.focus_force()

    def close(self):
        try:
            if self._after:  # hủy hẹn giờ làm mới, tránh lỗi Tcl "invalid command name" sau khi đóng
                self.win.after_cancel(self._after)
            self.win.destroy()
        except tk.TclError:
            pass
