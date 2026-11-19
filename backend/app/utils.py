"""时间、ID 与统一响应信封。

协议里对时间、字段格式的要求都在这里收口，避免各路由各写一套。
"""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

try:
    APP_TZ = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:  # Windows 上没装 tzdata 时的兜底
    APP_TZ = timezone(timedelta(hours=8))


def now() -> datetime:
    return datetime.now(APP_TZ)


def now_iso() -> str:
    """ISO 8601 带时区，例如 2026-11-18T20:45:12+08:00。"""
    return now().isoformat(timespec="seconds")


def new_id(prefix: str) -> str:
    """生成 req_20261118_204512_a1b2 这种可读 ID。"""
    return f"{prefix}_{now():%Y%m%d_%H%M%S}_{uuid4().hex[:4]}"


def truncate(text: str, limit: int) -> str:
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    return text[: max(limit - 1, 0)] + "…"


def to_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def envelope(
    data: Any,
    request_id: str,
    code: int = 0,
    message: str = "ok",
) -> dict[str, Any]:
    """协议 2.1 的统一响应信封。"""
    return {
        "code": code,
        "message": message,
        "request_id": request_id,
        "server_time": now_iso(),
        "data": data,
    }
