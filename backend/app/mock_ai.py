"""Mock AI 模块。

真实链路是「后端组装 Prompt -> 大模型 -> 严格 JSON」，原型阶段用关键词规则
模拟一个稳定的大模型，输出结构完全按 docs/API-Protocol.md 4.3。

替换成真模型时只需要改 ``call_mock_model``：

    async def call_mock_model(...):
        resp = await openai.chat.completions.create(
            model="deepseek-chat",
            messages=[{"role": "system", "content": SYSTEM_PROMPT},
                      {"role": "user", "content": text}],
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=800,
        )
        return resp.choices[0].message.content

后面 ai_parser 的防御式解析不用动。
"""

from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, time, timedelta
from typing import Any

from .utils import APP_TZ, now, truncate

# --------------------------------------------------------------------- 规则表
# (关键词, 命中后给老人看的特征, 规则编号)
_FRAUD_RULES: tuple[tuple[tuple[str, ...], str, str], ...] = (
    (("转账", "汇款"), "催促转账", "R-101 要求转账"),
    (("验证码",), "索要验证码", "R-301 索要验证码"),
    (("安全账户",), "提到安全账户", "R-102 冒充公检法"),
    (("共享屏幕",), "要求共享屏幕", "R-207 共享屏幕"),
    (("公检法", "公安", "检察院", "法院"), "冒充公检法", "R-102 冒充公检法"),
    (("社保", "医保"), "冒充社保/医保部门", "R-102 冒充公检法"),
    (("刷单",), "刷单返利", "R-401 刷单返利"),
    (("退款", "理赔"), "退款理赔", "R-402 退款理赔"),
    (("中奖", "抽奖"), "中奖信息", "R-403 中奖诈骗"),
    (("涉嫌", "违法"), "涉嫌违法", "R-102 冒充公检法"),
    (("冻结",), "账户被冻结", "R-102 冒充公检法"),
    (("陌生链接", "点击链接"), "陌生链接", "R-501 钓鱼链接"),
    (("领导", "熟人"), "冒充领导/熟人", "R-103 冒充熟人"),
)

_SCHEDULE_WORDS = (
    "体检", "挂号", "缴费", "交费", "吃药", "用药", "复诊",
    "打针", "开会", "生日", "社区", "报名", "接送", "领药",
)
_EXPRESS_WORDS = ("快递", "取件", "驿站", "物流", "签收", "包裹", "寄件")

# 隐私识别（协议 3.4 的 L2/L3 类型）
_ID_RE = re.compile(r"(?<!\d)\d{17}[\dXx](?!\d)")
_CARD_RE = re.compile(r"(?<!\d)\d{16,19}(?!\d)")
_CODE_RE = re.compile(r"验证码[^\d]{0,8}\d{4,6}")
_PWD_RE = re.compile(r"密码[^\d]{0,4}\d{4,10}")

_DRUG_RE = re.compile(r"吃([\u4e00-\u9fa5]{2,8}?药)")
_LOCATION_RE = re.compile(r"(?:在|到|去)([\u4e00-\u9fa5]{2,10}?(?:医院|社区|中心|银行|药店|驿站|家))")

_CN_NUM = {
    "一": 1, "二": 2, "两": 2, "三": 3, "四": 4, "五": 5, "六": 6,
    "七": 7, "八": 8, "九": 9, "十": 10, "十一": 11, "十二": 12,
}
_WEEKDAY = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6}

_TIME_RE = re.compile(
    r"(?P<day>今天|今晚|明天|明晚|后天|本周[一二三四五六日天]|周[一二三四五六日天])?"
    r"\s*(?P<period>上午|下午|晚上|中午|早上|凌晨)?\s*"
    r"(?P<hour>[0-9]{1,2}|十[一二]?|[一二两三四五六七八九])\s*[:：点时]\s*"
    r"(?P<minute>[0-9]{1,2}|[一二三四五六七八九十]{1,2})?\s*分?"
)


def _to_number(value: str | None) -> int:
    if not value:
        return 0
    value = value.strip()
    if value.isdigit():
        return int(value)
    if value in _CN_NUM:
        return _CN_NUM[value]
    if len(value) == 2 and value[1] == "十":
        return _CN_NUM.get(value[0], 0) * 10
    if len(value) == 3 and value[1] == "十":
        return _CN_NUM.get(value[0], 0) * 10 + _CN_NUM.get(value[2], 0)
    return 0


def _extract_time(text: str) -> tuple[str | None, str, datetime | None]:
    """从口语里抽时间，失败就返回 (None, "", None)。

    只覆盖原型演示够用的表达：今晚八点 / 本周五上午 9 点 / 明天 14:30。
    """
    match = _TIME_RE.search(text or "")
    if not match:
        return None, "", None

    hour = _to_number(match.group("hour"))
    minute = _to_number(match.group("minute"))
    period = match.group("period") or ""
    day_word = match.group("day") or ""

    if period in ("下午", "晚上") and hour < 12:
        hour += 12
    elif period == "中午" and hour < 11:
        hour += 12
    elif day_word in ("今晚", "明晚") and not period and hour < 12:
        hour += 12
    hour %= 24

    base = now().date()
    if day_word in ("今天", "今晚"):
        delta = 0
    elif day_word in ("明天", "明晚"):
        delta = 1
    elif day_word == "后天":
        delta = 2
    elif day_word.startswith("本周") or day_word.startswith("周"):
        target = _WEEKDAY.get(day_word[-1], base.weekday())
        delta = (target - base.weekday()) % 7
    else:
        delta = 0

    target_date = base + timedelta(days=delta)
    dt = datetime.combine(target_date, time(hour, min(minute, 59)), tzinfo=APP_TZ)
    time_text = re.sub(r"\s+", "", match.group(0))
    return dt.isoformat(timespec="seconds"), time_text, dt


def _detect_privacy(text: str) -> dict[str, Any]:
    types: list[str] = []
    redacted = text or ""
    if _ID_RE.search(redacted):
        types.append("身份证号")
        redacted = _ID_RE.sub("【身份证号】", redacted)
    if _CARD_RE.search(redacted):
        types.append("银行卡号")
        redacted = _CARD_RE.sub("【银行卡号】", redacted)
    if _CODE_RE.search(redacted):
        types.append("验证码")
        redacted = _CODE_RE.sub("验证码【已隐藏】", redacted)
    if _PWD_RE.search(redacted):
        types.append("密码")
        redacted = _PWD_RE.sub("密码【已隐藏】", redacted)
    return {
        "contains_sensitive": bool(types),
        "sensitive_types": types,
        "redacted_text": truncate(redacted, 500),
    }


def _fraud_signals(text: str) -> list[tuple[str, str]]:
    """返回 [(特征, 规则编号)]，同一特征只保留一次。"""
    hits: list[tuple[str, str]] = []
    for keywords, signal, rule in _FRAUD_RULES:
        if any(keyword in text for keyword in keywords) and all(
            signal != existing for existing, _ in hits
        ):
            hits.append((signal, rule))
    return hits


def _schedule_subtype(text: str) -> str | None:
    if "体检" in text:
        return "体检"
    if "挂号" in text:
        return "挂号"
    if "缴费" in text or "交费" in text:
        return "缴费"
    if "药" in text:
        return "用药"
    if "生日" in text:
        return "生日"
    if "社区" in text:
        return "社区通知"
    return None


def _base_result() -> dict[str, Any]:
    return {
        "schema_version": "1.0",
        "intent_type": "无用",
        "intent_subtype": None,
        "intent_confidence": 0.5,
        "risk_level": "低",
        "risk_score": 0.0,
        "summary": "",
        "action_suggestion": {
            "type": "静默记录",
            "priority": "P3",
            "bubble_text": "",
            "speech": "",
            "timeout_ms": 0,
            "quick_actions": [],
        },
        "entities": {
            "time": None,
            "time_text": "",
            "location": "",
            "item": "",
            "deadline": None,
        },
        "card": None,
        "reply_text": "",
        "need_user_confirm": False,
        "privacy": {"contains_sensitive": False, "sensitive_types": [], "redacted_text": ""},
        "source": "云端",
        "expires_at": None,
        "fraud_detail": None,
    }


def _fraud_result(text: str, signals: list[tuple[str, str]], base: dict[str, Any]) -> dict[str, Any]:
    high = len(signals) >= 2
    names = [name for name, _ in signals]
    summary = truncate("，".join(names[:2]) or "疑似诈骗电话", 20)
    bubble = "先别转！这可能是诈骗" if high else "这个电话有点可疑，先别急着操作"
    base.update(
        {
            "intent_type": "诈骗",
            "intent_confidence": 0.97 if high else 0.78,
            "risk_level": "高" if high else "中",
            "risk_score": 0.93 if high else 0.62,
            "summary": summary,
            "action_suggestion": {
                "type": "强提醒" if high else "气泡提示",
                "priority": "P0" if high else "P1",
                "bubble_text": bubble,
                "speech": "先别转账，这是诈骗，需要的话我帮您联系家人" if high else "",
                "timeout_ms": 0 if high else 8000,
                "quick_actions": (
                    [
                        {"id": "call_96110", "label": "打 96110"},
                        {"id": "call_child", "label": "找孩子"},
                        {"id": "cooldown", "label": "冷静 10 分钟"},
                    ]
                    if high
                    else [{"id": "know", "label": "知道了"}]
                ),
            },
            "entities": {
                "time": None,
                "time_text": "",
                "location": "",
                "item": "转账" if ("转账" in text or "汇款" in text) else "",
                "deadline": None,
            },
            "card": None,
            "reply_text": "先别转账，也别共享屏幕。" if high else "先别急着操作，我帮您看看。",
            "need_user_confirm": False,
            "fraud_detail": {
                "risk_signals": names,
                "hit_rules": list(dict.fromkeys(rule for _, rule in signals)),
                "suggest_family_alert": high,
                "family_alert_text": truncate(f"疑似诈骗：{summary}", 60),
            },
            "expires_at": None,
        }
    )
    return base


def _schedule_result(text: str, base: dict[str, Any]) -> dict[str, Any]:
    subtype = _schedule_subtype(text)
    drug_match = _DRUG_RE.search(text)
    location_match = _LOCATION_RE.search(text)
    iso_time, time_text, dt = _extract_time(text)

    if drug_match:
        item = drug_match.group(1)
    elif subtype and subtype != "社区通知":
        item = subtype
    else:
        item = "待办"

    location = location_match.group(1) if location_match else ""
    note = "带身份证" if "身份证" in text else ""

    if time_text and drug_match:
        bubble = f"您{time_text}该吃{item}了，别忘了"
    elif time_text:
        bubble = f"您{time_text}有{item}，别忘了"
    else:
        bubble = f"您别忘了{item}"
    bubble = truncate(bubble, 30)

    summary = truncate(f"{time_text}{item}" if time_text else f"记得{item}", 20)
    expires_at = (dt + timedelta(hours=2)).isoformat(timespec="seconds") if dt else None
    remind_at = [(dt - timedelta(minutes=5)).isoformat(timespec="seconds")] if dt else []

    base.update(
        {
            "intent_type": "日程",
            "intent_subtype": subtype,
            "intent_confidence": 0.86,
            "risk_level": "低",
            "risk_score": 0.02,
            "summary": summary,
            "action_suggestion": {
                "type": "气泡提示",
                "priority": "P1",
                "bubble_text": bubble,
                "speech": f"提醒您，{summary}",
                "timeout_ms": 8000,
                "quick_actions": (
                    [{"id": "done", "label": "吃了"}, {"id": "later", "label": "等会儿"}]
                    if drug_match
                    else [{"id": "done", "label": "已完成"}, {"id": "later", "label": "等会儿"}]
                ),
            },
            "entities": {
                "time": iso_time,
                "time_text": time_text,
                "location": location,
                "item": item,
                "deadline": None,
            },
            "card": {
                "title": item,
                "time_text": time_text or "待定",
                "place_text": location,
                "note": note,
                "remind_at": remind_at,
            },
            "reply_text": "好，我记下了，到点提醒您。",
            "need_user_confirm": True,
            "expires_at": expires_at,
        }
    )
    return base


def _express_result(text: str, base: dict[str, Any]) -> dict[str, Any]:
    place = "驿站" if "驿站" in text else ""
    base.update(
        {
            "intent_type": "快递",
            "intent_subtype": "取件",
            "intent_confidence": 0.8,
            "risk_level": "低",
            "risk_score": 0.01,
            "summary": "快递已到，记得去取",
            "action_suggestion": {
                "type": "托盘红点",
                "priority": "P2",
                "bubble_text": "您的快递到了，记得去取",
                "speech": "",
                "timeout_ms": 0,
                "quick_actions": [],
            },
            "entities": {
                "time": None,
                "time_text": "",
                "location": place,
                "item": "快递",
                "deadline": None,
            },
            "card": {
                "title": "取快递",
                "time_text": "",
                "place_text": place,
                "note": "凭取件码取件",
                "remind_at": [],
            },
            "reply_text": "好，记下了。",
            "need_user_confirm": False,
            "expires_at": (now() + timedelta(hours=48)).isoformat(timespec="seconds"),
        }
    )
    return base


def build_result(
    text: str,
    *,
    has_image: bool = False,
    source: str = "云端",
) -> dict[str, Any]:
    """同步版本：给定文本直接产出协议 JSON，方便单测。"""
    text = (text or "").strip()
    base = _base_result()
    base["source"] = source
    base["privacy"] = _detect_privacy(text)
    if has_image and not text:
        base["privacy"]["redacted_text"] = "[图片]"

    signals = _fraud_signals(text)
    if signals:
        return _fraud_result(text, signals, base)
    if any(word in text for word in _SCHEDULE_WORDS) or _DRUG_RE.search(text):
        return _schedule_result(text, base)
    if any(word in text for word in _EXPRESS_WORDS):
        return _express_result(text, base)

    base.update(
        {
            "summary": "收到一张截图，暂未识别出文字" if has_image and not text else "闲聊或广告，无需处理",
            "intent_confidence": 0.3 if has_image and not text else 0.55,
            "reply_text": "图片收到，我看看。" if has_image and not text else "",
            "expires_at": (now() + timedelta(hours=24)).isoformat(timespec="seconds"),
        }
    )
    return base


async def call_mock_model(
    *,
    text: str,
    has_image: bool = False,
    source: str = "云端",
    attempt: int = 1,
) -> str:
    """模拟一次大模型调用：有网络延迟，返回的是 JSON 字符串（不是 dict）。

    真模型返回的也是字符串，后面的 ai_parser 才能原样复用。
    """
    await asyncio.sleep(0.08 if attempt == 1 else 0.03)
    return json.dumps(
        build_result(text, has_image=has_image, source=source),
        ensure_ascii=False,
    )
