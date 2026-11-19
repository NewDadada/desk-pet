# AI 意图识别模块（3 号）

输入一段杂乱的手机通知 / 短信 / 聊天记录，输出四个字段的标准 JSON，并归一成客户端可直接渲染的结构。

## 目录

| 文件 | 作用 |
|---|---|
| `prompts/system_prompt.txt` | System Prompt 正本（严格 JSON、诈骗优先、动作映射） |
| `parse.py` | 解析 + 归一化 + 协议自检（纯标准库） |
| `analyze.py` | 调 DeepSeek 的联调入口，含离线假模型 `--mock` |
| `test_parse.py` | 解析层单元测试，35 条，覆盖脏输出与兜底 |
| `cases.jsonl` | 10 条真实语料，带期望意图，用于端到端抽查 |

## 四字段契约

```json
{
  "intent_type": "日程 | 快递 | 诈骗 | 无用",
  "risk_level": "高 | 中 | 低",
  "summary": "≤ 20 字，什么事 + 什么时候",
  "action_suggestion": {
    "type": "静默记录 | 托盘红点 | 气泡提示 | 语音播报 | 强提醒",
    "priority": "P0 | P1 | P2 | P3",
    "bubble_text": "≤ 30 字，用「您」"
  }
}
```

解析时会补上 `action_suggestion.timeout_ms`（P0 固定 0，其余默认 8000），客户端据此自动收起。

## 动作由协议定，不由模型定

| intent | risk | type | priority |
|---|---|---|---|
| 诈骗 | 高 | 强提醒 | P0 |
| 诈骗 | 中 / 低 | 气泡提示 | P1 |
| 日程 | 任意 | 气泡提示 | P1 |
| 快递 | 任意 | 托盘红点 | P2 |
| 无用 | 低 / 中 | 静默记录 | P3 |
| 无用 | 高 | 气泡提示 | P1（模型自相矛盾，不静默） |

模型如果给出别的 `action_suggestion`，`normalize()` 会强制改回上表，并把 `action_type_overridden:旧值->新值` 记进 `issues`。**弹不弹全屏不能由模型一句话决定。**

## 跑起来

```powershell
# 1) 解析层自测（不需要网络和 Key）
python ai/test_parse.py -v

# 2) 离线跑通整条链路（假模型 → 解析 → 归一）
python ai/analyze.py --mock --text "我是社保局的，把钱转到安全账户"

# 3) 真调 DeepSeek
$env:DEEPSEEK_API_KEY = "sk-..."
python ai/analyze.py --text "您的快递已放至菜鸟驿站，取件码 8-2-3056"

# 4) 批量抽查 10 条语料，--strict 时有失败返回 1
python ai/analyze.py --file ai/cases.jsonl --strict
```

`--json` 只输出归一化后的 JSON，方便管道给后端；`--no-retry` 关闭非法 JSON 的 1 次重试。

环境变量：`DEEPSEEK_API_KEY`（必需）、`DEEPSEEK_BASE_URL`、`DEEPSEEK_MODEL`（默认 `deepseek-chat`）。

## 脏输出怎么兜底

| 情况 | 处理 | issues 标记 |
|---|---|---|
| 带 ` ```json ` 代码块 / 前后寒暄 | 剥壳后取第一个配平 JSON 对象 | — |
| 缺 `risk_level` | 按「高」（安全优先） | `risk_missing_default_high` |
| 缺 `intent_type` | 按「无用」 | `intent_missing` |
| 英文枚举 `FRAUD` / `HIGH` | 别名映射为中文 | — |
| 诈骗 + 低 | 提升为「中」，走 P1 | `fraud_low_escalated_to_medium` |
| 动作与判定表不符 | 强制修正 | `action_type_overridden:*` |
| summary 超 40 字 | 截断加省略号 | `summary_truncated` |
| 气泡里用「你」 | 换成「您」 | `bubble_tone_fixed` |
| 非 JSON / 数组 / 截断 | 抛 `ParseError` | 调用方重试 1 次，仍失败按 2002 |

## 边界

- 本模块只落地四字段；`docs/API-Protocol.md` V1.0 里的 `schema_version` / `source` / `privacy` / `entities` 由服务层补齐，属下一步。
- 不做 OCR、不做 TTS、不落库；只负责「文本进 → 结构出」。
- `risk_score` 暂未输出：四字段契约里没有它，等接入完整协议时再加，避免现在多一个没人消费的字段。
