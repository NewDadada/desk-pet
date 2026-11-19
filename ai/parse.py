"""「小伴」意图识别结果的解析与归一化。

模型只负责给出四个字段（intent_type / risk_level / summary / action_suggestion），
本模块负责把它变成客户端可以无条件信任的结构：

1. 剥掉 Markdown 代码块、前后寒暄、BOM；
2. 枚举值做中英文 / 别名归一；
3. 按判定表强制 action_suggestion —— 弹不弹全屏由协议决定，不由模型决定；
4. 缺字段、非法枚举按「安全优先」兜底，问题记录在 issues 里，不静默吞掉。

只依赖标准库，Python 3.10+。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

__all__ = [
    "INTENT_TYPES",
    "RISK_LEVELS",
    "ACTION_TYPES",
    "PRIORITIES",
    "ParseError",
    "ParseOutcome",
    "parse_ai_json",
    "normalize",
    "validate_result",
]

INTENT_TYPES = ("日程", "快递", "诈骗", "无用")
RISK_LEVELS = ("高", "中", "低")
ACTION_TYPES = ("静默记录", "托盘红点", "气泡提示", "语音播报", "强提醒")
PRIORITIES = ("P0", "P1", "P2", "P3")

_DEFAULT_BUBBLE = {
    "日程": "有一条新消息，要记一下吗？",
    "快递": "您的快递到了，记得去取",
    "诈骗": "这条信息有点可疑，先别着急操作",
    "无用": "",
}
_HIGH_RISK_BUBBLE = "先别转！这可能是诈骗"
_DEFAULT_SUMMARY = {
    "日程": "有一条日程信息",
    "快递": "有一条快递信息",
    "诈骗": "疑似诈骗信息",
    "无用": "无实际待办的信息",
}

# 模型偶尔会输出英文、同义词或带后缀的写法，统一在这里收口。
_INTENT_ALIASES = {
    "日程": "日程", "行程": "日程", "提醒": "日程", "待办": "日程", "计划": "日程",
    "日程提醒": "日程", "schedule": "日程", "calendar": "日程", "reminder": "日程",
    "快递": "快递", "包裹": "快递", "物流": "快递", "取件": "快递", "快递通知": "快递",
    "express": "快递", "delivery": "快递", "package": "快递",
    "诈骗": "诈骗", "欺诈": "诈骗", "风险": "诈骗", "可疑": "诈骗", "反诈": "诈骗",
    "诈骗风险": "诈骗", "诈骗信息": "诈骗",
    "fraud": "诈骗", "scam": "诈骗", "phishing": "诈骗", "risky": "诈骗",
    "无用": "无用", "其他": "无用", "其它": "无用", "闲聊": "无用", "广告": "无用",
    "垃圾": "无用", "无意义": "无用", "无用信息": "无用",
    "none": "无用", "useless": "无用", "other": "无用", "spam": "无用", "noise": "无用",
}

_RISK_ALIASES = {
    "高": "高", "高风险": "高", "高危": "高", "严重": "高",
    "high": "高", "high risk": "高", "critical": "高",
    "中": "中", "中风险": "中", "中等": "中", "一般": "中",
    "medium": "中", "mid": "中", "moderate": "中",
    "低": "低", "低风险": "低", "安全": "低",
    "low": "低", "low risk": "低", "safe": "低",
}

_ACTION_ALIASES = {
    "静默记录": "静默记录", "静默": "静默记录", "记录": "静默记录",
    "quiet": "静默记录", "ignore": "静默记录", "silent": "静默记录",
    "托盘红点": "托盘红点", "红点": "托盘红点", "tray": "托盘红点",
    "气泡提示": "气泡提示", "气泡": "气泡提示", "提示": "气泡提示",
    "bubble": "气泡提示", "toast": "气泡提示",
    "语音播报": "语音播报", "语音": "语音播报", "播报": "语音播报",
    "voice": "语音播报", "tts": "语音播报",
    "强提醒": "强提醒", "全屏": "强提醒", "警报": "强提醒",
    "alert": "强提醒", "fullscreen": "强提醒",
}

_FENCE_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


class ParseError(ValueError):
    """模型返回无法解析成协议结构时抛出（对应协议错误码 2002）。"""


@dataclass(frozen=True)
class ParseOutcome:
    """解析成功的结果。

    data   —— 归一化后的四字段结构，保证通过 validate_result；
    issues —— 可解释的告警（如 risk_missing_default_high），用于日志与复盘；
    raw    —— 模型原文，便于排查。
    """

    data: dict
    issues: tuple[str, ...]
    raw: str

    def as_dict(self) -> dict:
        return dict(self.data)


def _canon(value, aliases: dict) -> str | None:
    if not isinstance(value, str):
        return None
    key = value.strip().strip("\"'“”").strip().lower()
    return aliases.get(key)


def _clean_text(value) -> str:
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    return value.strip().strip("\"'“”").strip()


def _first_json_object(text: str) -> str:
    """从混杂文本中取出第一个「括号配平」的 JSON 对象。

    用括号配平而不是贪婪正则，避免 summary 里出现 } 时截断；
    字符串内的括号不计数，因此 {你好} 这种也被正确保留。
    """
    start = text.find("{")
    while start != -1:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(text)):
            ch = text[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    return text[start : i + 1]
        start = text.find("{", start + 1)
    raise ParseError("响应里找不到完整的 JSON 对象")


def _strip_wrappers(raw: str) -> str:
    text = raw.lstrip("\ufeff").strip()
    match = _FENCE_RE.search(text)
    if match:
        inner = match.group(1).strip()
        if inner.startswith("{"):
            text = inner
    return text


def _action_for(intent: str, risk: str) -> tuple[str, str]:
    """判定表：动作只由 intent + risk 决定，模型无权自行升级打扰级别。"""
    if intent == "诈骗":
        return ("强提醒", "P0") if risk == "高" else ("气泡提示", "P1")
    if intent == "日程":
        return "气泡提示", "P1"
    if intent == "快递":
        return "托盘红点", "P2"
    if risk == "高":
        # 「无用」却被判了高风险，说明模型自相矛盾：不静默，降级成一次气泡。
        return "气泡提示", "P1"
    return "静默记录", "P3"


def _fix_tone(text: str) -> str:
    return text.replace("你们", "您").replace("你", "您")


def normalize(obj: dict) -> tuple[dict, list[str]]:
    """把模型给的四个字段归一成协议结构，返回 (data, issues)。"""
    issues: list[str] = []

    raw_intent = obj.get("intent_type")
    intent = _canon(raw_intent, _INTENT_ALIASES)
    if intent is None:
        issues.append(
            "intent_missing" if raw_intent in (None, "") else f"intent_unknown:{raw_intent}"
        )
        intent = "无用"

    raw_risk = obj.get("risk_level")
    risk = _canon(raw_risk, _RISK_ALIASES)
    if risk is None:
        issues.append(
            "risk_missing_default_high" if raw_risk in (None, "") else f"risk_unknown:{raw_risk}"
        )
        risk = "高"

    # 协议 4.5：诈骗 + 低 → 至少「中」，走 P1 气泡，不静默放过。
    if intent == "诈骗" and risk == "低":
        risk = "中"
        issues.append("fraud_low_escalated_to_medium")

    summary = _clean_text(obj.get("summary"))
    if not summary:
        summary = _DEFAULT_SUMMARY[intent]
        issues.append("summary_missing")
    elif len(summary) > 40:
        summary = summary[:39] + "…"
        issues.append("summary_truncated")

    raw_action = obj.get("action_suggestion")
    if isinstance(raw_action, dict):
        action = dict(raw_action)
    elif isinstance(raw_action, str):
        action = {"type": raw_action}
        issues.append("action_given_as_string")
    elif raw_action is None:
        action = {}
        issues.append("action_missing")
    else:
        action = {}
        issues.append(f"action_invalid_type:{type(raw_action).__name__}")

    want_type, want_priority = _action_for(intent, risk)
    got_type = _canon(action.get("type"), _ACTION_ALIASES)
    got_priority = _canon(action.get("priority"), {p.lower(): p for p in PRIORITIES})
    if got_type is not None and got_type != want_type:
        issues.append(f"action_type_overridden:{got_type}->{want_type}")
    if got_priority is not None and got_priority != want_priority:
        issues.append(f"action_priority_overridden:{got_priority}->{want_priority}")

    bubble = _clean_text(action.get("bubble_text"))
    if bubble and "你" in bubble:
        bubble = _fix_tone(bubble)
        issues.append("bubble_tone_fixed")
    if not bubble and want_type != "静默记录":
        bubble = _HIGH_RISK_BUBBLE if (intent == "诈骗" and risk == "高") else _DEFAULT_BUBBLE[intent]
        issues.append("bubble_missing_filled")
    if len(bubble) > 60:
        bubble = bubble[:59] + "…"
        issues.append("bubble_truncated")
    elif len(bubble) > 30:
        issues.append("bubble_too_long")

    timeout_ms = 0 if want_priority == "P0" else 8000
    raw_timeout = action.get("timeout_ms")
    if isinstance(raw_timeout, int) and not isinstance(raw_timeout, bool) and raw_timeout >= 0:
        timeout_ms = 0 if want_priority == "P0" else raw_timeout
    elif raw_timeout is not None:
        issues.append("timeout_invalid")

    data = {
        "intent_type": intent,
        "risk_level": risk,
        "summary": summary,
        "action_suggestion": {
            "type": want_type,
            "priority": want_priority,
            "bubble_text": bubble,
            "timeout_ms": timeout_ms,
        },
    }
    return data, issues


def validate_result(data) -> list[str]:
    """协议自检：解析后的结构必须能过这一关，客户端才允许直接渲染。"""
    problems: list[str] = []
    if not isinstance(data, dict):
        return ["结果不是 JSON 对象"]

    for key in ("intent_type", "risk_level", "summary", "action_suggestion"):
        if key not in data:
            problems.append(f"缺少字段 {key}")
    if problems:
        return problems

    if data["intent_type"] not in INTENT_TYPES:
        problems.append(f"intent_type 非法：{data['intent_type']}")
    if data["risk_level"] not in RISK_LEVELS:
        problems.append(f"risk_level 非法：{data['risk_level']}")
    if not isinstance(data["summary"], str) or not data["summary"].strip():
        problems.append("summary 为空或不是字符串")
    elif len(data["summary"]) > 40:
        problems.append("summary 超过 40 字")

    action = data["action_suggestion"]
    if not isinstance(action, dict):
        return problems + ["action_suggestion 不是对象"]
    if action.get("type") not in ACTION_TYPES:
        problems.append(f"action.type 非法：{action.get('type')}")
    if action.get("priority") not in PRIORITIES:
        problems.append(f"action.priority 非法：{action.get('priority')}")
    if not isinstance(action.get("bubble_text"), str):
        problems.append("action.bubble_text 不是字符串")
    elif len(action["bubble_text"]) > 60:
        problems.append("action.bubble_text 超过 60 字")
    timeout = action.get("timeout_ms")
    if not isinstance(timeout, int) or isinstance(timeout, bool) or timeout < 0:
        problems.append("action.timeout_ms 必须是非负整数")
    elif action.get("priority") == "P0" and (action.get("type") != "强提醒" or timeout != 0):
        problems.append("P0 必须是「强提醒」且 timeout_ms=0")
    return problems


def parse_ai_json(raw: str) -> ParseOutcome:
    """解析模型原始输出；硬失败抛 ParseError，软问题进 issues。"""
    if not isinstance(raw, str) or not raw.strip():
        raise ParseError("模型返回为空")

    body = _strip_wrappers(raw)
    if body.startswith("["):
        raise ParseError("顶层必须是 JSON 对象，模型输出了数组")
    snippet = _first_json_object(body)
    try:
        obj = json.loads(snippet, strict=False)
    except json.JSONDecodeError as exc:
        raise ParseError(f"JSON 解析失败：{exc.msg}（第 {exc.lineno} 行）") from exc

    if not isinstance(obj, dict):
        raise ParseError(f"顶层必须是对象，实际是 {type(obj).__name__}")

    data, issues = normalize(obj)
    problems = validate_result(data)
    if problems:
        raise ParseError("归一化后仍不符合协议：" + "；".join(problems))
    return ParseOutcome(data=data, issues=tuple(issues), raw=raw)
