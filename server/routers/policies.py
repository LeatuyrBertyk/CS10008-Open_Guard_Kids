"""Router quản lý Policy (luật) - phụ huynh cập nhật luật cho từng thiết bị.

Tích hợp:
- Rate limiting
- WebSocket push (policy_update realtime)
"""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy.orm import Session

from server.auth import get_client_ip, get_current_user
from server.db.models import User
from server.db.session import get_db
from server.permissions import get_device_for_user
from server.rate_limiter import limiter
from server.services import policy_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_notify, send_policy_update
from shared.allowlist import is_domain_allowed
from shared.classification import CATEGORIES, CATEGORY_LABELS_VI, category_members, classify_domain
from shared.constants import RATE_LIMIT_EVENTS  # dùng 30/min cho mọi update
from shared.domains import clean_domain

router = APIRouter(prefix="/api/policies", tags=["policies"])


@router.get("/site-groups")
def site_groups(current_user: User = Depends(get_current_user)):
    """Những trang và ứng dụng OGK biết sẵn trong từng nhóm, cho chỗ tra cứu nhóm ở trang Sửa
    luật và trang của em (NT5)."""
    return {"groups": [{"key": c, "label": CATEGORY_LABELS_VI[c], **category_members(c)} for c in CATEGORIES]}


@router.get("/site-group")
def site_group(domain: str = "", current_user: User = Depends(get_current_user)):
    """Nhóm có sẵn của một trang. Nhóm bố mẹ tự xếp nằm trong luật từng máy (`domain_categories`),
    trang web tự ghép vào vì luật đang sửa có thể chưa lưu. `always_open`: không bao giờ bị chặn."""
    name = clean_domain(domain[:300])
    if not name:
        raise HTTPException(status_code=400, detail="Hãy gõ tên trang đủ cả đuôi, vd youtube.com")
    return {"domain": name, "category": classify_domain(name), "always_open": is_domain_allowed(name)}


@router.put("/{device_id}")
@limiter.limit(RATE_LIMIT_EVENTS)
async def update_policy(
    request: Request,
    response: Response,
    device_id: int,
    payload: dict,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Cập nhật policy cho 1 thiết bị + đẩy policy_update qua WebSocket realtime."""
    get_device_for_user(db, current_user, device_id, write=True)  # chống IDOR

    # Trang Sửa luật gửi CẢ form kèm phiên bản lúc mở trang. Luật đã đổi từ đó (vd vừa
    # duyệt "chặn nhầm" ở trang khác) mà vẫn lưu thì sẽ âm thầm ghi đè thay đổi mới hơn.
    base_version = payload.get("policy_version")
    current = policy_service.get_policy_by_device(db, device_id)
    if base_version is not None and current is not None and str(base_version) != str(current.version or 1):
        raise HTTPException(
            status_code=409,
            detail="Luật của máy này vừa được thay đổi ở nơi khác. Hãy tải lại luật mới nhất rồi sửa tiếp.",
        )

    fields = {k: payload.get(k) for k in policy_service.EDITABLE_FIELDS}
    try:
        policy, changes = policy_service.update_policy_with_diff(
            db,
            device_id,
            user_id=current_user.id,
            # Ô "cuối tuần" để trống trên form = dùng chung hạn mức ngày thường
            clear_weekend=(
                "weekend_max_minutes_per_day" in payload
                and payload.get("weekend_max_minutes_per_day") in (None, "")
            ),
            **fields,
        )
    except (ValueError, TypeError) as e:
        raise HTTPException(status_code=400, detail=f"Dữ liệu không hợp lệ: {e}")

    if not policy:
        raise HTTPException(status_code=404, detail="Chưa có policy")

    # Nhật ký kiểm toán (spec F4): ai, lúc nào, IP nào, GIÁ TRỊ CŨ VÀ MỚI.
    # NT5: trẻ xem được nhật ký này.
    log_action(
        db,
        username=current_user.username,
        action="update_policy",
        target=f"device:{device_id}",
        details={"policy_version": policy.version, "changes": changes},
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )

    policy_dict = policy_service.effective_policy_dict(db, policy)

    # Đẩy policy mới qua WebSocket realtime (không cần đợi heartbeat 60s)
    sent = await send_policy_update(device_id, policy_dict)

    # Thông báo cho con biết luật đã đổi
    if sent > 0:
        await send_notify(
            device_id,
            "Bố mẹ đã cập nhật luật mới",
            "Mở bảng thông tin để xem chi tiết.",
        )

    return {**policy_dict, "realtime_sent": sent > 0}
