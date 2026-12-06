"""待办卡片与到点提醒路由：/v1/cards（配合协议 6.3 / 7.1 reminder.due）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request

from ..db import Database
from ..deps import get_db, get_manager
from ..errors import ApiError
from ..schemas import CardCreateRequest, CardStatus, CardUpdateRequest
from ..security import Principal, require_principal
from ..services import dispatch_card_reminder
from ..utils import envelope, new_id
from ..ws_manager import ConnectionManager

router = APIRouter(tags=["cards"])


@router.post(
    "/v1/cards",
    summary="保存老人确认后的日程 / 快递待办卡片",
)
async def create_card(
    payload: CardCreateRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if principal.role == "elder" and payload.user_id != principal.user_id:
        raise ApiError(1001, 403, "老人端只能创建自己的待办卡片")
    if principal.role == "family" and not db.is_bound(
        elder_user_id=payload.user_id, family_user_id=principal.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人")

    card = db.create_card(
        card_id=new_id("card"),
        user_id=payload.user_id,
        request_id=payload.request_id,
        title=payload.title.strip(),
        time_text=payload.time_text.strip(),
        place_text=payload.place_text.strip(),
        note=payload.note.strip(),
        remind_at=[item.strip() for item in payload.remind_at if item.strip()],
    )
    return envelope(card, request_id)


@router.get(
    "/v1/cards",
    summary="查看老人待办卡片列表",
)
async def list_cards(
    request: Request,
    status: CardStatus | None = Query(default=None),
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if principal.role != "elder":
        raise ApiError(1001, 403, "子女端不查看老人待办明细，请改用 /v1/family/daily-report")
    items = db.list_cards(user_id=principal.user_id, status=status)
    return envelope({"items": items, "count": len(items)}, request_id)


@router.patch(
    "/v1/cards/{card_id}",
    summary="更新待办卡片状态（done / later / dismissed）",
)
async def update_card(
    card_id: str,
    payload: CardUpdateRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if principal.role != "elder":
        raise ApiError(1001, 403, "只有老人端可以更新待办卡片状态")
    updated = db.update_card_status(
        card_id=card_id,
        user_id=principal.user_id,
        status=payload.status,
    )
    if not updated:
        raise ApiError(1001, 404, "未找到该待办卡片")
    return envelope(updated, request_id)


@router.post(
    "/v1/cards/{card_id}/remind",
    summary="触发一次到点提醒，通过 WebSocket 推送 reminder.due 到老人端",
)
async def trigger_card_reminder(
    card_id: str,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
    manager: ConnectionManager = Depends(get_manager),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    card = db.get_card(card_id)
    if not card:
        raise ApiError(1001, 404, "未找到该待办卡片")
    if principal.role == "elder" and card["user_id"] != principal.user_id:
        raise ApiError(1001, 403, "无权触发其他用户的卡片提醒")
    if principal.role == "family" and not db.is_bound(
        elder_user_id=card["user_id"], family_user_id=principal.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人")

    result = await dispatch_card_reminder(db=db, manager=manager, card=card)
    return envelope(result, request_id)
