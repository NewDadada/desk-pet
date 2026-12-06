"""WebSocket 路由：/v1/ws。

客户端（老人端 / 子女端）连接示例::

    ws://127.0.0.1:8000/v1/ws?token=elder.u_1001&device_id=dev_android_01

连接后：

- 每 30 秒发 ``{"type":"ping"}``，服务端回 ``pong``；
- 收到 ``ack_required=true`` 的消息后 3 秒内回 ``{"type":"ack","msg_id":"...","data":{"status":"ok"}}``；
- 老人端也可以直接在 WS 上发 ``fraud.alert``，服务端会转发给绑定的子女端。
"""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import ValidationError

from ..db import Database
from ..schemas import ChildMessageRequest, FraudEventRequest
from ..security import AuthError, parse_token
from ..services import dispatch_child_message, dispatch_fraud_event
from ..utils import now_iso
from ..ws_manager import Connection, ConnectionManager
from ..ws_messages import make_envelope

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websocket"])


async def _notice(
    manager: ConnectionManager,
    conn: Connection,
    text: str,
    **extra: Any,
) -> None:
    await manager.send(
        conn,
        make_envelope("system.notice", {"text": text, **extra}),
    )


async def _handle_fraud_report(
    manager: ConnectionManager,
    conn: Connection,
    message: dict[str, Any],
    db: Database,
) -> None:
    if conn.role != "elder":
        await _notice(manager, conn, "只有老人端可以上报诈骗预警")
        return

    data = message.get("data")
    if not isinstance(data, dict):
        data = {}

    try:
        event = FraudEventRequest.model_validate(
            {
                "user_id": conn.user_id,
                "event_id": data.get("event_id"),
                "risk_level": data.get("risk_level") or "高",
                "risk_signals": data.get("risk_signals") or [],
                "summary": data.get("summary"),
                "notify_family": data.get("notify_family", True),
            }
        )
    except ValidationError:
        await _notice(manager, conn, "诈骗预警格式不正确，risk_level 只能是 高 / 中 / 低")
        return

    result = await dispatch_fraud_event(
        db=db, manager=manager, event=event, source="ws"
    )
    await _notice(
        manager,
        conn,
        "已收到预警，正在通知家人",
        event_id=result["event_id"],
    )


async def _handle_child_message(
    manager: ConnectionManager,
    conn: Connection,
    message: dict[str, Any],
    db: Database,
) -> None:
    if conn.role != "family":
        await _notice(manager, conn, "只有子女端可以发送关怀留言")
        return

    data = message.get("data")
    if not isinstance(data, dict):
        data = {}

    try:
        req = ChildMessageRequest.model_validate(
            {
                "elder_user_id": data.get("elder_user_id") or "",
                "from_name": data.get("from_name") or "家人",
                "text": data.get("text") or "",
                "voice_url": data.get("voice_url") or "",
                "display_style": data.get("display_style") or "气泡提示",
                "expire_at": data.get("expire_at"),
            }
        )
    except ValidationError:
        await _notice(manager, conn, "关怀留言格式不正确，请提供 elder_user_id 与有效内容")
        return

    if not req.text.strip() and not req.voice_url.strip():
        await _notice(manager, conn, "留言 text 和 voice_url 至少提供一个")
        return

    if not db.is_bound(
        elder_user_id=req.elder_user_id, family_user_id=conn.user_id
    ):
        await _notice(manager, conn, "尚未绑定该老人账号，无法发送留言")
        return

    result = await dispatch_child_message(
        db=db,
        manager=manager,
        from_user_id=conn.user_id,
        message=req,
    )
    await _notice(
        manager,
        conn,
        "留言已发送" if result["devices"] else "老人暂不在线，留言已暂存待补拉",
        msg_id=result["msg_id"],
    )


async def _handle_message(
    manager: ConnectionManager,
    conn: Connection,
    message: Any,
    db: Database,
) -> None:
    if not isinstance(message, dict):
        await _notice(manager, conn, "消息必须是 JSON 对象")
        return

    message_type = message.get("type")

    if message_type == "ping":
        await manager.send(
            conn,
            make_envelope(
                "pong",
                {"server_ts": now_iso(), "echo_msg_id": message.get("msg_id")},
            ),
        )
        return

    if message_type == "ack":
        msg_id = str(message.get("msg_id") or "")
        if not msg_id:
            await _notice(manager, conn, "ack 缺少 msg_id")
            return
        ack_data = message.get("data")
        ack_status = (
            str(ack_data.get("status") or "ok") if isinstance(ack_data, dict) else "ok"
        )
        acked = db.ack_ws_message(
            msg_id=msg_id, user_id=conn.user_id, status=ack_status
        )
        if not acked:
            logger.debug("ack ignored msg_id=%s user=%s", msg_id, conn.user_id)
        return

    if message_type == "fraud.alert":
        await _handle_fraud_report(manager, conn, message, db)
        return

    if message_type == "child.message":
        await _handle_child_message(manager, conn, message, db)
        return

    await _notice(manager, conn, f"暂不支持的消息类型：{message_type!r}")


@router.websocket("/v1/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: str | None = None,
    device_id: str | None = None,
) -> None:
    db: Database = websocket.app.state.db
    manager: ConnectionManager = websocket.app.state.manager
    settings = websocket.app.state.settings

    try:
        principal = parse_token(
            token,
            secret=settings.jwt_secret,
            allow_legacy=settings.allow_legacy_token,
        )
    except AuthError as exc:
        await websocket.close(code=4401, reason=str(exc)[:120])
        return

    device = (device_id or f"dev_{principal.role}_{principal.user_id}")[:64]

    await websocket.accept()
    conn = Connection(
        websocket=websocket,
        user_id=principal.user_id,
        device_id=device,
        role=principal.role,
    )
    db.register_device(
        device_id=device,
        user_id=principal.user_id,
        role=principal.role,
    )
    await manager.register(conn)

    try:
        while True:
            try:
                raw = await websocket.receive_text()
            except WebSocketDisconnect:
                break

            try:
                message = json.loads(raw)
            except json.JSONDecodeError:
                await _notice(manager, conn, "消息不是合法 JSON")
                continue

            try:
                await _handle_message(manager, conn, message, db)
            except Exception:  # 单条消息处理失败不拖垮整条连接
                logger.exception(
                    "ws message failed user=%s device=%s", conn.user_id, conn.device_id
                )
                await _notice(manager, conn, "消息处理失败，请稍后重试")
    except WebSocketDisconnect:
        pass
    except Exception:
        logger.exception("ws loop failed user=%s device=%s", conn.user_id, conn.device_id)
    finally:
        await manager.unregister(conn)
