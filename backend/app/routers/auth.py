"""POST /v1/auth/token：签发标准 HS256 JWT（支持老人端与子女端）。"""

from __future__ import annotations

from fastapi import APIRouter, Request

from ..config import Settings
from ..errors import ApiError
from ..schemas import TokenIssueRequest
from ..security import AuthError, issue_jwt
from ..utils import envelope, new_id

router = APIRouter(tags=["auth"])


@router.post(
    "/v1/auth/token",
    summary="签发标准 HS256 JWT（用于正式鉴权或 WebSocket 握手）",
)
async def create_token(payload: TokenIssueRequest, request: Request):
    settings: Settings = request.app.state.settings
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    try:
        access_token, expires_in = issue_jwt(
            user_id=payload.user_id.strip(),
            role=payload.role,
            secret=settings.jwt_secret,
            ttl_seconds=settings.jwt_ttl_seconds,
            display_name=payload.display_name,
        )
    except AuthError as exc:
        raise ApiError(1001, 400, str(exc)) from exc

    return envelope(
        {
            "access_token": access_token,
            "token_type": "Bearer",
            "expires_in": expires_in,
            "user_id": payload.user_id.strip(),
            "role": payload.role,
            "display_name": payload.display_name,
        },
        request_id,
    )
