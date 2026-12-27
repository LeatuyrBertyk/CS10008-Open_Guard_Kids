"""Cửa sổ ghép đôi máy của trẻ với OGK (cho phụ huynh, thay cho dòng lệnh).

    Bản cài: "Ghép đôi OGK" trong Start menu (OGK-GhepDoi.exe)
    Dev:     python -m agent.enroll_gui          (hoặc scripts\\enroll_gui.bat)

Người dùng cửa sổ này là CHA MẸ, không phải trẻ: bước ghép đôi là lúc phụ
huynh đọc và xác nhận điều kiện giám sát ngay tại máy (NĐ 13/2023, spec F5).
Mọi việc thật (kiểm tra URL, gọi server, lưu token DPAPI) nằm ở lõi
`agent.enroll.enroll_device`; file này chỉ là giao diện.
"""

import queue
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path
from typing import Callable, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import tkinter as tk  # noqa: E402
from tkinter import messagebox  # noqa: E402

from agent import config as agent_config  # noqa: E402
from agent import enroll  # noqa: E402
from agent.paths import is_frozen  # noqa: E402

# Cùng bảng màu với agent/tray_ui.py
# Bảng màu Fluent, khớp giao diện web (server/static/style.css)
BLUE, GREEN, ORANGE, RED, GREY = "#0f6cbd", "#107c10", "#bc4b09", "#c50f1f", "#616161"
TEXT = "#242424"
FONT = "Segoe UI"
WIDTH = 560


# ==========================================
# Logic thuần (test được, không cần màn hình)
# ==========================================
def form_problem(server: str, code: str, pin: str, consent: bool, allow_http: bool) -> Optional[str]:
    """Lý do chưa bấm được 'Ghép đôi' (None = đủ điều kiện)."""
    try:
        enroll.validate_server(server, allow_http)
    except enroll.EnrollError as e:
        return e.message
    if not enroll.valid_code(code):
        return f"Nhập mã ghép đôi {enroll.CODE_LENGTH} ký tự lấy trên dashboard."
    if not enroll.valid_pin(pin):
        return "Dấu vân tay chứng chỉ phải là SHA-256 (64 ký tự hex) hoặc để trống."
    if not consent:
        return "Hãy đọc điều kiện và tích ô xác nhận."
    return None


def can_submit(server: str, code: str, pin: str, consent: bool, allow_http: bool) -> bool:
    return form_problem(server, code, pin, consent, allow_http) is None


def minutes_text(m) -> str:
    if m is None:
        return "không giới hạn"
    h, mm = divmod(int(m), 60)
    return f"{h} giờ {mm:02d} phút" if h else f"{mm} phút"


def summary_lines(s: dict) -> list:
    lines = [
        f"Hồ sơ trẻ: {s.get('child_name') or '?'}   (mã máy #{s.get('device_id')})",
    ]
    if s.get("reenrolled"):
        lines.append("Đây là máy đã ghép trước đó: giữ nguyên luật, lịch sử và nhiệm vụ (không tạo máy mới).")
    lines += [
        f"Server: {s.get('server_url')}" + ("  — đã chốt chứng chỉ" if s.get("pinned") else ""),
        f"Hạn mức: {minutes_text(s.get('weekday_max_minutes'))} ngày thường, "
        f"{minutes_text(s.get('weekend_max_minutes'))} cuối tuần",
    ]
    if s.get("bedtime_start") and s.get("bedtime_end"):
        lines.append(f"Giờ ngủ: {s['bedtime_start']} – {s['bedtime_end']} (máy bị khóa trong khung này)")
    cats = s.get("blocked_categories") or []
    if cats:
        try:
            from shared.classification import CATEGORY_LABELS_VI

            cats = [CATEGORY_LABELS_VI.get(c, c) for c in cats]
        except Exception:
            pass
        lines.append("Nhóm web bị chặn: " + ", ".join(cats))
    return lines


def dev_agent_command() -> list:
    """python.exe (không phải pythonw) để cửa sổ console hiện log và Ctrl+C được."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe" and exe.with_name("python.exe").exists():
        exe = exe.with_name("python.exe")
    return [str(exe), "-m", "agent.main", "--dev"]


def launch_dev_agent(popen: Callable = subprocess.Popen):
    flags = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
    return popen(dev_agent_command(), cwd=str(PROJECT_ROOT), creationflags=flags)


def start_installed_agent():
    """Bản cài: khởi động lại service để nạp thông tin ghép đôi + mở biểu tượng khay."""
    from agent import installer

    if not installer.start_protection():
        raise RuntimeError("Service OGKAgent chưa chạy được. Hãy khởi động lại máy rồi kiểm tra lại.")


def data_dir_writable() -> bool:
    try:
        probe = agent_config.data_dir() / ".ogk_write_test"
        probe.write_text("x")
        probe.unlink()
        return True
    except OSError:
        return False


def relaunch_as_admin() -> bool:
    """Thư mục dữ liệu của bản cài chỉ Administrators ghi được → xin quyền (UAC)."""
    try:
        import ctypes

        params = subprocess.list2cmdline(sys.argv[1:])
        return ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1) > 32
    except Exception:
        return False


# ==========================================
# Giao diện
# ==========================================
class EnrollApp:
    POLL_MS = 100

    def __init__(
        self,
        root: tk.Tk,
        enroll_fn: Callable = enroll.enroll_device,
        check_fn: Callable = enroll.check_server,
        launch_fn: Optional[Callable] = None,
        installed: Optional[bool] = None,
    ):
        self.root = root
        # Bản cài (OGK-GhepDoi.exe) hay chạy từ mã nguồn (dev)
        self.installed = is_frozen() if installed is None else installed
        self.enroll_fn, self.check_fn = enroll_fn, check_fn
        self.launch_fn = launch_fn or (start_installed_agent if self.installed else launch_dev_agent)
        self.started = False
        self.result: Optional[dict] = None
        self.busy = False
        self._jobs: "queue.Queue" = queue.Queue()

        cfg = agent_config.load_config()
        self.server_var = tk.StringVar(value=cfg.get("server_url") or "http://127.0.0.1:8000")
        self.code_var = tk.StringVar()
        self.pin_var = tk.StringVar(value=cfg.get("server_cert_sha256") or "")
        self.consent_var = tk.BooleanVar(value=False)
        self.allow_http_var = tk.BooleanVar(value=False)

        # Màn hình DPI cao (125%, 150%): đổi bề rộng thiết kế theo tỉ lệ thật
        self.width = int(WIDTH * max(1.0, root.winfo_fpixels("1i") / 96))
        root.title("OGK — Ghép máy này")
        root.configure(bg="white")
        root.resizable(False, False)
        self._build_header("Ghép máy này với OGK", BLUE)
        tk.Frame(root, bg="white", width=self.width, height=0).pack()  # giữ bề rộng cố định
        self.body = tk.Frame(root, bg="white", padx=20, pady=14)
        self.body.pack(fill="both", expand=True)
        self._build_form()
        for v in (self.server_var, self.code_var, self.pin_var, self.consent_var, self.allow_http_var):
            v.trace_add("write", lambda *_: self._on_change())
        self._refresh()
        self.code_entry.focus_set()

    # ---------- dựng giao diện ----------
    def _build_header(self, title: str, color: str):
        self.header = tk.Frame(self.root, bg=color)
        self.header.pack(fill="x")
        self.header_label = tk.Label(
            self.header,
            text=title,
            bg=color,
            fg="white",
            font=(FONT, 14, "bold"),
            padx=20,
            pady=12,
            anchor="w",
        )
        self.header_label.pack(fill="x")

    def _set_header(self, title: str, color: str):
        self.header.configure(bg=color)
        self.header_label.configure(text=title, bg=color)

    def _label(self, parent, text, size=10, bold=False, fg=TEXT, pady=(0, 2)):
        lb = tk.Label(
            parent,
            text=text,
            bg=parent["bg"],
            fg=fg,
            justify="left",
            anchor="w",
            wraplength=self.width - 50,
            font=(FONT, size, "bold" if bold else "normal"),
        )
        lb.pack(fill="x", pady=pady)
        return lb

    def _entry(self, parent, var, size=11, mono=False):
        e = tk.Entry(
            parent,
            textvariable=var,
            width=1,  # bề rộng theo cửa sổ, không theo số ký tự
            font=("Consolas" if mono else FONT, size),
            relief="solid",
            bd=1,
        )
        e.pack(fill="x", ipady=4, pady=(0, 8))
        return e

    @staticmethod
    def _button(parent, text, cmd, color=BLUE, side="left"):
        b = tk.Button(
            parent,
            text=text,
            command=cmd,
            bg=color,
            fg="white",
            activebackground=color,
            activeforeground="white",
            disabledforeground="#e0e0e0",
            relief="flat",
            font=(FONT, 10, "bold"),
            padx=14,
            pady=6,
            cursor="hand2",
        )
        b.pack(side=side, padx=(0, 8) if side == "left" else (8, 0))
        return b

    def _build_form(self):
        f = self.body
        self._label(
            f,
            "Dành cho cha mẹ. Mở OGK Phụ huynh → “Ghép máy của con” (hoặc trang của trẻ trên "
            "bảng điều khiển → “+ Tạo mã ghép đôi máy mới”) rồi chép 3 thông tin dưới đây. "
            "Mã dùng 1 lần, hạn 10 phút.",
            fg=GREY,
            pady=(0, 10),
        )
        self._label(f, "Địa chỉ server", bold=True)
        self.server_entry = self._entry(f, self.server_var)
        self._label(f, f"Mã ghép đôi ({enroll.CODE_LENGTH} ký tự)", bold=True)
        self.code_entry = self._entry(f, self.code_var, size=16, mono=True)
        self.code_var.trace_add("write", lambda *_: self._upper_code())
        self._label(f, "Dấu vân tay SHA-256 của máy chủ", bold=True)
        self._label(
            f,
            "Chép từ OGK Phụ huynh → “Ghép máy của con”. Giúp máy con chắc chắn đang nói chuyện "
            "với đúng máy của bố mẹ. Chỉ để trống khi máy chủ chạy ngay trên máy này.",
            size=9,
            fg=GREY,
        )
        self.pin_entry = self._entry(f, self.pin_var, size=9, mono=True)

        self.adv_btn = tk.Button(
            f,
            text="▸ Nâng cao",
            command=self._toggle_advanced,
            bg="white",
            fg=BLUE,
            relief="flat",
            bd=0,
            cursor="hand2",
            font=(FONT, 9),
            anchor="w",
        )
        self.adv = tk.Frame(f, bg="white")
        self.http_check = tk.Checkbutton(
            self.adv,
            text="Cho phép http:// không mã hóa (CHỈ thử trong phòng lab)",
            variable=self.allow_http_var,
            bg="white",
            fg=RED,
            activebackground="white",
            font=(FONT, 9),
            anchor="w",
        )
        self.adv_open = False

        self._label(f, "Điều kiện sử dụng", bold=True, pady=(8, 2))
        box = tk.Frame(f, bg="white")
        box.pack(fill="x", pady=(0, 6))
        self.consent_text = tk.Text(
            box,
            width=1,
            height=11,
            wrap="word",
            font=(FONT, 9),
            bg="#fafafa",
            relief="solid",
            bd=1,
            padx=8,
            pady=6,
        )
        sb = tk.Scrollbar(box, command=self.consent_text.yview)
        self.consent_text.configure(yscrollcommand=sb.set)
        # Tk 8.6 không vẽ được emoji ngoài BMP (🛡️) → thay bằng chữ
        consent = enroll.CONSENT_TEXT.strip().replace("biểu tượng 🛡️", "biểu tượng chiếc khiên")
        self.consent_text.insert("1.0", consent)
        self.consent_text.configure(state="disabled")
        sb.pack(side="right", fill="y")
        self.consent_text.pack(side="left", fill="x", expand=True)
        tk.Checkbutton(
            f,
            text="Tôi là cha/mẹ/người giám hộ hợp pháp của trẻ dùng máy này, đã đọc và đồng ý.",
            variable=self.consent_var,
            bg="white",
            activebackground="white",
            font=(FONT, 10),
            anchor="w",
            justify="left",
            wraplength=self.width - 80,
        ).pack(fill="x")

        self.status = self._label(f, "", size=9, fg=GREY, pady=(8, 6))
        row = tk.Frame(f, bg="white")
        row.pack(fill="x", pady=(4, 0))
        self.enroll_btn = self._button(row, "Ghép đôi", self.submit, GREEN)
        self.check_btn = self._button(row, "Kiểm tra kết nối", self.check, GREY)
        self._button(row, "Đóng", self.root.destroy, GREY, side="right")

    def _toggle_advanced(self, show: Optional[bool] = None):
        self.adv_open = (not self.adv_open) if show is None else show
        if self.adv_open:
            self.adv_btn.pack(fill="x", after=self.pin_entry)
            self.adv.pack(fill="x", after=self.adv_btn)
            self.adv_btn.configure(text="▾ Nâng cao")
        else:
            self.adv.pack_forget()
            self.adv_btn.configure(text="▸ Nâng cao")

    def _upper_code(self):
        v = self.code_var.get()
        if v != v.upper():
            self.code_var.set(v.upper())

    # ---------- trạng thái ----------
    def _form(self) -> dict:
        return {
            "server": self.server_var.get(),
            "code": self.code_var.get(),
            "pin": self.pin_var.get(),
            "consent": bool(self.consent_var.get()),
            "allow_http": bool(self.allow_http_var.get()),
        }

    def _refresh(self):
        if self.result is not None or not hasattr(self, "enroll_btn"):
            return
        form = self._form()
        insecure = enroll._insecure_remote(enroll.normalize_server(form["server"]))
        packed = bool(self.http_check.winfo_manager())
        if insecure and not packed:
            self.http_check.pack(fill="x")
            self._toggle_advanced(True)
        elif not insecure and packed:
            self.http_check.pack_forget()
            self.allow_http_var.set(False)
            self._toggle_advanced(False)
            self.adv_btn.pack_forget()
        problem = form_problem(**form)
        ok = problem is None and not self.busy
        self.enroll_btn.configure(state="normal" if ok else "disabled")
        self.check_btn.configure(state="disabled" if self.busy else "normal")
        if not self.busy and not getattr(self, "_sticky", False):
            self._show(problem or "Sẵn sàng ghép đôi.", GREY if problem else GREEN)

    def _on_change(self):
        self._sticky = False
        self._refresh()

    def _show(self, text: str, color: str = GREY, sticky: bool = False):
        self._sticky = sticky
        self.status.configure(text=text, fg=color)
        if sticky:
            self._keep_buttons_on_screen()

    def _keep_buttons_on_screen(self):
        """Lời báo lỗi vài dòng làm cửa sổ cao thêm: nhích lên để hàng nút không nằm dưới thanh tác vụ."""
        w = self.root
        w.update_idletasks()
        taskbar = int(48 * w.winfo_fpixels("1i") / 96)
        bottom = w.winfo_rooty() + w.winfo_reqheight()
        over = bottom - (w.winfo_screenheight() - taskbar)
        if over > 0 and w.winfo_viewable():
            w.geometry(f"+{w.winfo_x()}+{max(0, w.winfo_y() - over)}")

    # ---------- chạy nền ----------
    def _run_bg(self, work: Callable, done: Callable):
        self.busy = True
        self._refresh()
        self.root.configure(cursor="watch")

        def runner():
            try:
                self._jobs.put((done, work(), None))
            except Exception as e:  # noqa: BLE001 — chuyển lỗi về luồng giao diện
                self._jobs.put((done, None, e))

        threading.Thread(target=runner, daemon=True).start()
        self.root.after(self.POLL_MS, self._poll)

    def _poll(self):
        try:
            done, value, err = self._jobs.get_nowait()
        except queue.Empty:
            self.root.after(self.POLL_MS, self._poll)
            return
        self.busy = False
        self.root.configure(cursor="")
        done(value, err)
        self._refresh()

    def _error_text(self, err: Exception) -> str:
        if isinstance(err, enroll.EnrollError):
            if err.code == enroll.INSECURE_HTTP:
                self.http_check.pack(fill="x")
                self._toggle_advanced(True)
            return err.message
        return f"Lỗi không mong đợi: {err}"

    # ---------- hành động ----------
    def check(self):
        if self.busy:
            return
        form = self._form()
        self._show("Đang kết nối tới server...", BLUE, sticky=True)

        def work():
            client = self.check_fn(form["server"], form["pin"], form["allow_http"])
            return getattr(client, "base_url", form["server"])

        def done(url, err):
            if err:
                self._show(self._error_text(err), RED, sticky=True)
            else:
                self._show(f"Kết nối được tới {url}.", GREEN, sticky=True)

        self._run_bg(work, done)

    def submit(self):
        if self.busy:
            return
        form = self._form()
        problem = form_problem(**form)
        if problem:
            self._show(problem, RED, sticky=True)
            return
        if agent_config.is_enrolled():
            cfg = agent_config.load_config()
            if not messagebox.askyesno(
                "Ghép lại?",
                f"Máy này đã được ghép với hồ sơ “{cfg.get('child_name') or '?'}” "
                f"(mã máy #{cfg.get('device_id')}).\n\n"
                "Ghép lại cho cùng hồ sơ trẻ sẽ giữ nguyên luật và lịch sử của máy này "
                "(không tạo máy mới trên dashboard). "
                + (
                    "Ghép xong, bấm “Bắt đầu bảo vệ” để phần mềm dùng thông tin mới."
                    if self.installed
                    else "Nếu agent đang chạy, hãy khởi động lại agent sau khi ghép."
                )
                + "\n\nTiếp tục?",
                parent=self.root,
            ):
                return
        self._show("Đang ghép đôi...", BLUE, sticky=True)

        def work():
            return self.enroll_fn(form["code"], form["server"], form["pin"], form["allow_http"])

        def done(summary, err):
            if err:
                self._show(self._error_text(err), RED, sticky=True)
            else:
                self._show_success(summary)

        self._run_bg(work, done)

    def _show_success(self, s: dict):
        self.result = s
        self._set_header("Ghép đôi thành công", GREEN)
        for w in self.body.winfo_children():
            w.destroy()
        f = self.body
        for line in summary_lines(s):
            self._label(f, line, size=10)
        if s.get("bedtime_start") and s.get("bedtime_end"):
            now = enroll.in_bedtime(s["bedtime_start"], s["bedtime_end"])
            warn = tk.Frame(f, bg="#fdf6f3", padx=10, pady=8)
            warn.pack(fill="x", pady=(10, 4))
            self._label(
                warn,
                (
                    "BÂY GIỜ ĐANG TRONG GIỜ NGỦ: agent chạy lên sẽ khóa máy ngay và đóng các ứng dụng đang mở. "
                    if now
                    else ""
                )
                + "Muốn đổi giờ ngủ hoặc hạn mức, mở dashboard → trang của trẻ → Sửa luật.",
                size=9,
                fg="#8a3707",
            )
        self._label(
            f,
            (
                "Bấm “Bắt đầu bảo vệ” để áp dụng ngay. Từ nay OGK tự chạy mỗi khi bật máy và luôn hiện "
                "biểu tượng chiếc khiên ở khay để con biết phần mềm đang hoạt động."
                if self.installed
                else "Bản dev: bấm “Chạy thử agent (dev)” để chạy trong cửa sổ console. "
                "Bản phát hành dùng bộ cài OGK-Setup.exe."
            ),
            size=9,
            fg=GREY,
            pady=(8, 8),
        )
        row = tk.Frame(f, bg="white")
        row.pack(fill="x", pady=(6, 0))
        self.start_btn = self._button(
            row, "Bắt đầu bảo vệ" if self.installed else "Chạy thử agent (dev)", self.start_dev_agent, BLUE
        )
        self._button(row, "Mở dashboard", lambda: webbrowser.open(s.get("server_url") or ""), GREY)
        self._button(row, "Đóng", self.root.destroy, GREY, side="right")
        self.status = self._label(f, "", size=9, fg=GREY, pady=(8, 0))

    def start_dev_agent(self):
        s = self.result or {}
        if enroll.in_bedtime(s.get("bedtime_start"), s.get("bedtime_end")) and not messagebox.askyesno(
            "Đang trong giờ ngủ",
            "Agent sẽ khóa máy ngay và đóng các ứng dụng đang mở (trình duyệt, trình soạn thảo...).\n"
            "Hãy lưu bài trước. Vẫn chạy?",
            parent=self.root,
        ):
            return
        if self.installed:
            self._start_installed()
            return
        try:
            self.launch_fn()
        except Exception as e:  # noqa: BLE001
            self.status.configure(text=f"Không chạy được agent: {e}", fg=RED)
            return
        self.status.configure(
            text="Đã mở agent trong cửa sổ console mới (đóng cửa sổ đó hoặc Ctrl+C để dừng). "
            "Biểu tượng chiếc khiên sẽ hiện ở khay hệ thống.",
            fg=GREEN,
        )

    def _start_installed(self):
        """Khởi động lại service mất vài giây → chạy nền, giao diện không bị treo."""
        self.start_btn.configure(state="disabled")
        self.status.configure(text="Đang khởi động OGK...", fg=BLUE)
        self.busy = True
        result: "queue.Queue" = queue.Queue()

        def work():
            try:
                self.launch_fn()
                result.put(None)
            except Exception as e:  # noqa: BLE001 — chuyển lỗi về luồng giao diện
                result.put(e)

        def poll():
            try:
                err = result.get_nowait()
            except queue.Empty:
                self.root.after(self.POLL_MS, poll)
                return
            self.busy = False
            if err:
                self.start_btn.configure(state="normal")
                self.status.configure(text=f"Không khởi động được: {err}", fg=RED)
            else:
                self.started = True
                self.status.configure(
                    text="OGK đang bảo vệ máy này. Biểu tượng chiếc khiên đã hiện ở khay hệ thống.", fg=GREEN
                )

        threading.Thread(target=work, daemon=True).start()
        self.root.after(self.POLL_MS, poll)


def main():
    try:  # chữ nét trên màn hình DPI cao
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    if is_frozen() and not data_dir_writable():
        if not relaunch_as_admin():
            messagebox.showerror("OGK", "Cần quyền Administrator để ghép đôi máy này.")
        return
    root = tk.Tk()
    from agent.paths import apply_window_icon

    apply_window_icon(root)
    EnrollApp(root)
    root.update_idletasks()
    w, h = root.winfo_reqwidth(), root.winfo_reqheight()
    root.geometry(f"+{(root.winfo_screenwidth() - w) // 2}+{max(20, (root.winfo_screenheight() - h) // 3)}")
    root.mainloop()


if __name__ == "__main__":
    main()
