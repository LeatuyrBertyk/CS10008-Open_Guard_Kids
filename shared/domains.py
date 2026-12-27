"""Tiện ích tên miền dùng chung (agent + server).

spec F3: trường `subject` của sự kiện là "tên ứng dụng hoặc tên miền cấp
hai, KHÔNG phải URL đầy đủ". Hàm `registrable_domain` rút gọn một tên miền
đầy đủ (vd `m.youtube.com`) về tên miền cấp hai có thể đăng ký
(`youtube.com`), có xử lý các hậu tố 2 cấp phổ biến (`edu.vn`, `co.uk`...).
"""

import re

# Hậu tố công cộng 2 cấp hay gặp (rút gọn từ Public Suffix List — đủ cho
# phạm vi đồ án; tên miền dưới các hậu tố này giữ 3 nhãn).
_TWO_LEVEL_SUFFIXES = frozenset(
    {
        # Việt Nam
        "com.vn",
        "net.vn",
        "org.vn",
        "edu.vn",
        "gov.vn",
        "ac.vn",
        "info.vn",
        "biz.vn",
        "name.vn",
        "pro.vn",
        "health.vn",
        "int.vn",
        # Phổ biến khác
        "co.uk",
        "org.uk",
        "ac.uk",
        "gov.uk",
        "co.jp",
        "ac.jp",
        "or.jp",
        "com.au",
        "edu.au",
        "gov.au",
        "org.au",
        "co.kr",
        "or.kr",
        "com.br",
        "com.cn",
        "edu.cn",
        "com.sg",
        "edu.sg",
        "co.in",
        "co.nz",
        "github.io",
        "blogspot.com",
    }
)


def normalize_domain(domain: str) -> str:
    """Chữ thường, bỏ khoảng trắng, dấu chấm cuối, tiền tố www."""
    if not domain:
        return ""
    d = domain.strip().lower().rstrip(".")
    # Phòng trường hợp truyền nhầm URL: chỉ giữ phần host (NT2 - không URL)
    if "://" in d:
        d = d.split("://", 1)[1]
    for sep in ("/", "?", "#", "\\"):
        d = d.split(sep, 1)[0]
    d = d.rsplit("@", 1)[-1].split(":", 1)[0]
    if d.startswith("www."):
        d = d[4:]
    return d


def registrable_domain(domain: str) -> str:
    """Tên miền cấp hai có thể đăng ký (eTLD+1).

    >>> registrable_domain("m.youtube.com")
    'youtube.com'
    >>> registrable_domain("thpt-abc.hcm.edu.vn")
    'hcm.edu.vn'
    """
    d = normalize_domain(domain)
    labels = [p for p in d.split(".") if p]
    if len(labels) <= 2:
        return ".".join(labels)
    last_two = ".".join(labels[-2:])
    if last_two in _TWO_LEVEL_SUFFIXES:
        return ".".join(labels[-3:])
    return last_two


def domain_matches(domain: str, rule: str) -> bool:
    """`domain` khớp luật `rule` (chính nó HOẶC tên miền con của nó)."""
    d = normalize_domain(domain)
    r = normalize_domain(rule)
    if not d or not r:
        return False
    return d == r or d.endswith("." + r)


# Đuôi tên miền hay gặp — để nhận ra phụ huynh gõ NHẦM tên miền vào ô "ứng dụng"
# (vd "youtube.com" thay vì "steam.exe"). Không dùng "mọi chuỗi có dấu chấm"
# vì tên tiến trình cũng có thể có dấu chấm.
_COMMON_TLDS = frozenset(
    "com net org vn io tv gg me edu gov info co app dev xyz us uk jp kr cn ru de fr au sg in ai ly to fm cc"
    " site online store live fun club top".split()
)


def looks_like_domain(text: str) -> bool:
    """'youtube.com', 'https://www.tiktok.com/@x', 'zingmp3.vn' → True;
    'steam.exe', 'steam', 'notepad++' → False."""
    t = (text or "").strip().lower()
    if not t or t.endswith(".exe"):
        return False
    if "://" in t:
        return True
    host = t.split("/", 1)[0].split(":", 1)[0].rstrip(".")
    labels = host.split(".")
    return len(labels) >= 2 and all(labels) and labels[-1] in _COMMON_TLDS


# Nhãn tên miền hợp lệ (sau khi chuyển IDN sang dạng xn--)
_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")


def clean_domain(raw) -> str:
    """Tên miền do phụ huynh gõ → dạng dùng để so khớp; '' nếu không phải tên miền.

    'https://www.tiktok.com/@abc' → 'tiktok.com'; '*.youtube.com' → 'youtube.com';
    'youtube' (thiếu đuôi), '192.168.1.1' (bộ lọc DNS không thấy địa chỉ IP) → ''.
    """
    host = normalize_domain(str(raw or "")).lstrip("*.")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return ""
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.match(x) for x in labels) or labels[-1].isdigit():
        return ""
    return host


def clean_school_url(raw) -> str:
    """Chuẩn hóa "trang web của trường" do phụ huynh nhập (nút trên màn khóa).

    'thcs-abc.hcm.edu.vn' → 'https://thcs-abc.hcm.edu.vn'; '' → '' (xóa).
    Chỉ nhận http/https tới một TÊN MIỀN (không IP, không user:pass@) — địa
    chỉ này được truyền cho trình duyệt và cho qua bộ lọc DNS lúc máy khóa.
    Sai → ValueError (câu tiếng Việt cho phụ huynh).
    """
    from urllib.parse import urlsplit, urlunsplit

    t = str(raw or "").strip()
    if not t:
        return ""
    bad = ValueError("trang web của trường phải là địa chỉ web, vd thcs-abc.hcm.edu.vn hoặc https://azota.vn")
    if len(t) > 300 or any(c.isspace() or ord(c) < 32 for c in t):
        raise bad
    if "://" not in t:
        t = "https://" + t
    try:
        p = urlsplit(t)
        port = p.port
    except ValueError:
        raise bad
    if p.scheme.lower() not in ("http", "https") or "@" in p.netloc:
        raise bad
    host = (p.hostname or "").rstrip(".")
    try:
        host = host.encode("idna").decode("ascii").lower()
    except UnicodeError:
        raise bad
    labels = host.split(".")
    if len(labels) < 2 or not all(_LABEL.match(x) for x in labels) or labels[-1].isdigit():
        raise bad  # thiếu đuôi tên miền, ký tự lạ, hoặc là địa chỉ IP
    netloc = host + (f":{port}" if port else "")
    return urlunsplit((p.scheme.lower(), netloc, p.path, p.query, p.fragment))


def school_host(url) -> str:
    """Tên miền của trang trường (bỏ 'www.') để bộ lọc DNS cho qua; '' nếu
    không có hoặc không hợp lệ. 'https://www.azota.vn/abc' → 'azota.vn'."""
    try:
        u = clean_school_url(url)
    except ValueError:
        return ""
    return normalize_domain(u) if u else ""
