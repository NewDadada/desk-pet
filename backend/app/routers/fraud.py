"""POST /v1/events/fraud：上报一次反诈事件，并主动推送到绑定设备。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..db import Database
from ..deps import get_db, get_manager
from ..errors import ApiError
from ..schemas import FraudEventRequest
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
