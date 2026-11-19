"""FastAPI 依赖：从 app.state 取单例，测试时可以换掉 DB。"""

from __future__ import annotations

from fastapi import Request

from .db import Database
from .ws_manager import ConnectionManager


async def get_db(request: Request) -> Database:
    return request.app.state.db


async def get_manager(request: Request) -> ConnectionManager:
    return request.app.state.manager
