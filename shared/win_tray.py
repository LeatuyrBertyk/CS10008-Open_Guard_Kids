"""Ghim biểu tượng khay ra thanh tác vụ Windows 11 (mặc định bị giấu vào mục "^").

Dùng chung cho khay máy của con (agent/tray_ui.py, NT1) và ứng dụng OGK Phụ huynh.
"""

_NOTIFY_ICON_KEY = r"Control Panel\NotifyIconSettings"


def promote_tray_icon(exe_path: str) -> int:
    """NT1: Windows 11 mặc định GIẤU biểu tượng khay mới vào mục "^". Đặt
    IsPromoted=1 (HKCU — tài khoản của chính trẻ, cùng chỗ với cài đặt
    "Other system tray icons") cho biểu tượng của OGK để nó luôn hiện trên
    thanh tác vụ. Trả về số mục đã ghim; không có registry thì trả 0."""
    try:
        import winreg
    except ImportError:
        return 0
    exe = exe_path.replace("/", "\\").lower()
    tail = "\\" + "\\".join(
        exe.split("\\")[-2:]
    )  # "\ogk\ogk.exe" (Explorer có thể ghi dạng {GUID}\OGK\OGK.exe)
    done = 0
    try:
        root = winreg.OpenKey(winreg.HKEY_CURRENT_USER, _NOTIFY_ICON_KEY)
    except OSError:
        return 0
    with root:
        i = 0
        while True:
            try:
                name = winreg.EnumKey(root, i)
            except OSError:
                break
            i += 1
            try:
                with winreg.OpenKey(root, name, 0, winreg.KEY_READ | winreg.KEY_SET_VALUE) as k:
                    path = str(winreg.QueryValueEx(k, "ExecutablePath")[0]).lower()
                    if path != exe and not path.endswith(tail):
                        continue
                    try:
                        if winreg.QueryValueEx(k, "IsPromoted")[0] == 1:
                            done += 1
                            continue
                    except OSError:
                        pass
                    winreg.SetValueEx(k, "IsPromoted", 0, winreg.REG_DWORD, 1)
                    done += 1
            except OSError:
                continue
    return done
