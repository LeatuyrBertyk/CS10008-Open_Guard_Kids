"""Phần dùng chung cho khay máy của con (agent/tray_ui.py) và ứng dụng OGK Phụ huynh.

- promote_tray_icon: ghim biểu tượng ra thanh tác vụ Windows 11 (NT1; mặc định bị
  giấu vào mục "^").
- clip_notification: cắt thông báo cho vừa giới hạn của Windows.
- log_ui_error: ghi lỗi giao diện mà không làm đầy log.
"""

import logging
import time

_NOTIFY_ICON_KEY = r"Control Panel\NotifyIconSettings"

# NOTIFYICONDATAW: szInfoTitle 64, szInfo 256 (đơn vị UTF-16, gồm ký tự kết thúc)
NOTIFY_TITLE_MAX = 63
NOTIFY_MESSAGE_MAX = 255


def _clip_utf16(text: str, limit: int) -> str:
    """Cắt theo đơn vị UTF-16 như Windows đếm (biểu tượng cảm xúc chiếm 2)."""

    def units(s: str) -> int:
        return sum(2 if ord(c) > 0xFFFF else 1 for c in s)

    if units(text) <= limit:
        return text
    out, used = [], 0
    for c in text:
        used += 2 if ord(c) > 0xFFFF else 1
        if used > limit - 1:
            break
        out.append(c)
    return "".join(out).rstrip() + "…"


def clip_notification(title, message) -> tuple:
    """(tiêu đề, nội dung) vừa giới hạn. Dài hơn thì Windows báo lỗi và thông báo
    KHÔNG hiện: câu trả lời của bố mẹ hay cảnh báo mất luôn mà không ai biết."""
    return (
        _clip_utf16(str(title or "OGK"), NOTIFY_TITLE_MAX),
        _clip_utf16(str(message or " "), NOTIFY_MESSAGE_MAX),
    )


UI_ERROR_REPEAT_SECONDS = 300
_ui_errors: dict = {}


def log_ui_error(logger: logging.Logger, where: str, error: BaseException) -> None:
    """Vòng giao diện chạy mỗi vài giây: cùng một lỗi chỉ ghi chi tiết 5 phút/lần."""
    key = (where, type(error).__name__, str(error))
    now = time.monotonic()
    if now - _ui_errors.get(key, -1e9) < UI_ERROR_REPEAT_SECONDS:
        return
    if len(_ui_errors) > 200:
        _ui_errors.clear()
    _ui_errors[key] = now
    logger.error(f"Lỗi giao diện ({where}) — bỏ qua phần này, khay vẫn chạy", exc_info=error)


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
