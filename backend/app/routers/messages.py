"""GET /v1/messages/pending：断线重连后补拉未 ack 的消息。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..db import Database
from ..deps import get_db
from ..security import Principal, require_principal
from ..utils import envelope, new_id, now_iso

router = APIRouter(tags=["messages"])


@router.get(
    "/v1/messages/pending",
    summary="补拉未确认的推送消息（按当前 token 的角色过滤）",
)
async def pending_messages(
    request: Request,
    since: str | None = None,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    messages = db.pending_ws_messages(
        user_id=principal.user_id,
        role=principal.role,
        since=since,
    )
    return envelope(
        {
            "messages": messages,
            "count": len(messages),
            "server_time": now_iso(),
        },
        request_id,
    )
