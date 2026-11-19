"""FastAPI 应用入口。

启动::

    cd backend
    uvicorn app.main:app --reload --host 127.0.0.1 --port 8000

或者直接::

    python run.py
"""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import __version__
from .config import Settings
from .db import Database
from .errors import ApiError
from .routers import analyze, family, fraud, messages, ws
from .utils import envelope, new_id, now_iso
from .ws_manager import ConnectionManager

logger = logging.getLogger(__name__)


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

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        purge_task = asyncio.create_task(_purge_loop(db, settings))
        try:
            yield
        finally:
            purge_task.cancel()
            with suppress(asyncio.CancelledError):
                await purge_task
            await manager.close_all()

    app = FastAPI(
        title="小伴后端 API",
        version=__version__,
        description=(
            "老人端桌宠的后端原型：接收文本 / 截图，落库并调用 Mock AI；"
            "通过 WebSocket 向绑定的 Android 设备推送反诈告警。"
        ),
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.db = db
    app.state.manager = manager

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def attach_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-Id") or new_id("req")
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-Id"] = request_id
        return response

    app.add_exception_handler(ApiError, _api_error_handler)
    app.add_exception_handler(RequestValidationError, _validation_error_handler)

    app.include_router(analyze.router)
    app.include_router(fraud.router)
    app.include_router(family.router)
    app.include_router(messages.router)
    app.include_router(ws.router)

    @app.get("/", include_in_schema=False)
    async def root() -> dict[str, str]:
        return {"service": "xiaoban-backend", "version": __version__, "docs": "/docs"}

    @app.get("/health", tags=["ops"], summary="健康检查 / 查看在线设备")
    async def health(request: Request) -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "time": now_iso(),
            "db": request.app.state.db.stats(),
            "ws": await request.app.state.manager.summary(),
        }

    return app


app = create_app()
