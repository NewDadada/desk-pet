"""AI 结果的防御式解析（协议 4.5）。

模型可能返回 Markdown 包裹、缺字段、枚举拼错。这里做三件事：

1. 剥掉 ```json 外壳，把字符串转成 dict；
2. 按 4.5 兜底：枚举未知按「无用」，缺 risk_level 按「高」，诈骗 + 低危提升为「中」；
3. 按 4.6 判定表校正 action / priority，再用 Pydantic 做最终字段校验。

任何一步失败都抛 AIFormatError，路由层负责「重试 1 次 -> 2002」。
"""

from __future__ import annotations

import json
import re
from typing import Any

from pydantic import ValidationError

from .schemas import AiResult
from .utils import truncate

INTENTS = ("日程", "快递", "诈骗", "无用")
RISKS = ("高", "中", "低")
ACTION_TYPES = ("静默记录", "托盘红点", "气泡提示", "语音播报", "强提醒")
PRIORITIES = ("P0", "P1", "P2", "P3")

# 协议 8.1：模型偶尔吐出英文枚举时在后端出口统一映射为中文
_INTENT_ALIASES: dict[str, str] = {
    "SCHEDULE": "日程",
    "REMINDER": "日程",
    "EXPRESS": "快递",
    "DELIVERY": "快递",
    "PARCEL": "快递",
    "FRAUD": "诈骗",
    "SCAM": "诈骗",
    "USELESS": "无用",
    "NONE": "无用",
    "OTHER": "无用",
}
_RISK_ALIASES: dict[str, str] = {
    "HIGH": "高",
    "MEDIUM": "中",
    "MID": "中",
    "LOW": "低",
}

# 协议 4.6：intent × risk -> (action.type, priority)
_DECISION_TABLE: dict[tuple[str, str], tuple[str, str]] = {
    ("诈骗", "高"): ("强提醒", "P0"),
    ("诈骗", "中"): ("气泡提示", "P1"),
    ("诈骗", "低"): ("气泡提示", "P1"),
    ("日程", "低"): ("气泡提示", "P1"),
    ("日程", "中"): ("气泡提示", "P1"),
    ("快递", "低"): ("托盘红点", "P2"),
    ("无用", "低"): ("静默记录", "P3"),
}


class AIFormatError(Exception):
    """模型输出不可用。"""


def _strip_code_fence(raw: str) -> str:
    text = (raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```[A-Za-z0-9_-]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]
    return text.strip()


def _clamp(value: Any, default: float) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    return max(0.0, min(1.0, number))


def _fallback_action(intent: str, risk: str) -> tuple[str, str]:
    return _DECISION_TABLE.get((intent, risk), ("气泡提示", "P1"))


def _normalize_action(
    action: Any,
    *,
    intent: str,
    risk: str,
    warnings: list[str],
) -> dict[str, Any]:
    if not isinstance(action, dict):
        action = {}
        warnings.append("缺少 action_suggestion，已按判定表补全")

    want_type, want_priority = _fallback_action(intent, risk)
    action_type = action.get("type")
    priority = action.get("priority")

    # 日程允许「语音播报」这种纯语音提醒（协议 3.3）
    if (
        intent == "日程"
        and action_type == "语音播报"
        and priority == "P1"
    ):
        want_type, want_priority = "语音播报", "P1"

    if action_type not in ACTION_TYPES or priority not in PRIORITIES:
        warnings.append("action.type / priority 不合法，已按 intent × risk 判定表校正")
        action_type, priority = want_type, want_priority
    elif (action_type, priority) != (want_type, want_priority):
        # 高危诈骗必须强提醒；其余动作也以判定表为准，避免模型把 P0 用在小事上
        warnings.append("action 与判定表不一致，已校正为 %s / %s" % (want_type, want_priority))
        action_type, priority = want_type, want_priority

    try:
        timeout_ms = int(action.get("timeout_ms", 0))
    except (TypeError, ValueError):
        timeout_ms = 0
    timeout_ms = max(0, timeout_ms)
    if priority == "P0":
        timeout_ms = 0  # P0 不允许自动收起

    bubble_text = action.get("bubble_text")
    bubble_text = truncate(str(bubble_text), 30) if bubble_text else ""

    speech = action.get("speech")
    speech = str(speech) if speech else ""

    raw_actions = action.get("quick_actions")
    quick_actions: list[dict[str, str]] = []
    if isinstance(raw_actions, list):
        for item in raw_actions[:3]:
            if isinstance(item, dict) and item.get("id") and item.get("label"):
                quick_actions.append(
                    {"id": str(item["id"]), "label": str(item["label"])}
                )

    return {
        "type": action_type,
        "priority": priority,
        "bubble_text": bubble_text,
        "speech": speech,
        "timeout_ms": timeout_ms,
        "quick_actions": quick_actions,
    }


def normalize(data: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """把任意形状的 AI 输出整理成协议要求的形状。"""
    warnings: list[str] = []
    out = dict(data)

    intent = out.get("intent_type")
    if isinstance(intent, str):
        intent = _INTENT_ALIASES.get(intent.strip().upper(), intent.strip())
    if intent not in INTENTS:
        warnings.append(f"未知 intent_type={intent!r}，按「无用」处理")
        intent = "无用"
    out["intent_type"] = intent

    risk = out.get("risk_level")
    if isinstance(risk, str):
        risk = _RISK_ALIASES.get(risk.strip().upper(), risk.strip())
    if risk not in RISKS:
        warnings.append(f"缺失或未知 risk_level={risk!r}，按「高」处理")
        risk = "高"

    # 安全优先：诈骗不可能只给「低」
    if intent == "诈骗" and risk == "低":
        warnings.append("intent=诈骗 但 risk=低，强制提升为「中」")
        risk = "中"
    out["risk_level"] = risk

    out["schema_version"] = "1.0"
    out["intent_confidence"] = _clamp(out.get("intent_confidence"), 0.5)
    out["risk_score"] = _clamp(out.get("risk_score"), 0.0)

    summary = str(out.get("summary") or "").strip()
    out["summary"] = truncate(summary, 40)
    reply_text = str(out.get("reply_text") or "").strip()
    out["reply_text"] = truncate(reply_text, 30)

    out["action_suggestion"] = _normalize_action(
        out.get("action_suggestion"),
        intent=intent,
        risk=risk,
        warnings=warnings,
    )

    entities = out.get("entities")
    if not isinstance(entities, dict):
        entities = {}
    out["entities"] = {
        "time": entities.get("time"),
        "time_text": str(entities.get("time_text") or ""),
        "location": str(entities.get("location") or ""),
        "item": str(entities.get("item") or ""),
        "deadline": entities.get("deadline"),
    }

    privacy = out.get("privacy")
    if not isinstance(privacy, dict):
        privacy = {}
        warnings.append("缺少 privacy，按未脱敏处理")
    out["privacy"] = {
        "contains_sensitive": bool(privacy.get("contains_sensitive", False)),
        "sensitive_types": [
            str(item) for item in privacy.get("sensitive_types", [])
            if isinstance(item, str)
        ]
        if isinstance(privacy.get("sensitive_types"), list)
        else [],
        "redacted_text": str(privacy.get("redacted_text") or ""),
    }

    card = out.get("card")
    if intent in ("诈骗", "无用") or not isinstance(card, dict):
        out["card"] = None

    if "need_user_confirm" not in out:
        out["need_user_confirm"] = intent == "日程"

    fraud_detail = out.get("fraud_detail")
    if intent == "诈骗":
        if not isinstance(fraud_detail, dict):
            fraud_detail = {}
        out["fraud_detail"] = {
            "risk_signals": [
                str(item) for item in fraud_detail.get("risk_signals", [])
                if isinstance(item, str)
            ]
            if isinstance(fraud_detail.get("risk_signals"), list)
            else [],
            "hit_rules": [
                str(item) for item in fraud_detail.get("hit_rules", [])
                if isinstance(item, str)
            ]
            if isinstance(fraud_detail.get("hit_rules"), list)
            else [],
            "suggest_family_alert": bool(
                fraud_detail.get("suggest_family_alert", risk == "高")
            ),
            "family_alert_text": truncate(
                str(fraud_detail.get("family_alert_text") or ""), 60
            ),
        }
    else:
        out["fraud_detail"] = None

    if out.get("source") not in ("端侧", "云端"):
        out["source"] = "云端"

    expires_at = out.get("expires_at")
    out["expires_at"] = str(expires_at) if expires_at else None

    return out, warnings


def parse_ai_json(raw: str | dict[str, Any]) -> dict[str, Any]:
    """解析一次模型返回值；失败抛 AIFormatError。"""
    if isinstance(raw, dict):
        data: Any = raw
    else:
        cleaned = _strip_code_fence(raw)
        try:
            data = json.loads(cleaned)
        except (json.JSONDecodeError, TypeError) as exc:
            raise AIFormatError("模型返回不是合法 JSON") from exc

    if not isinstance(data, dict):
        raise AIFormatError("模型返回的 JSON 顶层必须是对象")

    normalized, warnings = normalize(data)
    try:
        parsed = AiResult.model_validate(normalized)
    except ValidationError as exc:
        first = exc.errors()[0] if exc.errors() else {}
        raise AIFormatError(f"AI 结果字段校验失败：{first.get('msg', 'unknown')}") from exc

    result = parsed.model_dump(mode="json")
    if warnings:
        result["parse_warnings"] = warnings
    return result
