"""Nhận diện + khởi chạy biểu tượng khay THẬT của OGK (spec F5, NT1).

Vì sao cần: token cục bộ (local_token.txt) buộc phải đọc được bằng tài khoản
của trẻ (khay chạy dưới quyền trẻ). Nếu chỉ dựa vào token, trẻ tự viết script
gọi được:
  - POST /activity báo "đang rảnh tay" liên tục → thời gian dùng máy không
    được đếm, hạn mức không bao giờ hết;
  - POST /tray-status {"available": false} → agent tự dừng.
Ở chế độ service, hai endpoint này chỉ nhận yêu cầu từ ĐÚNG tiến trình khay:
  - xác định PID gửi yêu cầu qua bảng kết nối TCP (cổng nguồn ↔ PID);
  - tiến trình phải là trình thông dịch Python CÙNG thư mục với service,
    chạy ở chế độ cô lập `-I` (bỏ qua PYTHONPATH/PYTHONSTARTUP/site của người
    dùng — không cài cắm được mã vào khay thật), đúng tệp <ROOT>/agent/main.py
    với tham số --tray. Thư mục ROOT có ACL chỉ Administrators ghi
    (scripts/install_service.bat) nên trẻ không sửa được mã.
  - Bản cài (OGK-Setup.exe): khay phải là ĐÚNG tệp OGK.exe cạnh service
    (thư mục Program Files/OGK — chỉ Administrators ghi được) với tham số --tray.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path
from typing import List, Optional, Tuple

from agent.paths import agent_exe, app_dir, is_frozen

logger = logging.getLogger("ogk.agent.tray_identity")

PROJECT_ROOT = Path(__file__).resolve().parent.parent
TRAY_SCRIPT = PROJECT_ROOT / "agent" / "main.py"
OTHER_MODES = ("--service", "--dev", "--setup-data", "--cleanup", "--selftest")


def _norm(p) -> str:
    return os.path.normcase(os.path.abspath(str(p)))


def interpreter_dir() -> str:
    return _norm(Path(sys.executable).parent)


def tray_command() -> List[str]:
    """Dòng lệnh chuẩn để chạy khay (giống mục Run trong install_service.bat / bộ cài)."""
    if is_frozen():
        return [str(agent_exe()), "--tray"]
    d = Path(sys.executable).parent
    pyw = d / "pythonw.exe"
    exe = str(pyw if pyw.exists() else sys.executable)
    return [exe, "-I", str(TRAY_SCRIPT), "--tray"]


def caller_pid(client_address: Tuple[str, int], server_port: int) -> Optional[int]:
    """PID của tiến trình đang giữ kết nối TCP tới LocalServer."""
    try:
        import psutil

        ip, port = client_address[0], int(client_address[1])
        for c in psutil.net_connections(kind="tcp"):
            if (
                c.laddr
                and c.raddr
                and c.laddr.port == port
                and c.raddr.port == server_port
                and c.laddr.ip == ip
                and c.pid
            ):
                return int(c.pid)
    except Exception as e:
        logger.debug(f"Không tra được PID của kết nối: {e}")
    return None


def is_genuine_tray(pid: Optional[int]) -> Tuple[bool, str]:
    if pid is None:
        return False, "không xác định được tiến trình gọi"
    if pid == os.getpid():
        return True, "cùng tiến trình (chế độ dev)"
    try:
        import psutil

        p = psutil.Process(pid)
        exe = p.exe()
        cmd = p.cmdline()
    except Exception as e:
        return False, f"không đọc được tiến trình {pid}: {e}"
    if is_frozen():
        return _check_frozen_tray(exe, cmd)
    if _norm(Path(exe).parent) != interpreter_dir() or Path(exe).name.lower() not in (
        "python.exe",
        "pythonw.exe",
    ):
        return False, f"trình thông dịch lạ: {exe}"
    args = cmd[1:]
    if "-I" not in args:
        return False, "khay không chạy ở chế độ cô lập (-I)"
    scripts = [a for a in args if a.lower().endswith(".py")]
    if len(scripts) != 1 or _norm(scripts[0]) != _norm(TRAY_SCRIPT):
        return False, f"tệp chạy không phải {TRAY_SCRIPT}"
    if "--tray" not in args or "-c" in args or "-m" in args:
        return False, "tham số dòng lệnh không đúng"
    return True, "ok"


def _check_frozen_tray(exe: str, cmd: List[str]) -> Tuple[bool, str]:
    """Bản cài: chỉ chấp nhận OGK.exe cạnh service (thư mục chỉ admin ghi) + --tray."""
    if _norm(exe) != _norm(agent_exe()):
        return False, f"chương trình lạ: {exe}"
    args = [a.lower() for a in cmd[1:]]
    if "--tray" not in args or any(m in args for m in OTHER_MODES):
        return False, "tham số dòng lệnh không đúng"
    return True, "ok"


def verify_caller(client_address: Tuple[str, int], server_port: int) -> bool:
    ok, why = is_genuine_tray(caller_pid(client_address, server_port))
    if not ok:
        logger.warning(f"Từ chối yêu cầu cục bộ không đến từ khay thật: {why}")
    return ok


def launch_tray() -> bool:
    """Chạy lại khay trong phiên của người dùng đang đăng nhập.

    Service chạy ở session 0 (SYSTEM) → dùng WTSQueryUserToken +
    CreateProcessAsUser để khay hiện trên màn hình của trẻ. Chế độ dev → Popen.
    """
    cmd = tray_command()
    if os.name == "nt":
        try:
            import win32con
            import win32process
            import win32profile
            import win32ts

            session = win32ts.WTSGetActiveConsoleSessionId()
            if session not in (0, 0xFFFFFFFF) and _in_session0():
                token = win32ts.WTSQueryUserToken(session)
                env = win32profile.CreateEnvironmentBlock(token, False)
                si = win32process.STARTUPINFO()
                si.lpDesktop = "winsta0\\default"
                win32process.CreateProcessAsUser(
                    token,
                    None,
                    subprocess.list2cmdline(cmd),
                    None,
                    None,
                    False,
                    win32con.CREATE_UNICODE_ENVIRONMENT | win32con.CREATE_NEW_PROCESS_GROUP,
                    env,
                    str(app_dir()),
                    si,
                )
                logger.info("Đã chạy lại biểu tượng khay trong phiên người dùng")
                return True
        except ImportError:
            pass
        except Exception as e:
            logger.error(f"Không chạy lại được khay trong phiên người dùng: {e}")
            return False
    try:
        subprocess.Popen(cmd, cwd=str(app_dir()))
        logger.info("Đã chạy lại biểu tượng khay")
        return True
    except Exception as e:
        logger.error(f"Không chạy lại được khay: {e}")
        return False


def _in_session0() -> bool:
    try:
        import ctypes

        sid = ctypes.c_ulong()
        ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
        return sid.value == 0
    except Exception:
        return False
