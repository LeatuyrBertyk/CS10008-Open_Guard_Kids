"""DNS proxy cục bộ — lọc web theo tên miền (spec F2).

Thứ tự quyết định cho mỗi truy vấn:
1. `use-application-dns.net` (canary của Firefox) → NXDOMAIN: Firefox tự tắt DoH
2. Danh sách miễn chặn (NT6: 111, .gov.vn, .edu.vn, ...) và trang web của trường
   → cho phép, kể cả lúc máy khóa
3. allowed_domains của phụ huynh → cho phép, trừ lúc máy khóa
4. Điểm cuối DNS-over-HTTPS phổ biến → chặn (để trình duyệt quay về DNS hệ
   thống, không vượt qua bộ lọc)
5. Máy đang khóa → chặn mọi thứ ngoài miễn chặn, trừ hai loại mà luật của bố mẹ
   không chặn: máy chủ báo cuộc gọi của ứng dụng Zalo (agent/call_apps.py) và kho
   phông chữ, thư viện mà trang trường hay dùng (allowlist.SCHOOL_PAGE_PARTS)
6. blocked_domains (khớp tên miền + tên miền con) → chặn
7. Nhóm nội dung bị chặn (shared/classification.py; nhóm bố mẹ tự xếp thắng bảng
   có sẵn) → chặn
7a. Nhóm đã dùng hết số phút hôm nay (đếm cả ứng dụng lẫn trang web,
    agent/app_controller.py) → chặn, trừ nhóm "Chưa phân loại"
7b. Tên miền ĐI KÈM dịch vụ bị chặn (googlevideo.com của youtube.com...,
    shared/classification.COMPANION_DOMAINS) → chặn, không hiện popup riêng
8. SafeSearch bật → trả CNAME về máy chủ "an toàn" của Google/Bing/
   DuckDuckGo/YouTube (forcesafesearch.google.com, strict.bing.com,
   safe.duckduckgo.com, restrict.youtube.com)
9. Còn lại → chuyển tiếp tới DNS gốc của mạng

Chặn: A → 127.0.0.2 nếu trang chặn (agent/block_page.py) mở được cổng 80,
ngược lại 0.0.0.0; AAAA → rỗng (khi có trang chặn, để trình duyệt dùng IPv4)
hoặc ::; kiểu khác → rỗng. Tray UI hiện popup kèm lý do + ai đặt luật (NT4).

DNS gốc (upstream): máy chủ DNS sẵn có của mạng (router/nhà mạng — đọc từ
cấu hình Windows hoặc `dns_upstream` trong config), tức là y như khi không
cài phần mềm — KHÔNG gửi truy vấn tới dịch vụ bên thứ ba do OGK chọn.

Hiệu lực ngay (kể cả trang đang mở): câu trả lời được cho phép có TTL tối đa
15 giây (trình duyệt không nhớ IP lâu); proxy nhớ IP vừa phân giải (chỉ trong
RAM, 6 giờ) — khi luật chặn thêm tên miền hoặc máy bị khóa, xóa bộ đệm DNS
và cắt kết nối đang mở tới các IP đó, lặp lại sau 10, 20, 35 và 65 giây
(agent/conn_reset.py). Câu trả lời "bị chặn" chỉ có TTL 5 giây và khi luật
NỚI ra (bỏ chặn, mở khóa) bộ đệm DNS của Windows được xóa: trang vừa bỏ chặn
vào lại được mà không phải tắt trình duyệt.

Nhật ký (NT2): chỉ tên miền ĐĂNG KÝ (eTLD+1) qua sự kiện domain_query
(khử trùng 10 phút) / blocked_domain; không URL, không nội dung.

Nghe ở 127.0.0.1 VÀ ::1 cổng 53: agent đặt DNS của card mạng = 127.0.0.1, ::1
(agent/dns_setup.py) — nslookup và một số chương trình chỉ hỏi máy chủ đầu
tiên, thường là ::1 (thử máy ảo 17/12: "No response from server").
"""

import logging
import os
import re
import socket
import threading
import time
from typing import Callable, Dict, List, Optional, Set, Tuple

try:
    from dnslib import AAAA, CNAME, QTYPE, RCODE, RR, A, DNSRecord
    from dnslib.server import BaseResolver, DNSServer
except ImportError:  # pragma: no cover
    DNSRecord = None
    BaseResolver = None
    DNSServer = None

from agent import notifications
from shared.allowlist import is_call_app_domain, is_call_domain, is_domain_allowed, is_school_page_part
from shared.background_hosts import is_background_host
from shared.classification import (
    CAT_UNCLASSIFIED,
    CATEGORY_LABELS_VI,
    DOH_CANARY_DOMAIN,
    classify_domain,
    companion_owners,
    is_doh_endpoint,
)
from shared.constants import DNS_PROXY_PORT, DNS_UPSTREAM_HOST, DNS_UPSTREAM_PORT
from shared.domains import clean_domain, domain_matches, normalize_domain

logger = logging.getLogger("ogk.agent.dns_proxy")

ALLOW, BLOCK, NXDOMAIN, SAFESEARCH = "allow", "block", "nxdomain", "safesearch"

# giây: trình duyệt hỏi lại DNS sau tối đa 15 giây → luật mới có hiệu lực nhanh
# (60 giây làm chặn/bỏ chặn youtube chậm ~30 giây — thử máy ảo 17/12)
MAX_TTL = 15
# Câu trả lời "bị chặn" chỉ sống vài giây: bố mẹ BỎ chặn thì máy hỏi lại gần như
# ngay, không phải tắt trình duyệt (thử máy ảo 16/12: phải mở lại trình duyệt)
BLOCK_TTL = 5
# Nhớ IP của tên miền vừa phân giải 6 giờ (chỉ RAM): tab mở từ lâu (game web,
# YouTube) vẫn bị cắt khi bố mẹ chặn — 15 phút là quá ngắn (W1/W4)
RECENT_SECONDS = 6 * 60 * 60
RECENT_MAX = 2000
# Dịch vụ dùng chung tên miền đi kèm (vd YouTube Kids dùng googlevideo.com)
# được coi là "đang dùng" nếu máy phân giải nó trong 30 phút gần đây
COMPANION_ACTIVE_SECONDS = 30 * 60
# Lắng nghe cả IPv4 và IPv6 (DNS của card mạng = 127.0.0.1, ::1)
LISTEN_ADDRESSES = ("127.0.0.1", "::1")
UPSTREAM_TIMEOUT_SECONDS = 3
UPSTREAM_FALLBACK_SECONDS = 300  # dùng DNS phụ bấy lâu rồi thử lại DNS chính
MIN_UDP_SIZE = 512  # cỡ gói DNS qua UDP khi máy hỏi không nói gì thêm (EDNS)


def clamp_ttl(record, max_ttl: int = MAX_TTL):
    """Giới hạn TTL mọi bản ghi trả lời (sửa tại chỗ, trả lại chính record).
    Bỏ qua OPT (EDNS): "TTL" của nó là mã lỗi mở rộng, phiên bản và cờ DO."""
    for section in (record.rr, record.auth, record.ar):
        for rr in section:
            if rr.ttl > max_ttl and rr.rtype != QTYPE.OPT:
                rr.ttl = max_ttl
    return record


def answers_question(response, request) -> bool:
    """Trả lời có đúng câu đã hỏi không: cùng mã giao dịch và cùng tên miền."""
    if response.header.id != request.header.id or not response.header.get_qr():
        return False
    return not response.questions or response.q.qname == request.q.qname


def fit_udp(reply, request):
    """Câu trả lời dài hơn cỡ gói UDP mà máy hỏi nhận được → gói rỗng có cờ TC,
    máy hỏi sẽ hỏi lại proxy bằng TCP (RFC 1035 mục 4.2.1; cỡ gói: RFC 6891)."""
    limit = max([MIN_UDP_SIZE] + [rr.rclass for rr in request.ar if rr.rtype == QTYPE.OPT])
    if len(reply.pack()) <= limit:
        return reply
    short = reply.truncate()
    short.add_question(request.q)
    return short


def answer_ips(record) -> Set[str]:
    """Địa chỉ IPv4/IPv6 trong phần trả lời."""
    return {str(rr.rdata) for rr in record.rr if rr.rtype in (QTYPE.A, QTYPE.AAAA)}


_GOOGLE_RE = re.compile(r"^(www\.)?google\.[a-z]{2,3}(\.[a-z]{2})?$")
_SAFESEARCH_EXACT = {
    "bing.com": "strict.bing.com",
    "www.bing.com": "strict.bing.com",
    "duckduckgo.com": "safe.duckduckgo.com",
    "www.duckduckgo.com": "safe.duckduckgo.com",
    "youtube.com": "restrict.youtube.com",
    "www.youtube.com": "restrict.youtube.com",
    "m.youtube.com": "restrict.youtube.com",
    "youtubei.googleapis.com": "restrict.youtube.com",
    "youtube.googleapis.com": "restrict.youtube.com",
    "www.youtube-nocookie.com": "restrict.youtube.com",
}


def safesearch_target(qname: str) -> Optional[str]:
    """Tên máy chủ SafeSearch tương ứng (None nếu không phải công cụ tìm kiếm)."""
    q = (qname or "").lower().rstrip(".")
    if q in _SAFESEARCH_EXACT:
        return _SAFESEARCH_EXACT[q]
    if _GOOGLE_RE.match(q):
        return "forcesafesearch.google.com"
    return None


def detect_system_dns() -> Optional[str]:
    """DNS gốc của mạng (bỏ qua 127.0.0.1 — chính proxy này)."""
    try:
        import winreg

        base = r"SYSTEM\CurrentControlSet\Services\Tcpip\Parameters\Interfaces"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, base) as root:
            for i in range(winreg.QueryInfoKey(root)[0]):
                with winreg.OpenKey(root, winreg.EnumKey(root, i)) as k:
                    for val in ("NameServer", "DhcpNameServer"):
                        try:
                            servers = str(winreg.QueryValueEx(k, val)[0])
                        except OSError:
                            continue
                        for s in re.split(r"[ ,]+", servers):
                            if s and not s.startswith("127.") and s != "::1" and "." in s:
                                return s
    except Exception:
        pass
    return None


def resolve_upstream_host() -> str:
    """Thứ tự: config `dns_upstream` → biến OGK_DNS_UPSTREAM (scripts/set_dns.bat
    lưu DNS gốc trước khi chuyển card mạng sang 127.0.0.1) → registry → hằng dự phòng."""
    try:
        from agent.config import get

        configured = get("dns_upstream")
        if configured:
            return configured
    except Exception:
        pass
    env = (os.environ.get("OGK_DNS_UPSTREAM") or "").strip()
    if env and not env.startswith("127.") and env != "::1":
        return env
    return detect_system_dns() or DNS_UPSTREAM_HOST


class FilteringResolver(BaseResolver if BaseResolver else object):
    def __init__(
        self,
        event_queue,
        upstream_host: Optional[str] = None,
        upstream_port: int = DNS_UPSTREAM_PORT,
        on_block: Optional[Callable[[str, str], None]] = None,
        on_stale: Optional[Callable[[List[str], Set[str]], None]] = None,
        on_relaxed: Optional[Callable[[], None]] = None,
    ):
        if BaseResolver:
            super().__init__()
        self.event_queue = event_queue
        # gọi khi luật mới chặn tên miền mà máy vừa phân giải (cắt kết nối đang mở)
        self.on_stale = on_stale
        # gọi khi luật NỚI ra (bỏ chặn tên miền / nhóm, thêm "luôn cho phép", mở khóa
        # máy): xóa bộ đệm DNS của Windows để câu trả lời "bị chặn" cũ không còn
        self.on_relaxed = on_relaxed
        self._recent: Dict[str, Tuple[Set[str], float]] = {}
        self._recent_lock = threading.Lock()
        self.upstream_host = upstream_host or DNS_UPSTREAM_HOST  # máy chủ DNS đang hỏi
        self.upstream_port = upstream_port
        self._upstreams: List[str] = [self.upstream_host]  # mọi DNS gốc của mạng, theo thứ tự
        self._fallback_until = 0.0
        self.on_block = on_block
        self.on_doh: Optional[Callable[[str], None]] = None  # vừa chặn một máy chủ DNS mã hóa
        self._blocked_domains: List[str] = []
        self._allowed_domains_extra: List[str] = []
        self._school_domains: List[str] = []  # trang trường: mở cả khi máy khóa (NT6)
        self._blocked_categories: set = set()
        self._domain_categories: Dict[str, str] = {}  # nhóm do bố mẹ tự xếp
        self._spent_groups: Dict[str, str] = {}  # nhóm đã hết số phút hôm nay → câu báo cho con
        self._safesearch = False
        self._is_locked = False
        self._lock_reason = ""
        self._rule_owner: Optional[str] = None
        self._rule_updated_at: Optional[str] = None
        self.block_ip = "0.0.0.0"  # 127.0.0.2 khi trang chặn đang chạy
        # Tên miền server OGK: KHÔNG BAO GIỜ chặn (kể cả lúc khóa máy / bố mẹ lỡ
        # chặn nhầm) — agent cần nó để gửi "xin mở khóa", nhận lệnh mở khóa
        self._server_host: Optional[str] = None

    def set_upstreams(self, hosts: List[str]):
        """Các DNS gốc của mạng. Danh sách không đổi thì giữ máy chủ đang dùng (có thể là
        DNS phụ, vì DNS chính vừa không trả lời)."""
        if hosts and hosts != self._upstreams:
            logger.info(f"DNS gốc của mạng: {', '.join(self._upstreams)} → {', '.join(hosts)}")
            self._upstreams, self.upstream_host = list(hosts), hosts[0]

    def set_server_host(self, host: Optional[str]):
        import ipaddress

        h = normalize_domain(host or "")
        try:
            ipaddress.ip_address((host or "").strip("[]"))
            h = ""  # server dùng địa chỉ IP: không cần phân giải DNS
        except ValueError:
            pass
        self._server_host = h or None

    def explain(self, domain: str) -> Tuple[str, str, str]:
        """Cho trang chặn: (lý do, người đặt luật, thời điểm cập nhật)."""
        action, reason = self.decide(domain)
        if action not in (BLOCK, NXDOMAIN):
            reason = "Trang vừa được bỏ chặn — hãy tải lại trang sau ít phút"
        return reason, self._rule_owner or "", self._rule_updated_at or ""

    def update_policy(
        self,
        blocked_domains: List[str],
        allowed_domains: Optional[List[str]] = None,
        blocked_categories: Optional[List[str]] = None,
        safesearch: bool = False,
        updated_by: Optional[str] = None,
        updated_at: Optional[str] = None,
        school_domains: Optional[List[str]] = None,
        domain_categories: Optional[Dict[str, str]] = None,
    ):
        old = (set(self._blocked_domains), set(self._allowed_domains_extra), set(self._blocked_categories))
        old_school, old_groups = set(self._school_domains), self._domain_categories
        old_safesearch = self._safesearch
        self._blocked_domains = [normalize_domain(d) for d in (blocked_domains or []) if d]
        self._allowed_domains_extra = [normalize_domain(d) for d in (allowed_domains or []) if d]
        self._school_domains = [normalize_domain(d) for d in (school_domains or []) if d]
        self._blocked_categories = set(blocked_categories or [])
        self._domain_categories = {normalize_domain(d): c for d, c in (domain_categories or {}).items() if d}
        self._safesearch = bool(safesearch)
        self._rule_owner = updated_by
        self._rule_updated_at = updated_at
        self._enforce_now()
        relaxed = (
            bool(old[0] - set(self._blocked_domains))
            or bool(set(self._allowed_domains_extra) - old[1])
            or bool(old[2] - self._blocked_categories)
            or bool(set(self._school_domains) - old_school)
            or old_groups != self._domain_categories  # trang chuyển sang nhóm không bị chặn
            or (old_safesearch and not self._safesearch)
        )
        if relaxed:
            self._relax_now()
        logger.info(
            f"Luật web: chặn {len(self._blocked_domains)} tên miền, cho phép "
            f"{len(self._allowed_domains_extra)}, nhóm {sorted(self._blocked_categories)}, "
            f"bố mẹ xếp nhóm {len(self._domain_categories)} trang, "
            f"SafeSearch={'bật' if self._safesearch else 'tắt'}"
        )

    def set_spent_groups(self, spent: Dict[str, str]) -> None:
        """{nhóm: câu báo} các nhóm đã hết số phút hôm nay. Nhóm "Chưa phân loại" không chặn ở
        đây: nó gồm mọi trang OGK chưa biết, kể cả máy chủ mà Windows và ứng dụng khác cần."""
        old = self._spent_groups
        self._spent_groups = {c: text for c, text in spent.items() if c != CAT_UNCLASSIFIED}
        if set(self._spent_groups) - set(old):
            self._enforce_now()
        if set(old) - set(self._spent_groups):
            self._relax_now()  # bố mẹ cho thêm giờ, sang ngày mới: vào lại được ngay

    def budget_group(self, domain: str) -> Optional[str]:
        """Nhóm mà số phút xem trang này được tính vào. None: trang chưa phân loại, trang luôn
        được mở (hết giờ của nhóm cũng không đóng), hoặc trang đang bị chặn (tab mở sẵn không
        được ăn vào số phút bố mẹ cho thêm sau đó)."""
        d = normalize_domain(domain)
        cat = classify_domain(d, self._domain_categories)
        always_open = is_domain_allowed(d) or self._school(d) or self._parent_allows(d)
        return None if cat == CAT_UNCLASSIFIED or always_open or self._is_blocked(d) else cat

    def set_locked(self, locked: bool, reason: str = ""):
        was = self._is_locked
        self._is_locked = bool(locked)
        self._lock_reason = reason or ""
        if self._is_locked and not was:
            self._enforce_now()
        elif was and not self._is_locked:
            self._relax_now()  # mở khóa: trang bị chặn lúc khóa vào lại được ngay

    def _relax_now(self) -> None:
        if not self.on_relaxed:
            return
        try:
            self.on_relaxed()
        except Exception as e:
            logger.debug(f"Không xóa được bộ đệm DNS sau khi nới luật: {e}")

    # ==========================================
    # Hiệu lực ngay với trang đang mở
    # ==========================================
    def _remember(self, qname: str, record) -> None:
        ips = answer_ips(record)
        d = normalize_domain(qname)
        if not ips or not d:
            return
        now = time.monotonic()
        with self._recent_lock:
            old = self._recent.get(d)
            if old and old[1] > now:
                ips = ips | old[0]
            self._recent[d] = (ips, now + RECENT_SECONDS)
            if len(self._recent) > RECENT_MAX:
                for k in [k for k, (_, exp) in self._recent.items() if exp <= now]:
                    del self._recent[k]
                while len(self._recent) > RECENT_MAX:
                    del self._recent[min(self._recent, key=lambda k: self._recent[k][1])]

    def stale_targets(self) -> Tuple[List[str], Set[str]]:
        """Tên miền vừa phân giải (còn hạn) mà luật HIỆN TẠI chặn + IP của chúng.
        Lấy ra là xóa khỏi bảng nhớ: mỗi tên miền chỉ bị cắt kết nối một lần."""
        now = time.monotonic()
        with self._recent_lock:
            items = list(self._recent.items())
        domains, ips = [], set()
        for d, (addrs, exp) in items:
            if exp <= now:
                continue
            if self.decide(d)[0] in (BLOCK, NXDOMAIN):
                domains.append(d)
                ips |= addrs
        with self._recent_lock:
            for d, (_, exp) in items:
                if exp <= now or d in domains:
                    self._recent.pop(d, None)
        # IP còn dùng chung với tên miền được phép (máy chủ CDN chung) vẫn cắt:
        # trình duyệt tự kết nối lại cho trang được phép, chỉ trang bị chặn hỏng.
        # Trừ máy chủ báo cuộc gọi Zalo: cắt là lỡ cuộc gọi trong phút đầu sau khi khóa.
        if self._is_locked:
            for d, (addrs, _) in items:
                if self._open_for_calls(d):
                    ips -= addrs
        return sorted(domains), ips

    def _enforce_now(self) -> None:
        if not self.on_stale:
            return
        try:
            domains, ips = self.stale_targets()
            if domains:
                self.on_stale(domains, ips)
        except Exception as e:
            logger.debug(f"Không áp ngay được luật chặn: {e}")

    # ==========================================
    # Quyết định (thuần, dễ test)
    # ==========================================
    def decide(self, qname: str) -> Tuple[str, str]:
        d = normalize_domain(qname)
        if not d:
            return ALLOW, ""
        if d == DOH_CANARY_DOMAIN:
            return NXDOMAIN, "Tắt DNS-over-HTTPS của trình duyệt để bộ lọc hoạt động"
        if self._server_host and domain_matches(d, self._server_host):
            return ALLOW, ""
        # "Cho phép" nghĩa là KHÔNG CHẶN, không phải tắt SafeSearch: phụ huynh
        # cho phép youtube.com / google.com thì vẫn cưỡng chế chế độ an toàn (F2)
        safe = SAFESEARCH if self._safesearch and safesearch_target(qname) else ALLOW
        if is_domain_allowed(d) or self._school(d):
            return safe, ""
        # Lúc khóa chỉ mở trang khẩn cấp và trang của trường: "Luôn cho phép" thắng luật chặn
        # chứ không thắng lệnh khóa (M11, 26/12: duyệt "chặn nhầm" từng mở trang cả khi khóa)
        if not self._is_locked and self._parent_allows(d):
            return safe, ""
        if is_doh_endpoint(d):
            return BLOCK, "Máy chủ DNS mã hóa (DoH) bị chặn để bộ lọc không bị vượt qua"
        if self._is_locked and not self._open_when_locked(d):
            return BLOCK, self._lock_reason or "Máy đang bị khóa — chỉ trang khẩn cấp/trường học được mở"
        reason = self._rule_reason(d)
        if reason:
            return BLOCK, reason
        owner = self._companion_blocked(d)
        if owner:
            return BLOCK, f"Máy chủ '{d}' phục vụ cho '{owner}' mà bố mẹ chặn"
        if self._safesearch and safesearch_target(qname):
            return SAFESEARCH, ""
        return ALLOW, ""

    def _open_for_calls(self, d: str) -> bool:
        """Máy khóa: máy chủ báo cuộc gọi Zalo vẫn hoạt động, trừ khi bố mẹ chặn Zalo."""
        return is_call_domain(d) and not self._rule_reason(d)

    def _open_when_locked(self, d: str) -> bool:
        return self._open_for_calls(d) or (is_school_page_part(d) and not self._rule_reason(d))

    def _school(self, d: str) -> bool:
        return any(domain_matches(d, s) for s in self._school_domains)

    def _parent_allows(self, d: str) -> bool:
        return any(domain_matches(d, a) for a in self._allowed_domains_extra)

    def site_info(self, domain: str) -> dict:
        """Con hỏi "trang này thuộc nhóm nào?" (bảng của con): chỉ trả lời, không ghi nhật ký."""
        d = clean_domain(domain)
        if not d:
            return {"ok": False, "error": "Con gõ tên trang đủ cả đuôi nhé, ví dụ youtube.com"}
        cat = classify_domain(d, self._domain_categories)
        action, reason = self.decide(d)
        return {
            "ok": True,
            "domain": d,
            "category": cat,
            "label": CATEGORY_LABELS_VI.get(cat, cat),
            "blocked": action in (BLOCK, NXDOMAIN),
            "reason": reason,
        }

    def _rule_reason(self, d: str) -> str:
        """Lý do chặn theo luật của bố mẹ (tên miền / nhóm / nhóm hết giờ); "" nếu không chặn."""
        if self._parent_allows(d):
            return ""
        if any(domain_matches(d, b) for b in self._blocked_domains):
            return f"Trang '{d}' nằm trong danh sách bố mẹ chặn"
        cat = classify_domain(d, self._domain_categories)
        if cat in self._blocked_categories:
            return f"Trang thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' mà bố mẹ chặn"
        return self._spent_groups.get(cat, "")

    def _owner_allowed(self, owner: str) -> bool:
        return is_domain_allowed(owner) or self._parent_allows(owner)

    def _recently_used(self, owner: str) -> bool:
        """Máy vừa phân giải `owner` (hoặc tên miền con) trong COMPANION_ACTIVE_SECONDS."""
        since = time.monotonic() + RECENT_SECONDS - COMPANION_ACTIVE_SECONDS
        with self._recent_lock:
            return any(exp > since and domain_matches(k, owner) for k, (_, exp) in self._recent.items())

    def _companion_blocked(self, d: str) -> str:
        """Tên dịch vụ bị chặn mà `d` đi kèm, hoặc "".

        Chặn khi có dịch vụ chủ bị chặn và không dịch vụ dùng chung nào còn
        được phép mà đang được dùng (chặn youtube.com nhưng con đang xem
        YouTube Kids thì googlevideo.com vẫn mở)."""
        owners = companion_owners(d)
        if any(self._owner_allowed(o) for o in owners):
            return ""  # bố mẹ "luôn cho phép" dịch vụ dùng nó
        blocked = [o for o in owners if self._rule_reason(o)]
        if not blocked:
            return ""
        for o in owners:
            if o not in blocked and self._recently_used(o):
                return ""
        return blocked[0]

    def _is_blocked(self, domain: str) -> bool:
        return self.decide(domain)[0] in (BLOCK, NXDOMAIN)

    # ==========================================
    # Trả lời DNS
    # ==========================================
    def resolve(self, request, handler):
        qname = str(request.q.qname).rstrip(".")
        qtype = request.q.qtype
        action, reason = self.decide(qname)
        reply = request.reply()

        if action == NXDOMAIN:
            reply.header.rcode = RCODE.NXDOMAIN
            return reply

        if action == BLOCK:
            page = self.block_ip != "0.0.0.0" and not is_doh_endpoint(qname)
            if qtype == QTYPE.A:
                ip = self.block_ip if page else "0.0.0.0"
                reply.add_answer(RR(request.q.qname, QTYPE.A, rdata=A(ip), ttl=BLOCK_TTL))
            elif qtype == QTYPE.AAAA and not page:
                reply.add_answer(RR(request.q.qname, QTYPE.AAAA, rdata=AAAA("::"), ttl=BLOCK_TTL))
            if is_doh_endpoint(qname):
                self._report_doh(qname)
            elif qtype in (QTYPE.A, QTYPE.AAAA):
                d = normalize_domain(qname)
                if self._rule_reason(d):
                    self._on_blocked(qname, reason)
                elif self._is_locked and is_background_host(qname):
                    logger.info(f"CHẶN (máy tự gọi, không báo con): {qname} — {reason}")
                elif self._is_locked and not is_call_app_domain(d):
                    self._on_blocked(qname, reason)
                else:
                    # tên miền đi kèm (googlevideo.com...): trang chính đã báo cho con;
                    # ảnh / nhãn dán của Zalo lúc máy khóa: Zalo tự hỏi, không phải con mở
                    logger.debug(f"CHẶN kèm: {qname} — {reason}")
            return reply

        if action == SAFESEARCH:
            target = safesearch_target(qname)
            up = self._query_upstream(DNSRecord.question(target, QTYPE[qtype]))
            if up is None:
                # DNS gốc không trả lời: báo lỗi như trang thường. Chỉ trả tên thay thế mà không
                # có địa chỉ thì trình duyệt nhớ kết quả rỗng, mạng có lại vẫn chưa vào được.
                reply.header.rcode = RCODE.SERVFAIL
                return reply
            reply.add_answer(RR(request.q.qname, QTYPE.CNAME, rdata=CNAME(target + "."), ttl=MAX_TTL))
            for rr in up.rr:
                reply.add_answer(rr)
            clamp_ttl(reply)
            self._remember(qname, reply)
            self._record_query(qname, qtype)
            return reply

        up = self._query_upstream(request)
        if up is None:
            reply.header.rcode = RCODE.SERVFAIL
            return reply
        clamp_ttl(up)
        self._remember(qname, up)
        self._record_query(qname, qtype)
        return fit_udp(up, request) if getattr(handler, "protocol", "") == "udp" else up

    def _record_query(self, qname: str, qtype):
        if self.event_queue is None or qtype not in (QTYPE.A, QTYPE.AAAA):
            return
        try:
            self.event_queue.domain_query(qname)
        except Exception:
            pass

    def _report_doh(self, qname: str):
        if self.on_doh:
            try:
                self.on_doh(normalize_domain(qname))
            except Exception as e:
                logger.debug(f"Không báo được việc chặn DNS mã hóa: {e}")

    def _on_blocked(self, qname: str, reason: str):
        logger.info(f"CHẶN: {qname} — {reason}")
        try:
            if self.event_queue is not None:
                self.event_queue.blocked_domain(qname)
            notifications.add(
                kind="web_blocked",
                subject=normalize_domain(qname),
                reason=reason,
                rule_owner=self._rule_owner,
                rule_updated_at=self._rule_updated_at,
                locked=self._is_locked,
                # hết giờ của nhóm: cửa sổ báo cho con nút "Xin thêm giờ cho nhóm …"
                budget_category=next((c for c, text in self._spent_groups.items() if text == reason), None),
            )
        except Exception as e:
            logger.debug(f"Không ghi được thông báo chặn: {e}")
        if self.on_block:
            try:
                self.on_block(qname, reason)
            except Exception:
                pass

    def _query_upstream(self, request):
        """Hỏi DNS gốc; không trả lời thì hỏi DNS kế tiếp của mạng, như Windows vẫn làm."""
        if self.upstream_host != self._upstreams[0] and time.monotonic() >= self._fallback_until:
            self.upstream_host = self._upstreams[0]
        first = self.upstream_host
        for host in [first] + [h for h in self._upstreams if h != first]:
            try:
                answer = self._ask_udp(request, host)
            except Exception as e:
                logger.warning(f"Truy vấn DNS gốc ({host}) thất bại: {e}")
                continue
            if host != first:
                logger.info(f"DNS gốc {first} không trả lời → dùng {host}")
                self.upstream_host = host
                self._fallback_until = time.monotonic() + UPSTREAM_FALLBACK_SECONDS
            if answer.header.tc:  # câu trả lời dài quá một gói UDP: hỏi lại bằng TCP
                try:
                    return self._ask_tcp(request, host)
                except Exception as e:
                    logger.debug(f"DNS gốc ({host}) không trả lời qua TCP: {e}")
            return answer
        return None

    def _ask_udp(self, request, host: str):
        """Hỏi qua UDP; gói sai mã giao dịch / sai tên miền (trả lời giả) thì bỏ, chờ tiếp."""
        deadline = time.monotonic() + UPSTREAM_TIMEOUT_SECONDS
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect((host, self.upstream_port))  # chỉ nhận gói từ địa chỉ này
            sock.send(request.pack())
            while True:
                left = deadline - time.monotonic()
                if left <= 0:
                    raise TimeoutError("hết giờ chờ")
                sock.settimeout(left)
                data = sock.recv(65535)
                try:
                    answer = DNSRecord.parse(data)
                except Exception:
                    continue
                if answers_question(answer, request):
                    return answer

    def _ask_tcp(self, request, host: str):
        """DNS qua TCP: 2 byte độ dài rồi tới nội dung (RFC 1035 mục 4.2.2)."""
        data = request.pack()
        with socket.create_connection((host, self.upstream_port), timeout=UPSTREAM_TIMEOUT_SECONDS) as sock:
            sock.sendall(len(data).to_bytes(2, "big") + data)
            with sock.makefile("rb") as f:
                answer = DNSRecord.parse(f.read(int.from_bytes(f.read(2), "big")))
        if not answers_question(answer, request):
            raise ValueError("trả lời không khớp câu hỏi")
        return answer


class DNSProxy:
    def __init__(self, event_queue, on_block: Optional[Callable[[str, str], None]] = None):
        if not DNSRecord or not DNSServer:
            raise ImportError("Cần cài 'dnslib' để chạy DNS proxy: pip install dnslib")
        from agent.conn_reset import enforce_async, relax_async

        self.resolver = FilteringResolver(
            event_queue,
            upstream_host=resolve_upstream_host(),
            on_block=on_block,
            # mỗi lần cắt lại hỏi lại luật: đã mở khóa / bỏ chặn thì thôi
            on_stale=lambda domains, ips: enforce_async(
                domains, ips, still_blocked=self.resolver._is_blocked
            ),
            on_relaxed=relax_async,
        )
        self.servers: list = []
        self.block_page = None
        logger.info(f"DNS gốc của mạng: {self.resolver.upstream_host}")

    def update_policy(self, *args, **kwargs):
        self.resolver.update_policy(*args, **kwargs)

    def set_locked(self, locked: bool, reason: str = ""):
        self.resolver.set_locked(locked, reason)

    def site_info(self, domain: str) -> dict:
        return self.resolver.site_info(domain)

    def set_server_host(self, host: Optional[str]):
        self.resolver.set_server_host(host)

    def start(self, port: int = DNS_PROXY_PORT):
        if self.servers:
            return
        listening = []
        for address in LISTEN_ADDRESSES:
            opened = set()
            for tcp in (False, True):
                proto = "TCP" if tcp else "UDP"
                where = f"[{address}]:{port}" if ":" in address else f"{address}:{port}"
                # IPv6 bị tắt trên máy thì chỉ cảnh báo: Windows vẫn hỏi 127.0.0.1
                report = logger.error if address == "127.0.0.1" else logger.warning
                try:
                    srv = DNSServer(self.resolver, port=port, address=address, tcp=tcp)
                    srv.start_thread()
                    self.servers.append(srv)
                    opened.add(proto)
                except PermissionError as e:
                    # Windows: WinError 10013 KHÔNG phải do thiếu quyền admin (Windows
                    # không giới hạn cổng < 1024) mà do cổng đang bị tiến trình khác
                    # giữ độc quyền hoặc nằm trong dải cổng bị hệ thống loại trừ.
                    report(
                        f"Không mở được DNS proxy ({proto}) tại {where}: "
                        f"cổng đang bị chương trình khác dùng hoặc bị hệ thống chặn ({e}). "
                        f"Kiểm tra: netstat -ano | findstr :{port}"
                    )
                except OSError as e:
                    report(f"Không mở được DNS proxy ({proto}) tại {where}: {e}")
            if opened:
                listening.append(address)
            if address == "127.0.0.1" and "UDP" not in opened:
                # Windows hỏi 127.0.0.1 qua UDP trước: thiếu cổng này thì chương trình đang giữ
                # cổng trả lời thay → coi như chưa chạy (agent thử lại mỗi phút)
                self.stop()
                return
        if self.servers:
            logger.info(f"DNS proxy chạy tại {', '.join(listening)} cổng {port}")
            self._start_block_page()

    def _start_block_page(self):
        try:
            from agent.block_page import BLOCK_PAGE_HOST, BlockPageServer

            self.block_page = BlockPageServer(self.resolver.explain)
            if self.block_page.start():
                self.resolver.block_ip = BLOCK_PAGE_HOST
        except Exception as e:
            logger.debug(f"Trang chặn không khả dụng: {e}")

    def stop(self):
        for srv in self.servers:
            try:
                srv.stop()
            except Exception:
                pass
        self.servers = []
        if self.block_page:
            self.block_page.stop()
            self.block_page = None
        self.resolver.block_ip = "0.0.0.0"
