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


# ==========================================
# Mỗi phiên đăng nhập chỉ một khay
# ==========================================
TRAY_MUTEX = "Local\\OGK-Tray"  # Local\ = riêng từng phiên đăng nhập
_ERROR_ACCESS_DENIED, _ERROR_ALREADY_EXISTS = 5, 183
_mutex_handle = None  # giữ tới khi khay thoát


def _create_tray_mutex() -> bool:
    """True nếu khay này là khay đầu tiên của phiên (hoặc không xác định được)."""
    global _mutex_handle
    if os.name != "nt":
        return True
    try:
        import ctypes
        from ctypes import wintypes

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = wintypes.HANDLE
        k32.CreateMutexW.argtypes = (ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR)
        ctypes.set_last_error(0)
        handle = k32.CreateMutexW(None, False, TRAY_MUTEX)
        err = ctypes.get_last_error()
    except Exception as e:
        logger.debug(f"Không tạo được mutex của khay: {e}")
        return True
    if err == _ERROR_ALREADY_EXISTS:
        k32.CloseHandle(wintypes.HANDLE(handle))
        return False
    if not handle:
        return err != _ERROR_ACCESS_DENIED
    _mutex_handle = handle
    return True


def _session_of(pid: int) -> Optional[int]:
    try:
        import ctypes

        sid = ctypes.c_ulong()
        if ctypes.windll.kernel32.ProcessIdToSessionId(int(pid), ctypes.byref(sid)):
            return int(sid.value)
    except Exception:
        pass
    return None


def tray_pids(session: Optional[int]) -> List[int]:
    """PID các khay THẬT đang chạy trong một phiên đăng nhập."""
    names = {agent_exe().name.lower()} if is_frozen() else {"python.exe", "pythonw.exe"}
    out = []
    try:
        import psutil

        for p in psutil.process_iter(["name", "pid"]):
            pid = p.info["pid"]
            if (
                (p.info["name"] or "").lower() in names
                and pid != os.getpid()
                and _session_of(pid) == session
                and is_genuine_tray(pid)[0]
            ):
                out.append(pid)
    except Exception as e:
        logger.debug(f"Không liệt kê được khay đang chạy: {e}")
    return out


def other_tray_pids() -> List[int]:
    return tray_pids(_session_of(os.getpid()))


def another_tray_running() -> bool:
    """Phiên này đã có khay khác chưa (nháy đúp 2 lần, mục Run + service cùng chạy
    khay lúc máy thức dậy). Tên mutex ai cũng tạo được, nên phải thấy khay thật rồi
    mới nhường: không để ai chặn được biểu tượng OGK (NT1)."""
    return not _create_tray_mutex() and bool(other_tray_pids())


def _stop_stale_trays(session: int) -> None:
    """Khay cũ còn chạy mà không báo gì nữa (bị treo): đóng trước, nếu không khay mới
    thấy đã có khay thì tự thoát."""
    import psutil

    for pid in tray_pids(session):
        try:
            p = psutil.Process(pid)
            p.terminate()
            p.wait(timeout=5)
            logger.warning(f"Đã đóng khay cũ không còn phản hồi (pid={pid})")
        except psutil.NoSuchProcess:
            pass
        except Exception as e:
            logger.warning(f"Không đóng được khay cũ (pid={pid}): {e}")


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
                _stop_stale_trays(session)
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
