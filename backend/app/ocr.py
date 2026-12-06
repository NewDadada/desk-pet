"""截图 OCR 兜底模块。

当客户端仅上传 ``ocr_image_base64`` 且未提供 ``text`` / ``ocr_text`` 时，
尝试解码真实图片并用 ``rapidocr-onnxruntime`` 提取文字送入 AI 分析。

设计原则：
- 懒加载 OCR 引擎，不拖慢服务启动；
- 未安装 OCR 依赖或图片字节非有效图像时优雅返回空字符串，绝不导致接口 500。
"""

from __future__ import annotations

import asyncio
import base64
import io
import logging
import threading
from typing import Any

logger = logging.getLogger(__name__)

_engine_lock = threading.Lock()
_ocr_engine: Any = None
_ocr_init_failed = False


def _get_engine() -> Any:
    global _ocr_engine, _ocr_init_failed
    if _ocr_engine is not None:
        return _ocr_engine
    if _ocr_init_failed:
        return None
    with _engine_lock:
        if _ocr_engine is not None:
            return _ocr_engine
        if _ocr_init_failed:
            return None
        try:
            from rapidocr_onnxruntime import RapidOCR  # type: ignore[import-not-found]

            _ocr_engine = RapidOCR()
            logger.info("RapidOCR engine initialized")
        except Exception as exc:
            _ocr_init_failed = True
            logger.warning("RapidOCR unavailable, falling back to no-op OCR: %s", exc)
            return None
    return _ocr_engine


def extract_text_from_image_bytes(image_bytes: bytes) -> str:
    """同步识别真实图片字节中的中文/数字文本；非有效图片返回空串。"""
    if not image_bytes:
        return ""
    try:
        from PIL import Image
    except ImportError:
        return ""

    try:
        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            # 按协议 5.4：超大图缩放至长边 <= 1280，避免 OCR 耗时过长
            rgb.thumbnail((1280, 1280))
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            normalized_bytes = buf.getvalue()
    except Exception:
        # 例如单测传入的假字节，直接优雅忽略
        return ""

    engine = _get_engine()
    if engine is None:
        return ""

    try:
        result, _ = engine(normalized_bytes)
    except Exception as exc:
        logger.warning("OCR inference failed: %s", exc)
        return ""

    if not result:
        return ""
    lines = [str(item[1]).strip() for item in result if len(item) >= 2 and str(item[1]).strip()]
    return " ".join(lines)[:2000]


async def extract_text_from_base64(image_base64: str) -> str:
    """异步在后台线程执行 OCR，不阻塞 FastAPI 事件循环。"""
    if not image_base64:
        return ""
    try:
        raw_bytes = base64.b64decode(image_base64, validate=True)
    except Exception:
        return ""
    return await asyncio.to_thread(extract_text_from_image_bytes, raw_bytes)
