"""POST /v1/family/bind：子女账号绑定老人账号。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..db import Database
from ..deps import get_db
from ..errors import ApiError
from ..schemas import BindRequest
from ..security import Principal, require_principal
from ..utils import envelope, new_id, now_iso

router = APIRouter(tags=["family"])


@router.post(
    "/v1/family/bind",
    summary="子女账号绑定老人账号（绑定后才会收到反诈推送）",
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
