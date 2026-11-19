"""反诈事件分发。

HTTP ``POST /v1/events/fraud`` 和老人端在 WebSocket 上报的 ``fraud.alert``
共用这一份逻辑：

1. 生成事件 ID；
2. 给绑定的子女账号推 ``fraud.alert``（脱敏，不含原文）；
3. 给老人自己的在线设备推 ``risk.alert``（高危二次提醒）；
4. 推送前先写 ``ws_messages``，对方不在线也能在重连后补拉。
"""

from __future__ import annotations

import logging
from typing import Any

from .db import Database
from .schemas import FraudEventRequest
from .utils import new_id, now_iso, truncate
from .ws_manager import ConnectionManager
from .ws_messages import make_envelope

logger = logging.getLogger(__name__)


async def dispatch_fraud_event(
    *,
    db: Database,
    manager: ConnectionManager,
    event: FraudEventRequest,
) -> dict[str, Any]:
    event_id = event.event_id or new_id("evt")
    happened_at = now_iso()
    high = event.risk_level == "高"
    signals = [truncate(item, 40) for item in event.risk_signals if item.strip()][:8]
    if not signals:
        signals = ["用户主动上报"]
    summary = truncate(event.summary or "疑似诈骗，已提醒老人注意", 40)
    elder_name = event.elder_name or "老人"

    # 1) 通知子女端
    family_users = db.list_family_user_ids(event.user_id) if event.notify_family else []
    family_messages: list[dict[str, Any]] = []
    for family_user_id in family_users:
        payload = make_envelope(
            "fraud.alert",
            {
                "event_id": event_id,
                "user_id": event.user_id,
                "elder_name": elder_name,
                "risk_level": event.risk_level,
                "summary": summary,
                "risk_signals": signals,
                "happened_at": happened_at,
                "handled": event.handled,
                "suggested_action": (
                    "立即回拨老人，提醒不要转账" if high else "稍后给老人打个电话确认"
                ),
            },
            ack_required=True,
        )
        db.save_ws_message(
            msg_id=payload["msg_id"],
            user_id=family_user_id,
            role="family",
            type="fraud.alert",
            payload=payload,
            ack_required=True,
        )
        devices = await manager.send_to_user(
            family_user_id, payload, roles={"family"}
        )
        family_messages.append(
            {"user_id": family_user_id, "msg_id": payload["msg_id"], "devices": devices}
        )

    # 2) 老人端高危二次提醒（老人自己也在线时立刻弹）
    risk_payload = make_envelope(
        "risk.alert",
        {
            "event_id": event_id,
            "user_id": event.user_id,
            "risk_level": event.risk_level,
            "summary": summary,
            "bubble_text": "先别转！这可能是诈骗" if high else "这个电话有点可疑，先别急着操作",
            "quick_actions": (
                [
                    {"id": "call_96110", "label": "打 96110"},
                    {"id": "call_child", "label": "找孩子"},
                    {"id": "cooldown", "label": "冷静 10 分钟"},
                ]
                if high
                else [{"id": "know", "label": "知道了"}, {"id": "call_child", "label": "找孩子"}]
            ),
            "happened_at": happened_at,
        },
        ack_required=True,
    )
    db.save_ws_message(
        msg_id=risk_payload["msg_id"],
        user_id=event.user_id,
        role="elder",
        type="risk.alert",
        payload=risk_payload,
        ack_required=True,
    )
    elder_devices = await manager.send_to_user(
        event.user_id, risk_payload, roles={"elder"}
    )

    delivered_any = bool(elder_devices) or any(item["devices"] for item in family_messages)
    logger.info(
        "fraud event %s user=%s family_bound=%s elder_devices=%s",
        event_id,
        event.user_id,
        len(family_users),
        elder_devices,
    )

    return {
        "event_id": event_id,
        "risk_level": event.risk_level,
        "happened_at": happened_at,
        "family": {"bound_users": family_users, "messages": family_messages},
        "elder": {
            "user_id": event.user_id,
            "msg_id": risk_payload["msg_id"],
            "devices": elder_devices,
        },
        "offline_hint": (
            None
            if delivered_any
            else "对方当前不在线，消息已入库；重连后 GET /v1/messages/pending 补拉"
        ),
    }
