"""Phần việc của bộ cài OGK-Setup.exe (thay scripts/install_service.bat).

    OGK.exe --install    (bộ cài gọi, quyền Administrator)
        1. Tạo %ProgramData%\\OGK + token cục bộ, đặt ACL: SYSTEM/Administrators
           toàn quyền; Users chỉ duyệt thư mục và ĐỌC local_token.txt (để khay
           chạy bằng tài khoản của trẻ nói chuyện được với service).
        2. Đăng ký service OGKAgent (LocalSystem, tự khởi động, tự chạy lại khi
           lỗi) với lệnh "<Program Files>\\OGK\\OGK.exe" --service.
        3. Khởi động service (chưa ghép đôi thì service chờ).

    OGK.exe --cleanup    (trình gỡ cài đặt gọi)
        Dừng service (service tự trả DNS gốc), trả DNS nếu còn sót, đóng các
        biểu tượng khay đang chạy, xóa service. Gỡ được hoàn toàn — không có cơ
        chế chống gỡ (danh mục cấm #2).

Lệnh được dựng bằng hàm thuần để test; thao tác thật cần quyền admin.
"""

import logging
import os
import subprocess
import time
from pathlib import Path
from typing import Callable, List

from agent.paths import SERVICE_NAME, agent_exe, app_dir, default_data_dir

logger = logging.getLogger("ogk.agent.installer")

SID_SYSTEM = "*S-1-5-18"
SID_ADMINS = "*S-1-5-32-544"
SID_USERS = "*S-1-5-32-545"
TOKEN_FILE = "local_token.txt"

SERVICE_DISPLAY = "OGK Parental Control Agent"
SERVICE_DESCRIPTION = (
    "Hỗ trợ phụ huynh quản lý thời gian dùng máy của trẻ. Luôn hiển thị biểu tượng ở khay "
    "hệ thống; tự dừng nếu không hiển thị được. Gỡ trong Settings > Apps."
)
# Tự chạy lại sau 5s / 10s / 30s nếu service lỗi; đếm lại sau 60s (giống install_service.bat)
FAILURE_RESET_SECONDS = 60
FAILURE_DELAYS_MS = (5000, 10000, 30000)

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ==========================================
# Hàm thuần
# ==========================================
def acl_commands(data: Path) -> List[List[str]]:
    return [
        [
            "icacls",
            str(data),
            "/inheritance:r",
            "/grant:r",
            f"{SID_SYSTEM}:(OI)(CI)F",
            f"{SID_ADMINS}:(OI)(CI)F",
            f"{SID_USERS}:(RX)",
        ],
        ["icacls", str(data / TOKEN_FILE), "/grant", f"{SID_USERS}:R"],
    ]


def service_binpath(exe=None) -> str:
    return f'"{exe or agent_exe()}" --service'


def failure_actions() -> dict:
    import win32service

    return {
        "ResetPeriod": FAILURE_RESET_SECONDS,
        "RebootMsg": None,
        "Command": None,
        "Actions": [(win32service.SC_ACTION_RESTART, ms) for ms in FAILURE_DELAYS_MS],
    }


def _run(cmd: List[str]) -> int:
    r = subprocess.run(cmd, capture_output=True, timeout=60, creationflags=_NO_WINDOW)
    if r.returncode != 0:
        logger.warning(f"{cmd[0]} trả mã {r.returncode}: {r.stdout[-300:]!r}")
    return r.returncode


# ==========================================
# Thư mục dữ liệu
# ==========================================
def setup_data(run: Callable[[List[str]], int] = _run) -> Path:
    d = default_data_dir()
    d.mkdir(parents=True, exist_ok=True)
    from agent.local_server import ensure_token

    ensure_token()
    for cmd in acl_commands(d):
        run(cmd)
    return d


# ==========================================
# Service (pywin32)
# ==========================================
def _scm():
    import win32service

    return win32service.OpenSCManager(None, None, win32service.SC_MANAGER_ALL_ACCESS)


def register_service(binpath: str) -> None:
    import pywintypes
    import win32service

    scm = _scm()
    try:
        try:
            hs = win32service.OpenService(scm, SERVICE_NAME, win32service.SERVICE_ALL_ACCESS)
            win32service.ChangeServiceConfig(
                hs,
                win32service.SERVICE_WIN32_OWN_PROCESS,
                win32service.SERVICE_AUTO_START,
                win32service.SERVICE_ERROR_NORMAL,
                binpath,
                None,
                0,
                None,
                None,
                None,
                SERVICE_DISPLAY,
            )
        except pywintypes.error as e:
            if e.winerror != 1060:  # ERROR_SERVICE_DOES_NOT_EXIST
                raise
            hs = win32service.CreateService(
                scm,
                SERVICE_NAME,
                SERVICE_DISPLAY,
                win32service.SERVICE_ALL_ACCESS,
                win32service.SERVICE_WIN32_OWN_PROCESS,
                win32service.SERVICE_AUTO_START,
                win32service.SERVICE_ERROR_NORMAL,
                binpath,
                None,
                0,
                None,
                None,  # LocalSystem
                None,
            )
        try:
            win32service.ChangeServiceConfig2(
                hs, win32service.SERVICE_CONFIG_DESCRIPTION, SERVICE_DESCRIPTION
            )
            win32service.ChangeServiceConfig2(
                hs, win32service.SERVICE_CONFIG_FAILURE_ACTIONS, failure_actions()
            )
        finally:
            win32service.CloseServiceHandle(hs)
    finally:
        win32service.CloseServiceHandle(scm)
    logger.info(f"Đã đăng ký service {SERVICE_NAME}: {binpath}")


def service_state():
    """Trạng thái hiện tại (win32service.SERVICE_*) hoặc None nếu chưa cài."""
    try:
        import win32serviceutil

        return win32serviceutil.QueryServiceStatus(SERVICE_NAME)[1]
    except Exception:
        return None


def _wait_state(target, timeout: float) -> bool:
    end = time.time() + timeout
    while time.time() < end:
        if service_state() == target:
            return True
        time.sleep(0.5)
    return service_state() == target


def start_service(timeout: float = 30) -> bool:
    import win32service
    import win32serviceutil

    if service_state() == win32service.SERVICE_RUNNING:
        return True
    try:
        win32serviceutil.StartService(SERVICE_NAME)
    except Exception as e:
        logger.error(f"Không khởi động được service: {e}")
        return False
    return _wait_state(win32service.SERVICE_RUNNING, timeout)


def stop_service(timeout: float = 30) -> bool:
    import win32service
    import win32serviceutil

    state = service_state()
    if state is None or state == win32service.SERVICE_STOPPED:
        return True
    try:
        win32serviceutil.StopService(SERVICE_NAME)
    except Exception as e:
        logger.warning(f"Lệnh dừng service: {e}")
    return _wait_state(win32service.SERVICE_STOPPED, timeout)


def restart_service(timeout: float = 30) -> bool:
    stop_service(timeout)
    return start_service(timeout)


def delete_service() -> None:
    import win32serviceutil

    try:
        win32serviceutil.RemoveService(SERVICE_NAME)
        logger.info(f"Đã xóa service {SERVICE_NAME}")
    except Exception as e:
        logger.warning(f"Xóa service: {e}")


# ==========================================
# Biểu tượng khay
# ==========================================
def other_agent_processes() -> list:
    """Các tiến trình OGK.exe khác (khay của mọi người dùng) — trừ chính mình."""
    try:
        import psutil
    except ImportError:
        return []
    target = os.path.normcase(str(agent_exe()))
    out = []
    for p in psutil.process_iter(["pid", "exe"]):
        try:
            if p.info["pid"] != os.getpid() and os.path.normcase(p.info["exe"] or "") == target:
                out.append(p)
        except Exception:
            continue
    return out


def tray_running() -> bool:
    for p in other_agent_processes():
        try:
            if "--tray" in [a.lower() for a in p.cmdline()[1:]]:
                return True
        except Exception:
            continue
    return False


def launch_tray(popen: Callable = subprocess.Popen):
    return popen([str(agent_exe()), "--tray"], cwd=str(app_dir()))


# ==========================================
# Điểm vào cho bộ cài / cửa sổ ghép đôi
# ==========================================
def install() -> int:
    from agent.dns_setup import DnsManager

    stop_service()
    d = setup_data()
    try:
        DnsManager().restore_if_needed()
    except Exception as e:
        logger.warning(f"Dọn DNS cũ: {e}")
    register_service(service_binpath())
    ok = start_service()
    logger.info(f"Cài đặt xong (dữ liệu: {d}; service {'đang chạy' if ok else 'CHƯA chạy'})")
    return 0 if ok else 1


def cleanup() -> int:
    from agent.dns_setup import DnsManager

    stopped = stop_service()
    try:
        DnsManager().restore_if_needed()
    except Exception as e:
        logger.error(f"Không trả được DNS gốc: {e}")
    try:
        from agent import browser_policy

        browser_policy.remove()
    except Exception as e:
        logger.error(f"Không trả được chính sách trình duyệt: {e}")
    for p in other_agent_processes():
        try:
            p.kill()
        except Exception:
            pass
    delete_service()
    logger.info("Đã gỡ phần chạy nền của OGK")
    return 0 if stopped else 1


def start_protection() -> bool:
    """Sau khi ghép đôi (bản cài): khởi động lại service để nạp thông tin ghép đôi
    mới, rồi mở biểu tượng khay nếu chưa có. True nếu service đang chạy."""
    ok = restart_service()
    if not tray_running():
        try:
            launch_tray()
        except Exception as e:
            logger.error(f"Không mở được biểu tượng khay: {e}")
    return ok
