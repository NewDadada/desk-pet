"""POST /v1/analyze：文本 / 截图 Base64 -> SQLite -> AI 引擎 -> 协议 JSON + 高危自动联动。"""

from __future__ import annotations

import base64
import binascii
import hashlib
import logging
import re

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..ai_client import AITimeoutError, AIUpstreamError, call_ai_model
from ..ai_parser import AIFormatError, parse_ai_json
from ..config import Settings
from ..db import Database
from ..deps import get_db, get_manager
from ..errors import ApiError
from ..ocr import extract_text_from_base64
from ..schemas import AnalyzeRequest, FraudEventRequest
from ..services import dispatch_fraud_event
from ..utils import envelope, new_id
from ..ws_manager import ConnectionManager

logger = logging.getLogger(__name__)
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
    manager: ConnectionManager = Depends(get_manager),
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

    # 协议 5.3：两个都给时以 ocr_text 优先；仅给图片且开启 OCR 时自动抽取图片文字
    if not text and not ocr_text and image_base64 and settings.enable_ocr:
        extracted = await extract_text_from_base64(image_base64)
        if extracted:
            ocr_text = extracted

    # 先入库，再分析：原始 text / 图片 Base64 都先落 SQLite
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

    analysis_text = ocr_text or text
    source = "端侧" if payload.privacy_mode == "local_only" else "云端"

    try:
        raw = await call_ai_model(
            text=analysis_text,
            has_image=bool(image_base64),
            source=source,
            settings=settings,
            attempt=1,
        )
    except AITimeoutError as exc:
        raise ApiError(2001, 504, f"模型超时，请转端侧兜底：{exc}") from exc
    except AIUpstreamError as exc:
        raise ApiError(3001, 503, f"模型服务暂不可用：{exc}") from exc

    try:
        result = parse_ai_json(raw)
    except AIFormatError:
        # 协议 4.5：重试 1 次；仍失败返回 2002，由客户端转端侧兜底
        try:
            raw = await call_ai_model(
                text=analysis_text,
                has_image=bool(image_base64),
                source=source,
                settings=settings,
                attempt=2,
            )
        except AITimeoutError as exc:
            raise ApiError(2001, 504, f"模型重试超时：{exc}") from exc
        except AIUpstreamError as exc:
            raise ApiError(3001, 503, f"模型服务暂不可用：{exc}") from exc

        try:
            result = parse_ai_json(raw)
        except AIFormatError as exc:
            raise ApiError(2002, 502, f"模型返回非法 JSON，已重试一次：{exc}") from exc

    db.save_analysis_result(request_id=request_id, result=result)

    # 协议 5.6：服务端日志绝不打印 text / ocr_image_base64 原文，仅记哈希与结论
    redacted = (result.get("privacy") or {}).get("redacted_text", "")
    redacted_hash = hashlib.sha256(redacted.encode("utf-8")).hexdigest()[:12]
    logger.info(
        "analyze ok request_id=%s intent=%s risk=%s redacted_sha256=%s",
        request_id,
        result.get("intent_type"),
        result.get("risk_level"),
        redacted_hash,
    )

    # 协议 1.1 第 ⑦ 步 & 7.2：分析命中高危诈骗时自动向绑定的子女端推送脱敏 fraud.alert
    fraud_detail = result.get("fraud_detail") or {}
    if result.get("intent_type") == "诈骗" and (
        result.get("risk_level") == "高" or fraud_detail.get("suggest_family_alert")
    ):
        alert_summary = fraud_detail.get("family_alert_text") or result.get("summary")
        await dispatch_fraud_event(
            db=db,
            manager=manager,
            event=FraudEventRequest(
                user_id=payload.user_id,
                risk_level=result["risk_level"],
                risk_signals=list(fraud_detail.get("risk_signals") or []),
                summary=alert_summary,
                handled=False,
                notify_family=True,
            ),
            notify_elder=False,  # 老人端正通过本次 HTTP 响应直接渲染 P0 强提醒
            source="analyze",
        )

    return envelope(result, request_id)
