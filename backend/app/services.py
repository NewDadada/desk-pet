"""多端协同核心服务：反诈分发、子女关怀留言、安心日报聚合、到点提醒推送。

所有推送到 WebSocket 的消息一律先落 ``ws_messages``，再向在线设备发送；
对方不在线时可在重连后通过 ``GET /v1/messages/pending`` 补拉。
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from .db import Database
from .schemas import ChildMessageRequest, FraudEventRequest
from .utils import APP_TZ, new_id, now, now_iso, truncate
from .ws_manager import ConnectionManager
from .ws_messages import make_envelope

logger = logging.getLogger(__name__)


async def dispatch_fraud_event(
    *,
    db: Database,
    manager: ConnectionManager,
    event: FraudEventRequest,
    notify_elder: bool = True,
    source: str = "report",
) -> dict[str, Any]:
    event_id = event.event_id or new_id("evt")
    happened_at = now_iso()
    high = event.risk_level == "高"
    signals = [truncate(item, 40) for item in event.risk_signals if item.strip()][:8]
    if not signals:
        signals = ["用户主动上报"]
    summary = truncate(event.summary or "疑似诈骗，已提醒老人注意", 40)
    elder_name = event.elder_name or "老人"

    # 记录脱敏后的反诈事件（绝不保存原始文本 / 通话内容）
    db.upsert_fraud_event(
        event_id=event_id,
        user_id=event.user_id,
        risk_level=event.risk_level,
        summary=summary,
        risk_signals=signals,
        handled=event.handled,
        handled_action=event.handled_action,
        source=source,
    )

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

    # 2) 老人端高危二次提醒（来自 /v1/analyze 同步返回时可关闭，避免重复弹窗）
    elder_info: dict[str, Any] = {
        "user_id": event.user_id,
        "msg_id": None,
        "devices": [],
    }
    if notify_elder:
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
        elder_info = {
            "user_id": event.user_id,
            "msg_id": risk_payload["msg_id"],
            "devices": elder_devices,
        }

    delivered_any = bool(elder_info["devices"]) or any(
        item["devices"] for item in family_messages
    )
    logger.info(
        "fraud event %s user=%s source=%s family_bound=%s elder_devices=%s",
        event_id,
        event.user_id,
        source,
        len(family_users),
        elder_info["devices"],
    )

    return {
        "event_id": event_id,
        "risk_level": event.risk_level,
        "happened_at": happened_at,
        "family": {"bound_users": family_users, "messages": family_messages},
        "elder": elder_info,
        "offline_hint": (
            None
            if delivered_any
            else "对方当前不在线，消息已入库；重连后 GET /v1/messages/pending 补拉"
        ),
    }


async def dispatch_child_message(
    *,
    db: Database,
    manager: ConnectionManager,
    from_user_id: str,
    message: ChildMessageRequest,
) -> dict[str, Any]:
    """协议 6.5：子女向绑定的老人发送关怀留言 / 语音。"""
    expire_at = message.expire_at or (now() + timedelta(hours=24)).isoformat(
        timespec="seconds"
    )
    payload = make_envelope(
        "child.message",
        {
            "from_user_id": from_user_id,
            "from_name": truncate(message.from_name, 32),
            "text": truncate(message.text, 200),
            "voice_url": message.voice_url.strip(),
            "display_style": message.display_style,
            "expire_at": expire_at,
        },
        ack_required=True,
    )
    db.save_ws_message(
        msg_id=payload["msg_id"],
        user_id=message.elder_user_id,
        role="elder",
        type="child.message",
        payload=payload,
        ack_required=True,
    )
    devices = await manager.send_to_user(
        message.elder_user_id, payload, roles={"elder"}
    )
    logger.info(
        "child message %s from=%s to=%s devices=%s",
        payload["msg_id"],
        from_user_id,
        message.elder_user_id,
        devices,
    )
    return {
        "msg_id": payload["msg_id"],
        "elder_user_id": message.elder_user_id,
        "devices": devices,
        "envelope": payload,
        "offline_hint": (
            None
            if devices
            else "老人当前不在线，留言已入库；重连后 GET /v1/messages/pending 补拉"
        ),
    }


def build_daily_report(
    *,
    db: Database,
    elder_user_id: str,
    report_date: str | None = None,
) -> dict[str, Any]:
    """协议 5.1 / 6.3：生成子女可见的脱敏安心日报（绝不包含原文）。"""
    date_str = (report_date or now().strftime("%Y-%m-%d")).strip()
    counts = db.daily_analysis_counts(user_id=elder_user_id, date_prefix=date_str)
    fraud_events = db.list_fraud_events(user_id=elder_user_id, date_prefix=date_str)
    cards = db.list_cards(user_id=elder_user_id, limit=100)

    pending_cards = sum(1 for item in cards if item["status"] == "pending")
    done_cards = sum(1 for item in cards if item["status"] == "done")
    high_events = [item for item in fraud_events if item["risk_level"] == "高"]
    unhandled_high = [item for item in high_events if not item["handled"]]

    if unhandled_high:
        status = "attention"
        headline = f"今日有 {len(unhandled_high)} 条高危反诈预警待确认，建议给老人打个电话"
    elif high_events:
        status = "guarded"
        headline = f"今日拦截 {len(high_events)} 次高危风险，均已处理，目前平安"
    else:
        status = "peaceful"
        headline = (
            f"今日一切平安，共整理 {counts['schedule']} 条日程、"
            f"{counts['express']} 条快递提醒"
        )

    return {
        "user_id": elder_user_id,
        "date": date_str,
        "status": status,
        "headline": headline,
        "summary_counts": {
            "analyzed_total": counts["total"],
            "schedule_count": counts["schedule"],
            "express_count": counts["express"],
            "fraud_detected": max(counts["fraud"], len(fraud_events)),
            "fraud_high_count": max(counts["fraud_high"], len(high_events)),
            "fraud_handled_count": sum(1 for item in fraud_events if item["handled"]),
            "cards_pending": pending_cards,
            "cards_done": done_cards,
        },
        "fraud_alerts": [
            {
                "event_id": item["event_id"],
                "risk_level": item["risk_level"],
                "summary": item["summary"],
                "risk_signals": item["risk_signals"],
                "handled": item["handled"],
                "happened_at": item["created_at"],
            }
            for item in fraud_events[:10]
        ],
        "generated_at": now_iso(),
    }


async def dispatch_card_reminder(
    *,
    db: Database,
    manager: ConnectionManager,
    card: dict[str, Any],
) -> dict[str, Any]:
    """协议 6.3 / 7.1：向老人端在线设备推送 reminder.due 到点提醒。"""
    time_part = f"{card['time_text']}" if card["time_text"] else "到点了"
    bubble_text = truncate(f"提醒您，{time_part}：{card['title']}", 30)
    payload = make_envelope(
        "reminder.due",
        {
            "card_id": card["card_id"],
            "title": card["title"],
            "time_text": card["time_text"],
            "place_text": card["place_text"],
            "note": card["note"],
            "bubble_text": bubble_text,
            "quick_actions": [
                {"id": "done", "label": "办完了"},
                {"id": "later", "label": "等会儿"},
            ],
        },
        ack_required=True,
    )
    db.save_ws_message(
        msg_id=payload["msg_id"],
        user_id=card["user_id"],
        role="elder",
        type="reminder.due",
        payload=payload,
        ack_required=True,
    )
    devices = await manager.send_to_user(card["user_id"], payload, roles={"elder"})
    return {
        "card_id": card["card_id"],
        "msg_id": payload["msg_id"],
        "devices": devices,
        "envelope": payload,
        "offline_hint": (
            None
            if devices
            else "老人当前不在线，提醒已入库；重连后 GET /v1/messages/pending 补拉"
        ),
    }


def _parse_iso_dt(value: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(value.strip())
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=APP_TZ)
    return dt


async def dispatch_due_reminders(
    *,
    db: Database,
    manager: ConnectionManager,
    reference_time: datetime | None = None,
) -> list[dict[str, Any]]:
    """扫描已到点且未发送过的待办卡片提醒，自动推送 reminder.due（防重复推）。"""
    current = reference_time or now()
    dispatched: list[dict[str, Any]] = []
    for card in db.list_pending_cards_with_reminders():
        already_sent = set(card.get("reminded_slots") or [])
        for slot in card.get("remind_at") or []:
            if slot in already_sent:
                continue
            due_dt = _parse_iso_dt(slot)
            if due_dt is None or due_dt > current:
                continue
            db.mark_card_reminder_sent(card_id=card["card_id"], slot=slot)
            result = await dispatch_card_reminder(db=db, manager=manager, card=card)
            result["slot"] = slot
            dispatched.append(result)
            already_sent.add(slot)
    return dispatched
