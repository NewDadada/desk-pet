"""WebSocket 消息信封构造（协议 6.2）。"""

from __future__ import annotations

from typing import Any

from .utils import new_id, now_iso


def make_envelope(
    type_: str,
    data: dict[str, Any],
    *,
    ack_required: bool = False,
    msg_id: str | None = None,
) -> dict[str, Any]:
    return {
        "type": type_,
        "msg_id": msg_id or new_id("msg"),
        "ts": now_iso(),
        "ack_required": ack_required,
        "data": data,
    }
