"""FastAPI 应用入口。

启动::

    cd backend
    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

或者直接::

    python run.py

打开 http://127.0.0.1:8000/demo 即可进入双端实时联调与答辩演示台。
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__
from .config import Settings
from .db import Database
from .errors import ApiError
from .rate_limit import SlidingWindowLimiter
from .routers import analyze, auth, cards, family, feedback, fraud, messages, ws
from .services import dispatch_due_reminders
from .utils import envelope, new_id, now_iso
from .ws_manager import ConnectionManager

logger = logging.getLogger(__name__)
STATIC_DIR = Path(__file__).resolve().parent / "static"
_RATE_LIMIT_EXEMPT_PREFIXES = ("/health", "/docs", "/redoc", "/openapi.json", "/demo")


async def _purge_loop(db: Database, settings: Settings) -> None:
    """每小时清一次超期原文；只清 text / 图片，结论保留。"""
    while True:
        try:
            purged = db.purge_raw_inputs(settings.retention_hours)
            if purged:
                logger.info("purged raw input of %s analyze_requests", purged)
        except Exception:
            logger.exception("purge raw inputs failed")
        await asyncio.sleep(3600)


async def _reminder_loop(
    db: Database,
    manager: ConnectionManager,
    poll_seconds: int,
) -> None:
    """后台扫描到点待办卡片，自动向老人端推送 reminder.due。"""
    interval = max(1, int(poll_seconds))
    while True:
        try:
            sent = await dispatch_due_reminders(db=db, manager=manager)
            if sent:
                logger.info("auto-dispatched %s due card reminders", len(sent))
        except Exception:
            logger.exception("reminder scheduler tick failed")
        await asyncio.sleep(interval)


async def _api_error_handler(request: Request, exc: ApiError) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    return JSONResponse(
        status_code=exc.http_status,
        content=envelope(None, request_id, code=exc.code, message=exc.message),
    )


async def _validation_error_handler(
    request: Request, exc: RequestValidationError
) -> JSONResponse:
    request_id = getattr(request.state, "request_id", None) or new_id("req")
    errors = exc.errors()
    first = errors[0] if errors else {}
    location = ".".join(str(part) for part in first.get("loc", ()))
    detail = first.get("msg", "参数错误")
    return JSONResponse(
        status_code=400,
        content=envelope(
            None,
            request_id,
            code=1001,
            message=f"参数错误：{location} {detail}".strip(),
        ),
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    logging.basicConfig(
        level=getattr(logging, settings.log_level, logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    db = Database(settings.db_path)
    db.init()
    manager = ConnectionManager()
    limiter = SlidingWindowLimiter(settings.rate_limit_per_min)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        purge_task = asyncio.create_task(_purge_loop(db, settings))
        reminder_task = asyncio.create_task(
            _reminder_loop(db, manager, settings.reminder_poll_seconds)
        )
        try:
            yield
        finally:
            purge_task.cancel()
            reminder_task.cancel()
            with suppress(asyncio.CancelledError):
                await purge_task
            with suppress(asyncio.CancelledError):
                await reminder_task
            await manager.close_all()

    app = FastAPI(
        title="小伴后端 API",
        version=__version__,
        description=(
            "面向老年人日常信息整理与反诈防护的 AI 桌宠后端服务："
            "支持文本/截图 OCR 分析、可切换大模型引擎、HS256 JWT 鉴权、限流保护、"
            "定时提醒调度，以及老人端/子女端 WebSocket 实时协同。"
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.manager = manager
    app.state.limiter = limiter

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id_and_rate_limit(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or new_id("req")
        request.state.request_id = request_id

        path = request.url.path
        if path != "/" and not path.startswith(_RATE_LIMIT_EXEMPT_PREFIXES):
            client_host = request.client.host if request.client else "unknown"
            auth_hdr = request.headers.get("Authorization", "")
            rate_key = f"{client_host}:{auth_hdr[:48]}" if auth_hdr else client_host
            allowed, retry_after = limiter.allow(rate_key)
            if not allowed:
                return JSONResponse(
                    status_code=429,
                    headers={
                        "X-Request-Id": request_id,
                        "Retry-After": str(retry_after),
                    },
                    content=envelope(
                        None,
                        request_id,
                        code=1004,
                        message=f"请求过于频繁，请 {retry_after} 秒后重试",
                    ),
                )

        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)

    app.include_router(auth.router)
    app.include_router(analyze.router)
    app.include_router(cards.router)
    app.include_router(feedback.router)
    app.include_router(fraud.router)
    app.include_router(family.router)
    app.include_router(messages.router)
    app.include_router(ws.router)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {
            "service": "xiaoban-backend",
            "version": __version__,
            "docs": "/docs",
            "demo": "/demo",
        }

    @app.get("/demo", include_in_schema=False, response_class=HTMLResponse)
    async def demo_console() -> HTMLResponse:
        html_path = STATIC_DIR / "demo.html"
        if not html_path.exists():
            return HTMLResponse("<h3>demo.html not found</h3>", status_code=404)
        return HTMLResponse(html_path.read_text(encoding="utf-8"))

    @app.get("/health", tags=["ops"], summary="健康检查 / 查看在线设备")
    async def health(request: Request) -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "ai_provider": settings.ai_provider,
            "ocr_enabled": settings.enable_ocr,
            "time": now_iso(),
            "db": request.app.state.db.stats(),
            "ws": await request.app.state.manager.summary(),
        }

    return app


app = create_app()
