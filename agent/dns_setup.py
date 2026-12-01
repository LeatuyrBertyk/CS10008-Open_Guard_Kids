"""Tự bật / tắt lọc DNS ở chế độ service (thay scripts/set_dns.bat cho bản cài).

Bật: mọi card mạng đang kết nối dùng DNS = 127.0.0.1 (DNS proxy của agent).
Trước khi đổi, lưu DNS gốc của từng card vào ``dns_backup.json`` (thư mục
dữ liệu — chỉ SYSTEM/Administrators ghi được) để trả lại đúng như cũ.

Tắt (service dừng — kể cả khi tự dừng vì không có khay, bị gỡ khỏi tài khoản
phụ huynh, hoặc gỡ cài đặt): trả DNS gốc, để máy không bị mất mạng.

DNS gốc (upstream) mà proxy chuyển truy vấn tới = DNS tĩnh cũ của card, nếu
không có thì DNS do DHCP của mạng hiện tại cấp. Áp lại mỗi phút nên đổi mạng
(Wi-Fi nhà → Wi-Fi trường) vẫn đúng. Không bao giờ chuyển tới dịch vụ DNS bên
thứ ba (danh mục cấm #3).

Mọi lệnh PowerShell được dựng bằng hàm thuần (test được); chỉ ``_run_ps`` chạy thật.
"""

import ipaddress
import json
import logging
import os
import re
import subprocess
import threading
from pathlib import Path
from typing import Callable, Dict, List, Optional

logger = logging.getLogger("ogk.agent.dns_setup")

FILTER_SERVERS = ("127.0.0.1", "::1")
BACKUP_FILE = "dns_backup.json"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# Liệt kê card đang Up: chỉ số, tên, DNS IPv4 đang dùng, DNS tĩnh (NameServer)
# và DNS do DHCP cấp (DhcpNameServer) trong registry.
QUERY_SCRIPT = (
    "[Console]::OutputEncoding=[Text.Encoding]::UTF8; $ErrorActionPreference='SilentlyContinue'; "
    "$base='HKLM:\\SYSTEM\\CurrentControlSet\\Services\\Tcpip\\Parameters\\Interfaces\\'; "
    "$r=@(Get-NetAdapter | Where-Object { $_.Status -eq 'Up' } | ForEach-Object { "
    "$a=$_; $reg=Get-ItemProperty ($base + $a.InterfaceGuid); "
    "[pscustomobject]@{ index=[int]$a.ifIndex; name=[string]$a.Name; "
    "servers=@((Get-DnsClientServerAddress -InterfaceIndex $a.ifIndex -AddressFamily IPv4).ServerAddresses "
    "| ForEach-Object { [string]$_ }); "
    "static=[string]$reg.NameServer; dhcp=[string]$reg.DhcpNameServer } }); "
    "ConvertTo-Json -InputObject $r -Compress -Depth 3"
)


# ==========================================
# Hàm thuần
# ==========================================
def split_servers(value) -> List[str]:
    """'1.1.1.1,8.8.8.8' / '1.1.1.1 8.8.8.8' / list → danh sách IP hợp lệ."""
    items = value if isinstance(value, list) else re.split(r"[\s,;]+", str(value or ""))
    out = []
    for s in items:
        s = str(s).strip()
        try:
            ipaddress.ip_address(s)
        except ValueError:
            continue
        if s not in out:
            out.append(s)
    return out


def is_loopback(ip: str) -> bool:
    try:
        return ipaddress.ip_address(ip).is_loopback
    except ValueError:
        return False


def parse_adapters(text: str) -> List[dict]:
    """Kết quả QUERY_SCRIPT → [{index, name, servers, static, dhcp}]."""
    text = (text or "").strip()
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        logger.warning(f"Không đọc được danh sách card mạng: {text[:200]}")
        return []
    if isinstance(data, dict):
        data = [data]
    out = []
    for a in data or []:
        try:
            out.append(
                {
                    "index": int(a.get("index")),
                    "name": str(a.get("name") or ""),
                    "servers": split_servers(a.get("servers") or []),
                    "static": split_servers(a.get("static")),
                    "dhcp": split_servers(a.get("dhcp")),
                }
            )
        except (TypeError, ValueError):
            continue
    return out


def is_filtered(adapter: dict) -> bool:
    servers = adapter.get("static") or adapter.get("servers") or []
    return bool(servers) and servers[0] == FILTER_SERVERS[0]


def original_static(adapter: dict) -> List[str]:
    """DNS tĩnh gốc cần lưu (rỗng = card dùng DHCP). Bỏ địa chỉ loopback — nếu
    card đang trỏ 127.0.0.1 (agent trước bị tắt đột ngột) thì coi như DHCP."""
    return [s for s in adapter.get("static") or [] if not is_loopback(s)]


def pick_upstream(adapters: List[dict], backup: Dict[str, dict]) -> Optional[str]:
    """DNS gốc cho proxy: DNS tĩnh cũ (đã lưu) → DNS của DHCP → DNS tĩnh khác loopback."""
    for a in adapters:
        saved = (backup.get(a["name"]) or {}).get("static") or []
        for s in saved + a.get("dhcp", []) + original_static(a):
            if not is_loopback(s) and ":" not in s:
                return s
    return None


def _ps_list(items) -> str:
    return "(" + ",".join(f"'{ipaddress.ip_address(s)}'" for s in items) + ")"


def build_set_script(indices: List[int]) -> str:
    """Đặt DNS = 127.0.0.1, ::1 cho các card (chỉ số nguyên — không chèn được lệnh)."""
    servers = _ps_list(FILTER_SERVERS)
    parts = [
        f"Set-DnsClientServerAddress -InterfaceIndex {int(i)} -ServerAddresses {servers}" for i in indices
    ]
    return "; ".join(parts + ["Clear-DnsClientCache"]) if parts else ""


def build_restore_script(entries: List[tuple]) -> str:
    """entries: [(chỉ số card, [DNS tĩnh] hoặc [] = DHCP)]."""
    parts = []
    for index, servers in entries:
        servers = [s for s in split_servers(servers) if not is_loopback(s)]
        if servers:
            parts.append(
                f"Set-DnsClientServerAddress -InterfaceIndex {int(index)} -ServerAddresses {_ps_list(servers)}"
            )
        else:
            parts.append(f"Set-DnsClientServerAddress -InterfaceIndex {int(index)} -ResetServerAddresses")
    return "; ".join(parts + ["Clear-DnsClientCache"]) if parts else ""


# ==========================================
# Chạy thật
# ==========================================
def _run_ps(script: str) -> str:
    r = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True,
        timeout=90,
        creationflags=_NO_WINDOW,
    )
    if r.returncode != 0 and r.stderr:
        logger.warning(f"PowerShell báo lỗi: {r.stderr.decode('utf-8', 'replace')[:300]}")
    return r.stdout.decode("utf-8", "replace")


def _default_backup_path() -> Path:
    from agent.config import data_dir

    return data_dir() / BACKUP_FILE


class DnsManager:
    def __init__(self, backup_path: Optional[Path] = None, runner: Callable[[str], str] = _run_ps):
        self.backup_path = Path(backup_path) if backup_path else _default_backup_path()
        self.run = runner
        self._lock = threading.Lock()

    # ---------- bản lưu DNS gốc ----------
    def load_backup(self) -> Dict[str, dict]:
        try:
            data = json.loads(self.backup_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    def _save_backup(self, backup: Dict[str, dict]):
        tmp = self.backup_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(backup, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, self.backup_path)

    def adapters(self) -> List[dict]:
        return parse_adapters(self.run(QUERY_SCRIPT))

    # ---------- bật / tắt ----------
    def apply(self) -> Optional[str]:
        """Đặt 127.0.0.1 cho card đang Up chưa được lọc. Trả DNS gốc cho proxy."""
        with self._lock:
            adapters = self.adapters()
            backup = self.load_backup()
            changed = False
            for a in adapters:
                if a["name"] not in backup:
                    backup[a["name"]] = {"index": a["index"], "static": original_static(a)}
                    changed = True
                elif backup[a["name"]].get("index") != a["index"]:
                    backup[a["name"]]["index"] = a["index"]
                    changed = True
            if changed:
                self._save_backup(backup)
            todo = [a for a in adapters if not is_filtered(a)]
            script = build_set_script([a["index"] for a in todo])
            if script:
                self.run(script)
                logger.info("Đã bật lọc DNS (127.0.0.1) cho: " + ", ".join(a["name"] for a in todo))
            return pick_upstream(adapters, backup)

    def restore(self) -> bool:
        """Trả DNS gốc cho mọi card đã đổi. True nếu có việc phải làm."""
        with self._lock:
            backup = self.load_backup()
            entries, seen = [], set()
            for a in self.adapters():
                if a["name"] in backup:
                    entries.append((a["index"], backup[a["name"]].get("static") or []))
                    seen.add(a["name"])
                elif is_filtered(a):  # card trỏ 127.0.0.1 nhưng không có bản lưu → về DHCP
                    entries.append((a["index"], []))
            for name, b in backup.items():  # card đang tắt: thử theo chỉ số đã lưu
                if name not in seen and b.get("index") is not None:
                    entries.append((b["index"], b.get("static") or []))
            script = build_restore_script(entries)
            if script:
                self.run(script)
                logger.info(f"Đã trả DNS gốc cho {len(entries)} card mạng")
            try:
                self.backup_path.unlink()
            except OSError:
                pass
            return bool(script)

    def restore_if_needed(self) -> bool:
        """Dọn trạng thái sót (agent trước bị tắt đột ngột khi DNS còn trỏ 127.0.0.1)."""
        if self.backup_path.exists():
            return self.restore()
        return False
