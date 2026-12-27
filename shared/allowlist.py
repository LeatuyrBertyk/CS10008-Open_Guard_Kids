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
    # Tổng đài bảo vệ trẻ em. Không thêm 111.vn, cuuhoa.vn: hai tên này nay thuộc trang bán
    # tên miền và một công ty tư nhân (kiểm 25/12/2026)
    "tongdai111.vn",
    "childfund.org.vn",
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
# Máy chủ tải bản cập nhật Windows dùng tên miền con đánh số
# (2.au.download.windowsupdate.com, *.dl.delivery.mp.microsoft.com): miễn cả miền con
# để khóa máy không cắt Windows Update (máy ảo 17/12). Không miễn cả *.microsoft.com.
ALLOWED_DOMAINS_WINDOWS_TREE: tuple[str, ...] = (
    "windowsupdate.com",
    "update.microsoft.com",
    "delivery.mp.microsoft.com",
)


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
    if any(domain_lower == t or domain_lower.endswith("." + t) for t in ALLOWED_DOMAINS_WINDOWS_TREE):
        return True

    # So khớp suffix (cả miền con)
    for suffix in ALLOWED_DOMAINS_SUFFIX:
        if domain_lower.endswith(suffix):
            return True

    return False


# Kho dùng chung mà trang trường học hay lấy phông chữ, kiểu dáng, thư viện. Chặn chúng lúc
# khóa máy thì trang trường mở được nhưng vỡ giao diện (azota.vn), hoặc đứng ở bước xác minh
# của Cloudflare (olm.vn) — đo 25/12/2026. Chỉ gồm nơi KHÔNG phục vụ được trang web hoàn chỉnh:
# unpkg.com trả tệp .html như trang thật (có thể giấu game) nên không có ở đây.
SCHOOL_PAGE_PARTS: frozenset[str] = frozenset(
    {
        "ajax.googleapis.com",
        "cdn.jsdelivr.net",
        "cdn.tailwindcss.com",
        "cdnjs.cloudflare.com",
        "challenges.cloudflare.com",
        "code.jquery.com",
        "fonts.googleapis.com",
        "fonts.gstatic.com",
        "ka-f.fontawesome.com",
        "kit.fontawesome.com",
        "maxcdn.bootstrapcdn.com",
        "netdna.bootstrapcdn.com",
        "stackpath.bootstrapcdn.com",
        "use.fontawesome.com",
    }
)


def is_school_page_part(domain: str) -> bool:
    """Máy khóa vẫn cho qua, trừ khi luật của bố mẹ chặn (agent/dns_proxy.py)."""
    return (domain or "").strip().rstrip(".").lower() in SCHOOL_PAGE_PARTS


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


# Thư mục con của %SystemRoot% mà Windows cho tài khoản THƯỜNG ghi vào: tệp nằm đây có thể
# do con chép vào nên không được coi là tệp của Windows. Chỉ kể đúng các thư mục này, vì
# công cụ trợ năng và thành phần Windows ở những chỗ khác vẫn phải được tin (NT6).
USER_WRITABLE_WINDOWS_DIRS = (
    "Tasks",
    "Temp",
    "tracing",
    r"debug\WIA",
    r"PLA\Reports",
    r"PLA\Rules",
    r"PLA\Templates",
    r"Registration\CRMLog",
    r"System32\Com\dmp",
    r"System32\FxsTmp",
    r"System32\Microsoft\Crypto\RSA\MachineKeys",
    r"System32\spool\drivers\color",
    r"System32\spool\PRINTERS",
    r"System32\spool\SERVERS",
    r"System32\Tasks",
    r"SysWOW64\Com\dmp",
    r"SysWOW64\FxsTmp",
    r"SysWOW64\Tasks",
)


def _under(exe: str, dirs: list) -> bool:
    try:
        path = _os.path.normcase(_os.path.abspath(exe))
    except Exception:
        return False
    if any(path.startswith(_env_dir("SystemRoot", r"C:\Windows", sub)) for sub in USER_WRITABLE_WINDOWS_DIRS):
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
# khóa máy: trẻ không có quyền Admin nên không đặt được game vào thư mục đó, trừ các
# thư mục trong USER_WRITABLE_WINDOWS_DIRS.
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


# NT6 "khóa máy không bao giờ chặn cuộc gọi khẩn cấp của hệ điều hành": Windows
# không có trình gọi điện riêng; gọi điện từ PC đi qua Phone Link (Liên kết điện
# thoại) nối với điện thoại. Thử máy ảo 16/12: khóa máy từng đóng ứng dụng này.
EMERGENCY_CALL_APPS: set[str] = {"phoneexperiencehost"}
# Gói Store của Phone Link (tên gói cũ "YourPhone" vẫn giữ)
EMERGENCY_CALL_PACKAGES = ("microsoft.yourphone_",)


def is_emergency_call_app(process_name: str, exe: str = None) -> bool:
    """Phone Link thật: tên tiến trình đúng VÀ tệp nằm trong gói Store của Microsoft
    (Program Files\\WindowsApps chỉ TrustedInstaller ghi được — trẻ không đặt được
    game tên PhoneExperienceHost.exe vào đó)."""
    if not exe or _base(process_name) not in EMERGENCY_CALL_APPS:
        return False
    apps = _env_dir("ProgramFiles", r"C:\Program Files", "WindowsApps")
    try:
        path = _os.path.normcase(_os.path.abspath(exe))
    except Exception:
        return False
    if not path.startswith(apps):
        return False
    package = path[len(apps) :].split(_os.sep, 1)[0]
    return package.startswith(EMERGENCY_CALL_PACKAGES)


# ==========================================
# Zalo: nghe cuộc gọi tới khi máy khóa
# ==========================================
# Không thuộc NT6 (đề chỉ nói cuộc gọi khẩn cấp của hệ điều hành) mà là quyết định của nhóm:
# nhiều gia đình gọi cho con qua Zalo. Cách kiểm tệp Zalo thật ở agent/call_apps.py.
# Tên tiến trình -> ứng dụng chính (luật bố mẹ đặt cho "zalo" áp cho cả chương trình gọi)
CALL_APPS: dict[str, str] = {
    "zalo": "zalo",  # nhận tín hiệu gọi tới
    "zalocall": "zalo",  # cửa sổ cuộc gọi (Trả lời / Từ chối)
    "zavimeet": "zalo",  # cuộc gọi nhóm ở các bản Zalo cũ
}
# Chỉ cửa sổ của các tiến trình này được hiện trên màn khóa
CALL_WINDOW_APPS: set[str] = {"zalocall", "zavimeet"}


def call_app_owner(process_name: str):
    """Tên ứng dụng chính ("zalo") nếu tiến trình cần cho cuộc gọi Zalo, None nếu không."""
    return CALL_APPS.get(_base(process_name))


# Máy chủ đăng nhập, tin nhắn và cuộc gọi mà ứng dụng Zalo cần. KHÔNG gồm trang để mở bằng
# trình duyệt (zalo.me, chat.zalo.me, id.zalo.me): máy khóa thì con không chat trên web được.
_CALL_DOMAIN_SUFFIX = (".chat.zalo.me", ".api.zalo.me", ".zaloapp.com")
# Ảnh, nhãn dán, thống kê của Zalo: cuộc gọi không cần. Khi khóa vẫn chặn nhưng không báo,
# vì Zalo tự hỏi lại liên tục.
_CALL_APP_DOMAINS = ("zalo.me", "zaloapp.com", "zadn.vn", "zdn.vn", "zing.vn", "zavi.me")


def _lower_domain(domain: str) -> str:
    return (domain or "").lower().strip().rstrip(".")


def is_call_domain(domain: str) -> bool:
    """Máy chủ mà ứng dụng Zalo cần để nhận cuộc gọi."""
    d = _lower_domain(domain)
    if d.endswith(_CALL_DOMAIN_SUFFIX):
        return True
    return d.endswith(".zalo.me") and d.split(".", 1)[0].endswith("-wpa")  # voicecall-wpa.zalo.me


def is_call_app_domain(domain: str) -> bool:
    """Tên miền bất kỳ của Zalo."""
    d = _lower_domain(domain)
    return any(d == x or d.endswith("." + x) for x in _CALL_APP_DOMAINS)
