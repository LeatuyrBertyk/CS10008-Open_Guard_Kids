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

# Mô phỏng nội dung KHÔNG phù hợp lứa tuổi — chỉ miền thử nghiệm trung tính .example
_INAPPROPRIATE_DOMAINS = [f"khongphuhop-sim-{i:02d}.example" for i in range(1, 31)] + [
    "bao-luc-mo-phong.example",
    "co-bac-mo-phong.example",
    "ruou-bia-mo-phong.example",
    "thuoc-la-mo-phong.example",
    "noi-dung-18-mo-phong.example",
]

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


def classify_domain(domain: str) -> str:
    """Nhóm của tên miền (khớp chính nó hoặc tên miền cha gần nhất)."""
    d = normalize_domain(domain)
    labels = d.split(".")
    for i in range(len(labels) - 1):
        cand = ".".join(labels[i:])
        if cand in DOMAIN_CATEGORIES:
            return DOMAIN_CATEGORIES[cand]
    return CAT_UNCLASSIFIED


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
    """Bảng phân loại dạng Markdown (nộp kèm báo cáo)."""
    lines = [
        "# Bảng phân loại nội dung (spec F2)",
        "",
        "> Sinh tự động: `python -m shared.classification --markdown > docs/CLASSIFICATION.md`",
        "",
        f"Tổng số mục: **{table_size()}** "
        f"({len(DOMAIN_CATEGORIES)} tên miền, {len(APP_CATEGORIES)} ứng dụng, "
        f"{len(DOH_ENDPOINTS)} điểm cuối DoH).",
        "",
        "Nhóm *Không phù hợp lứa tuổi* chỉ gồm tên miền **mô phỏng** dưới TLD dành riêng "
        "`.example` (RFC 2606) — không có tên miền nội dung người lớn thật.",
        "",
        "## Chính sách mặc định theo độ tuổi",
        "",
        "| Độ tuổi | Nhóm bị chặn | Ghi chú |",
        "|---|---|---|",
        "| 6–11 | "
        + ", ".join(CATEGORY_LABELS_VI[c] for c in DEFAULT_BLOCKED_CATEGORIES_6_11)
        + " | Mạng xã hội yêu cầu ≥ 13 tuổi theo điều khoản; trò chơi tính vào hạn mức; SafeSearch bật |",
        "| 12–15 | "
        + ", ".join(CATEGORY_LABELS_VI[c] for c in DEFAULT_BLOCKED_CATEGORIES_12_15)
        + " | SafeSearch bật |",
        "| Mọi lứa tuổi | (không chặn) Giáo dục, danh sách miễn chặn NT6 | Luôn được phép |",
        "",
        "## Tên miền",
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
    lines += ["", "## Ứng dụng (tên tiến trình)", "", "| # | Tiến trình | Nhóm |", "|---|---|---|"]
    for i, (a, c) in enumerate(sorted(APP_CATEGORIES.items()), 1):
        lines.append(f"| {i} | `{a}.exe` | {CATEGORY_LABELS_VI[c]} |")
    lines += ["", "## Điểm cuối DNS-over-HTTPS (luôn chặn)", "", "| # | Tên miền |", "|---|---|"]
    for i, d in enumerate(DOH_ENDPOINTS, 1):
        lines.append(f"| {i} | `{d}` |")
    lines += ["", f"Miền canary `{DOH_CANARY_DOMAIN}` được trả NXDOMAIN để Firefox tự tắt DoH.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    import sys

    if "--markdown" in sys.argv:
        sys.stdout.reconfigure(encoding="utf-8")
        print(to_markdown())
    else:
        print(f"{table_size()} mục phân loại")
