"""「小伴」意图识别联调入口：调用 DeepSeek，拿到四个字段的标准 JSON。

用法（PowerShell）：
    $env:DEEPSEEK_API_KEY = "sk-..."
    python ai/analyze.py --text "您的快递已放至菜鸟驿站，取件码 8-2-3056"
    python ai/analyze.py --file ai/cases.jsonl
    python ai/analyze.py --mock --text "我是社保局的，把钱转到安全账户"   # 没 key 也能跑通链路

协议要点：
    - response_format = json_object，temperature 0.1，max_tokens 300；
    - 8 秒超时；解析失败追加「只输出 JSON」重试 1 次，仍失败按 2002 处理；
    - 模型只给四个字段，动作与优先级由 parse.normalize 按判定表强制。
"""

from __future__ import annotations

import argparse
import json
import os
import re
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

try:  # 支持 python ai/analyze.py 与 python -m ai.analyze
    from .parse import ParseError, ParseOutcome, parse_ai_json
except ImportError:  # pragma: no cover
    from parse import ParseError, ParseOutcome, parse_ai_json

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_BASE_URL = "https://api.deepseek.com/v1/chat/completions"
DEFAULT_MODEL = "deepseek-chat"
PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "system_prompt.txt"

_FRAUD_SIGNALS = (
    "转账", "汇款", "安全账户", "验证码", "共享屏幕", "公检法", "社保局", "医保卡",
    "刷单", "退款", "中奖", "贷款", "冻结", "点击链接", "银行卡", "不要告诉家人", "领导",
)
_SCHEDULE_SIGNALS = (
    "体检", "挂号", "缴费", "开会", "吃药", "服药", "用药", "降压药", "生日", "活动",
    "停水", "停电", "复诊", "面试", "预约", "门诊", "就诊", "取号",
)
_EXPRESS_SIGNALS = ("快递", "驿站", "取件码", "包裹", "签收", "派送", "快递柜")
_TIME_RE = re.compile(r"(今天|明天|后天|周[一二三四五六日天]|星期[一二三四五六日天]|上午|下午|晚上|\d{1,2}\s*[点:：])")

_HIGH_RISK_WORDS = ("转账", "共享屏幕", "安全账户")


class ModelError(RuntimeError):
    """上游模型失败（超时 / 非 200 / 结构异常 / 连续两次非法 JSON）。"""


def load_system_prompt() -> str:
    return PROMPT_PATH.read_text(encoding="utf-8")


def _build_user_message(text: str, retry: bool = False) -> str:
    message = f"识别下面这段信息，并按四字段 JSON 输出：\n<信息>\n{text.strip()}\n</信息>"
    if retry:
        message += "\n\n只输出 JSON，不要任何解释，不要 Markdown 代码块。"
    return message


def _http_post_json(url: str, payload: dict, api_key: str, timeout: float) -> str:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    request = urllib.request.Request(
        url,
        data=data,
        method="POST",
        headers={
            "Content-Type": "application/json; charset=utf-8",
            "Accept": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.read().decode("utf-8")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:300]
        raise ModelError(f"HTTP {exc.code}：{detail}") from exc
    except (urllib.error.URLError, TimeoutError, socket.timeout) as exc:
        raise ModelError(f"网络错误或超时（{timeout:g}s）：{exc}") from exc


def _call_model(
    text: str,
    *,
    system_prompt: str,
    api_key: str,
    base_url: str,
    model: str,
    timeout: float,
    retry_hint: bool,
) -> str:
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": _build_user_message(text, retry=retry_hint)},
        ],
        "response_format": {"type": "json_object"},
        "temperature": 0.1,
        "top_p": 0.9,
        "max_tokens": 300,
        "stream": False,
    }
    raw = _http_post_json(base_url, payload, api_key, timeout)
    try:
        body = json.loads(raw)
        content = body["choices"][0]["message"]["content"]
    except (json.JSONDecodeError, KeyError, IndexError, TypeError) as exc:
        raise ModelError(f"模型响应结构异常：{raw[:200]}") from exc
    if not isinstance(content, str) or not content.strip():
        raise ModelError("模型返回了空内容")
    return content


def mock_classify(text: str) -> str:
    """离线假模型：只为在没有 API Key 时把「调用 → 解析 → 归一」整条链路跑通。"""
    fraud_hits = [word for word in _FRAUD_SIGNALS if word in text]
    has_time = bool(_TIME_RE.search(text))

    if fraud_hits:
        high = len(fraud_hits) >= 2 or any(word in fraud_hits for word in _HIGH_RISK_WORDS)
        payload = {
            "intent_type": "诈骗",
            "risk_level": "高" if high else "中",
            "summary": f"疑似诈骗：{'、'.join(fraud_hits[:2])}",
            "action_suggestion": {
                "type": "强提醒" if high else "气泡提示",
                "priority": "P0" if high else "P1",
                "bubble_text": "先别转！这可能是诈骗" if high else "这条信息有点可疑，先别急着操作",
            },
        }
    elif any(word in text for word in _EXPRESS_SIGNALS):
        payload = {
            "intent_type": "快递",
            "risk_level": "低",
            "summary": "有一条快递信息",
            "action_suggestion": {"type": "托盘红点", "priority": "P2", "bubble_text": ""},
        }
    elif has_time and any(word in text for word in _SCHEDULE_SIGNALS):
        payload = {
            "intent_type": "日程",
            "risk_level": "低",
            "summary": "有一条日程信息",
            "action_suggestion": {
                "type": "气泡提示",
                "priority": "P1",
                "bubble_text": "有一件事要记一下吗？",
            },
        }
    else:
        payload = {
            "intent_type": "无用",
            "risk_level": "低",
            "summary": "无实际待办的信息",
            "action_suggestion": {"type": "静默记录", "priority": "P3", "bubble_text": ""},
        }
    return json.dumps(payload, ensure_ascii=False)


def analyze(
    text: str,
    *,
    mock: bool = False,
    api_key: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
    model: str = DEFAULT_MODEL,
    timeout: float = 8.0,
    retry: bool = True,
    system_prompt: str | None = None,
) -> ParseOutcome:
    """一段文本 → ParseOutcome；硬失败抛 ModelError / ValueError。"""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("输入文本为空")

    if mock:
        return parse_ai_json(mock_classify(text))

    if not api_key:
        raise ModelError("未配置 DEEPSEEK_API_KEY（没 key 时请加 --mock 先跑通解析链路）")

    prompt = system_prompt if system_prompt is not None else load_system_prompt()
    last_error: ParseError | None = None
    for attempt in (1, 2):
        raw = _call_model(
            text,
            system_prompt=prompt,
            api_key=api_key,
            base_url=base_url,
            model=model,
            timeout=timeout,
            retry_hint=attempt == 2,
        )
        try:
            return parse_ai_json(raw)
        except ParseError as exc:
            last_error = exc
            if attempt == 1 and retry:
                print(f"[warn] 第 1 次返回不是合法 JSON，追加约束重试：{exc}", file=sys.stderr)
                continue
            break
    raise ModelError(f"2002 模型返回非法 JSON：{last_error}") from last_error


def render(outcome: ParseOutcome) -> str:
    data = outcome.data
    action = data["action_suggestion"]
    lines = [
        f"意图：{data['intent_type']} / 风险：{data['risk_level']}",
        f"动作：{action['type']}（{action['priority']}，{action['timeout_ms']} ms）",
        f"摘要：{data['summary']}",
    ]
    if action["bubble_text"]:
        lines.append(f"气泡：{action['bubble_text']}")
    lines.append("告警：" + ("、".join(outcome.issues) if outcome.issues else "无"))
    return "\n".join(lines)


def _expected_ok(row: dict, outcome: ParseOutcome) -> bool:
    want_intent = row.get("expect_intent")
    want_risk = row.get("expect_risk")
    if want_intent and outcome.data["intent_type"] != want_intent:
        return False
    if want_risk:
        allowed = want_risk if isinstance(want_risk, list) else [want_risk]
        if outcome.data["risk_level"] not in allowed:
            return False
    return True


def run_cases(path: Path, args: argparse.Namespace) -> int:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    failures = 0
    for row in rows:
        try:
            outcome = analyze(
                row["text"],
                mock=args.mock,
                api_key=args.api_key,
                base_url=args.base_url,
                model=args.model,
                timeout=args.timeout,
                retry=not args.no_retry,
            )
        except (ModelError, ValueError, ParseError) as exc:
            failures += 1
            print(f"[ERR ] {row.get('id', '?')} {exc}", file=sys.stderr)
            continue
        ok = _expected_ok(row, outcome)
        failures += 0 if ok else 1
        if args.json:
            print(json.dumps({"id": row.get("id"), "ok": ok, "data": outcome.data,
                              "issues": list(outcome.issues)}, ensure_ascii=False))
        else:
            mark = "OK  " if ok else "MISS"
            action = outcome.data["action_suggestion"]
            print(f"[{mark}] {row.get('id', '?')} {outcome.data['intent_type']}/"
                  f"{outcome.data['risk_level']} {action['priority']} | {outcome.data['summary']}")
    if not args.json:
        print(f"\n共 {len(rows)} 条，失败 {failures} 条")
    return 1 if (failures and args.strict) else 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="小伴意图识别联调脚本（DeepSeek）")
    parser.add_argument("--text", help="待识别的一段文本")
    parser.add_argument("--file", type=Path, help="JSONL 用例文件，每行含 text 与可选 expect_*")
    parser.add_argument("--mock", action="store_true", help="离线假模型，不调用 API")
    parser.add_argument("--json", action="store_true", help="只输出归一化后的 JSON")
    parser.add_argument("--strict", action="store_true", help="用例有失败时返回退出码 1")
    parser.add_argument("--model", default=os.environ.get("DEEPSEEK_MODEL", DEFAULT_MODEL))
    parser.add_argument("--base-url", default=os.environ.get("DEEPSEEK_BASE_URL", DEFAULT_BASE_URL))
    parser.add_argument("--timeout", type=float, default=8.0)
    parser.add_argument("--no-retry", action="store_true", help="关闭非法 JSON 的 1 次重试")
    args = parser.parse_args(argv)
    args.api_key = os.environ.get("DEEPSEEK_API_KEY", "").strip()

    if args.file:
        if not args.mock and not args.api_key:
            print("错误：未配置 DEEPSEEK_API_KEY（或用 --mock 跑离线链路）", file=sys.stderr)
            return 2
        return run_cases(args.file, args)

    text = args.text
    if not text and not sys.stdin.isatty():
        text = sys.stdin.read()
    if not text or not text.strip():
        parser.error("请用 --text / --file 或标准输入提供一段信息")

    try:
        outcome = analyze(
            text,
            mock=args.mock,
            api_key=args.api_key,
            base_url=args.base_url,
            model=args.model,
            timeout=args.timeout,
            retry=not args.no_retry,
        )
    except (ModelError, ValueError, ParseError) as exc:
        print(f"失败：{exc}", file=sys.stderr)
        return 2

    print(json.dumps(outcome.data, ensure_ascii=False, indent=2) if args.json else render(outcome))
    return 0


if __name__ == "__main__":
    sys.exit(main())
