"""Danh sách miễn chặn vĩnh viễn (theo nguyên tắc NT6 - An toàn).

Đây là danh sách QUAN TRỌNG, được tích hợp vào mọi nơi có chặn.
Nguyên tắc: khi hết giờ, khóa máy, hoặc bất kỳ luật nào,
những domain và process dưới đây LUÔN được phép hoạt động.

Lý do: trẻ có thể cần gọi cứu hỏa, gọi 111, hoặc vào web trường
trong tình huống khẩn cấp - phần mềm không được phép cản trở.
"""

# ==========================================
# Domain miễn chặn vĩnh viễn
# ==========================================
# Theo yêu cầu giáo viên (mục NT6):
# - Cổng thông tin trường học
# - Tổng đài quốc gia bảo vệ trẻ em 111
# - Dịch vụ cứu hộ khẩn cấp

# Format: domain phải khớp chính xác (case-insensitive)
# Có thể dùng suffix match: nếu domain kết thúc bằng ".gov.vn" thì cả miền con cũng được phép
ALLOWED_DOMAINS_EXACT: set[str] = {
    # Tổng đài bảo vệ trẻ em
    "111.vn",
    "tongdai111.vn",
    "childfund.org.vn",
    # Cứu hỏa / cứu thương (một số dịch vụ có web)
    "cuuhoa.vn",
    "115.vn",  # Cấp cứu y tế
    # Một số dịch vụ cứu nạn phổ biến
    "redcross.org.vn",
    "who.int",  # Tổ chức y tế thế giới (tra cứu thông tin y tế)
}

# Domain suffix - cả miền con cũng được phép
# Ví dụ: nếu có ".gov.vn" thì "cantho.gov.vn" cũng OK
ALLOWED_DOMAINS_SUFFIX: set[str] = {
    ".gov.vn",  # Cổng thông tin chính phủ và các cơ quan nhà nước
    ".edu.vn",  # Tên miền giáo dục Việt Nam
    # Lưu ý: thêm ".edu.vn" có thể cho phép sinh viên vào web trường
    # trong mọi tình huống, kể cả khi "hết giờ" - đây là chủ ý.
    ".edu",
    # Các trang tìm kiếm lớn - KHÔNG bắt buộc, có thể bỏ nếu muốn chặt
    # "google.com",
}

# Domain đặc biệt của Microsoft Windows Update - cần thiết để máy hoạt động ổn định
ALLOWED_DOMAINS_WINDOWS: set[str] = {
    "windowsupdate.microsoft.com",
    "update.microsoft.com",
    "download.windowsupdate.com",
    "microsoft.com",
}


def is_domain_allowed(domain: str) -> bool:
    """Kiểm tra domain có nằm trong allowlist không.

    Args:
        domain: tên miền cần kiểm tra, ví dụ "facebook.com"

    Returns:
        True nếu domain được phép (nằm trong allowlist)
    """
    if not domain:
        return True  # domain rỗng thì bỏ qua

    domain_lower = domain.lower().strip()

    # Bỏ www. phía trước để so sánh công bằng
    if domain_lower.startswith("www."):
        domain_lower = domain_lower[4:]

    # So khớp chính xác
    if domain_lower in ALLOWED_DOMAINS_EXACT:
        return True

    if domain_lower in ALLOWED_DOMAINS_WINDOWS:
        return True

    # So khớp suffix (cả miền con)
    for suffix in ALLOWED_DOMAINS_SUFFIX:
        if domain_lower.endswith(suffix):
            return True

    return False


# ==========================================
# Process miễn chặn vĩnh viễn
# ==========================================
# NT6: KHÔNG BAO GIỜ chặn tiến trình hệ thống, thành phần vỏ Windows và công
# cụ trợ năng. NHƯNG chỉ so TÊN là lỗ hổng: đổi tên game thành svchost.exe
# sẽ thoát mọi luật (kể cả khi khóa máy). Vì vậy tiến trình chỉ được miễn khi
# TỆP THỰC THI nằm trong thư mục mà tài khoản thường KHÔNG ghi được
# (C:\Windows, thư mục Defender, ...) — xem is_process_allowed(name, exe).

import os as _os

# Tên process (không bao gồm .exe, chữ thường)
ALLOWED_PROCESSES: set[str] = {
    # Lõi hệ thống / dịch vụ
    "system",
    "system idle process",
    "registry",
    "smss",
    "svchost",
    "lsass",
    "csrss",
    "wininit",
    "services",
    "winlogon",
    "dwm",
    "fontdrvhost",
    "wmiprvse",
    "spoolsv",
    "audiodg",
    "msmpeng",
    "securityhealthservice",
    "securityhealthhost",
    "securityhealthsystray",
    "wuauserv",
    "bits",
    "dllhost",
    "conhost",
    "smartscreen",
    "backgroundtaskhost",
    "runtimebroker",
    "taskhost",
    "taskhostw",
    "sihost",
    "useroobebroker",
    "wudfhost",
    "ctfmon",
    # Vỏ Windows (mất là mất desktop / bàn phím / menu Start)
    "explorer",
    "shellexperiencehost",
    "startmenuexperiencehost",
    "searchhost",
    "searchapp",
    "textinputhost",
    "applicationframehost",
    "lockapp",
    "logonui",
    "systemsettings",
    "systemsettingsbroker",
    "taskmgr",
    # Trợ năng (NT6: trẻ khuyết tật vẫn dùng được màn hình khóa)
    "osk",
    "narrator",
    "magnify",
    "tabtip",
    "atbroker",
    "utilman",
}

# Trình duyệt được phép chạy KHI MÁY KHÓA để vào trang khẩn cấp/trường học
# (DNS proxy lúc khóa chỉ phân giải tên miền trong danh sách miễn chặn).
EMERGENCY_BROWSERS: set[str] = {"msedge", "chrome", "firefox"}


def _norm_dir(p: str) -> str:
    return _os.path.normcase(_os.path.abspath(p)).rstrip("/\\") + _os.sep


def _env_dir(var: str, default: str, *sub: str) -> str:
    return _norm_dir(_os.path.join(_os.environ.get(var) or default, *sub))


def trusted_system_dirs() -> list:
    """Thư mục chỉ SYSTEM/Administrators ghi được, chứa tệp của Windows."""
    return [
        _env_dir("SystemRoot", r"C:\Windows"),
        _env_dir("ProgramFiles", r"C:\Program Files", "Windows Defender"),
        _env_dir("ProgramData", r"C:\ProgramData", "Microsoft", "Windows Defender"),
        _env_dir("CommonProgramFiles", r"C:\Program Files\Common Files", "microsoft shared", "ink"),
    ]


def trusted_browser_dirs() -> list:
    """Bản cài trình duyệt cho cả máy (Program Files — trẻ không ghi được).
    Chỉ đúng thư mục của nhà phát hành, không cả Program Files (vd thư mục Steam
    thường cho Users ghi → đặt game tên chrome.exe vào đó sẽ không được tin)."""
    out = []
    for var, default in (
        ("ProgramFiles", r"C:\Program Files"),
        ("ProgramFiles(x86)", r"C:\Program Files (x86)"),
    ):
        out += [
            _env_dir(var, default, "Microsoft", "Edge", "Application"),
            _env_dir(var, default, "Google", "Chrome", "Application"),
            _env_dir(var, default, "Mozilla Firefox"),
        ]
    return out


def _under(exe: str, dirs: list) -> bool:
    try:
        path = _os.path.normcase(_os.path.abspath(exe))
    except Exception:
        return False
    return any(path.startswith(d) for d in dirs)


def _base(process_name: str) -> str:
    name = (process_name or "").lower().strip()
    return name[:-4] if name.endswith(".exe") else name


def is_process_allowed(process_name: str, exe: str = None) -> bool:
    """True nếu process KHÔNG BAO GIỜ được chặn (NT6).

    exe: đường dẫn tệp thực thi. Có đường dẫn thì bắt buộc nằm trong thư mục
    hệ thống tin cậy (chống đổi tên game thành svchost.exe/explorer.exe).
    Không biết đường dẫn (tiến trình hệ thống không đọc được) → tin theo tên;
    app_controller luôn truyền exe cho tiến trình của người dùng.
    """
    if not process_name:
        return True
    if _base(process_name) not in ALLOWED_PROCESSES:
        return False
    if exe is None:
        return True
    return _under(exe, trusted_system_dirs())


# Công cụ của Windows mà trẻ có thể dùng như "ứng dụng" (khi khóa máy vẫn phải
# đóng). Mọi tệp KHÁC trong %SystemRoot% là thành phần của Windows / driver
# (ShellHost, dịch vụ âm thanh trong DriverStore, ...) — không bao giờ đóng khi
# khóa máy: trẻ không có quyền Admin nên không đặt được game vào thư mục đó.
WINDOWS_USER_TOOLS: set[str] = {
    "notepad",
    "mspaint",
    "wordpad",
    "write",
    "cmd",
    "powershell",
    "powershell_ise",
    "pwsh",
    "regedit",
    "wscript",
    "cscript",
    "mshta",
    "control",
    "mmc",
}


def is_windows_component(process_name: str, exe: str = None) -> bool:
    """Tệp nằm trong %SystemRoot% và không phải công cụ người dùng ở trên."""
    if not exe or _base(process_name) in WINDOWS_USER_TOOLS:
        return False
    return _under(exe, [_env_dir("SystemRoot", r"C:\Windows")])


def is_emergency_browser(process_name: str, exe: str = None) -> bool:
    """Trình duyệt cài cho cả máy (Edge/Chrome/Firefox trong Program Files)."""
    return bool(exe) and _base(process_name) in EMERGENCY_BROWSERS and _under(exe, trusted_browser_dirs())
