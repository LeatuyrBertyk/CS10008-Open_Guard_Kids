"""Chạy thử agent AN TOÀN trên máy cá nhân (dev mode: lõi + biểu tượng khay).

So với `python -m agent.main --dev`, chỉ khác MỘT điểm: agent chỉ được ĐÓNG
các tiến trình có file .exe nằm trong thư mục thử nghiệm (mặc định
%USERPROFILE%\\OGK_thu_nghiem). Mọi logic quyết định khác (chặn theo tên,
SHA-256, nhóm, khóa máy, lịch, hạn mức, DNS...) vẫn y như thật, log và popup
cũng hiện như thật.

Lý do: khi máy bị khóa, agent thật đóng MỌI ứng dụng ngoài danh sách cho phép
(trình duyệt, terminal, VS Code, cả server). Trên laptop của chính mình thì
dùng script này. Chạy thật cho trẻ thì dùng Windows Service hoặc
`python -m agent.main --dev` trên máy ảo.

    python scripts\\try_safe_dev.py

Thư mục thử nghiệm có sẵn 2 "ứng dụng" giả (bản sao file của Windows):
    game.exe    = bản sao cmd.exe       (để thử chặn theo tên / SHA-256)
    bai_tap.exe = bản sao nslookup.exe  (ứng dụng "được phép", để so sánh)
"""

import hashlib
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

SANDBOX = Path(os.environ.get("OGK_DEMO_SANDBOX") or (Path.home() / "OGK_thu_nghiem"))
SYS32 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32"
DEMO_APPS = {"game.exe": "cmd.exe", "bai_tap.exe": "nslookup.exe"}


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def prepare_sandbox() -> None:
    SANDBOX.mkdir(parents=True, exist_ok=True)
    for name, src in DEMO_APPS.items():
        dst = SANDBOX / name
        if not dst.exists():
            shutil.copy2(SYS32 / src, dst)


def install_kill_guard() -> None:
    """Chỉ cho phép đóng tiến trình có exe nằm trong SANDBOX."""
    from agent import app_controller as ac

    root = os.path.normcase(str(SANDBOX.resolve())) + os.sep
    original = ac.AppController._is_user_process

    def only_sandbox(proc) -> bool:
        try:
            exe = os.path.normcase(os.path.abspath(proc.exe() or ""))
        except Exception:
            return False
        return exe.startswith(root) and original(proc)

    ac.AppController._is_user_process = staticmethod(only_sandbox)


def main() -> int:
    from agent.config import is_enrolled
    from agent.main import run_dev_mode, setup_logging

    setup_logging()
    if not is_enrolled():
        print("Máy chưa được ghép đôi. Chạy trước: python -m agent.enroll --code <MÃ>")
        return 1

    prepare_sandbox()
    install_kill_guard()
    print("=" * 60)
    print("CHẾ ĐỘ THỬ AN TOÀN: agent CHỈ đóng ứng dụng trong thư mục:")
    print(f"  {SANDBOX}")
    print(f"  game.exe    SHA-256 = {_sha256(SANDBOX / 'game.exe')}")
    print(f"  bai_tap.exe SHA-256 = {_sha256(SANDBOX / 'bai_tap.exe')}")
    print("Ứng dụng thật của bạn (trình duyệt, terminal...) KHÔNG bị đóng khi khóa máy.")
    print("=" * 60)
    try:
        os.startfile(SANDBOX)  # mở thư mục để bấm đúp chạy thử
    except OSError:
        pass
    return run_dev_mode()


if __name__ == "__main__":
    sys.exit(main())
