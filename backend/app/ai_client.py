"""可切换的 AI 模型调用适配层（协议 4.1 / 4.2）。

默认 ``XIAOBAN_AI_PROVIDER=mock``，离线零依赖，直接走规则型 Mock AI；
联调真实大模型时设置::

    XIAOBAN_AI_PROVIDER=deepseek
    DEEPSEEK_API_KEY=sk-...

也支持任意 OpenAI 兼容端点（``XIAOBAN_AI_PROVIDER=openai_compatible`` + ``XIAOBAN_AI_BASE_URL``）。
"""

from __future__ import annotations

import asyncio
import json
import socket
import urllib.error
import urllib.request
from typing import Any

from .config import Settings
from .mock_ai import call_mock_model

PROTOCOL_SYSTEM_PROMPT = """你是「小伴」的信息分类器，服务对象是 60 岁以上的老人。

任务：读一段文本（可能是通知、短信、聊天记录或截图识别结果），
判断它属于哪一类，并给出桌面宠物应该做的动作。

只输出一个 JSON 对象，不要输出 Markdown 代码块，不要输出解释。

字段要求：
- schema_version：固定 "1.0"
- intent_type：只能是 日程 / 快递 / 诈骗 / 无用 之一
- intent_subtype：可选，如 体检 / 挂号 / 缴费 / 取件 / 用药 / 生日 / 社区通知，无则 null
- intent_confidence：0 到 1 的小数，表示你对分类的把握
- risk_level：只能是 高 / 中 / 低
- risk_score：0 到 1，诈骗风险越高分越高
- summary：20 字以内，说清「什么事、什么时候」，不要复述原文
- action_suggestion：对象，包含 type（静默记录 / 托盘红点 / 气泡提示 / 语音播报 / 强提醒）、priority（P0 / P1 / P2 / P3）、bubble_text（不超过 30 字，用「您」）、speech（播报文案，可空）、timeout_ms（P0 固定 0，其余建议 8000）、quick_actions（最多 3 项，每项 {id, label}）
- entities：对象，包含 time（ISO 8601 带时区或 null）、time_text、location、item、deadline
- card：日程或快递时包含 {title, time_text, place_text, note, remind_at}，诈骗或无用时为 null
- reply_text：桌宠确认话术，不超过 30 字
- need_user_confirm：需要老人点头确认才写入日程时为 true
- privacy：{contains_sensitive, sensitive_types, redacted_text}
- fraud_detail：仅 intent_type 为 诈骗 时给出 {risk_signals, hit_rules, suggest_family_alert, family_alert_text}，其余为 null

判定顺序（重要）：
1. 先判断是不是诈骗。只要出现「转账、验证码、安全账户、共享屏幕、公检法、刷单、退款理赔」等词，且对象是陌生人，risk_level 至少为「中」；
2. 再判断是不是有明确时间地点的日程；
3. 再判断是不是快递；
4. 都不是，就是「无用」。

安全优先：宁可把可疑的判成「诈骗」，也不要把诈骗判成「日程」。"""


class AITimeoutError(Exception):
    """上游模型超时（对应协议错误码 2001）。"""


class AIUpstreamError(Exception):
    """上游模型不可用或配置缺失（对应协议错误码 3001）。"""


def _post_openai_compatible(
    *,
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout_s: float,
) -> str:
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        base_url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")[:200]
        raise AIUpstreamError(f"上游模型 HTTP {exc.code}: {detail}") from exc
    except (TimeoutError, socket.timeout) as exc:
        raise AITimeoutError("上游模型请求超时") from exc
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, (TimeoutError, socket.timeout)):
            raise AITimeoutError("上游模型请求超时") from exc
        raise AIUpstreamError(f"上游模型连接失败：{exc.reason}") from exc

    try:
        envelope = json.loads(raw)
        content = envelope["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise AIUpstreamError("上游模型响应结构异常") from exc
    if not isinstance(content, str):
        raise AIUpstreamError("上游模型未返回文本内容")
    return content


async def call_ai_model(
    *,
    text: str,
    has_image: bool,
    source: str,
    settings: Settings,
    attempt: int = 1,
) -> str:
    """按配置选择 Mock 或真实大模型，并统一实施超时约束。"""
    provider = (settings.ai_provider or "mock").lower()
    timeout_s = max(0.5, settings.ai_timeout_ms / 1000.0)

    if provider == "mock":
        try:
            return await asyncio.wait_for(
                call_mock_model(
                    text=text,
                    has_image=has_image,
                    source=source,
                    attempt=attempt,
                ),
                timeout=timeout_s,
            )
        except asyncio.TimeoutError as exc:
            raise AITimeoutError("Mock AI 超时") from exc

    if provider in ("deepseek", "openai", "openai_compatible"):
        if not settings.ai_api_key:
            raise AIUpstreamError("未配置 XIAOBAN_AI_API_KEY / DEEPSEEK_API_KEY")

        user_content = text.strip() or "（用户上传了一张图片，暂未提供文字说明）"
        if has_image and text.strip():
            user_content += "\n（附带一张图片，请结合文字分析）"
        if attempt > 1:
            user_content += "\n\n只输出 JSON，不要任何解释，不要 Markdown 代码块。"

        payload = {
            "model": settings.ai_model,
            "messages": [
                {"role": "system", "content": PROTOCOL_SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            "response_format": {"type": "json_object"},
            "temperature": 0.1,
            "top_p": 0.9,
            "max_tokens": 800,
        }
        try:
            return await asyncio.wait_for(
                asyncio.to_thread(
                    _post_openai_compatible,
                    base_url=settings.ai_base_url,
                    api_key=settings.ai_api_key,
                    payload=payload,
                    timeout_s=timeout_s,
                ),
                timeout=timeout_s + 0.5,
            )
        except asyncio.TimeoutError as exc:
            raise AITimeoutError("上游模型请求超时") from exc

    raise AIUpstreamError(f"不支持的 AI provider：{provider}")
