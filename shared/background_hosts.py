"""Địa chỉ mà Windows, trình duyệt và các trang web TỰ GỌI, không phải do con mở.

Lúc máy khóa, chúng vẫn bị chặn và vẫn ghi vào agent.log, nhưng không hiện thông báo
"Trang web bị chặn": con đang xem trang của trường mà thông báo cứ nhảy lên cho
functional.events.data.microsoft.com thì tưởng trang trường bị chặn (thử máy ảo 25/12).
Trang con tự gõ (youtube.com, bing.com...) KHÔNG nằm ở đây, nên con vẫn được báo (NT4).

Đo bằng Edge với hồ sơ trống qua bộ lọc lúc khóa, ngày 25/12/2026.
"""

# Chỉ có máy gọi: cả tên miền lẫn mọi tên miền con
_MACHINE_ONLY = (
    # Windows, Edge
    "azureedge.net",
    "msedge.net",
    "msauth.net",
    "msftauth.net",
    "msftconnecttest.com",
    "msftncsi.com",
    "msecnd.net",
    "office.net",
    "trafficmanager.net",
    "windows.net",
    # Chrome, Firefox
    "googleapis.com",
    "gstatic.com",
    "gvt1.com",
    "gvt2.com",
    "mozaws.net",
    "mozgcp.net",
    "mozilla.net",
    "safebrowsing.google.com",
    "services.mozilla.com",
    # đếm lượt xem, quảng cáo gắn trong trang web
    "clarity.ms",
    "cloudflareinsights.com",
    "doubleclick.net",
    "facebook.net",
    "google-analytics.com",
    "googleadservices.com",
    "googlesyndication.com",
    "googletagmanager.com",
    "hotjar.com",
    # kiểm chứng chỉ
    "digicert.com",
    "lencr.org",
    "pki.goog",
)

# Trang thật, nhưng tên miền con của chúng thường do Windows / Edge tự gọi
_MIXED = (
    "live.com",
    "microsoft.com",
    "microsoftonline.com",
    "msn.com",
    "office.com",
    "skype.com",
    "windows.com",
)
# ... trừ những trang người dùng có thể tự mở
_PAGES = {
    "account.microsoft.com",
    "answers.microsoft.com",
    "apps.microsoft.com",
    "forms.office.com",
    "learn.microsoft.com",
    "onedrive.live.com",
    "outlook.live.com",
    "outlook.office.com",
    "support.microsoft.com",
    "teams.live.com",
    "teams.microsoft.com",
    "web.skype.com",
}

_EXACT = {
    "accounts.google.com",
    "www.bing.com",  # Edge gọi ngay khi mở, kể cả trang trống; con gõ "bing.com" thì vẫn được báo
    *(f"clients{i}.google.com" for i in range(1, 7)),
}


def _under(host: str, domain: str) -> bool:
    return host == domain or host.endswith("." + domain)


def is_background_host(host: str) -> bool:
    """host: tên đầy đủ như trong truy vấn DNS (giữ nguyên "www.")."""
    h = (host or "").strip().rstrip(".").lower()
    if h in _EXACT or any(_under(h, d) for d in _MACHINE_ONLY):
        return True
    if h in _PAGES:
        return False
    return any(h.endswith("." + d) and h != "www." + d for d in _MIXED)
