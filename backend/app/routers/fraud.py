"""POST /v1/events/fraud：上报一次反诈事件，并主动推送到绑定设备。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..db import Database
from ..deps import get_db, get_manager
from ..errors import ApiError
from ..schemas import FraudEventRequest, FraudHandleRequest
from ..security import Principal, require_principal
from ..services import dispatch_fraud_event
from ..utils import envelope, new_id
from ..ws_manager import ConnectionManager

router = APIRouter(tags=["fraud"])


@router.post(
    "/v1/events/fraud",
    summary="上报反诈事件，向绑定的老人端 / 子女端推送 WebSocket 告警",
)
async def report_fraud(
    payload: FraudEventRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
    manager: ConnectionManager = Depends(get_manager),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")

    if principal.role == "elder" and principal.user_id != payload.user_id:
        raise ApiError(1001, 403, "老人端只能上报自己账号的预警")
    if principal.role == "family" and principal.user_id not in db.list_family_user_ids(
        payload.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人，请先调用 /v1/family/bind")

    result = await dispatch_fraud_event(db=db, manager=manager, event=payload)
    return envelope(result, request_id)


@router.patch(
    "/v1/events/fraud/{event_id}",
    summary="更新反诈事件处置状态（老人端或绑定子女端均可标记已处理）",
)
async def handle_fraud_event(
    event_id: str,
    payload: FraudHandleRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    existing = db.get_fraud_event(event_id)
    if not existing:
        raise ApiError(1001, 404, "未找到该反诈事件")

    if principal.role == "elder" and existing["user_id"] != principal.user_id:
        raise ApiError(1001, 403, "老人端只能处置自己账号的反诈事件")
    if principal.role == "family" and not db.is_bound(
        elder_user_id=existing["user_id"], family_user_id=principal.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人，无权处置")

    updated = db.mark_fraud_event_handled(
        event_id=event_id,
        handled=payload.handled,
        handled_action=payload.handled_action.strip(),
    )
    return envelope(updated, request_id)
