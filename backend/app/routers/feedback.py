"""POST /v1/feedback & GET /v1/feedback：用户纠正误报 / 漏报（协议 5.1 / 5.7）。"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request

from ..db import Database
from ..deps import get_db
from ..errors import ApiError
from ..schemas import FeedbackRequest
from ..security import Principal, require_principal
from ..utils import envelope, new_id

router = APIRouter(tags=["feedback"])


@router.post(
    "/v1/feedback",
    summary="提交模型识别反馈（误报 / 漏报 / 正确 / 不关心，不携带原文）",
)
async def submit_feedback(
    payload: FeedbackRequest,
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")

    if principal.role == "elder" and payload.user_id != principal.user_id:
        raise ApiError(1001, 403, "老人端只能提交自己账号的反馈")
    if principal.role == "family" and not db.is_bound(
        elder_user_id=payload.user_id, family_user_id=principal.user_id
    ):
        raise ApiError(1001, 403, "该子女账号尚未绑定此老人，无法代提交反馈")

    saved = db.save_feedback(
        feedback_id=new_id("fb"),
        request_id=payload.request_id,
        user_id=payload.user_id,
        feedback=payload.feedback,
        correct_intent=payload.correct_intent,
        note=payload.note.strip(),
    )
    return envelope(saved, request_id)


@router.get(
    "/v1/feedback",
    summary="查看当前用户的反馈记录",
)
async def list_feedbacks(
    request: Request,
    principal: Principal = Depends(require_principal),
    db: Database = Depends(get_db),
):
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    items = db.list_feedbacks(user_id=principal.user_id)
    return envelope({"items": items, "count": len(items)}, request_id)
