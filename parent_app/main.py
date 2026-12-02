"""OGK-PhuHuynh.exe — ứng dụng trên máy Windows của bố mẹ.

    OGK-PhuHuynh.exe                    máy chủ + biểu tượng khay + mở cửa sổ app
    OGK-PhuHuynh.exe --quit [--silent]  tắt bản đang chạy (dừng máy chủ) — lối tắt "Tắt OGK Phụ huynh";
                                        --silent: không hiện hộp thoại (bộ cài dùng khi cài đè/gỡ)
    OGK-PhuHuynh.exe --headless         chỉ máy chủ (kiểm thử; --run-seconds N để tự dừng)
    OGK-PhuHuynh.exe --selftest [tệp]   kiểm tra bản build (không mở cổng, không đụng dữ liệu thật)

Mở lần hai khi đang chạy → chỉ mở cửa sổ bảng điều khiển rồi thoát.
"""

import argparse
import logging
import os
import sys
import tempfile
import time
from logging.handlers import RotatingFileHandler
from pathlib import Path

from parent_app import paths, runner


def setup_logging(console: bool = False) -> Path:
    log_file = paths.logs_dir() / "server.log"
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handlers = [RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")]
    if console and sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )
    # exe không có console: sys.stdout/stderr là None → print() trong server sẽ lỗi
    if sys.stdout is None or sys.stderr is None:
        console_log = log_file.with_name("console.log")
        try:  # xoay vòng đơn giản: > 2 MB thì giữ 1 bản cũ (.1), mở tệp mới
            if console_log.exists() and console_log.stat().st_size > 2_000_000:
                console_log.replace(console_log.with_name("console.log.1"))
        except OSError:
            pass
        stream = open(console_log, "a", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or stream
        sys.stderr = sys.stderr or stream
    return log_file


def _error_box(text: str) -> None:
    try:
        import tkinter as tk
        from tkinter import messagebox

        r = tk.Tk()
        r.withdraw()
        messagebox.showerror("OGK Phụ huynh", text)
        r.destroy()
    except Exception:
        print(text, file=sys.stderr)


def run_app() -> int:
    runner.configure()
    log_file = setup_logging()
    log = logging.getLogger("ogk.parent")
    from parent_app.tray import open_app_window

    if runner.already_running():
        open_app_window("/")
        return 0
    try:
        fp = runner.ensure_cert()
    except Exception as e:
        log.exception("Không tạo được chứng chỉ")
        _error_box(f"Không tạo được chứng chỉ TLS: {e}\n\nNhật ký: {log_file}")
        return 1
    holder: dict = {}

    def on_quit():  # lệnh --quit (lối tắt Start menu) → luồng Tk thoát gọn
        tray = holder.get("tray")
        if tray is not None:
            tray.q.put(("quit",))
        else:
            server._request_stop()  # đang ở luồng server: không join chính nó

    server = runner.start_server(on_quit=on_quit)
    if server.error:
        _error_box(f"Không khởi động được máy chủ OGK.\n\n{server.error}\n\nNhật ký: {log_file}")
        return 1
    log.info(f"SHA-256 chứng chỉ: {fp}")
    ensure_autostart(log)
    from parent_app.tray import ParentTray

    tray = holder["tray"] = ParentTray(server, fp)
    code = tray.run()
    if server.is_alive():
        server.stop()
    log.info("Đã tắt OGK Phụ huynh")
    logging.shutdown()
    # Luồng nền (pystray, Edge watcher...) không được giữ tiến trình → máy chủ
    # chắc chắn không còn nghe cổng sau khi bố mẹ chọn "Tắt".
    os._exit(code)


AUTOSTART_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE = "OGKPhuHuynh"


def ensure_autostart(log) -> None:
    """Bản cài đặt: tự ghi HKCU\\...\\Run của tài khoản ĐANG chạy app.

    Bộ cài chạy với quyền admin nên khóa HKCU của nó có thể rơi vào tài khoản
    Administrator nhập ở hộp UAC (khi bố mẹ dùng tài khoản thường) — còn app thì
    chạy bằng tài khoản của bố mẹ (runasoriginaluser). Ghi lại ở đây để lần đăng
    nhập sau app chắc chắn tự chạy đúng tài khoản. Bản chạy từ mã nguồn: bỏ qua.
    """
    if not paths.is_frozen() or sys.platform != "win32":
        return
    try:
        import winreg

        want = f'"{sys.executable}"'
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, AUTOSTART_KEY) as k:
            try:
                cur, _ = winreg.QueryValueEx(k, AUTOSTART_VALUE)
            except FileNotFoundError:
                cur = None
            if cur != want:
                winreg.SetValueEx(k, AUTOSTART_VALUE, 0, winreg.REG_SZ, want)
                log.info(f"Đã đặt tự khởi động: {want}")
    except Exception:
        log.exception("Không đặt được tự khởi động (HKCU Run)")


def quit_running(silent: bool = False) -> int:
    """--quit: yêu cầu bản đang chạy tự tắt. silent: không hiện hộp thoại (bộ cài dùng)."""
    runner.configure()
    if runner.request_quit():
        for _ in range(40):  # chờ cổng được nhả
            if not runner.already_running(timeout=0.5):
                break
            time.sleep(0.25)
        msg = "Đã tắt OGK Phụ huynh (máy chủ đã dừng)."
        code = 0
    elif runner.already_running():
        msg = "OGK Phụ huynh đang chạy nhưng không nhận lệnh tắt. Hãy chuột phải biểu tượng khay → Tắt OGK Phụ huynh."
        code = 1
    else:
        msg = "OGK Phụ huynh không chạy."
        code = 0
    if sys.stdout is not None:
        print(msg)
    elif not silent:
        _info_box(msg)
    return code


def _info_box(text: str, seconds: float = 4) -> None:
    """Cửa sổ báo kết quả cho lối tắt "Tắt OGK Phụ huynh" — tự đóng sau vài giây."""
    try:
        import tkinter as tk

        r = tk.Tk()
        r.title("OGK Phụ huynh")
        r.resizable(False, False)
        r.attributes("-topmost", True)
        tk.Label(r, text=text, font=("Segoe UI", 11), wraplength=380, justify="left").pack(
            padx=22, pady=(18, 10)
        )
        tk.Button(r, text="OK", width=10, command=r.destroy).pack(pady=(0, 14))
        r.update_idletasks()
        x = (r.winfo_screenwidth() - r.winfo_reqwidth()) // 2
        y = (r.winfo_screenheight() - r.winfo_reqheight()) // 3
        r.geometry(f"+{max(x, 0)}+{max(y, 0)}")
        r.after(int(seconds * 1000), r.destroy)
        r.mainloop()
    except Exception:
        pass


def run_headless(run_seconds: float = 0) -> int:
    runner.configure()
    setup_logging(console=True)
    fp = runner.ensure_cert()
    server = runner.start_server()
    if server.error:
        print(f"LỖI: {server.error}", file=sys.stderr)
        return 1
    print(f"OGK Phụ huynh (headless): https://0.0.0.0:{runner.lan_port()} + {runner.local_url()}")
    print(f"SHA-256: {fp}", flush=True)
    t0 = time.time()
    try:
        while server.is_alive() and (not run_seconds or time.time() - t0 < run_seconds):
            time.sleep(0.5)
    except KeyboardInterrupt:
        pass
    server.stop()
    return 0 if not server.error else 1


def selftest(report: str = "") -> int:
    """Kiểm tra bản build có đủ thành phần. Dùng thư mục tạm, không mở cổng."""
    lines, ok = [], True

    def check(name, fn):
        nonlocal ok
        try:
            res = fn()
            lines.append(f"[OK]  {name}" + (f": {res}" if res else ""))
        except Exception as e:
            ok = False
            lines.append(f"[LỖI] {name}: {e.__class__.__name__}: {e}")

    tmp = tempfile.mkdtemp(prefix="ogk-parent-selftest-")
    os.environ["OGK_PARENT_DATA_DIR"] = tmp
    for k in ("OGK_DB_PATH", "OGK_SECRETS_DIR", "OGK_SSL_CERT", "OGK_SSL_KEY"):
        os.environ.pop(k, None)
    runner.configure()

    def _templates():
        from server.config import PROJECT_ROOT

        t = PROJECT_ROOT / "server" / "templates"
        s = PROJECT_ROOT / "server" / "static"
        need = ["dashboard.html", "login.html", "register.html", "child_detail.html", "requests.html"]
        missing = [n for n in need if not (t / n).is_file()]
        if missing or not (s / "style.css").is_file():
            raise FileNotFoundError(f"thiếu {missing or 'static/style.css'} trong {PROJECT_ROOT}")
        return str(PROJECT_ROOT)

    def _app():
        from server.main import app

        return f"{len(app.routes)} route"

    def _cert():
        fp1 = runner.ensure_cert()
        fp2 = runner.ensure_cert()
        if fp1 != fp2 or len(fp1) != 64:
            raise RuntimeError("dấu vân tay không ổn định")
        return fp1[:16] + "…"

    def _tls():
        import ssl

        from server.tls import tls12_context_factory, uvicorn_ssl_kwargs

        kw, _ = uvicorn_ssl_kwargs(os.environ["OGK_SSL_CERT"], os.environ["OGK_SSL_KEY"])
        if "ssl_context_factory" not in kw:
            raise RuntimeError("uvicorn thiếu ssl_context_factory")
        ctx = tls12_context_factory(None, lambda: ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER))
        ctx.load_cert_chain(os.environ["OGK_SSL_CERT"], os.environ["OGK_SSL_KEY"])
        return f"tối thiểu {ctx.minimum_version.name}"

    def _db():
        from server.db.init_db import ensure_schema

        ensure_schema()
        from parent_app.tray import has_parent_account

        return "chưa có tài khoản (đúng: lần đầu mở trang đăng ký)" if not has_parent_account() else "?"

    def _gui():
        import tkinter  # noqa: F401

        import PIL.ImageDraw  # noqa: F401
        import pystray  # noqa: F401

        return "tkinter, pystray, Pillow"

    def _deps():
        import bcrypt  # noqa: F401
        import jinja2  # noqa: F401
        import multipart  # noqa: F401
        import slowapi  # noqa: F401
        import uvicorn  # noqa: F401
        import websockets  # noqa: F401

        return f"uvicorn {uvicorn.__version__}"

    check("Thư viện server", _deps)
    check("Giao diện khay", _gui)
    check("Template + static", _templates)
    check("Ứng dụng FastAPI", _app)
    check("Chứng chỉ TLS (tạo 1 lần)", _cert)
    check("Cấu hình TLS", _tls)
    check("Cơ sở dữ liệu", _db)
    from parent_app.tray import find_edge

    lines.append(f"[i]   Edge: {find_edge() or 'không thấy (sẽ dùng trình duyệt mặc định)'}")
    lines.append("KẾT QUẢ: " + ("ĐẠT" if ok else "THẤT BẠI"))
    text = "\n".join(lines)
    if report:
        Path(report).write_text(text + "\n", encoding="utf-8")
    elif sys.stdout is not None:
        print(text)
    try:
        import shutil

        from server.db import session as _s

        _s.engine.dispose()
        shutil.rmtree(tmp, ignore_errors=True)
    except Exception:
        pass
    return 0 if ok else 1


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog=paths.EXE_NAME, description=__doc__)
    ap.add_argument("--headless", action="store_true")
    ap.add_argument("--quit", action="store_true", help="tắt bản đang chạy")
    ap.add_argument("--silent", action="store_true", help="với --quit: không hiện hộp thoại")
    ap.add_argument("--run-seconds", type=float, default=0)
    ap.add_argument("--selftest", nargs="?", const="", default=None, metavar="TỆP_BÁO_CÁO")
    a = ap.parse_args(argv)
    if a.selftest is not None:
        return selftest(a.selftest)
    if a.quit:
        return quit_running(silent=a.silent)
    if a.headless:
        return run_headless(a.run_seconds)
    return run_app()


if __name__ == "__main__":
    sys.exit(main())
