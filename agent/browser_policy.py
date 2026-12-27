"""Chính sách trình duyệt Edge/Chrome để bộ lọc web không bị lọt (spec F2).

- ``QuicAllowed = 0``: tắt QUIC (HTTP/3 chạy trên UDP). Kết nối QUIC không
  cắt được như TCP (agent/conn_reset.py), nên tab đang mở (vd YouTube) có thể
  chạy tiếp dù tên miền vừa bị chặn. Tắt QUIC → trình duyệt dùng TCP, cắt được.
- ``DnsOverHttpsMode = "off"``: tắt "DNS bảo mật" (DoH) — nếu bật, trình duyệt
  hỏi DNS thẳng tới máy chủ bên ngoài, đi vòng qua bộ lọc DNS của agent.
  (Firefox tự tắt DoH nhờ tên miền canary — xem agent/dns_proxy.py.)
- ``BuiltInDnsClientEnabled = 1``: trình duyệt dùng bộ phân giải DNS riêng (vẫn
  hỏi DNS hệ thống = proxy của agent) nên làm theo TTL 15 giây của proxy; bộ
  phân giải của Windows thì trình duyệt tự nhớ IP 60 giây → chặn/bỏ chặn chậm.

Ghi vào ``HKLM\\SOFTWARE\\Policies\\…`` (máy). Hệ quả cho người dùng: Edge/Chrome
hiện dòng "do tổ chức của bạn quản lý" (minh bạch với trẻ, NT1) và cần khởi
động lại trình duyệt một lần để nhận chính sách.

Chỉ chạy ở bản cài (service SYSTEM) — chạy dev/test thì không đụng registry.
Giá trị cũ được lưu vào ``browser_policy.json`` (thư mục dữ liệu, chỉ
SYSTEM/Administrators ghi) để khi dừng/gỡ cài đặt trả lại ĐÚNG như trước.
"""

import json
import logging
import os
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

logger = logging.getLogger("ogk.agent.browser_policy")

TARGET_KEYS = (
    r"SOFTWARE\Policies\Microsoft\Edge",
    r"SOFTWARE\Policies\Google\Chrome",
)
# (tên giá trị, kiểu, giá trị OGK đặt)
VALUES = (
    ("QuicAllowed", "dword", 0),
    ("DnsOverHttpsMode", "sz", "off"),
    ("BuiltInDnsClientEnabled", "dword", 1),
)
STATE_FILE = "browser_policy.json"

Value = Optional[Tuple[str, object]]  # (kiểu, giá trị) hoặc None nếu chưa có
Reader = Callable[[str, str], Value]


# ==========================================
# Hàm thuần (test được, không đụng registry)
# ==========================================
def _id(key: str, name: str) -> str:
    return f"{key}\\{name}"


def plan_apply(read: Reader, saved: Dict[str, object]) -> List[Tuple[str, str, str, object]]:
    """Các giá trị cần ghi; cập nhật `saved` = giá trị CŨ (lần đầu OGK đổi nó)."""
    writes = []
    for key in TARGET_KEYS:
        for name, typ, val in VALUES:
            cur = read(key, name)
            if cur is not None and tuple(cur) == (typ, val):
                continue
            ident = _id(key, name)
            if ident not in saved:
                saved[ident] = list(cur) if cur is not None else None
            writes.append((key, name, typ, val))
    return writes


def plan_remove(read: Reader, saved: Dict[str, object]) -> List[tuple]:
    """Trả lại giá trị cũ cho những gì OGK đã đổi. Bỏ qua giá trị đã bị người
    quản trị đổi sang thứ khác sau đó (không ghi đè quyết định của họ)."""
    ours = {_id(k, n): (t, v) for k in TARGET_KEYS for n, t, v in VALUES}
    actions = []
    for ident, prev in saved.items():
        if ident not in ours:
            continue
        key, name = ident.rsplit("\\", 1)
        cur = read(key, name)
        if cur is None or tuple(cur) != ours[ident]:
            continue
        if prev is None:
            actions.append(("delete", key, name))
        else:
            actions.append(("set", key, name, prev[0], prev[1]))
    return actions


def run_restore(
    read: Reader, saved: Dict[str, object], do_set: Callable, do_delete: Callable
) -> Tuple[int, Dict[str, object]]:
    """Thực hiện `plan_remove`. Trả (số giá trị đã trả lại, các mục CHƯA trả được).

    Mục lỗi được giữ nguyên giá trị cũ trong kết quả để lưu lại và thử tiếp ở lần
    dừng service / gỡ cài sau — không được quên giá trị gốc của người dùng.
    """
    done = 0
    failed: Dict[str, object] = {}
    for a in plan_remove(read, saved):
        ident = _id(a[1], a[2])
        try:
            if a[0] == "delete":
                do_delete(a[1], a[2])
            else:
                do_set(a[1], a[2], a[3], a[4])
            done += 1
        except OSError as e:
            logger.warning(f"Không trả được chính sách {ident}: {e}")
            failed[ident] = saved[ident]
    return done, failed


# ==========================================
# Registry thật (chỉ Windows)
# ==========================================
def _reg_read(key: str, name: str) -> Value:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_READ | winreg.KEY_WOW64_64KEY) as k:
            val, typ = winreg.QueryValueEx(k, name)
    except OSError:
        return None
    if typ == winreg.REG_DWORD:
        return ("dword", int(val))
    if typ in (winreg.REG_SZ, winreg.REG_EXPAND_SZ):
        return ("sz", str(val))
    return ("other", val)


def _reg_set(key: str, name: str, typ: str, val) -> None:
    import winreg

    reg_type = winreg.REG_DWORD if typ == "dword" else winreg.REG_SZ
    with winreg.CreateKeyEx(
        winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
    ) as k:
        winreg.SetValueEx(k, name, 0, reg_type, val)


def _reg_delete(key: str, name: str) -> None:
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, key, 0, winreg.KEY_SET_VALUE | winreg.KEY_WOW64_64KEY
        ) as k:
            winreg.DeleteValue(k, name)
    except FileNotFoundError:
        pass


def _enabled() -> bool:
    from agent.paths import is_frozen

    return os.name == "nt" and is_frozen()


def _state_path() -> Path:
    from agent.config import data_dir

    return data_dir() / STATE_FILE


def _load(path: Path) -> Dict[str, object]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def apply() -> int:
    """Bật chính sách (gọi lặp lại được). Trả số giá trị vừa ghi."""
    if not _enabled():
        return 0
    path = _state_path()
    saved = _load(path)
    writes = plan_apply(_reg_read, saved)
    if not writes:
        return 0
    path.write_text(json.dumps(saved, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, name, typ, val in writes:
        _reg_set(key, name, typ, val)
    logger.info("Đã tắt QUIC và DNS-over-HTTPS trong Edge/Chrome (cần mở lại trình duyệt một lần)")
    return len(writes)


def remove() -> int:
    """Trả lại như trước khi cài (dừng service / gỡ cài đặt)."""
    if not _enabled():
        return 0
    path = _state_path()
    saved = _load(path)
    done, failed = run_restore(_reg_read, saved, _reg_set, _reg_delete)
    if failed:
        # Giữ lại giá trị gốc của các mục lỗi: lần dừng/gỡ sau thử tiếp
        # (apply() khi service chạy lại cũng không ghi đè vì mục đã có trong tệp)
        try:
            path.write_text(json.dumps(failed, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError as e:
            logger.error(f"Không lưu được trạng thái chính sách trình duyệt: {e}")
        logger.error(f"Còn {len(failed)} chính sách trình duyệt chưa trả lại được: {sorted(failed)}")
    else:
        try:
            path.unlink()
        except OSError:
            pass
    if done:
        logger.info("Đã trả chính sách Edge/Chrome về như trước")
    return done


def pending_restore() -> List[str]:
    """Các chính sách trình duyệt OGK đã đổi mà chưa trả lại được (cho bộ gỡ báo)."""
    if not _enabled():
        return []
    return sorted(_load(_state_path()))
