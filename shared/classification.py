"""Hạ tầng phân loại 6 nhóm nội dung (spec F2, BẮT BUỘC).

6 nhóm: giáo dục, giải trí, mạng xã hội, trò chơi, không phù hợp lứa
tuổi, chưa phân loại. Có chính sách mặc định cho trẻ 6–11 tuổi.

QUY ĐỊNH DỮ LIỆU KIỂM THỬ (spec F2): nhóm "không phù hợp lứa tuổi" CHỈ
gồm tên miền MÔ PHỎNG trung tính dưới TLD dành riêng `.example`
(RFC 2606 - không bao giờ phân giải được), tuyệt đối không có tên miền
nội dung người lớn thật.

Bảng đầy đủ (≥ 200 mục) được sinh ra docs/CLASSIFICATION.md bằng
`python -m shared.classification --markdown`.
"""

from typing import Optional

from shared.domains import normalize_domain

CAT_EDUCATION = "education"
CAT_ENTERTAINMENT = "entertainment"
CAT_SOCIAL = "social"
CAT_GAMES = "games"
CAT_INAPPROPRIATE = "inappropriate"
CAT_UNCLASSIFIED = "unclassified"

CATEGORIES = (CAT_EDUCATION, CAT_ENTERTAINMENT, CAT_SOCIAL, CAT_GAMES, CAT_INAPPROPRIATE, CAT_UNCLASSIFIED)

CATEGORY_LABELS_VI = {
    CAT_EDUCATION: "Giáo dục",
    CAT_ENTERTAINMENT: "Giải trí",
    CAT_SOCIAL: "Mạng xã hội",
    CAT_GAMES: "Trò chơi",
    CAT_INAPPROPRIATE: "Không phù hợp lứa tuổi",
    CAT_UNCLASSIFIED: "Chưa phân loại",
}

# ==========================================
# Chính sách mặc định theo độ tuổi
# ==========================================
# Trẻ 6–11 tuổi: chặn mạng xã hội (đa số nền tảng yêu cầu ≥ 13 tuổi theo
# điều khoản sử dụng) và nội dung không phù hợp; trò chơi được phép nhưng
# nằm trong hạn mức thời gian chung; giáo dục luôn được phép.
DEFAULT_BLOCKED_CATEGORIES_6_11 = [CAT_SOCIAL, CAT_INAPPROPRIATE]
DEFAULT_BLOCKED_CATEGORIES_12_15 = [CAT_INAPPROPRIATE]


def default_blocked_categories(age: Optional[int]) -> list:
    """Nhóm bị chặn mặc định theo tuổi (None = coi như 6–11, an toàn nhất)."""
    if age is None or age <= 11:
        return list(DEFAULT_BLOCKED_CATEGORIES_6_11)
    if age <= 15:
        return list(DEFAULT_BLOCKED_CATEGORIES_12_15)
    return []


# ==========================================
# Bảng phân loại tên miền
# ==========================================
_EDUCATION_DOMAINS = [
    # Cổng học tập / trường học Việt Nam
    "moet.gov.vn",
    "hcm.edu.vn",
    "hanoi.edu.vn",
    "danang.edu.vn",
    "vnu.edu.vn",
    "hcmus.edu.vn",
    "hust.edu.vn",
    "olm.vn",
    "hocmai.vn",
    "vietjack.com",
    "loigiaihay.com",
    "hoc247.net",
    "vndoc.com",
    "violet.vn",
    "tailieu.vn",
    "hoctot.nam.name.vn",
    "giaoducthoidai.vn",
    "vnedu.vn",
    "smas.edu.vn",
    "k12online.vn",
    "lms.vnedu.vn",
    "tienganh123.com",
    "monkey.edu.vn",
    "vuihoc.vn",
    "hocthongminh.vn",
    # Quốc tế
    "khanacademy.org",
    "wikipedia.org",
    "wikimedia.org",
    "wiktionary.org",
    "britannica.com",
    "nationalgeographic.com",
    "kids.nationalgeographic.com",
    "duolingo.com",
    "scratch.mit.edu",
    "code.org",
    "coursera.org",
    "edx.org",
    "ted.com",
    "brainpop.com",
    "pbskids.org",
    "starfall.com",
    "abcya.com",
    "funbrain.com",
    "mathplayground.com",
    "ixl.com",
    "quizlet.com",
    "kahoot.com",
    "classroom.google.com",
    "docs.google.com",
    "geogebra.org",
    "desmos.com",
    "wolframalpha.com",
    "oxfordlearnersdictionaries.com",
    "cambridge.org",
    "dictionary.cambridge.org",
    "merriam-webster.com",
    "nasa.gov",
    "smithsonianmag.com",
    "readworks.org",
    "storylineonline.net",
    "mit.edu",
    "stanford.edu",
    "harvard.edu",
]

_ENTERTAINMENT_DOMAINS = [
    "youtubekids.com",
    "kids.youtube.com",
    "youtube.com",
    "netflix.com",
    "disneyplus.com",
    "spotify.com",
    "nhaccuatui.com",
    "zingmp3.vn",
    "fptplay.vn",
    "vieon.vn",
    "galaxyplay.vn",
    "tv360.vn",
    "vtv.vn",
    "vtvgo.vn",
    "vnexpress.net",
    "tuoitre.vn",
    "thanhnien.vn",
    "dantri.com.vn",
    "nhandan.vn",
    "kenh14.vn",
    "cartoonnetwork.com",
    "nickjr.com",
    "nick.com",
    "disney.com",
    "pixar.com",
    "lego.com",
    "crunchyroll.com",
    "soundcloud.com",
    "vimeo.com",
    "dailymotion.com",
    "twitch.tv",
    "imdb.com",
    "truyenqq.com.vn",
    "comic.vn",
    "kimdong.com.vn",
]

_SOCIAL_DOMAINS = [
    "facebook.com",
    "fb.com",
    "fbcdn.net",
    "messenger.com",
    "instagram.com",
    "tiktok.com",
    "tiktokv.com",
    "tiktokcdn.com",
    "twitter.com",
    "x.com",
    "snapchat.com",
    "reddit.com",
    "pinterest.com",
    "tumblr.com",
    "threads.net",
    "discord.com",
    "discord.gg",
    "telegram.org",
    "t.me",
    "zalo.me",
    "chat.zalo.me",
    "linkedin.com",
    "quora.com",
    "weibo.com",
    "vk.com",
    "bigo.tv",
    "omegle.com",
    "likee.video",
    "lemon8-app.com",
    "bereal.com",
]

_GAMES_DOMAINS = [
    "roblox.com",
    "rbxcdn.com",
    "minecraft.net",
    "epicgames.com",
    "fortnite.com",
    "steampowered.com",
    "steamcommunity.com",
    "ea.com",
    "riotgames.com",
    "leagueoflegends.com",
    "garena.vn",
    "garena.com",
    "playtogether.vn",
    "lienquan.garena.vn",
    "freefire.garena.vn",
    "miniclip.com",
    "poki.com",
    "crazygames.com",
    "friv.com",
    "y8.com",
    "kizi.com",
    "coolmathgames.com",
    "chess.com",
    "lichess.org",
    "nintendo.com",
    "playstation.com",
    "xbox.com",
    "blizzard.com",
    "battle.net",
    "supercell.com",
    "pubg.com",
    "genshin.hoyoverse.com",
    "hoyoverse.com",
    "zingplay.com",
    "vtcgame.vn",
]

# Mô phỏng nội dung KHÔNG phù hợp lứa tuổi — chỉ miền thử nghiệm TRUNG TÍNH
# dưới TLD .example (phụ lục đề bài): tên chỉ là số thứ tự, không gợi nội dung.
_INAPPROPRIATE_DOMAINS = [f"khongphuhop-sim-{i:02d}.example" for i in range(1, 36)]

# Một số mục "chưa phân loại" điển hình (mọi miền không có trong bảng
# cũng rơi vào nhóm này — mặc định ĐƯỢC PHÉP, chỉ ghi nhận domain_query)
_UNCLASSIFIED_DOMAINS = [
    "example.com",
    "example.org",
    "example.net",
    "github.com",
    "stackoverflow.com",
    "shopee.vn",
    "lazada.vn",
    "tiki.vn",
    "google.com",
    "bing.com",
]

DOMAIN_CATEGORIES: dict = {}
for _cat, _lst in (
    (CAT_EDUCATION, _EDUCATION_DOMAINS),
    (CAT_ENTERTAINMENT, _ENTERTAINMENT_DOMAINS),
    (CAT_SOCIAL, _SOCIAL_DOMAINS),
    (CAT_GAMES, _GAMES_DOMAINS),
    (CAT_INAPPROPRIATE, _INAPPROPRIATE_DOMAINS),
    (CAT_UNCLASSIFIED, _UNCLASSIFIED_DOMAINS),
):
    for _d in _lst:
        DOMAIN_CATEGORIES.setdefault(normalize_domain(_d), _cat)

# ==========================================
# Bảng phân loại ứng dụng (tên tiến trình, không .exe)
# ==========================================
APP_CATEGORIES: dict = {
    # Giáo dục / học tập
    "winword": CAT_EDUCATION,
    "excel": CAT_EDUCATION,
    "powerpnt": CAT_EDUCATION,
    "onenote": CAT_EDUCATION,
    "geogebra": CAT_EDUCATION,
    "scratch": CAT_EDUCATION,
    "mspaint": CAT_EDUCATION,
    "notepad": CAT_EDUCATION,
    "calc": CAT_EDUCATION,
    "calculatorapp": CAT_EDUCATION,
    "unikey": CAT_EDUCATION,
    "evkey": CAT_EDUCATION,
    "code": CAT_EDUCATION,
    "thonny": CAT_EDUCATION,
    "anki": CAT_EDUCATION,
    "zoom": CAT_EDUCATION,
    "teams": CAT_EDUCATION,
    "ms-teams": CAT_EDUCATION,
    # Giải trí
    "spotify": CAT_ENTERTAINMENT,
    "vlc": CAT_ENTERTAINMENT,
    "wmplayer": CAT_ENTERTAINMENT,
    "netflix": CAT_ENTERTAINMENT,
    "potplayermini64": CAT_ENTERTAINMENT,
    # Mạng xã hội
    "discord": CAT_SOCIAL,
    "telegram": CAT_SOCIAL,
    "zalo": CAT_SOCIAL,
    "messenger": CAT_SOCIAL,
    "whatsapp": CAT_SOCIAL,
    "skype": CAT_SOCIAL,
    # Trò chơi
    "steam": CAT_GAMES,
    "epicgameslauncher": CAT_GAMES,
    "riotclientservices": CAT_GAMES,
    "leagueclient": CAT_GAMES,
    "robloxplayerbeta": CAT_GAMES,
    "minecraftlauncher": CAT_GAMES,
    "javaw": CAT_GAMES,
    "garena": CAT_GAMES,
    "battle.net": CAT_GAMES,
    "genshinimpact": CAT_GAMES,
    "valorant": CAT_GAMES,
    # Trình duyệt = chưa phân loại (nội dung lọc ở tầng DNS)
    "chrome": CAT_UNCLASSIFIED,
    "msedge": CAT_UNCLASSIFIED,
    "firefox": CAT_UNCLASSIFIED,
    "coccoc": CAT_UNCLASSIFIED,
    "opera": CAT_UNCLASSIFIED,
    "brave": CAT_UNCLASSIFIED,
}

# Tên tiến trình của trình duyệt ("browser" = Cốc Cốc): con xem trang nào thì phút tính
# vào nhóm của trang đó (agent/browser_site.py)
BROWSER_APPS = frozenset({"chrome", "msedge", "firefox", "coccoc", "browser", "opera", "brave", "vivaldi"})


def is_browser(process_name: str) -> bool:
    return (process_name or "").strip().lower().removesuffix(".exe") in BROWSER_APPS


# ==========================================
# Điểm cuối DNS-over-HTTPS (Phụ lục: "phát hiện và xử lý DoH")
# DoH vượt qua DNS proxy cục bộ => chặn các điểm cuối DoH phổ biến để
# trình duyệt quay về DNS hệ thống (127.0.0.1). Miền canary của Firefox
# `use-application-dns.net` được trả NXDOMAIN => Firefox tự tắt DoH.
# ==========================================
DOH_ENDPOINTS = [
    "dns.google",
    "dns.google.com",
    "cloudflare-dns.com",
    "mozilla.cloudflare-dns.com",
    "one.one.one.one",
    "1dot1dot1dot1.cloudflare-dns.com",
    "dns.quad9.net",
    "doh.opendns.com",
    "dns.adguard.com",
    "dns.nextdns.io",
    "doh.cleanbrowsing.org",
    "chrome.cloudflare-dns.com",
]
DOH_CANARY_DOMAIN = "use-application-dns.net"

# Tên miền ĐI KÈM: máy chủ video/ảnh/link rút gọn mà một dịch vụ dùng nhưng
# mang tên khác (thử máy ảo 17/12: chặn youtube.com nhưng video đang phát vẫn
# tải tiếp từ googlevideo.com). Chặn dịch vụ thì chặn kèm — trừ khi một dịch
# vụ dùng chung còn được phép và máy vừa dùng nó (vd YouTube Kids), xem
# agent/dns_proxy.py: FilteringResolver._companion_blocked.
COMPANION_DOMAINS = {
    "googlevideo.com": ("youtube.com", "youtubekids.com"),
    "ytimg.com": ("youtube.com", "youtubekids.com"),
    "youtu.be": ("youtube.com",),
    "youtube-nocookie.com": ("youtube.com",),
    "tiktokcdn.com": ("tiktok.com",),
    "tiktokv.com": ("tiktok.com",),
    "fbcdn.net": ("facebook.com", "instagram.com", "messenger.com"),
    "cdninstagram.com": ("instagram.com",),
    "twimg.com": ("twitter.com", "x.com"),
}


def companion_owners(domain: str) -> tuple:
    """Các dịch vụ mà `domain` (hoặc tên miền cha của nó) đi kèm; () nếu không có."""
    d = normalize_domain(domain)
    for comp, owners in COMPANION_DOMAINS.items():
        if d == comp or d.endswith("." + comp):
            return owners
    return ()


def _nearest(domain: str, table: dict) -> Optional[str]:
    """Giá trị của chính `domain` hoặc tên miền cha gần nhất có trong `table`."""
    labels = domain.split(".")
    for i in range(len(labels) - 1):
        cand = ".".join(labels[i:])
        if cand in table:
            return table[cand]
    return None


def classify_domain(domain: str, by_parent: Optional[dict] = None) -> str:
    """Nhóm của tên miền (khớp chính nó hoặc tên miền cha gần nhất).

    by_parent: {tên miền: nhóm} bố mẹ tự xếp ở trang Sửa luật. Luôn thắng bảng có sẵn
    và gồm mọi tên miền con, giống ô "Chặn thêm"."""
    d = normalize_domain(domain)
    return _nearest(d, by_parent or {}) or _nearest(d, DOMAIN_CATEGORIES) or CAT_UNCLASSIFIED


# Nhóm "không phù hợp lứa tuổi" không liệt kê tên trang: trẻ mở danh sách này được, và bảng
# có sẵn chỉ gồm tên miền mô phỏng (quy định dữ liệu kiểm thử ở đầu tệp)
CATEGORY_NOTES_VI = {
    CAT_INAPPROPRIATE: "Trang có nội dung không dành cho trẻ em. OGK không liệt kê tên trang của nhóm này.",
    CAT_UNCLASSIFIED: "Mọi trang và ứng dụng OGK chưa biết đều thuộc nhóm này, không chỉ các tên ở đây.",
}


def category_members(category: str, by_parent: Optional[dict] = None) -> dict:
    """{"domains", "apps", "note"}: những gì OGK biết sẵn trong một nhóm, cho chỗ tra cứu nhóm
    (bảng của con, trang Sửa luật, trang của em). Trang bố mẹ tự xếp thì nơi gọi hiện riêng,
    nên không nằm trong "domains"."""
    hidden, own = category == CAT_INAPPROPRIATE, by_parent or {}
    return {
        "domains": []
        if hidden
        else sorted(
            d
            for d, c in DOMAIN_CATEGORIES.items()
            if c == category and d not in own and classify_domain(d, own) == category
        ),
        "apps": [] if hidden else sorted(a for a, c in APP_CATEGORIES.items() if c == category),
        "note": CATEGORY_NOTES_VI.get(category, ""),
    }


def classify_app(process_name: str) -> str:
    name = (process_name or "").strip().lower()
    if name.endswith(".exe"):
        name = name[:-4]
    return APP_CATEGORIES.get(name, CAT_UNCLASSIFIED)


def is_doh_endpoint(domain: str) -> bool:
    d = normalize_domain(domain)
    return any(d == e or d.endswith("." + e) for e in DOH_ENDPOINTS)


def table_size() -> int:
    return len(DOMAIN_CATEGORIES) + len(APP_CATEGORIES) + len(DOH_ENDPOINTS)


def to_markdown() -> str:
    """Bảng phân loại dạng Markdown chuẩn học thuật (nộp kèm báo cáo)."""
    lines = [
        "# Bảng phân loại nội dung và điểm cuối DoH {#sec-classification-table}",
        "",
        "> Nguồn sinh dữ liệu chuẩn: `python -m shared.classification --markdown > docs/CLASSIFICATION.md`",
        "",
        f"Hệ thống phân loại sẵn {table_size()} mục gồm "
        f"{len(DOMAIN_CATEGORIES)} tên miền, {len(APP_CATEGORIES)} ứng dụng "
        f"và {len(DOH_ENDPOINTS)} điểm cuối DNS-over-HTTPS.",
        "",
        "Nhóm Không phù hợp lứa tuổi chỉ gồm các tên miền mô phỏng dưới hậu tố "
        "`.example` dành riêng theo chuẩn RFC 2606 và không chứa tên miền nội dung người lớn thật.",
        "",
        "## 1. Chính sách mặc định theo độ tuổi {#sec-default-age-policies}",
        "",
        "| Độ tuổi | Nhóm bị chặn | Ghi chú |",
        "|---|---|---|",
        "| 6-11 | "
        + ", ".join(CATEGORY_LABELS_VI[c] for c in DEFAULT_BLOCKED_CATEGORIES_6_11)
        + r" | Mạng xã hội yêu cầu $\ge 13$ tuổi theo điều khoản; trò chơi tính vào hạn mức; SafeSearch bật |",
        "| 12-15 | "
        + ", ".join(CATEGORY_LABELS_VI[c] for c in DEFAULT_BLOCKED_CATEGORIES_12_15)
        + " | SafeSearch bật |",
        "| Mọi lứa tuổi | Không chặn: Giáo dục và danh sách miễn chặn NT6 | Luôn được phép |",
        "",
        f"## 2. Danh mục {len(DOMAIN_CATEGORIES)} tên miền phân loại sẵn {{#sec-classified-domains}}",
        "",
        "| # | Tên miền (gồm mọi tên miền con) | Nhóm |",
        "|---|---|---|",
    ]
    n = 0
    for cat in CATEGORIES:
        for d, c in sorted(DOMAIN_CATEGORIES.items()):
            if c == cat:
                n += 1
                lines.append(f"| {n} | `{d}` | {CATEGORY_LABELS_VI[c]} |")
    lines += [
        "",
        f"## 3. Danh mục {len(APP_CATEGORIES)} ứng dụng phân loại sẵn {{#sec-classified-apps}}",
        "",
        "| # | Tiến trình | Nhóm |",
        "|---|---|---|",
    ]
    for i, (a, c) in enumerate(sorted(APP_CATEGORIES.items()), 1):
        lines.append(f"| {i} | `{a}.exe` | {CATEGORY_LABELS_VI[c]} |")
    lines += [
        "",
        f"## 4. Danh mục {len(DOH_ENDPOINTS)} điểm cuối DNS-over-HTTPS luôn chặn {{#sec-blocked-doh-endpoints}}",
        "",
        "| # | Tên miền |",
        "|---|---|",
    ]
    for i, d in enumerate(DOH_ENDPOINTS, 1):
        lines.append(f"| {i} | `{d}` |")
    lines += ["", f"Miền canary `{DOH_CANARY_DOMAIN}` được trả `NXDOMAIN` để Firefox tự tắt DoH.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    if "--markdown" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        print(to_markdown())
    else:
        print(f"{table_size()} mục phân loại")
