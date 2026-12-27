"""Spec F5 — Đặc quyền cục bộ: tài khoản của trẻ KHÔNG thuộc nhóm Administrators.

Agent không tự đổi quyền tài khoản (việc của phụ huynh), nhưng kiểm tra định
kỳ: tài khoản đang đăng nhập (chủ tiến trình explorer.exe) mà nằm trong nhóm
Administrators (SID S-1-5-32-544) thì báo phụ huynh — với quyền admin, trẻ
có thể dừng service, sửa ACL, đổi DNS, gỡ phần mềm.
"""

import logging
import os
import subprocess
from typing import List, Set

logger = logging.getLogger("ogk.agent.privileges")

ADMINS_SID = "S-1-5-32-544"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _run(cmd: List[str]) -> str:
    r = subprocess.run(cmd, capture_output=True, timeout=30, creationflags=_NO_WINDOW)
    for enc in ("utf-8", "mbcs" if os.name == "nt" else "latin-1"):
        try:
            return r.stdout.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return r.stdout.decode("latin-1", errors="replace")


def _short(name: str) -> str:
    return (name or "").strip().split("\\")[-1].lower()


def interactive_users() -> Set[str]:
    """Tài khoản đang đăng nhập (chủ explorer.exe), dạng 'MÁY\\tên'."""
    try:
        import psutil
    except ImportError:
        return set()
    out = set()
    for p in psutil.process_iter(["name"]):
        try:
            if (p.info["name"] or "").lower() == "explorer.exe":
                out.add(p.username())
        except Exception:
            continue
    return out


def admin_members() -> Set[str]:
    """Thành viên nhóm Administrators (theo SID — không phụ thuộc ngôn ngữ Windows)."""
    if os.name != "nt":
        return set()
    ps = (
        # không có dòng này thì tên có dấu ra sai ("Thắng" → "Th?ng") và không khớp tài khoản nào
        "[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "$g=(New-Object System.Security.Principal.SecurityIdentifier('%s'))"
        ".Translate([System.Security.Principal.NTAccount]).Value.Split('\\')[-1];"
        "try { Get-LocalGroupMember -SID '%s' -ErrorAction Stop | %% { $_.Name } }"
        ' catch { net localgroup "$g" }' % (ADMINS_SID, ADMINS_SID)
    )
    try:
        text = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps])
    except Exception as e:
        logger.debug(f"Không đọc được nhóm Administrators: {e}")
        return set()
    names = set()
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("-") or line.endswith(".") or " " in line and "\\" not in line:
            continue
        names.add(line)
    return names


def logged_on_admins() -> List[str]:
    """Tài khoản đang đăng nhập mà thuộc nhóm Administrators."""
    users = interactive_users()
    if not users:
        return []
    admins = {_short(n) for n in admin_members()}
    if not admins:  # nhóm này luôn có ít nhất tài khoản Administrator → chưa đọc được
        raise RuntimeError("không đọc được nhóm Administrators")
    return sorted(u for u in users if _short(u) in admins)
