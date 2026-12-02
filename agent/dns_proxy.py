"""DNS proxy cục bộ — lọc web theo tên miền (spec F2).

Thứ tự quyết định cho mỗi truy vấn:
1. `use-application-dns.net` (canary của Firefox) → NXDOMAIN: Firefox tự tắt DoH
2. Danh sách miễn chặn (NT6: 111, .gov.vn, .edu.vn, ...) → cho phép
3. allowed_domains của phụ huynh → cho phép
4. Điểm cuối DNS-over-HTTPS phổ biến → chặn (để trình duyệt quay về DNS hệ
   thống, không vượt qua bộ lọc)
5. Máy đang khóa → chặn mọi thứ ngoài miễn chặn
6. blocked_domains (khớp tên miền + tên miền con) → chặn
7. Nhóm nội dung bị chặn (shared/classification.py) → chặn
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
60 giây (trình duyệt không nhớ IP lâu); proxy nhớ IP vừa phân giải (chỉ trong
RAM, 15 phút) — khi luật chặn thêm tên miền hoặc máy bị khóa, xóa bộ đệm DNS
và cắt kết nối đang mở tới các IP đó (agent/conn_reset.py).

Nhật ký (NT2): chỉ tên miền ĐĂNG KÝ (eTLD+1) qua sự kiện domain_query
(khử trùng 10 phút) / blocked_domain; không URL, không nội dung.

Cần cấu hình DNS của card mạng về 127.0.0.1 (scripts/set_dns.bat).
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
from shared.allowlist import is_domain_allowed
from shared.classification import (
    CATEGORY_LABELS_VI,
    DOH_CANARY_DOMAIN,
    classify_domain,
    is_doh_endpoint,
)
from shared.constants import DNS_PROXY_PORT, DNS_UPSTREAM_HOST, DNS_UPSTREAM_PORT
from shared.domains import domain_matches, normalize_domain

logger = logging.getLogger("ogk.agent.dns_proxy")

ALLOW, BLOCK, NXDOMAIN, SAFESEARCH = "allow", "block", "nxdomain", "safesearch"

MAX_TTL = 60  # giây: trình duyệt hỏi lại DNS ít nhất mỗi phút → luật mới có hiệu lực nhanh
RECENT_SECONDS = 15 * 60
RECENT_MAX = 2000


def clamp_ttl(record, max_ttl: int = MAX_TTL):
    """Giới hạn TTL mọi bản ghi trả lời (sửa tại chỗ, trả lại chính record)."""
    for section in (record.rr, record.auth, record.ar):
        for rr in section:
            if rr.ttl > max_ttl:
                rr.ttl = max_ttl
    return record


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
    ):
        if BaseResolver:
            super().__init__()
        self.event_queue = event_queue
        # gọi khi luật mới chặn tên miền mà máy vừa phân giải (cắt kết nối đang mở)
        self.on_stale = on_stale
        self._recent: Dict[str, Tuple[Set[str], float]] = {}
        self._recent_lock = threading.Lock()
        self.upstream_host = upstream_host or DNS_UPSTREAM_HOST
        self.upstream_port = upstream_port
        self.on_block = on_block
        self._blocked_domains: List[str] = []
        self._allowed_domains_extra: List[str] = []
        self._blocked_categories: set = set()
        self._safesearch = False
        self._is_locked = False
        self._lock_reason = ""
        self._rule_owner: Optional[str] = None
        self._rule_updated_at: Optional[str] = None
        self.block_ip = "0.0.0.0"  # 127.0.0.2 khi trang chặn đang chạy
        # Tên miền server OGK: KHÔNG BAO GIỜ chặn (kể cả lúc khóa máy / bố mẹ lỡ
        # chặn nhầm) — agent cần nó để gửi "xin mở khóa", nhận lệnh mở khóa
        self._server_host: Optional[str] = None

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
    ):
        self._blocked_domains = [normalize_domain(d) for d in (blocked_domains or []) if d]
        self._allowed_domains_extra = [normalize_domain(d) for d in (allowed_domains or []) if d]
        self._blocked_categories = set(blocked_categories or [])
        self._safesearch = bool(safesearch)
        self._rule_owner = updated_by
        self._rule_updated_at = updated_at
        self._enforce_now()
        logger.info(
            f"Luật web: chặn {len(self._blocked_domains)} tên miền, cho phép "
            f"{len(self._allowed_domains_extra)}, nhóm {sorted(self._blocked_categories)}, "
            f"SafeSearch={'bật' if self._safesearch else 'tắt'}"
        )

    def set_locked(self, locked: bool, reason: str = ""):
        was = self._is_locked
        self._is_locked = bool(locked)
        self._lock_reason = reason or ""
        if self._is_locked and not was:
            self._enforce_now()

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
        if is_domain_allowed(d):
            return safe, ""
        if any(domain_matches(d, a) for a in self._allowed_domains_extra):
            return safe, ""
        if is_doh_endpoint(d):
            return BLOCK, "Máy chủ DNS mã hóa (DoH) bị chặn để bộ lọc không bị vượt qua"
        if self._is_locked:
            return BLOCK, self._lock_reason or "Máy đang bị khóa — chỉ trang khẩn cấp/trường học được mở"
        if any(domain_matches(d, b) for b in self._blocked_domains):
            return BLOCK, f"Trang '{d}' nằm trong danh sách bố mẹ chặn"
        cat = classify_domain(d)
        if cat in self._blocked_categories:
            return BLOCK, f"Trang thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' mà bố mẹ chặn"
        if self._safesearch and safesearch_target(qname):
            return SAFESEARCH, ""
        return ALLOW, ""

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
                reply.add_answer(RR(request.q.qname, QTYPE.A, rdata=A(ip), ttl=60))
            elif qtype == QTYPE.AAAA and not page:
                reply.add_answer(RR(request.q.qname, QTYPE.AAAA, rdata=AAAA("::"), ttl=60))
            if qtype in (QTYPE.A, QTYPE.AAAA) and not is_doh_endpoint(qname):
                self._on_blocked(qname, reason)
            return reply

        if action == SAFESEARCH:
            target = safesearch_target(qname)
            reply.add_answer(RR(request.q.qname, QTYPE.CNAME, rdata=CNAME(target + "."), ttl=MAX_TTL))
            up = self._query_upstream(DNSRecord.question(target, QTYPE[qtype]))
            if up:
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
        return up

    def _record_query(self, qname: str, qtype):
        if self.event_queue is None or qtype not in (QTYPE.A, QTYPE.AAAA):
            return
        try:
            self.event_queue.domain_query(qname)
        except Exception:
            pass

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
            )
        except Exception as e:
            logger.debug(f"Không ghi được thông báo chặn: {e}")
        if self.on_block:
            try:
                self.on_block(qname, reason)
            except Exception:
                pass

    def _query_upstream(self, request):
        try:
            data = request.pack()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(3)
                sock.sendto(data, (self.upstream_host, self.upstream_port))
                response_data, _ = sock.recvfrom(4096)
            return DNSRecord.parse(response_data)
        except Exception as e:
            logger.warning(f"Truy vấn DNS gốc ({self.upstream_host}) thất bại: {e}")
            return None


class DNSProxy:
    def __init__(self, event_queue, on_block: Optional[Callable[[str, str], None]] = None):
        if not DNSRecord or not DNSServer:
            raise ImportError("Cần cài 'dnslib' để chạy DNS proxy: pip install dnslib")
        from agent.conn_reset import enforce_async

        self.resolver = FilteringResolver(
            event_queue, upstream_host=resolve_upstream_host(), on_block=on_block, on_stale=enforce_async
        )
        self.servers: list = []
        self.block_page = None
        logger.info(f"DNS gốc của mạng: {self.resolver.upstream_host}")

    def update_policy(self, *args, **kwargs):
        self.resolver.update_policy(*args, **kwargs)

    def set_locked(self, locked: bool, reason: str = ""):
        self.resolver.set_locked(locked, reason)

    def set_server_host(self, host: Optional[str]):
        self.resolver.set_server_host(host)

    def start(self, port: int = DNS_PROXY_PORT):
        if self.servers:
            return
        for tcp in (False, True):
            try:
                srv = DNSServer(self.resolver, port=port, address="127.0.0.1", tcp=tcp)
                srv.start_thread()
                self.servers.append(srv)
            except PermissionError as e:
                # Windows: WinError 10013 KHÔNG phải do thiếu quyền admin (Windows
                # không giới hạn cổng < 1024) mà do cổng đang bị tiến trình khác
                # giữ độc quyền hoặc nằm trong dải cổng bị hệ thống loại trừ.
                logger.error(
                    f"Không mở được DNS proxy ({'TCP' if tcp else 'UDP'}) tại 127.0.0.1:{port}: "
                    f"cổng đang bị chương trình khác dùng hoặc bị hệ thống chặn ({e}). "
                    f"Kiểm tra: netstat -ano | findstr :{port}"
                )
                continue
            except OSError as e:
                logger.error(f"Không mở được DNS proxy ({'TCP' if tcp else 'UDP'}): {e}")
        if self.servers:
            logger.info(f"DNS proxy chạy tại 127.0.0.1:{port}")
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
