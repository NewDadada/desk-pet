"""POST /v1/analyze：文本 / 截图 Base64 -> SQLite -> Mock AI -> 协议 JSON。"""

from __future__ import annotations

import base64
import binascii
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..ai_parser import AIFormatError, parse_ai_json
from ..config import Settings
from ..db import Database
from ..deps import get_db
from ..errors import ApiError
from ..mock_ai import call_mock_model
from ..schemas import AnalyzeRequest
from ..utils import envelope, new_id

router = APIRouter(tags=["analyze"])

_DATA_URL_RE = re.compile(r"^data:[^,]*;base64,", re.IGNORECASE)
_WHITESPACE_RE = re.compile(r"\s+")


def _clean_base64(raw: str) -> str:
    value = raw.strip()
    if value.lower().startswith("data:"):
        value = _DATA_URL_RE.sub("", value, count=1)
    return _WHITESPACE_RE.sub("", value)


@router.post(
    "/v1/analyze",
    summary="分析一段文本或一张截图，返回桌宠可执行的动作 JSON",
)
async def analyze(
    payload: AnalyzeRequest,
    request: Request,
    db: Database = Depends(get_db),
):
    settings: Settings = request.app.state.settings
    request_id = getattr(request.state, "request_id", None) or new_id("req")

    text = payload.text.strip()
    ocr_text = payload.ocr_text.strip()
    image_base64 = _clean_base64(payload.ocr_image_base64)

    if not text and not ocr_text and not image_base64:
        raise ApiError(1001, 400, "text / ocr_text / ocr_image_base64 至少提供一个")
    if len(text) > settings.max_text_chars:
        raise ApiError(1001, 400, f"text 超过 {settings.max_text_chars} 字，请分条发送")
    if image_base64:
        if len(image_base64) > settings.max_image_base64_chars:
            raise ApiError(1003, 413, "图片 Base64 超过 2 MB，请压缩后重试")
        try:
            base64.b64decode(image_base64, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ApiError(1001, 400, "ocr_image_base64 不是合法的 Base64") from exc

    # 幂等：同一个 X-Request-Id 重试时直接返回上次的结果，不重复落库 / 不重复弹窗
    cached = db.get_analysis_result(request_id)
    if cached is not None:
        return JSONResponse(
            status_code=409,
            content=envelope(
                cached,
                request_id,
                code=4001,
                message="幂等命中：直接使用返回的 data",
            ),
        )

    # 用户明确要求「先入库，再分析」：原始 text / 图片 Base64 都先落 SQLite
    db.save_analyze_request(
        request_id=request_id,
        user_id=payload.user_id,
        session_id=payload.session_id,
        text=text,
        image_base64=image_base64,
        ocr_text=ocr_text,
        privacy_mode=payload.privacy_mode,
        context=payload.context.model_dump() if payload.context else None,
    )

    analysis_text = text or ocr_text
    source = "端侧" if payload.privacy_mode == "local_only" else "云端"

    raw = await call_mock_model(
        text=analysis_text,
        has_image=bool(image_base64),
        source=source,
    )
    try:
        result = parse_ai_json(raw)
    except AIFormatError:
        # 协议 4.5：重试 1 次；仍失败返回 2002，由客户端转端侧兜底
        raw = await call_mock_model(
            text=analysis_text,
            has_image=bool(image_base64),
            source=source,
            attempt=2,
        )
        try:
            result = parse_ai_json(raw)
        except AIFormatError as exc:
            raise ApiError(2002, 502, f"模型返回非法 JSON，已重试一次：{exc}") from exc

    db.save_analysis_result(request_id=request_id, result=result)
    return envelope(result, request_id)
