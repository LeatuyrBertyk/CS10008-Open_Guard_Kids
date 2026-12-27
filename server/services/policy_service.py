"""Service xử lý logic về Policy (luật áp dụng cho thiết bị)."""

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, Optional, Tuple

from sqlalchemy.orm import Session

from server.db.models import Child, Device, Policy
from server.db.models import Request as RequestModel
from shared.classification import CATEGORIES, CATEGORY_LABELS_VI, default_blocked_categories
from shared.constants import REQUEST_APPROVED
from shared.domains import clean_domain
from shared.policy_integrity import sign_policy
from shared.schedule import DAYS, SLOTS_PER_DAY, compact_schedule, normalize_schedule

# Các trường policy mà phụ huynh được sửa (dùng cho update + audit cũ/mới)
EDITABLE_FIELDS = (
    "max_minutes_per_day",
    "weekend_max_minutes_per_day",
    "blocked_apps",
    "blocked_app_hashes",
    "blocked_domains",
    "allowed_domains",
    "domain_categories",
    "school_url",
    "schedule",
    "bedtime_start",
    "bedtime_end",
    "blocked_categories",
    "safesearch_enabled",
    "app_allowlist_mode",
    "allowed_apps",
    "allowed_app_hashes",
    "category_budgets",
    "quota_exempt_categories",
    "app_budgets",
)


def get_policy_by_device(db: Session, device_id: int) -> Optional[Policy]:
    """Lấy policy hiện tại của 1 device."""
    return db.query(Policy).filter(Policy.device_id == device_id).first()


def local_utc_offset(now_utc: Optional[datetime] = None) -> timedelta:
    """Độ lệch giờ địa phương so với UTC (Việt Nam: +7h).

    Biến môi trường OGK_TZ_OFFSET_MINUTES (vd 420) nếu đặt; mặc định lấy
    múi giờ của máy chạy server (server đặt trong LAN của gia đình, cùng
    múi giờ với máy trẻ)."""
    env = os.environ.get("OGK_TZ_OFFSET_MINUTES", "").strip()
    if env:
        try:
            return timedelta(minutes=int(env))
        except ValueError:
            pass
    now_utc = now_utc or datetime.utcnow()
    try:
        return now_utc.replace(tzinfo=timezone.utc).astimezone().utcoffset() or timedelta(0)
    except (OverflowError, OSError, ValueError):
        return timedelta(0)


def today_granted_minutes(db: Session, device_id: int, now: Optional[datetime] = None) -> int:
    """Tổng số phút được phụ huynh cộng thêm CHO HÔM NAY.

    Ngữ nghĩa grant (quyết định của nhóm, audit #13): 'xin thêm giờ' là
    one-time — chỉ hiệu lực trong ngày được duyệt, tự revert khi sang ngày
    mới (không tăng vĩnh viễn max_minutes_per_day).

    "Hôm nay" tính theo NGÀY ĐỊA PHƯƠNG (nửa đêm giờ Việt Nam), khớp với
    bộ đếm của agent — không theo ngày UTC (nếu không, ở UTC+7 phút cộng
    thêm hết hạn lúc 7h sáng thay vì nửa đêm).

    now: thời điểm UTC (naive), mặc định utcnow(). responded_at lưu UTC.
    """
    return _today_grants(db, device_id, now)[0]


def request_app(context) -> Optional[str]:
    """Tên ứng dụng (chuẩn hóa) của yêu cầu 'xin thêm giờ cho RIÊNG ứng dụng X'."""
    if not isinstance(context, dict) or not context.get("app"):
        return None
    names = _app_list([context.get("app")])
    return names[0] if names else None


def request_category(context) -> Optional[str]:
    """Nhóm của yêu cầu 'xin thêm giờ cho nhóm Y' (nhóm ứng dụng đã hết giờ hôm nay)."""
    if not isinstance(context, dict) or request_app(context):
        return None
    cat = context.get("category")
    return cat if cat in CATEGORIES else None


def grant_target(context) -> str:
    """Số phút xin thêm dành riêng cho gì, để hiện cho bố mẹ và con: "notepad",
    "nhóm Giáo dục", hoặc "" khi là giờ dùng máy cả ngày."""
    cat = request_category(context)
    return request_app(context) or (f"nhóm {CATEGORY_LABELS_VI[cat]}" if cat else "")


def _today_grants(
    db: Session, device_id: int, now: Optional[datetime] = None
) -> Tuple[int, Dict[str, int], Dict[str, int]]:
    """Phút bố mẹ cộng thêm hôm nay: (cả ngày, theo từng ứng dụng, theo từng nhóm)."""
    now = now or datetime.utcnow()
    offset = local_utc_offset(now)
    local_midnight = (now + offset).replace(hour=0, minute=0, second=0, microsecond=0)
    day_start = local_midnight - offset  # nửa đêm địa phương, quy về UTC
    rows = (
        db.query(RequestModel.grant_minutes, RequestModel.context)
        .filter(
            RequestModel.device_id == device_id,
            RequestModel.status == REQUEST_APPROVED,
            RequestModel.request_type.in_(("extra_time", "task_done")),
            RequestModel.grant_minutes > 0,
            RequestModel.responded_at >= day_start,
            RequestModel.responded_at < day_start + timedelta(days=1),
        )
        .all()
    )
    total, per_app, per_category = 0, {}, {}
    for minutes, context in rows:
        app, cat = request_app(context), request_category(context)
        if app:
            per_app[app] = per_app.get(app, 0) + int(minutes or 0)
        elif cat:
            per_category[cat] = per_category.get(cat, 0) + int(minutes or 0)
        else:
            total += int(minutes or 0)
    return total, per_app, per_category


def effective_policy_dict(db: Session, policy: Policy) -> dict:
    """Luật gửi cho agent kèm phút bố mẹ cộng thêm HÔM NAY (cả ngày, từng ứng dụng, từng nhóm)."""
    now = datetime.utcnow()  # cùng một mốc cho số phút và ngày hiệu lực (đúng cả lúc nửa đêm)
    extra, per_app, per_category = _today_grants(db, policy.device_id, now)
    return policy_to_dict(
        policy,
        extra_minutes=extra,
        app_extra_minutes=per_app,
        category_extra_minutes=per_category,
        granted_date=(now + local_utc_offset(now)).date().isoformat(),
    )


def _child_age(db: Session, device_id: int) -> Optional[int]:
    device = db.query(Device).filter(Device.id == device_id).first()
    if not device:
        return None
    child = db.query(Child).filter(Child.id == device.child_id).first()
    if not child or not child.birth_year:
        return None
    return datetime.utcnow().year - int(child.birth_year)


def create_default_policy(db: Session, device_id: int) -> Policy:
    """Tạo policy mặc định khi enroll máy mới.

    Mặc định cho trẻ 6–11 tuổi (spec F2): chặn nhóm mạng xã hội + không
    phù hợp lứa tuổi, SafeSearch bật; 120 phút ngày thường / 180 phút
    cuối tuần; lịch tuần cho phép cả ngày, giờ đi ngủ 21:30–06:00.
    """
    age = _child_age(db, device_id)
    policy = Policy(
        device_id=device_id,
        max_minutes_per_day=120,
        weekend_max_minutes_per_day=180,
        blocked_apps=[],
        blocked_app_hashes={},
        blocked_domains=[],
        allowed_domains=[],
        domain_categories={},
        schedule={},
        bedtime_start="21:30" if (age is None or age <= 11) else "22:00",
        bedtime_end="06:00",
        blocked_categories=default_blocked_categories(age),
        safesearch_enabled=True,
        app_allowlist_mode=False,
        allowed_apps=[],
        allowed_app_hashes={},
        category_budgets={},
        app_budgets={},
        quota_exempt_categories=["education"],  # học tập không trừ vào hạn mức tổng
    )
    db.add(policy)
    db.commit()
    db.refresh(policy)
    return policy


def snapshot(policy: Policy) -> dict:
    """Giá trị các trường có thể sửa (dùng cho audit 'giá trị cũ và mới')."""
    return {
        "max_minutes_per_day": policy.max_minutes_per_day,
        "weekend_max_minutes_per_day": policy.weekend_max_minutes_per_day,
        "blocked_apps": _app_list(policy.blocked_apps),
        "blocked_app_hashes": dict(policy.blocked_app_hashes or {}),
        "blocked_domains": list(policy.blocked_domains or []),
        "allowed_domains": list(policy.allowed_domains or []),
        "domain_categories": dict(policy.domain_categories or {}),
        "school_url": policy.school_url or None,
        "schedule": compact_schedule(policy.schedule or {}),
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "blocked_categories": list(policy.blocked_categories or []),
        "safesearch_enabled": True if policy.safesearch_enabled is None else bool(policy.safesearch_enabled),
        "app_allowlist_mode": bool(policy.app_allowlist_mode),
        "allowed_apps": _app_list(policy.allowed_apps),
        "allowed_app_hashes": dict(policy.allowed_app_hashes or {}),
        "category_budgets": dict(policy.category_budgets or {}),
        "quota_exempt_categories": list(policy.quota_exempt_categories or []),
        "app_budgets": {(_app_list([k]) or [k])[0]: v for k, v in (policy.app_budgets or {}).items()},
    }


def diff_snapshots(before: dict, after: dict) -> dict:
    """{field: {"old": ..., "new": ...}} cho các trường đã đổi (spec F4)."""
    return {k: {"old": before.get(k), "new": after.get(k)} for k in after if before.get(k) != after.get(k)}


def _clean_minutes(v) -> Optional[int]:
    if v is None or v == "":
        return None
    try:
        v = int(v)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("Hạn mức phải là số phút (0–1440)")
    if v < 0 or v > 1440:
        raise ValueError("Hạn mức phải trong khoảng 0–1440 phút")
    return v


def update_policy(
    db: Session,
    device_id: int,
    max_minutes_per_day: Optional[int] = None,
    blocked_apps: Optional[list] = None,
    blocked_app_hashes: Optional[dict] = None,
    blocked_domains: Optional[list] = None,
    allowed_domains: Optional[list] = None,
    schedule: Optional[dict] = None,
    bedtime_start: Optional[str] = None,
    bedtime_end: Optional[str] = None,
    user_id: Optional[int] = None,
    weekend_max_minutes_per_day=None,
    blocked_categories: Optional[list] = None,
    safesearch_enabled: Optional[bool] = None,
    clear_weekend: bool = False,
) -> Optional[Policy]:
    """Cập nhật policy. Chỉ update những trường được truyền vào (không None).

    Nội dung đổi => version +1 (spec F4: đánh số phiên bản). Agent so
    policy_version; lệch thì GET /policy.
    """
    policy, _changes = update_policy_with_diff(
        db,
        device_id,
        user_id=user_id,
        clear_weekend=clear_weekend,
        max_minutes_per_day=max_minutes_per_day,
        weekend_max_minutes_per_day=weekend_max_minutes_per_day,
        blocked_apps=blocked_apps,
        blocked_app_hashes=blocked_app_hashes,
        blocked_domains=blocked_domains,
        allowed_domains=allowed_domains,
        schedule=schedule,
        bedtime_start=bedtime_start,
        bedtime_end=bedtime_end,
        blocked_categories=blocked_categories,
        safesearch_enabled=safesearch_enabled,
    )
    return policy


_HEX64 = re.compile(r"^[0-9a-f]{64}$")


_HHMM = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?$")


_QUOTES = " \t\"'“”"
APP_NAME_MAX = 64


def _reject_domains_as_apps(raw) -> None:
    """Phụ huynh gõ nhầm tên miền vào ô ứng dụng → báo rõ, không lưu luật
    chặn "ứng dụng youtube.com" vô tác dụng (trang web vẫn mở được)."""
    from shared.domains import looks_like_domain

    wrong = [str(a).strip() for a in raw if looks_like_domain(str(a).strip(_QUOTES))]
    if wrong:
        raise ValueError(
            f"“{', '.join(wrong[:3])}” là tên miền (trang web), không phải ứng dụng — "
            "hãy nhập vào ô “Tên miền”. Ô ứng dụng nhận tên chương trình, vd steam.exe"
        )


def _app_name(raw) -> str:
    """Một tên ứng dụng ở dạng lưu: chữ thường, chỉ tên tệp (bố mẹ hay dán cả đường dẫn),
    bỏ đuôi .exe. Riêng tên trông như tên miền (Battle.net, paint.net) thì GIỮ đuôi .exe:
    bỏ đi thì lần lưu sau nó bị hiểu là trang web. Agent tự bỏ .exe khi so tên."""
    from shared.domains import looks_like_domain

    n = re.split(r"[\\/]", str(raw).strip(_QUOTES))[-1].strip(_QUOTES).lower()
    if n.endswith(".exe"):
        n = n[:-4]
    return n + ".exe" if looks_like_domain(n) else n


def _app_list(raw) -> list:
    """Chuẩn hóa tên ứng dụng (`_app_name`), bỏ trùng. Dùng cho CẢ hai ô (chặn / được
    phép) — G1 — và cho snapshot, nên luật cũ lưu "steam.exe" so với "steam" không bị
    tính là thay đổi."""
    return list(dict.fromkeys(n[:APP_NAME_MAX] for n in map(_app_name, raw or []) if n))


def _reject_unusable_app_names(raw) -> None:
    """Tên cắt cụt hoặc đường dẫn không có tên tệp không khớp chương trình nào: báo ngay,
    không lưu một luật không có tác dụng."""
    for a in raw:
        text, name = str(a).strip(_QUOTES), _app_name(a)
        if text and not name:
            raise ValueError(f"“{text[:60]}” chưa có tên chương trình — hãy ghi tên tệp, vd steam.exe")
        if len(name) > APP_NAME_MAX:
            raise ValueError(f"tên ứng dụng “{name[:30]}…” quá dài (tối đa {APP_NAME_MAX} ký tự)")


def _clean_app_names(raw) -> list:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("danh sách ứng dụng phải là mảng tên tiến trình")
    _reject_domains_as_apps(raw)
    _reject_unusable_app_names(raw)
    return _app_list(raw)


def _clean_domain_names(raw, saved=None) -> list:
    """Chuẩn hóa tên miền; dòng không phải tên miền ("youtube") → báo lỗi, không lưu một luật
    không chặn được gì. saved: luật đang lưu — dòng sai có từ bản cũ được giữ nguyên, để duyệt
    một yêu cầu của con không bị hỏng vì nó (trang Sửa luật vẫn nhắc bố mẹ sửa)."""
    if not isinstance(raw, (list, tuple)):  # chuỗi "youtube.com" sẽ bị tách thành từng chữ cái
        raise ValueError("danh sách tên miền phải là mảng")
    out, bad = [], []
    for d in (str(x).strip().lower() for x in raw):
        if not d:
            continue
        name = clean_domain(d) or (d if d in (saved or []) else "")
        if not name:
            bad.append(d)
        elif name not in out:
            out.append(name)
    if bad:
        raise ValueError(f"“{', '.join(bad[:3])}” không phải tên miền — hãy ghi đủ cả đuôi, vd youtube.com")
    return out


APP_BUDGETS_MAX = 50


def _clean_app_budgets(raw) -> dict:
    """{tên ứng dụng: phút/ngày 0–1440}, tối đa 50 mục. Tên chuẩn hóa như ô chặn/cho phép
    (chữ thường, bỏ .exe) để khớp bộ đếm của agent; để trống số phút = bỏ mục đó."""
    if not isinstance(raw, dict):
        raise ValueError("app_budgets phải là {tên ứng dụng: số phút}")
    _reject_domains_as_apps(list(raw))
    _reject_unusable_app_names(list(raw))
    out = {}
    for k, v in raw.items():
        names = _app_list([k])
        if not names:
            raise ValueError(f"tên ứng dụng không hợp lệ: {k!r}")
        if v is None or v == "":
            continue
        try:
            m = int(v)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"thời gian của ứng dụng {names[0]} phải là số phút")
        if m < 0 or m > 1440:
            raise ValueError(f"thời gian của ứng dụng {names[0]} phải trong khoảng 0–1440 phút")
        out[names[0]] = m
    if len(out) > APP_BUDGETS_MAX:
        raise ValueError(f"tối đa {APP_BUDGETS_MAX} ứng dụng có giới hạn riêng")
    return dict(sorted(out.items()))


def _clean_budgets(raw) -> dict:
    """{nhóm: phút/ngày 0–1440}. Nhóm phải thuộc 6 nhóm phân loại."""
    if not isinstance(raw, dict):
        raise ValueError("category_budgets phải là {nhóm: số phút}")
    out = {}
    for k, v in raw.items():
        if k not in CATEGORIES:
            raise ValueError(f"nhóm nội dung không tồn tại: {k} (hợp lệ: {', '.join(CATEGORIES)})")
        if v is None or v == "":
            continue  # bỏ ngân sách nhóm này
        try:
            m = int(v)
        except (TypeError, ValueError, OverflowError):
            raise ValueError(f"ngân sách nhóm {k} phải là số phút")
        if m < 0 or m > 1440:
            raise ValueError(f"ngân sách nhóm {k} phải trong khoảng 0–1440 phút")
        out[k] = m
    return out


def _clean_hashes(raw) -> dict:
    """{tên hiển thị: SHA-256 hex} (spec F2: chặn theo hash).

    Mã băm sai định dạng → ValueError (không bỏ qua ngầm: phụ huynh sẽ
    tưởng ứng dụng đã bị chặn trong khi luật không có tác dụng)."""
    if isinstance(raw, list):  # cho phép gửi danh sách hash trần
        raw = {str(h)[:12]: h for h in raw}
    if not isinstance(raw, dict):
        raise ValueError("blocked_app_hashes phải là {tên: sha256}")
    out, bad = {}, []
    for k, v in raw.items():
        h = str(v or "").strip().lower()
        if _HEX64.match(h):
            out[str(k).strip()[:64] or h[:12]] = h
        else:
            bad.append(str(k))
    if bad:
        raise ValueError(f"mã SHA-256 phải gồm đúng 64 ký tự hex (sai ở: {', '.join(bad[:5])})")
    return out


def _clean_bedtime(v, label: str) -> Optional[str]:
    """'HH:MM' (chấp nhận 'HH:MM:SS' từ trình duyệt) hoặc None = tắt."""
    if v is None or str(v).strip() == "":
        return None
    m = _HHMM.match(str(v).strip())
    if not m:
        raise ValueError(f"{label} phải có dạng HH:MM (00:00–23:59)")
    return f"{int(m.group(1)):02d}:{m.group(2)}"


def _clean_categories(raw) -> list:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("blocked_categories phải là danh sách")
    unknown = [str(c) for c in raw if c not in CATEGORIES]
    if unknown:
        raise ValueError(
            f"nhóm nội dung không tồn tại: {', '.join(unknown[:5])} (hợp lệ: {', '.join(CATEGORIES)})"
        )
    return list(dict.fromkeys(raw))  # bỏ trùng, giữ thứ tự


DOMAIN_CATEGORIES_MAX = 200


def _clean_domain_categories(raw) -> dict:
    """{tên miền: nhóm} bố mẹ tự xếp, tối đa 200 trang. Tên miền chuẩn hóa như ô "Chặn thêm"."""
    if not isinstance(raw, dict):
        raise ValueError("domain_categories phải là {tên miền: nhóm}")
    out = {}
    for name, cat in raw.items():
        domain = _clean_domain_names([name])
        if not domain:
            raise ValueError("có trang tự xếp nhóm bị trống tên miền")
        _clean_categories([cat])
        if out.get(domain[0], cat) != cat:  # www.a.com và a.com là một trang
            raise ValueError(f"trang {domain[0]} được xếp vào hai nhóm khác nhau")
        out[domain[0]] = cat
    if len(out) > DOMAIN_CATEGORIES_MAX:
        raise ValueError(f"tối đa {DOMAIN_CATEGORIES_MAX} trang tự xếp nhóm")
    return dict(sorted(out.items()))


def _clean_schedule(raw, current: dict) -> dict:
    """Lịch 7×48. Ngày nào được gửi phải hợp lệ; ngày KHÔNG gửi giữ nguyên
    giá trị cũ (gửi {} = bỏ toàn bộ lịch, mọi ô được dùng)."""
    if not isinstance(raw, dict):
        raise ValueError("schedule phải là {thứ: 48 ký tự 0/1}")
    if not raw:
        return {}
    unknown = [k for k in raw if k not in DAYS]
    if unknown:
        raise ValueError(
            f"thứ không hợp lệ trong lịch: {', '.join(map(str, unknown[:5]))} (hợp lệ: {', '.join(DAYS)})"
        )
    cleaned = normalize_schedule(raw)
    bad = [d for d in raw if raw[d] is not None and d not in cleaned]
    if bad:
        raise ValueError(f"lịch ngày {', '.join(bad)} phải gồm đúng {SLOTS_PER_DAY} ô 0/1")
    # gộp TRƯỚC rồi mới bỏ ngày toàn '1' (gửi một ngày toàn '1' = mở lại ngày đó)
    return compact_schedule({**normalize_schedule(current or {}), **cleaned})


def update_policy_with_diff(
    db: Session,
    device_id: int,
    user_id: Optional[int] = None,
    clear_weekend: bool = False,
    **fields,
) -> Tuple[Optional[Policy], dict]:
    """Như update_policy nhưng trả thêm diff {field: {old, new}} (spec F4)."""
    policy = get_policy_by_device(db, device_id)
    if not policy:
        return None, {}

    before = snapshot(policy)

    # Kiểm tra TOÀN BỘ dữ liệu trước khi ghi: sai một trường → ValueError
    # (router trả 400), luật cũ giữ nguyên. Không lặng lẽ bỏ qua giá trị sai
    # vì có thể vô tình gỡ bảo vệ (vd nhóm gõ sai → mất hết nhóm chặn).
    new = {}
    if fields.get("max_minutes_per_day") is not None:
        new["max_minutes_per_day"] = _clean_minutes(fields["max_minutes_per_day"])
    if fields.get("weekend_max_minutes_per_day") is not None:
        new["weekend_max_minutes_per_day"] = _clean_minutes(fields["weekend_max_minutes_per_day"])
    elif clear_weekend:
        new["weekend_max_minutes_per_day"] = None
    if fields.get("blocked_apps") is not None:
        new["blocked_apps"] = _clean_app_names(fields["blocked_apps"])
    if fields.get("blocked_app_hashes") is not None:
        new["blocked_app_hashes"] = _clean_hashes(fields["blocked_app_hashes"])
    if fields.get("blocked_domains") is not None:
        new["blocked_domains"] = _clean_domain_names(fields["blocked_domains"], policy.blocked_domains)
    if fields.get("allowed_domains") is not None:
        new["allowed_domains"] = _clean_domain_names(fields["allowed_domains"], policy.allowed_domains)
    if fields.get("domain_categories") is not None:
        new["domain_categories"] = _clean_domain_categories(fields["domain_categories"])
    if fields.get("school_url") is not None:
        from shared.domains import clean_school_url

        new["school_url"] = clean_school_url(fields["school_url"]) or None  # "" = xóa
    if fields.get("schedule") is not None:
        new["schedule"] = _clean_schedule(fields["schedule"], policy.schedule)
    if fields.get("bedtime_start") is not None:
        new["bedtime_start"] = _clean_bedtime(fields["bedtime_start"], "Giờ bắt đầu ngủ")
    if fields.get("bedtime_end") is not None:
        new["bedtime_end"] = _clean_bedtime(fields["bedtime_end"], "Giờ kết thúc ngủ")
    if fields.get("blocked_categories") is not None:
        new["blocked_categories"] = _clean_categories(fields["blocked_categories"])
    if fields.get("safesearch_enabled") is not None:
        new["safesearch_enabled"] = bool(fields["safesearch_enabled"])
    if fields.get("app_allowlist_mode") is not None:
        new["app_allowlist_mode"] = bool(fields["app_allowlist_mode"])
    if fields.get("allowed_apps") is not None:
        new["allowed_apps"] = _clean_app_names(fields["allowed_apps"])
    if fields.get("allowed_app_hashes") is not None:
        new["allowed_app_hashes"] = _clean_hashes(fields["allowed_app_hashes"])
    if fields.get("category_budgets") is not None:
        new["category_budgets"] = _clean_budgets(fields["category_budgets"])
    if fields.get("quota_exempt_categories") is not None:
        new["quota_exempt_categories"] = _clean_categories(fields["quota_exempt_categories"])
    if fields.get("app_budgets") is not None:
        new["app_budgets"] = _clean_app_budgets(fields["app_budgets"])

    bs = new.get("bedtime_start", policy.bedtime_start)
    be = new.get("bedtime_end", policy.bedtime_end)
    if bool(bs) != bool(be):
        raise ValueError("cần nhập cả giờ bắt đầu và giờ kết thúc giờ ngủ (hoặc để trống cả hai)")
    if bs and bs == be:
        raise ValueError("giờ bắt đầu và kết thúc giờ ngủ không được trùng nhau")

    for k, v in new.items():
        setattr(policy, k, v)

    after = snapshot(policy)
    changes = diff_snapshots(before, after)

    # Bump version khi nội dung thực sự đổi (spec F4)
    if changes:
        policy.version = int(getattr(policy, "version", 1) or 1) + 1

    policy.updated_at = datetime.utcnow()
    if user_id is not None:
        policy.updated_by_user_id = user_id

    db.commit()
    db.refresh(policy)
    return policy, changes


def policy_to_dict(
    policy: Policy,
    extra_minutes: int = 0,
    app_extra_minutes: Optional[Dict[str, int]] = None,
    granted_date: Optional[str] = None,
    category_extra_minutes: Optional[Dict[str, int]] = None,
) -> dict:
    """Chuyển Policy ORM object thành dict (để gửi cho Agent).

    extra_minutes: phút 'xin thêm giờ' được duyệt CHO HÔM NAY (audit #13,
    one-time — tự revert qua ngày).

    - weekday_max_minutes / weekend_max_minutes: hạn mức gốc (spec F1)
    - max_minutes_per_day: hạn mức ngày thường + phút cộng thêm (tương thích
      ngược; agent dùng shared.schedule.quota_for_day để chọn đúng ngày)

    F4: dict được KÝ (policy_signature = HMAC-SHA256) kèm policy_version;
    agent từ chối nếu chữ ký sai.
    """
    snap = snapshot(policy)
    updated_by = None
    if policy.updated_by_user_id:
        from sqlalchemy.orm import object_session

        from server.db.models import User

        sess = object_session(policy)
        if sess is not None:
            u = sess.get(User, policy.updated_by_user_id)
            updated_by = u.username if u else None
    out = {
        "device_id": policy.device_id,
        "policy_id": policy.id,
        "max_minutes_per_day": policy.max_minutes_per_day + extra_minutes,
        "weekday_max_minutes": policy.max_minutes_per_day,
        "weekend_max_minutes": policy.weekend_max_minutes_per_day,
        "granted_minutes_today": extra_minutes,
        "blocked_apps": snap["blocked_apps"],
        "blocked_app_hashes": snap["blocked_app_hashes"],
        "blocked_domains": snap["blocked_domains"],
        "allowed_domains": snap["allowed_domains"],
        "domain_categories": snap["domain_categories"],
        "school_url": snap["school_url"],
        "schedule": snap["schedule"],
        "bedtime_start": policy.bedtime_start,
        "bedtime_end": policy.bedtime_end,
        "blocked_categories": snap["blocked_categories"],
        "safesearch_enabled": snap["safesearch_enabled"],
        "app_allowlist_mode": snap["app_allowlist_mode"],
        "allowed_apps": snap["allowed_apps"],
        "allowed_app_hashes": snap["allowed_app_hashes"],
        "category_budgets": snap["category_budgets"],
        "quota_exempt_categories": snap["quota_exempt_categories"],
        "app_budgets": snap["app_budgets"],
        "policy_version": int(getattr(policy, "version", 1) or 1),
        "updated_at": policy.updated_at.isoformat() if policy.updated_at else None,
        # NT4: trẻ được biết AI đặt luật (tên đăng nhập phụ huynh)
        "updated_by": updated_by,
    }
    # phút cộng thêm hôm nay cho giới hạn riêng từng ứng dụng, từng nhóm (được ký cùng luật)
    for field, extra in (
        ("app_extra_minutes", app_extra_minutes),
        ("category_extra_minutes", category_extra_minutes),
    ):
        if extra:
            out[field] = {str(k): int(v) for k, v in sorted(extra.items()) if int(v) > 0}
    if granted_date and (extra_minutes or app_extra_minutes or category_extra_minutes):
        # Ngày (giờ gia đình) mà số phút cộng thêm có hiệu lực: máy con offline qua
        # nửa đêm tự bỏ phút cộng của hôm qua (được ký cùng luật)
        out["granted_date"] = granted_date
    return sign_policy(out)
