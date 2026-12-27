"""Điểm vào của Agent.

Dev (mã nguồn):
    python -m agent.main --dev     # lõi agent + biểu tượng khay trong 1 tiến trình
    python -m agent.main --tray    # chỉ Tray UI (khi service đã chạy riêng)
    python -m agent.main           # chế độ Windows Service qua pythonservice (pywin32)

Bản cài (OGK.exe trong Program Files — bộ cài OGK-Setup.exe gọi, người dùng
không phải gõ lệnh):
    OGK.exe --service              # SCM chạy (service OGKAgent)
    OGK.exe --tray                 # biểu tượng khay, tự chạy khi đăng nhập
    OGK.exe --install / --cleanup  # bộ cài / trình gỡ cài đặt gọi (quyền admin)
    OGK.exe --selftest [tệp]       # kiểm tra bản build có đủ thư viện

KHÔNG có chế độ chạy ẩn (spec F5): ở mọi chế độ, nếu biểu tượng khay không
hiển thị được thì agent tự dừng và báo phụ huynh.
"""

import argparse
import logging
import signal
import sys
import threading
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from agent.paths import is_frozen, user_log_dir  # noqa: E402

ENROLL_HINT_FROZEN = "Mở “Ghép đôi OGK” trong Start menu để ghép máy này với tài khoản phụ huynh."
ENROLL_HINT_DEV = "Chạy: python -m agent.enroll_gui  (hoặc python -m agent.enroll --code <MÃ>)"

SELFTEST_MODULES = (
    "agent.service",
    "agent.tray_ui",
    "agent.enroll_gui",
    "agent.dns_proxy",
    "agent.dns_setup",
    "agent.installer",
    "agent.app_controller",
    "agent.ws_client",
    "pystray",
    "PIL.Image",
    "tkinter",
    "dnslib",
    "psutil",
    "requests",
    "websockets",
    "servicemanager",
    "win32service",
    "win32serviceutil",
    "win32event",
    "win32ts",
    "win32profile",
    "win32process",
    "win32timezone",
)


def setup_logging(mode: str = "agent"):
    """Log ra màn hình (nếu có console) + tệp. Khay chạy bằng tài khoản của trẻ không
    ghi được ProgramData → ghi vào %LOCALAPPDATA%\\OGK\\tray.log."""
    from agent import logs
    from agent.config import data_dir

    handlers = []
    if sys.stderr is not None:
        handlers.append(logging.StreamHandler())
    targets = [(user_log_dir(), "tray.log")] if mode == "tray" else [(data_dir(), "agent.log")]
    for folder, name in targets:
        try:
            folder.mkdir(parents=True, exist_ok=True)
            handlers.append(logs.file_handler(folder / name))
        except OSError:
            pass
    logging.basicConfig(
        level=logging.INFO,
        handlers=handlers or [logging.NullHandler()],
        format=logs.LOG_FORMAT,
        datefmt=logs.DATE_FORMAT,
    )
    for noisy in ("urllib3", "requests", "websockets", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def message_box(text: str, title: str = "OGK", error: bool = False):
    """Bản cài không có cửa sổ console → báo bằng hộp thoại thay cho print."""
    if not is_frozen():
        print(text)
        return
    try:
        import ctypes

        ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 if error else 0x40)
    except Exception:
        pass


def run_dev_mode() -> int:
    from agent.service import AgentCore
    from agent.tray_ui import TrayClient, TrayUI

    print("=" * 60)
    print("OGK Agent — DEV MODE (lõi + biểu tượng khay trong 1 tiến trình)")
    print("Nhấn Ctrl+C trong cửa sổ này để dừng.")
    print("=" * 60)

    core = AgentCore(require_tray=False)
    core.start()
    ui = TrayUI(TrayClient(token=core.local_server.token))

    def shutdown(*_):
        print("\nĐang dừng Agent...")
        ui.stop()

    signal.signal(signal.SIGINT, shutdown)
    # Agent tự dừng (vd thiết bị bị gỡ) → đóng UI
    threading.Thread(target=lambda: (core.stopped.wait(), ui.stop()), daemon=True).start()

    code = ui.run()
    if code != 0:
        # Không hiển thị được biểu tượng → không được chạy ẩn: báo phụ huynh rồi dừng
        core._stop_no_tray("Tray UI không khởi động được trong chế độ dev")
    core.stop()
    return code


def run_tray_only() -> int:
    """Tray chạy dưới quyền người dùng (trẻ) — KHÔNG đọc credentials.bin
    (chỉ SYSTEM/Administrators đọc được); chỉ cần token cục bộ do service tạo."""
    from agent.local_server import token_path
    from agent.tray_ui import TrayUI

    try:
        ok = token_path().read_text().strip() != ""
    except OSError:
        ok = False
    if not ok:
        hint = ENROLL_HINT_FROZEN if is_frozen() else ENROLL_HINT_DEV + "; rồi: sc start OGKAgent"
        logging.getLogger("ogk.agent").error(
            "Không thấy token cục bộ — service chưa chạy hoặc máy chưa ghép đôi"
        )
        message_box("Phần mềm OGK chưa sẵn sàng trên máy này.\n\n" + hint, error=True)
        return 1
    from agent import tray_identity

    if tray_identity.another_tray_running():
        logging.getLogger("ogk.agent").info("Phiên này đã có biểu tượng khay OGK — không chạy thêm")
        return 0
    return TrayUI().run()


def run_selftest(out_path=None) -> int:
    import importlib

    lines, bad = [], 0
    for name in SELFTEST_MODULES:
        try:
            importlib.import_module(name)
            lines.append(f"OK   {name}")
        except Exception as e:  # noqa: BLE001
            bad += 1
            lines.append(f"FAIL {name}: {e.__class__.__name__}: {e}")
    try:  # import được tkinter chưa đủ: thư viện Tcl phải khớp DLL (lỗi hay gặp khi đóng gói)
        import tkinter

        lines.append(f"OK   Tcl {tkinter.Tcl().eval('info patchlevel')}")
    except Exception as e:  # noqa: BLE001
        bad += 1
        lines.append(f"FAIL Tcl: {str(e).splitlines()[-1] if str(e) else e.__class__.__name__}")
    from shared.version import VERSION

    lines.append(f"OGK {VERSION} — frozen={is_frozen()} — {'ĐẠT' if not bad else f'{bad} LỖI'}")
    text = "\n".join(lines)
    if out_path:
        Path(out_path).write_text(text + "\n", encoding="utf-8")
    elif not is_frozen():
        print(text)
    else:
        message_box(text, "OGK — tự kiểm tra", error=bool(bad))
    return 1 if bad else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description="OGK Agent - chạy trên máy của trẻ")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dev", action="store_true", help="Chạy lõi + biểu tượng khay trong 1 tiến trình")
    mode.add_argument("--tray", action="store_true", help="Chỉ chạy Tray UI (service chạy riêng)")
    mode.add_argument("--service", action="store_true", help="Chạy như Windows Service (SCM gọi)")
    mode.add_argument("--install", action="store_true", help="Bộ cài gọi: thư mục dữ liệu + ACL + service")
    mode.add_argument(
        "--cleanup", action="store_true", help="Trình gỡ cài đặt gọi: dừng và xóa service, trả DNS"
    )
    mode.add_argument("--selftest", nargs="?", const="", metavar="TỆP", help="Kiểm tra bản build")
    parser.add_argument(
        "--uninstalling",
        action="store_true",
        help="Đi kèm --cleanup khi GỠ HẲN (không phải cài đè): báo bố mẹ phần mềm bị gỡ",
    )
    args = parser.parse_args(argv)

    if args.selftest is not None:
        sys.exit(run_selftest(args.selftest or None))

    setup_logging("tray" if args.tray else "agent")

    if args.install or args.cleanup:
        from agent import installer

        sys.exit(installer.install() if args.install else installer.cleanup(notify_server=args.uninstalling))
    if args.tray:
        sys.exit(run_tray_only())
    if args.service:
        from agent.service import run_as_service

        run_as_service(dispatch=True)  # service tự chờ tới khi được ghép đôi
        return
    if is_frozen():
        # Người dùng nháy đúp OGK.exe: không có gì để chạy trực tiếp
        message_box(
            "OGK chạy nền dưới dạng dịch vụ và hiện biểu tượng chiếc khiên ở khay hệ thống.\n\n"
            + ENROLL_HINT_FROZEN
        )
        return

    from agent.config import is_enrolled

    if not is_enrolled():
        print("Máy chưa được ghép đôi với tài khoản phụ huynh.")
        print(ENROLL_HINT_DEV)
        sys.exit(1)
    if args.dev:
        sys.exit(run_dev_mode())
    from agent.service import run_as_service

    run_as_service()


if __name__ == "__main__":
    main()
