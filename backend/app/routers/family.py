"""子女端协同路由：绑定管理、安心日报、关怀留言（协议 5.1 / 6.3 / 6.5）。"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Query, Request

from ..db import Database
from ..deps import get_db, get_manager
from ..errors import ApiError
from ..schemas import BindRequest, ChildMessageRequest
from ..security import Principal, require_principal
from ..services import build_daily_report, dispatch_child_message
from ..utils import envelope, new_id, now_iso
from ..ws_manager import ConnectionManager
from ..ws_messages import make_envelope

router = APIRouter(tags=["family"])

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@router.post(
    "/v1/family/bind",
    summary="子女账号绑定老人账号（绑定后才会收到反诈推送与安心日报）",
)
async def bind(
    payload: BindRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")

    if principal.role != "family":
        raise ApiError(1001, 403, "只有子女端（family token）可以发起绑定")
    if payload.family_user_id != principal.user_id:
        raise ApiError(1001, 403, "family_user_id 必须与 token 中的用户一致")

    db.upsert_binding(
        elder_user_id=payload.elder_user_id,
        family_user_id=payload.family_user_id,
    )
    return envelope(
        {
            "elder_user_id": payload.elder_user_id,
            "family_user_id": payload.family_user_id,
            "bound_at": now_iso(),
        },
        request_id,
    )


@router.get(
    "/v1/family/bindings",
    summary="查看当前账号的绑定关系列表",
)
async def list_bindings(
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if principal.role == "family":
        elders = db.list_elder_user_ids(principal.user_id)
        return envelope(
            {"role": "family", "user_id": principal.user_id, "elder_user_ids": elders},
            request_id,
        )
    families = db.list_family_user_ids(principal.user_id)
    return envelope(
        {"role": "elder", "user_id": principal.user_id, "family_user_ids": families},
        request_id,
    )


@router.delete(
    "/v1/family/bind",
    summary="解除老人与子女账号绑定",
)
async def unbind(
    request: Request,
    elder_user_id: str = Query(..., min_length=1, max_length=64),
    family_user_id: str = Query(..., min_length=1, max_length=64),
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if principal.role == "family" and principal.user_id != family_user_id:
        raise ApiError(1001, 403, "子女端只能解绑自己的账号")
    if principal.role == "elder" and principal.user_id != elder_user_id:
        raise ApiError(1001, 403, "老人端只能解绑自己的账号")

    removed = db.delete_binding(
        elder_user_id=elder_user_id,
        family_user_id=family_user_id,
    )
    return envelope(
        {
            "elder_user_id": elder_user_id,
            "family_user_id": family_user_id,
            "removed": removed,
        },
        request_id,
    )


@router.get(
    "/v1/family/daily-report",
    summary="拉取绑定的老人安心日报（脱敏统计，绝不含原文）",
)
async def daily_report(
    request: Request,
    elder_user_id: str | None = Query(default=None, max_length=64),
    date: str | None = Query(default=None, description="YYYY-MM-DD，默认当天"),
    push: bool = Query(default=False, description="是否同步推送 family.daily-report 到当前子女在线设备"),
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
    manager: ConnectionManager = Depends(get_manager),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    if date is not None and not _DATE_RE.match(date.strip()):
        raise ApiError(1001, 400, "date 格式应为 YYYY-MM-DD")

    if principal.role == "elder":
        target_elder = elder_user_id or principal.user_id
        if target_elder != principal.user_id:
            raise ApiError(1001, 403, "老人端只能查看自己的日报")
    else:
        bound_elders = db.list_elder_user_ids(principal.user_id)
        if not bound_elders:
            raise ApiError(1001, 403, "尚未绑定任何老人账号，请先调用 /v1/family/bind")
        target_elder = elder_user_id or bound_elders[0]
        if target_elder not in bound_elders:
            raise ApiError(1001, 403, "该子女账号尚未绑定此老人，无权查看日报")

    report = build_daily_report(
        db=db,
        elder_user_id=target_elder,
        report_date=date,
    )

    if push and principal.role == "family":
        ws_frame = make_envelope("family.daily-report", report, ack_required=False)
        await manager.send_to_user(principal.user_id, ws_frame, roles={"family"})

    return envelope(report, request_id)


@router.post(
    "/v1/family/messages",
    summary="子女向绑定的老人发送关怀留言 / 语音（推送 child.message）",
)
async def send_child_message(
    payload: ChildMessageRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
    manager: ConnectionManager = Depends(get_manager),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")

    if principal.role != "family":
        raise ApiError(1001, 403, "只有子女端可以发送关怀留言")
    if not payload.text.strip() and not payload.voice_url.strip():
        raise ApiError(1001, 400, "text 和 voice_url 至少提供一个")
    if not db.is_bound(
        elder_user_id=payload.elder_user_id, family_user_id=principal.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人，无法发送留言")

    result = await dispatch_child_message(
        db=db,
        manager=manager,
        from_user_id=principal.user_id,
        message=payload,
    )
    return envelope(result, request_id)
