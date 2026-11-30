"""Điểm vào của Agent.

    python -m agent.main --dev     # chạy đầy đủ trong 1 tiến trình (dev/demo):
                                   # lõi agent + biểu tượng khay
    python -m agent.main --tray    # chỉ Tray UI (khi service đã chạy riêng)
    python -m agent.main           # chế độ Windows Service (pywin32)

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


def setup_logging():
    from agent.config import data_dir

    handlers = [logging.StreamHandler()]
    try:
        handlers.append(logging.FileHandler(data_dir() / "agent.log", encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(
        level=logging.INFO,
        handlers=handlers,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )
    for noisy in ("urllib3", "requests", "websockets", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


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
        print(
            "Không thấy token cục bộ — service OGKAgent chưa chạy hoặc máy chưa được ghép đôi.\n"
            "Ghép đôi: python -m agent.enroll --code <MÃ>; rồi: sc start OGKAgent"
        )
        return 1
    return TrayUI().run()


def main():
    parser = argparse.ArgumentParser(description="OGK Agent - chạy trên máy của trẻ")
    parser.add_argument("--dev", action="store_true", help="Chạy lõi + biểu tượng khay trong 1 tiến trình")
    parser.add_argument("--tray", action="store_true", help="Chỉ chạy Tray UI (service chạy riêng)")
    args = parser.parse_args()

    setup_logging()
    from agent.config import is_enrolled

    if not is_enrolled() and not args.tray:
        print("Máy chưa được ghép đôi với tài khoản phụ huynh.")
        print("Chạy: python -m agent.enroll --code <MÃ_8_KÝ_TỰ_TỪ_DASHBOARD>")
        sys.exit(1)

    if args.tray:
        sys.exit(run_tray_only())
    elif args.dev:
        sys.exit(run_dev_mode())
    else:
        from agent.service import run_as_service

        run_as_service()


if __name__ == "__main__":
    main()
