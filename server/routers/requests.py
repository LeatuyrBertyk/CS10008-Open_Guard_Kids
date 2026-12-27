"""Router xử lý yêu cầu từ con: 'xin thêm giờ' / 'bị chặn nhầm'.

Tích hợp rate limiting và phân trang.
"""

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from sqlalchemy.orm import Session

from server.auth import get_client_ip, get_current_user
from server.db.models import Child, Device, User
from server.db.models import Request as RequestModel
from server.db.session import get_db
from server.permissions import get_request_for_user, visible_child_ids
from server.rate_limiter import limiter
from server.routers.devices import CMD_ADD_TIME, CMD_UNLOCK, _issue_command, require_device
from server.services import event_service, notice_service, policy_service, request_expiry, task_service
from server.services.audit_service import log_action
from server.services.ws_manager import send_notify, send_policy_update
from server.validation import clean_text, text_field
from shared.classification import CATEGORY_LABELS_VI, classify_app
from shared.constants import (
    DEFAULT_PAGE_SIZE,
    EVENT_OVERRIDE_GRANTED,
    EVENT_UNLOCK_REQUEST,
    MAX_PAGE_SIZE,
    RATE_LIMIT_REQUESTS,
    REQUEST_EXPIRED,
)
from shared.domains import clean_domain, domain_matches, normalize_domain, registrable_domain
from shared.schemas import PageInfo, PageResponse

# extra_time: xin thêm giờ · report_false_block: báo chặn nhầm ·
# unlock: xin chưa khóa (đang đếm ngược) / xin mở khóa (đã khóa từ xa)
# task_done: con báo đã làm xong nhiệm vụ bố mẹ giao (duyệt → thưởng giờ)
REQUEST_TYPES = ("extra_time", "report_false_block", "unlock", "task_done")
# Loại yêu cầu được cộng phút cho HÔM NAY khi duyệt (one-time)
GRANT_TYPES = ("extra_time", "task_done")
# Đoạn chữ trong lý do chặn mà agent gửi kèm khi ứng dụng bị nhận ra theo mã băm
BLOCKED_BY_HASH = "mã băm"
MAX_RESPONSE_LENGTH = 500  # câu trả lời của bố mẹ (khớp maxlength ở các trang web)
REQUEST_SENT_MESSAGE = "Yêu cầu đã được gửi đến phụ huynh. Vui lòng chờ phản hồi."


def false_block_target(context) -> str:
    """Tên miền sẽ được mở khi duyệt 'báo chặn nhầm' một trang: tên miền đăng ký
    (eTLD+1). Popup chặn mang tên đầy đủ (vd accounts.youtube.com), nếu chỉ cho
    phép đúng tên đó thì youtube.com vẫn bị chặn (W2b, thử máy ảo 04/12)."""
    if not isinstance(context, dict):
        return ""
    return clean_domain(registrable_domain(context.get("domain") or ""))


def false_block_changes(policy, context) -> tuple:
    """(các trường luật cần đổi, mô tả cho con, cảnh báo cho bố mẹ) khi duyệt
    'báo chặn nhầm'.

    - Trang: thêm tên miền đăng ký vào "Luôn cho phép" và bỏ nó (cùng tên miền
      con) khỏi "Chặn thêm" để trang Sửa luật không còn mâu thuẫn.
    - Ứng dụng: bỏ khỏi danh sách chặn (tên và mã băm), thêm vào "Ứng dụng được
      phép" (có tác dụng ở chế độ chỉ cho phép). Ứng dụng còn bị chặn theo NHÓM
      thì báo bố mẹ, vì bỏ chặn nhóm là quyết định riêng ở trang Sửa luật.
    """
    fields, done, warn = {}, "", ""
    if not isinstance(context, dict) or policy is None:
        return fields, done, warn
    target = false_block_target(context)
    if target:
        allowed = list(policy.allowed_domains or [])
        if not any(domain_matches(target, a) for a in allowed):
            fields["allowed_domains"] = allowed + [target]
        blocked = list(policy.blocked_domains or [])
        kept = [b for b in blocked if not domain_matches(b, target)]
        if len(kept) != len(blocked):
            fields["blocked_domains"] = kept
        return fields, f"đã mở lại trang {target}", warn
    names = policy_service._app_list([context.get("app") or ""])
    if not names:
        return fields, done, warn
    app = names[0]
    blocked_apps = policy_service._app_list(policy.blocked_apps or [])
    if app in blocked_apps:
        fields["blocked_apps"] = [a for a in blocked_apps if a != app]
    hashes = dict(policy.blocked_app_hashes or {})
    kept_hashes = {k: v for k, v in hashes.items() if policy_service._app_list([k]) != [app]}
    if hashes and len(kept_hashes) == len(hashes) and BLOCKED_BY_HASH in str(context.get("reason") or ""):
        # Tệp bị nhận ra theo mã băm dù đã đổi tên: tên con báo không có trong luật nên không
        # biết phải bỏ mục nào. Không đổi gì và nói thật, đừng báo "đã cho phép".
        warn = (
            f"Ứng dụng '{app}' vẫn bị chặn theo mã băm của tệp, dù đã đổi tên. Muốn mở, hãy xóa đúng mục "
            f"trong ô mã băm ở trang Sửa luật (đang có: {', '.join(list(hashes)[:5])})."
        )
        return fields, done, warn
    if len(kept_hashes) != len(hashes):
        fields["blocked_app_hashes"] = kept_hashes
    allowed_apps = policy_service._app_list(policy.allowed_apps or [])
    if app not in allowed_apps:
        fields["allowed_apps"] = allowed_apps + [app]
    cat = classify_app(app)
    budgets = {policy_service._app_list([k])[0]: v for k, v in (policy.app_budgets or {}).items() if k}
    if cat in (policy.blocked_categories or []):
        warn = (
            f"Ứng dụng '{app}' vẫn bị chặn vì thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}'. "
            f"Muốn mở, hãy bỏ chặn nhóm này ở trang Sửa luật."
        )
    elif app in budgets:
        # Máy ảo 17/12: notepad=1 hết giờ, con báo "chặn nhầm", bố mẹ đồng ý mà vẫn
        # không mở được — vì ứng dụng bị đóng do HẾT GIỜ RIÊNG, không do danh sách chặn
        warn = (
            f"Ứng dụng '{app}' có giới hạn riêng {budgets[app]} phút/ngày: hết giờ thì vẫn bị đóng. "
            f"Muốn cho thêm hôm nay, con bấm 'Xin thêm giờ cho {app}'; muốn đổi hẳn, sửa ở trang Sửa luật."
        )
    elif cat in (policy.category_budgets or {}):
        warn = (
            f"Ứng dụng '{app}' thuộc nhóm '{CATEGORY_LABELS_VI.get(cat, cat)}' có giới hạn "
            f"{policy.category_budgets[cat]} phút/ngày: hết giờ của nhóm thì vẫn bị đóng. Muốn cho thêm hôm nay, "
            f"con bấm 'Xin thêm giờ cho nhóm {CATEGORY_LABELS_VI.get(cat, cat)}'."
        )
    return fields, f"đã cho phép ứng dụng {app}", warn


# 2 router: agent tạo request, parent xem/respond
agent_router = APIRouter(prefix="/api/requests", tags=["requests-agent"])
parent_router = APIRouter(prefix="/api/requests", tags=["requests-parent"])


# ==========================================
# Agent tạo request (cần device token)
# ==========================================
@agent_router.post("")
@limiter.limit(RATE_LIMIT_REQUESTS)
async def create_request(
    request: Request,
    response: Response,
    payload: dict,
    db: Session = Depends(get_db),
    device: Device = Depends(require_device),
):
    """Con tạo yêu cầu: xin thêm giờ, báo chặn nhầm, hoặc xin chưa khóa /
    xin mở khóa ('unlock' — khi bố mẹ bấm khóa máy từ xa)."""
    request_type = text_field(payload, "request_type")
    if request_type not in REQUEST_TYPES:
        raise HTTPException(status_code=400, detail="request_type không hợp lệ")

    reason = text_field(payload, "reason").strip()[:500]
    if not reason:
        raise HTTPException(status_code=400, detail="Vui lòng nhập lý do")
    context = payload.get("context") if isinstance(payload.get("context"), dict) else None
    if context:
        # NT2: chỉ giữ tên miền/ứng dụng bị chặn, không nhận dữ liệu khác
        context = {
            k: clean_text(str(v))[:255]
            for k, v in context.items()
            if k in ("domain", "app", "category", "reason", "blocked_at", "task_id")
        }
        # NT2/F3: chỉ giữ TÊN MIỀN (bỏ scheme/đường dẫn/query) và TÊN tệp chạy
        # (bỏ đường dẫn có thể chứa tên tài khoản Windows) dù agent gửi gì
        if "domain" in context:
            context["domain"] = normalize_domain(context["domain"])
        if "app" in context:
            context["app"] = context["app"].replace("\\", "/").rsplit("/", 1)[-1]
        if "category" in context:
            # Chỉ dùng cho "xin thêm giờ cho nhóm". Nhóm lạ mà bỏ qua thì thành xin giờ cả ngày
            if request_type != "extra_time":
                del context["category"]
            elif context["category"] not in CATEGORY_LABELS_VI:
                raise HTTPException(status_code=400, detail="Nhóm nội dung không tồn tại")
        context = {k: v for k, v in context.items() if v}

    try:
        extra_minutes = int(payload.get("extra_minutes", 15))
    except (TypeError, ValueError, OverflowError):
        extra_minutes = 15
    if extra_minutes < 1 or extra_minutes > 120:
        extra_minutes = 15
    if request_type == "unlock":
        extra_minutes = 0

    # Mạng chậm: agent hết giờ chờ rồi gửi lại đúng yêu cầu đó (cùng mã) → trả yêu cầu
    # đã có. Từ đây tới commit không có await nên hai bản trùng không chen vào nhau.
    client_request_id = clean_text(str(payload.get("client_request_id") or ""))[:64] or None
    if client_request_id:
        dup = (
            db.query(RequestModel)
            .filter(
                RequestModel.device_id == device.id,
                RequestModel.client_request_id == client_request_id,
                RequestModel.status == "pending",
            )
            .first()
        )
        if dup:
            return {"id": dup.id, "status": dup.status, "message": REQUEST_SENT_MESSAGE}
    task = None
    if request_type == "task_done":
        task = task_service.get_task_for_device(db, device, (context or {}).get("task_id"))
        if not task:
            raise HTTPException(status_code=404, detail="Không tìm thấy nhiệm vụ")
        if task.status != task_service.TASK_OPEN:
            raise HTTPException(status_code=400, detail="Nhiệm vụ này đã được gửi hoặc đã xong")
        extra_minutes = task.reward_minutes  # phút thưởng do bố mẹ đặt, không theo agent

    req = RequestModel(
        device_id=device.id,
        request_type=request_type,
        reason=reason,
        extra_minutes=extra_minutes,
        context=context,
        status="pending",
        client_request_id=client_request_id,
    )
    db.add(req)
    db.commit()
    db.refresh(req)
    if task is not None:
        task.status = task_service.TASK_SUBMITTED
        task.submitted_at = datetime.utcnow()
        task.request_id = req.id
        db.commit()
        # A18: con có nhiều máy → máy kia thấy ngay "đã báo xong", không chờ heartbeat
        await task_service.push_tasks_to_devices(db, device.child_id)
    # spec F3: ghi sự kiện unlock_request (mọi yêu cầu của trẻ được ghi nhận - NT3)
    event_service.record_server_event(
        db,
        device,
        EVENT_UNLOCK_REQUEST,
        subject=(
            registrable_domain((context or {}).get("domain") or "")  # F3: eTLD+1, không URL
            or (context or {}).get("app")
            or request_type
        ),
        duration_sec=extra_minutes * 60 if request_type in GRANT_TYPES else 0,
    )

    # Ứng dụng "OGK Phụ huynh" (nếu server chạy trong app): hiện thông báo ngay
    from server.services import parent_notify

    parent_notify.request_created(
        device,
        request_type,
        reason,
        minutes=extra_minutes,
        subject=(context or {}).get("domain")
        or (context or {}).get("app")
        or policy_service.grant_target(context)
        or (task.title if task else None),
    )
    return {
        "id": req.id,
        "status": "pending",
        "message": REQUEST_SENT_MESSAGE,
    }


# ==========================================
# Phụ huynh xem và phản hồi (có phân trang)
# ==========================================
@parent_router.get("")
def list_requests(
    status: str = "pending",
    page: int = Query(1, ge=1),
    page_size: int = Query(DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh xem danh sách yêu cầu (phân trang)."""
    request_expiry.expire_stale_requests(db)  # N2: không treo "đang chờ" mãi
    child_ids = visible_child_ids(db, current_user)
    devices = db.query(Device).filter(Device.child_id.in_(child_ids)).all() if child_ids else []
    device_ids = [d.id for d in devices]

    if not device_ids:
        return PageResponse(
            items=[],
            page_info=PageInfo(
                page=page,
                page_size=page_size,
                total=0,
                total_pages=0,
                has_next=False,
                has_prev=False,
            ),
        )

    query = db.query(RequestModel).filter(RequestModel.device_id.in_(device_ids))
    if status != "all":
        query = query.filter(RequestModel.status == status)

    total = query.count()
    requests = (
        query.order_by(RequestModel.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()
    )
    total_pages = (total + page_size - 1) // page_size

    items = []
    for r in requests:
        device = db.query(Device).filter(Device.id == r.device_id).first()
        child = db.query(Child).filter(Child.id == device.child_id).first() if device else None
        items.append(
            {
                "id": r.id,
                "request_type": r.request_type,
                "reason": r.reason,
                "extra_minutes": r.extra_minutes,
                # Xin thêm giờ cho riêng một ứng dụng / một nhóm ("" = giờ dùng máy cả ngày)
                "grant_for": policy_service.grant_target(r.context) if r.request_type == "extra_time" else "",
                "status": r.status,
                "created_at": r.created_at.isoformat(),
                "responded_at": r.responded_at.isoformat() if r.responded_at else None,
                "parent_response": r.parent_response,
                "grant_minutes": r.grant_minutes,
                "device_hostname": device.hostname if device else "?",
                "child_name": child.name if child else "?",
                "context": r.context,
                # Duyệt "báo chặn nhầm" một trang sẽ mở tên miền này (eTLD+1)
                "allow_target": false_block_target(r.context)
                if r.request_type == "report_false_block"
                else "",
                "by_parent": event_service.is_parent_grant(r),
            }
        )
    return PageResponse(
        items=items,
        page_info=PageInfo(
            page=page,
            page_size=page_size,
            total=total,
            total_pages=total_pages,
            has_next=page < total_pages,
            has_prev=page > 1,
        ),
    )


@parent_router.post("/{request_id}/respond")
async def respond_request(
    request_id: int,
    payload: dict,
    request: Request,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Phụ huynh phản hồi yêu cầu + đẩy notification realtime qua WebSocket."""
    # Kiểm tra quyền sở hữu ở tầng truy vấn (chống IDOR) — child-view chỉ đọc
    req = get_request_for_user(db, current_user, request_id, write=True)
    device = req.device

    request_expiry.expire_stale_requests(db)
    db.refresh(req)
    if req.status == REQUEST_EXPIRED:
        raise HTTPException(
            status_code=400,
            detail="Máy của con đã được gỡ khỏi OGK nên không trả lời yêu cầu này được nữa."
            if req.parent_response == request_expiry.DEVICE_REMOVED_MESSAGE
            else "Yêu cầu này đã hết hạn (gửi từ hôm trước). Con có thể gửi lại nếu vẫn cần.",
        )
    if req.status != "pending":
        raise HTTPException(status_code=400, detail="Yêu cầu đã được phản hồi")

    approved = bool(payload.get("approved", False))
    response_msg = text_field(payload, "response_message").strip()
    try:
        grant = max(0, min(240, int(payload.get("grant_minutes", 0) or 0)))
    except (TypeError, ValueError, OverflowError):
        grant = 0

    if not response_msg:
        raise HTTPException(status_code=400, detail="Vui lòng nhập phản hồi")
    if len(response_msg) > MAX_RESPONSE_LENGTH:
        raise HTTPException(status_code=400, detail=f"Phản hồi tối đa {MAX_RESPONSE_LENGTH} ký tự")

    task = None
    if req.request_type == "task_done":
        task = task_service.get_task_for_device(db, device, (req.context or {}).get("task_id"))
        if approved and (task is None or task.status == task_service.TASK_CANCELLED):
            raise HTTPException(
                status_code=400,
                detail="Nhiệm vụ này đã bị hủy nên không cộng thưởng được. Hãy chọn Từ chối và nhắn cho con.",
            )
    if approved and req.request_type == "extra_time" and grant == 0:
        raise HTTPException(
            status_code=400,
            detail="Hãy nhập số phút cộng thêm (từ 1 phút). Không muốn cộng giờ thì chọn Từ chối.",
        )
    if approved and req.request_type == "task_done" and grant == 0:
        grant = req.extra_minutes  # mặc định: đúng số phút thưởng của nhiệm vụ
    if req.request_type not in GRANT_TYPES:
        # W2b: trang Yêu cầu từng gửi kèm 15 phút của ô ẩn khi duyệt "báo chặn
        # nhầm" → con nhận "(+15 phút)", nhật ký ghi "cộng 15 phút" dù hạn mức
        # không đổi. Chỉ xin thêm giờ / xong nhiệm vụ mới có phút.
        grant = 0
    req.status = "approved" if approved else "rejected"
    req.responded_at = datetime.utcnow()
    req.responded_by_user_id = current_user.id
    req.parent_response = response_msg
    req.grant_minutes = grant if approved else 0
    if task and task.status == task_service.TASK_SUBMITTED:
        task.status = task_service.TASK_DONE if approved else task_service.TASK_OPEN
        task.completed_at = datetime.utcnow() if approved else None

    db.commit()
    if req.request_type == "task_done" and device:
        await task_service.push_tasks_to_devices(db, device.child_id)

    if approved:
        event_service.record_server_event(
            db,
            device,
            EVENT_OVERRIDE_GRANTED,
            subject=req.request_type,
            duration_sec=req.grant_minutes * 60,
        )

    # Grant 'xin thêm giờ' (quyết định của nhóm, audit #13): one-time,
    # HẾT HIỆU LỰC KHI SANG NGÀY MỚI. Không tăng vĩnh viễn
    # policy.max_minutes_per_day — hạn mức hiệu lực được tính động từ
    # Request.grant_minutes trong policy_service.today_granted_minutes().
    # Agent nhận hạn mức hiệu lực qua heartbeat / WS push (policy_to_dict
    # có extra_minutes) — nếu agent đang online, đẩy ngay policy mới.
    if approved and grant > 0 and req.request_type in GRANT_TYPES and device:
        policy = policy_service.get_policy_by_device(db, device.id)
        if policy:
            policy_dict = policy_service.effective_policy_dict(db, policy)
            await send_policy_update(device.id, policy_dict)
        if req.request_type == "extra_time" and not policy_service.grant_target(req.context):
            # Máy đang khóa vì lịch / giờ ngủ thì hạn mức tăng không mở được máy: gửi kèm lệnh
            # cộng giờ để agent mở đúng số phút này rồi khóa lại
            payload = {"minutes": grant, "by": current_user.username, "via_request": req.id}
            await _issue_command(db, device, current_user, CMD_ADD_TIME, payload)

    # 'Con nghĩ trang/ứng dụng này bị chặn nhầm' được duyệt => mở trang hoặc ứng
    # dụng đó (đóng vòng phản hồi NT3), có audit giá trị cũ/mới (F4)
    fb_done, fb_warn = "", ""
    if approved and req.request_type == "report_false_block" and device:
        policy = policy_service.get_policy_by_device(db, device.id)
        fb_fields, fb_done, fb_warn = false_block_changes(policy, req.context)
        if fb_fields:
            policy, changes = policy_service.update_policy_with_diff(
                db, device.id, user_id=current_user.id, **fb_fields
            )
            log_action(
                db,
                username=current_user.username,
                action="update_policy",
                target=f"device:{device.id}",
                details={"policy_version": policy.version, "changes": changes, "via_request": req.id},
                ip_address=get_client_ip(request),
                user_id=current_user.id,
            )
            await send_policy_update(device.id, policy_service.effective_policy_dict(db, policy))

    # 'Xin chưa khóa / xin mở khóa' được duyệt => gửi lệnh "Mở khóa" (hủy
    # đếm ngược nếu máy chưa khóa, mở khóa nếu đã khóa) — có audit riêng
    if approved and req.request_type == "unlock" and device:
        res = await _issue_command(
            db, device, current_user, CMD_UNLOCK, {"by": current_user.username, "via_request": req.id}
        )
        log_action(
            db,
            username=current_user.username,
            action="unlock_device",
            target=f"device:{device.id}",
            details={**res, "via_request": req.id},
            ip_address=get_client_ip(request),
            user_id=current_user.id,
        )

    log_action(
        db,
        username=current_user.username,
        action="respond_request",
        target=f"device:{device.id}",
        details={
            "request_id": req.id,
            "approved": approved,
            "grant_minutes": req.grant_minutes,
            "type": req.request_type,
        },
        ip_address=get_client_ip(request),
        user_id=current_user.id,
    )

    # NT1: Đẩy notification realtime tới con qua WebSocket
    if device:
        title = "Phụ huynh đã phản hồi" if approved else "Phụ huynh từ chối"
        msg = f"{response_msg}"
        # Nói đúng việc bố mẹ đã làm (W2b: duyệt chặn nhầm từng báo "+15 phút")
        if approved and grant > 0:
            what = policy_service.grant_target(req.context) if req.request_type == "extra_time" else ""
            msg += f" (+{grant} phút cho {what})" if what else f" (+{grant} phút)"
        elif approved and fb_done:
            msg += f" (Bố mẹ {fb_done})"
        elif approved and req.request_type == "unlock":
            msg += " (Bố mẹ đồng ý: máy không bị khóa nữa)"
        notice_service.store(db, req, title, msg)
        await send_notify(device.id, title, msg, notice_id=req.id)

    out = {
        "id": req.id,
        "status": req.status,
        "message": "Phản hồi đã được gửi đến con" + (f" — {fb_done}" if fb_done else ""),
    }
    if fb_warn:
        out["warning"] = fb_warn
    return out
