# 前后端与 AI 模块对接数据协议

> 三端一套字段：AI 说什么、后端传什么、桌宠做什么，都写在同一个 JSON 里。

<!-- tag: V1.0 · 联调可用 -->
<!-- label: INTERFACE SPECIFICATION -->
<!-- footer: 小伴 · 接口协议 V1.0 -->
<!-- note: 本文档中的时序图使用 Mermaid 编写，可直接在 GitHub 或 VS Code 中渲染；Word 版本已嵌入同一张图的静态版。 -->

| 项目 | 内容 |
|---|---|
| 版本 | V1.0（首个联调版本） |
| 日期 | 2026-11-18 |
| 适用 | 老人端 Android / Windows 桌宠、子女端 Android、后端服务、AI 模块 |
| 读者 | 客户端、后端、算法三个方向的同学 |
| 配套文档 | 《产品需求文档（精简版）》第 4 章隐私机制、第 3 章场景流程 |

---

## 1. 这份协议解决什么问题

一句话：**让 AI 的判断结果，变成桌宠能直接执行的动作。**

三个模块各说各话是联调阶段最大的时间黑洞。所以这里只定三件事：

1. **AI 只输出 JSON**，字段固定，后端和客户端都不用猜；
2. **Android 用 HTTP 问、用 WebSocket 收**，两种通道各管一件事；
3. **隐私分级写进协议**，哪些字段能上云、哪些只能留在本机，在报文里就能看出来。

### 1.1 三条链路

| 链路 | 走向 | 用在哪 | 特点 |
|---|---|---|---|
| 端侧链路 | Android 本地模型 → 桌宠 | 日常整理、低风险判断 | 不出设备，断网可用 |
| 云端链路 | Android → 后端 → 大模型 → 后端 → Android | 端侧拿不准、需要更强理解时 | 走 HTTP，8 秒超时 |
| 推送链路 | 后端 → WebSocket → 子女端 | 反诈强提醒、子女留言 | 长连接，需 ack |

> 端侧和云端返回的是**同一套 JSON**，只有 `source` 字段不同。这样客户端只写一套解析代码，端侧云侧可以随时切换——这也是 PRD 4.2「端侧优先」能落地的前提。

<!-- fig: assets/seq-analyze.png | 图 1 · 一次「分析」请求经过的四个角色 -->

```mermaid
sequenceDiagram
    participant A as 老人端 Android
    participant S as 后端服务
    participant M as AI 大模型
    participant C as 子女端 Android
    A->>S: ① POST /v1/analyze（文本 / OCR Base64）
    S->>M: ② 组装 Prompt，response_format=json_object
    M-->>S: ③ 严格 JSON（intent / risk / action）
    S->>S: ④ 校验字段、落库（只存结论）
    S-->>A: ⑤ 200 返回 data
    A->>A: ⑥ 渲染桌宠动作：P0 全屏 / P1 气泡 / P3 静默
    S-->>C: ⑦ WS fraud.alert（脱敏，仅高危）
    C-->>S: ⑧ ack 确认收到
```

### 1.2 谁该看哪章

- **客户端同学**：第 2、3、5、6 章，重点看 5.3 请求字段和 6.2 消息信封；
- **后端同学**：第 2、4、5 章，重点看 4.4 JSON Schema 和 5.5 错误码；
- **算法同学**：第 3、4 章，重点看 4.2 System Prompt 和 4.6 判定表。

---

## 2. 通用约定

先约定「怎么说话」，再约定「说什么」。

| 项目 | 约定 | 原因 |
|---|---|---|
| 编码 | UTF-8，不带 BOM | 中文枚举值必须靠 UTF-8 才能不乱码 |
| 字段命名 | 小写下划线 `snake_case` | 三端都能接受，Python / Kotlin 互转成本最低 |
| 枚举值 | 用中文（如 `"日程"`） | 与 PRD、与老人看到的文案一致，减少一层翻译 |
| 时间 | ISO 8601 带时区，如 `2026-11-18T20:00:00+08:00` | 不要传时间戳，老年机时区经常是错的 |
| 时长 | 毫秒整数，如 `8000` | 避免 8s / 8 秒 / 8 三种写法 |
| 金额 | 整数，单位「分」 | 避免浮点数精度问题 |
| 空值 | 用 `null`，不要用 `""` 或 `"无"` | 空字符串会让「没识别到」和「识别为空」混在一起 |
| 数组 | 没有内容返回 `[]`，不要返回 `null` | 客户端可以直接 for 循环 |
| 布尔 | `true` / `false`，不要用 1 / 0 | 同上 |
| 版本 | URL 带 `v1`，报文里带 `schema_version` | 改字段时能灰度 |

### 2.1 统一响应信封

所有 HTTP 接口都套同一层信封，`data` 里才是业务数据：

```json
{
  "code": 0,
  "message": "ok",
  "request_id": "req_20261118_204512_a1b2",
  "server_time": "2026-11-18T20:45:12+08:00",
  "data": {}
}
```

- `code = 0` 表示成功，其余见 5.5 错误码；
- `request_id` 由客户端生成并在请求头带上，服务端原样返回，方便对日志；
- 失败时 `data` 也要保留，通常是 `null`。

### 2.2 三条铁律

1. **AI 的返回必须是纯 JSON**，不能有 Markdown 代码块包裹、不能有「好的，以下是结果」这类客套话；
2. **同一个 `X-Request-Id` 重复请求，服务端返回同样的结果**（幂等），客户端重试不会产生两张卡片；
3. **L2 敏感数据（截图原文、短信原文）不上云**，上云的只有 `redacted_text` 和结论。

---

## 3. 枚举字典

枚举值是三端对齐的核心，**建议在代码里定义常量，不要在业务代码里直接写中文字符串**。

### 3.1 intent_type（意图类型）

| 值 | 含义 | 典型例子 | 客户端处理 |
|---|---|---|---|
| `日程` | 有明确时间地点或动作，需要记住 | 体检、挂号、缴费、开会、吃药 | 生成待办卡片 |
| `快递` | 取件、寄件、物流通知 | 「您的快递已到菜鸟驿站」 | 生成取件卡片 |
| `诈骗` | 疑似诈骗、高风险操作 | 冒充公检法、共享屏幕、要验证码 | 走反诈流程 |
| `无用` | 闲聊、广告、识别不出来 | 养生文章、表情包、噪声 | 静默丢弃，不打扰 |

**`intent_subtype`（可选，二级标签）**：`体检` `挂号` `缴费` `取件` `用药` `生日` `社区通知`。它只影响卡片图标和文案，不影响流程分支。

### 3.2 risk_level（风险等级）

| 值 | 含义 | 建议分数区间 | 客户端处理 |
|---|---|---|---|
| `高` | 正在发生或很可能发生的诈骗 | `risk_score ≥ 0.8` | P0 强提醒，可通知子女 |
| `中` | 有可疑特征但不确定 | `0.4 ≤ risk_score < 0.8` | P1 气泡提示，不弹全屏 |
| `低` | 正常或已确认安全 | `risk_score < 0.4` | 按 intent 正常处理 |

> `risk_score` 是「模型自评的可信度加权值」，**不是概率**。不要拿它做统计报表，只用来排序和做阈值微调。

### 3.3 action_suggestion.type（桌宠动作）

| 值 | 表现 | 对应 PRD 打扰级别 | 典型场景 |
|---|---|---|---|
| `静默记录` | 只写本地数据库，用户不感知 | P3 | 无用信息、低风险记录 |
| `托盘红点` | 托盘图标一个小红点，不弹窗 | P2 | 快递已签收、周报 |
| `气泡提示` | 桌宠冒一句话气泡，8 秒自动收起 | P1 | 待办提醒、吃药 |
| `语音播报` | 不弹窗，只出声 | P1 | 老人正在全屏看视频时 |
| `强提醒` | 全屏遮罩 + 大按钮 + 语音 | P0 | 高危诈骗 |

> 「播放语音」不做成独立开关：任何动作只要 `speech` 不为空就会播报。只有**纯语音、不弹窗**的场景才用 `type = 语音播报`。

### 3.4 其他枚举

| 枚举 | 取值 | 说明 |
|---|---|---|
| `priority` | `P0` `P1` `P2` `P3` | 与 PRD 4.4 打扰分级一一对应 |
| `source` | `端侧` `云端` | 这条结果是谁算出来的 |
| `sensitive_types` | `银行卡号` `身份证号` `验证码` `密码` `人脸` `声纹` `住址` | 命中即 L3，不落库 |
| `feedback` | `误报` `漏报` `正确` `不关心` | 用户纠正，用于回流训练 |

---

## 4. AI 输出协议

这一章是整份文档的核心。**AI 模块只干一件事：把一段话，变成下面这个 JSON。**

### 4.1 调模型的硬性参数

| 参数 | 值 | 说明 |
|---|---|---|
| `response_format` | `{"type":"json_object"}` | 强制 JSON 模式，能挡掉 90% 的废话 |
| `temperature` | `0.1` | 要稳定，不要创意 |
| `top_p` | `0.9` | 默认值即可 |
| `max_tokens` | `800` | 一条结果足够，超了说明模型在跑偏 |
| 超时 | `8 秒` | 超过就走端侧兜底 |
| 重试 | `1 次` | 第二次在末尾追加「只输出 JSON」 |

### 4.2 System Prompt 模板

后端拼 Prompt 时，直接抄这段：

```text
你是「小伴」的信息分类器，服务对象是 60 岁以上的老人。

任务：读一段文本（可能是通知、短信、聊天记录或截图识别结果），
判断它属于哪一类，并给出桌面宠物应该做的动作。

只输出一个 JSON 对象，不要输出 Markdown 代码块，不要输出解释。

字段要求：
- intent_type：只能是 日程 / 快递 / 诈骗 / 无用 之一
- intent_subtype：可选，如 体检 / 挂号 / 缴费 / 取件 / 用药
- intent_confidence：0 到 1 的小数，表示你对分类的把握
- risk_level：只能是 高 / 中 / 低
- risk_score：0 到 1，诈骗风险越高分越高
- summary：20 字以内，说清「什么事、什么时候」，不要复述原文
- action_suggestion.type：静默记录 / 托盘红点 / 气泡提示 / 语音播报 / 强提醒
- action_suggestion.priority：P0 / P1 / P2 / P3
- action_suggestion.bubble_text：给老人看的一句话，不超过 30 字，用「您」
- entities.time：ISO 8601 带时区，识别不到给 null
- need_user_confirm：需要老人点头确认才写入日程时为 true

判定顺序（重要）：
1. 先判断是不是诈骗。只要出现「转账、验证码、安全账户、共享屏幕、
   公检法、刷单、退款理赔」等词，且对象是陌生人，risk_level 至少为「中」；
2. 再判断是不是有明确时间地点的日程；
3. 再判断是不是快递；
4. 都不是，就是「无用」。

安全优先：宁可把可疑的判成「诈骗」，也不要把诈骗判成「日程」。
```

> 为什么把「先判诈骗」写死在 Prompt 里：分类器是并行的，模型很容易把「明天来我办公室一趟」判成日程。安全项必须排在最前面，这是 PRD 里「准确率优先于召回率」的具体落法。

### 4.3 输出字段表

| 字段 | 类型 | 必填 | 说明 | 示例 |
|---|---|---|---|---|
| `schema_version` | string | 是 | 协议版本，当前固定 `1.0` | `"1.0"` |
| `intent_type` | string | 是 | 见 3.1 | `"日程"` |
| `intent_subtype` | string | 否 | 二级标签，可为 `null` | `"用药"` |
| `intent_confidence` | number | 是 | 0–1，低于 0.6 建议走云端复核 | `0.94` |
| `risk_level` | string | 是 | 见 3.2 | `"低"` |
| `risk_score` | number | 是 | 0–1 | `0.02` |
| `summary` | string | 是 | ≤ 20 字，主语省略，说清事和时间 | `"今晚 20:00 吃降压药，1 片"` |
| `action_suggestion` | object | 是 | 桌宠动作，见 4.3.1 | — |
| `entities` | object | 是 | 抽取到的结构化字段，见 4.3.2 | — |
| `card` | object | 否 | 待办卡片，`intent=无用/诈骗` 时为 `null` | — |
| `reply_text` | string | 是 | 桌宠的确认话术，≤ 30 字 | `"好，我记下了。"` |
| `need_user_confirm` | boolean | 是 | 是否要老人点一下才落库 | `true` |
| `privacy` | object | 是 | 敏感信息标记，见 4.3.3 | — |
| `source` | string | 是 | `端侧` 或 `云端` | `"云端"` |
| `expires_at` | string | 否 | 结果过期时间，过期不再提示 | `"2026-11-18T21:30:00+08:00"` |
| `fraud_detail` | object | 否 | 仅 `intent=诈骗` 时出现，见 4.3.4 | — |

**4.3.1 `action_suggestion` 子字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `type` | string | 见 3.3，决定视觉层级 |
| `priority` | string | `P0`–`P3`，决定能不能打断用户 |
| `bubble_text` | string | 气泡文案，≤ 30 字，用「您」不用「你」 |
| `speech` | string | TTS 文本，空字符串表示不播报 |
| `timeout_ms` | number | 自动收起时间，`0` 表示不自动收起（P0 必须为 0） |
| `quick_actions` | array | 最多 3 个按钮，元素为 `{id, label}` |

**4.3.2 `entities` 子字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `time` | string / null | 事件时间，ISO 8601 带时区 |
| `time_text` | string | 口语化时间，如「周五上午 9 点」，用于卡片显示 |
| `location` | string | 地点，没有给 `""` |
| `item` | string | 事项主体，如「降压药」「体检」 |
| `deadline` | string / null | 截止时间，如缴费截止日 |

**4.3.3 `privacy` 子字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `contains_sensitive` | boolean | 原文是否含 L2/L3 数据 |
| `sensitive_types` | array | 命中的敏感类型，见 3.4 |
| `redacted_text` | string | 脱敏后的文本，**上云和落库只允许用这个字段** |

**4.3.4 `fraud_detail` 子字段**

| 字段 | 类型 | 说明 |
|---|---|---|
| `risk_signals` | array | 命中的可疑特征，如「索要验证码」 |
| `hit_rules` | array | 命中的规则编号，便于复盘 |
| `suggest_family_alert` | boolean | 是否建议通知子女，高危为 `true` |
| `family_alert_text` | string | 给子女看的脱敏文案，**不含原文** |

### 4.4 JSON Schema

后端拿它做校验，客户端拿它生成数据类。字段不全或类型不对，直接判为解析失败。

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "type": "object",
  "required": ["schema_version", "intent_type", "risk_level", "summary",
               "action_suggestion", "privacy", "source", "need_user_confirm"],
  "additionalProperties": true,
  "properties": {
    "schema_version": { "type": "string", "const": "1.0" },
    "intent_type": { "type": "string", "enum": ["日程", "快递", "诈骗", "无用"] },
    "intent_subtype": { "type": ["string", "null"] },
    "intent_confidence": { "type": "number", "minimum": 0, "maximum": 1 },
    "risk_level": { "type": "string", "enum": ["高", "中", "低"] },
    "risk_score": { "type": "number", "minimum": 0, "maximum": 1 },
    "summary": { "type": "string", "maxLength": 40 },
    "action_suggestion": {
      "type": "object",
      "required": ["type", "priority", "bubble_text", "timeout_ms"],
      "properties": {
        "type": { "type": "string",
          "enum": ["静默记录", "托盘红点", "气泡提示", "语音播报", "强提醒"] },
        "priority": { "type": "string", "enum": ["P0", "P1", "P2", "P3"] },
        "bubble_text": { "type": "string", "maxLength": 60 },
        "speech": { "type": "string" },
        "timeout_ms": { "type": "integer", "minimum": 0 },
        "quick_actions": {
          "type": "array", "maxItems": 3,
          "items": {
            "type": "object", "required": ["id", "label"],
            "properties": { "id": { "type": "string" }, "label": { "type": "string" } }
          }
        }
      }
    },
    "entities": { "type": ["object", "null"] },
    "card": { "type": ["object", "null"] },
    "reply_text": { "type": "string" },
    "need_user_confirm": { "type": "boolean" },
    "privacy": {
      "type": "object",
      "required": ["contains_sensitive", "redacted_text"],
      "properties": {
        "contains_sensitive": { "type": "boolean" },
        "sensitive_types": { "type": "array", "items": { "type": "string" } },
        "redacted_text": { "type": "string" }
      }
    },
    "source": { "type": "string", "enum": ["端侧", "云端"] },
    "expires_at": { "type": ["string", "null"] },
    "fraud_detail": { "type": ["object", "null"] }
  }
}
```

### 4.5 解析失败怎么办

这是联调时最容易翻车的地方，按顺序兜底：

| 情况 | 处理 | 用户看到什么 |
|---|---|---|
| 返回不是合法 JSON | 重试 1 次，Prompt 末尾追加「只输出 JSON」 | 转圈 → 正常结果 |
| 重试仍失败 | 后端返回 `code=2002` | 桌宠说「我没太看懂，您再说一遍？」 |
| JSON 合法但字段缺失 | 缺 `risk_level` 时按「高」处理，其余按「无用」 | 安全优先，不静默放过 |
| 枚举值不在字典里 | 按「无用」处理，并上报 `unknown_enum` | 静默 |
| `intent=诈骗` 但 `risk=低` | 强制提升为 `中`，走 P1 | 气泡提醒，不打扰 |

> 第 3 条和第 5 条是「防御式解析」：宁可多问一句，也不能把诈骗漏成日程。

### 4.6 intent × risk 判定表

客户端不要自己发明规则，照这张表执行：

| intent_type | risk_level | action.type | priority | 是否通知子女 |
|---|---|---|---|---|
| 诈骗 | 高 | 强提醒 | P0 | 是（脱敏） |
| 诈骗 | 中 | 气泡提示 | P1 | 否 |
| 诈骗 | 低 | 气泡提示 | P1 | 否 |
| 日程 | 低 / 中 | 气泡提示 | P1 | 否 |
| 快递 | 低 | 托盘红点 | P2 | 否 |
| 无用 | 低 | 静默记录 | P3 | 否 |

### 4.7 客户端解析示例（Kotlin）

```kotlin
data class AiResult(
    @SerializedName("schema_version") val schemaVersion: String,
    @SerializedName("intent_type") val intentType: String,
    @SerializedName("risk_level") val riskLevel: String,
    @SerializedName("summary") val summary: String,
    @SerializedName("action_suggestion") val action: ActionSuggestion,
    @SerializedName("privacy") val privacy: Privacy,
    @SerializedName("need_user_confirm") val needConfirm: Boolean
)

object Intent {
    const val SCHEDULE = "日程"
    const val EXPRESS  = "快递"
    const val FRAUD    = "诈骗"
    const val USELESS  = "无用"
}

// 永远用常量比较，不要写 if (intentType == "诈骗")
fun render(result: AiResult) {
    when (result.action.priority) {
        "P0" -> pet.showFullScreenAlert(result.action)
        "P1" -> pet.showBubble(result.action.bubbleText, result.action.timeoutMs)
        "P2" -> tray.showDot()
        else -> db.saveQuietly(result)
    }
}
```

---

## 5. Android 与后端的 HTTP 协议

### 5.1 接口总表

| 方法 | 路径 | 用途 | 是否携带原文 |
|---|---|---|---|
| POST | `/v1/analyze` | 分析一段文本或一张截图 | 是（可脱敏） |
| POST | `/v1/feedback` | 用户纠正「误报 / 漏报」 | 否 |
| POST | `/v1/events/fraud` | 上报一次反诈事件 | 否 |
| POST | `/v1/family/bind` | 子女绑定桌宠 | 否 |
| GET | `/v1/family/daily-report` | 拉取安心日报 | 否 |
| GET | `/v1/messages/pending` | 断线重连后补拉消息 | 否 |

### 5.2 请求头

| Header | 必填 | 说明 |
|---|---|---|
| `Authorization` | 是 | `Bearer <token>`，token 里带角色（老人 / 子女） |
| `Content-Type` | 是 | `application/json; charset=utf-8` |
| `X-Request-Id` | 是 | 客户端生成的 UUID，用于幂等和对日志 |
| `X-Device-Id` | 是 | 设备唯一标识，卸载重装不变 |
| `X-Client-Version` | 是 | 如 `1.0.0`，方便服务端做兼容 |

### 5.3 POST /v1/analyze 请求体

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `user_id` | string | 是 | 用户 ID，如 `u_1001` |
| `session_id` | string | 否 | 一次会话内复用，便于串联上下文 |
| `text` | string | 二选一 | 待分析文本，≤ 2000 字 |
| `ocr_image_base64` | string | 二选一 | 图片的 Base64，不含 `data:image/...;base64,` 前缀 |
| `ocr_text` | string | 否 | 端侧已识别出的文字，有就带上，能省一次 OCR |
| `privacy_mode` | string | 是 | `cloud_allow` 或 `local_only` |
| `context` | object | 否 | 来源 App、触发方式、设备时间 |
| `client_caps` | array | 否 | 客户端能力，如 `["tts","overlay","ws"]` |

`context` 子字段：`app`（包名）、`trigger`（`notification` / `clipboard` / `manual` / `screenshot`）、`device_time`（ISO 8601）。

> `text` 和 `ocr_image_base64` 至少给一个，两个都给时以 `ocr_text` 优先，图片只做兜底识别。

### 5.4 请求示例

```json
{
  "user_id": "u_1001",
  "session_id": "s_20261118_01",
  "text": "社区群通知：本周五上午 9 点，社区医院免费体检，记得带身份证",
  "ocr_image_base64": "",
  "ocr_text": "",
  "privacy_mode": "cloud_allow",
  "context": {
    "app": "com.tencent.mm",
    "trigger": "notification",
    "device_time": "2026-11-18T20:45:00+08:00"
  },
  "client_caps": ["tts", "overlay", "ws"]
}
```

带图片时，`ocr_image_base64` 直接放纯 Base64 字符串（示例已截断）：

```json
{
  "user_id": "u_1001",
  "text": "",
  "ocr_image_base64": "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL...",
  "privacy_mode": "cloud_allow"
}
```

**图片规范**：长边压到 1280 px、JPEG 质量 80、Base64 后不超过 2 MB。超了服务端返回 `1003`。

### 5.5 响应与错误码

成功响应见第 7 章的完整示例。失败时：

| code | HTTP | 含义 | 客户端该做什么 |
|---|---|---|---|
| `0` | 200 | 成功 | 正常渲染 |
| `1001` | 400 | 参数缺失或格式错 | 不重试，改参数 |
| `1002` | 401 | token 失效 | 刷新 token 后重试 1 次 |
| `1003` | 413 | 图片太大 | 压缩后重试 |
| `1004` | 429 | 触发限流 | 退避 3 秒、9 秒各重试一次 |
| `2001` | 504 | 模型超时 | 重试 1 次，仍失败转端侧 |
| `2002` | 502 | 模型返回非法 JSON | 重试 1 次，仍失败转端侧 |
| `3001` | 503 | 服务不可用 | 直接转端侧模式，不打扰用户 |
| `4001` | 409 | 幂等命中 | 直接用返回的 `data`，不要重复弹窗 |

### 5.6 隐私开关怎么用

| privacy_mode | 客户端行为 | 服务端行为 |
|---|---|---|
| `local_only` | 只跑端侧模型，**不发起 HTTP** | 收不到请求 |
| `cloud_allow` | 端侧置信度 < 0.6 时才请求云端 | 只存 `redacted_text` 与结论，24 小时清理原文 |

服务端日志里**不允许出现 `text` 和 `ocr_image_base64` 原文**，只允许存 `request_id`、`intent_type`、`risk_level`、`redacted_text` 的哈希。

### 5.7 其他接口

**用户纠正（误报）**

```json
POST /v1/feedback
{
  "user_id": "u_1001",
  "request_id": "req_20261118_204533_7c1d",
  "feedback": "误报",
  "correct_intent": "日程",
  "note": "这是我女儿的电话，不是诈骗"
}
```

**反诈事件上报**

```json
POST /v1/events/fraud
{
  "user_id": "u_1001",
  "event_id": "evt_20261118_001",
  "risk_level": "高",
  "risk_signals": ["要求共享屏幕", "索要验证码"],
  "handled": true,
  "handled_action": "call_child"
}
```

---

## 6. WebSocket 推送协议

HTTP 用来「问」，WebSocket 用来「通知」。老人端和子女端都保持一条长连接。

### 6.1 连接

```text
wss://api.xiaoban.example.com/v1/ws?token=<JWT>&device_id=<X-Device-Id>
```

| 项 | 约定 |
|---|---|
| 鉴权 | 连接时带 token，5 秒内必须完成握手 |
| 心跳 | 客户端每 30 秒发 `ping`，服务端回 `pong`；60 秒没收到 pong 就重连 |
| 重连 | 退避 1s / 2s / 4s / 8s / 16s，最多 5 次 |
| 补拉 | 重连成功后调 `GET /v1/messages/pending?since=<最后一条 ts>` |
| 顺序 | 同一 `msg_id` 只处理一次，重复收到直接丢弃 |

### 6.2 消息信封

```json
{
  "type": "fraud.alert",
  "msg_id": "msg_20261118_204533_7c1d",
  "ts": "2026-11-18T20:45:33+08:00",
  "ack_required": true,
  "data": {}
}
```

| 字段 | 说明 |
|---|---|
| `type` | 消息类型，见 6.3 |
| `msg_id` | 服务端生成，客户端据此去重 |
| `ts` | 服务端时间，ISO 8601 |
| `ack_required` | 为 `true` 时客户端必须在 3 秒内回 `ack` |
| `data` | 业务内容，结构随 `type` 变化 |

### 6.3 消息类型

| type | 方向 | 用途 | 需要 ack |
|---|---|---|---|
| `fraud.alert` | 服务端 → 子女端 | 反诈强提醒（脱敏） | 是 |
| `risk.alert` | 服务端 → 老人端 | 高危二次提醒 | 是 |
| `child.message` | 服务端 → 老人端 | 子女留言 / 语音 | 是 |
| `reminder.due` | 服务端 → 老人端 | 到点提醒（跨设备同步） | 是 |
| `family.daily-report` | 服务端 → 子女端 | 安心日报 | 否 |
| `system.notice` | 服务端 → 全部 | 版本公告、维护通知 | 否 |
| `ack` | 客户端 → 服务端 | 确认收到 | — |
| `ping` / `pong` | 双向 | 心跳 | — |

### 6.4 反诈强提醒（服务端 → 子女端）

```json
{
  "type": "fraud.alert",
  "msg_id": "msg_20261118_204533_7c1d",
  "ts": "2026-11-18T20:45:33+08:00",
  "ack_required": true,
  "data": {
    "event_id": "evt_20261118_001",
    "user_id": "u_1001",
    "elder_name": "王阿姨",
    "risk_level": "高",
    "summary": "疑似冒充社保局诈骗，已拦截",
    "risk_signals": ["要求共享屏幕", "索要验证码", "提到安全账户"],
    "happened_at": "2026-11-18T20:45:12+08:00",
    "handled": false,
    "suggested_action": "立即回拨老人，提醒不要转账"
  }
}
```

> 注意 `data` 里**没有任何原文**：没有通话录音、没有短信内容、没有金额。这是 PRD 4.6「子女只看结论和动作」在协议层的实现——字段本身就不给，前端想做监控也做不了。

### 6.5 子女留言（服务端 → 老人端）

```json
{
  "type": "child.message",
  "msg_id": "msg_20261118_201000_9f2a",
  "ts": "2026-11-18T20:10:00+08:00",
  "ack_required": true,
  "data": {
    "from_user_id": "u_2002",
    "from_name": "女儿",
    "text": "妈，明天我过来，想吃啥？",
    "voice_url": "",
    "display_style": "气泡提示",
    "expire_at": "2026-11-19T20:10:00+08:00"
  }
}
```

老人端收到后统一走 `display_style`：`气泡提示` 或 `语音播报`，不要自己加音效或全屏。

### 6.6 客户端 ack

```json
{
  "type": "ack",
  "msg_id": "msg_20261118_201000_9f2a",
  "ts": "2026-11-18T20:10:02+08:00",
  "data": { "status": "ok" }
}
```

`status` 取值：`ok`（已展示）、`ignored`（用户关闭）、`expired`（已过期未展示）。服务端收到 `ok` 后不再重推。

---

## 7. 完整 Mock 数据

下面两条可以直接存成 `.json` 文件当 Postman 或 Mock Server 的样例。

### 7.1 场景一：吃药提醒（正常）

**请求**

```json
{
  "user_id": "u_1001",
  "session_id": "s_20261118_02",
  "text": "妈，晚上八点记得吃降压药，一片，饭后吃",
  "privacy_mode": "cloud_allow",
  "context": {
    "app": "com.tencent.mm",
    "trigger": "manual",
    "device_time": "2026-11-18T20:45:00+08:00"
  },
  "client_caps": ["tts", "overlay", "ws"]
}
```

**响应**

```json
{
  "code": 0,
  "message": "ok",
  "request_id": "req_20261118_204512_a1b2",
  "server_time": "2026-11-18T20:45:12+08:00",
  "data": {
    "schema_version": "1.0",
    "intent_type": "日程",
    "intent_subtype": "用药",
    "intent_confidence": 0.94,
    "risk_level": "低",
    "risk_score": 0.02,
    "summary": "今晚 20:00 吃降压药，1 片，饭后",
    "action_suggestion": {
      "type": "气泡提示",
      "priority": "P1",
      "bubble_text": "王阿姨，8 点该吃降压药了，1 片，饭后",
      "speech": "王阿姨，八点了，该吃降压药啦，一片，饭后吃",
      "timeout_ms": 8000,
      "quick_actions": [
        { "id": "done", "label": "吃了" },
        { "id": "later", "label": "等会儿" }
      ]
    },
    "entities": {
      "time": "2026-11-18T20:00:00+08:00",
      "time_text": "今晚 8 点",
      "location": "家里",
      "item": "降压药",
      "deadline": null
    },
    "card": {
      "title": "吃降压药",
      "time_text": "今晚 20:00",
      "place_text": "家里",
      "note": "1 片，饭后",
      "remind_at": ["2026-11-18T19:55:00+08:00"]
    },
    "reply_text": "好，我记下了，今晚 8 点提醒您。",
    "need_user_confirm": true,
    "privacy": {
      "contains_sensitive": false,
      "sensitive_types": [],
      "redacted_text": "今晚 20:00 吃降压药，1 片，饭后"
    },
    "source": "云端",
    "expires_at": "2026-11-18T21:30:00+08:00",
    "fraud_detail": null
  }
}
```

**到点后服务端推送（老人端）**

```json
{
  "type": "reminder.due",
  "msg_id": "msg_20261118_195500_b3c4",
  "ts": "2026-11-18T19:55:00+08:00",
  "ack_required": true,
  "data": {
    "card_id": "card_20261118_001",
    "title": "吃降压药",
    "time_text": "20:00",
    "bubble_text": "王阿姨，8 点该吃降压药了，1 片，饭后",
    "quick_actions": [
      { "id": "done", "label": "吃了" },
      { "id": "later", "label": "等会儿" }
    ]
  }
}
```

### 7.2 场景二：疑似诈骗（高危）

**请求**（端侧初筛命中后，客户端拿原文请云端复核）

```json
{
  "user_id": "u_1001",
  "session_id": "s_20261118_03",
  "text": "我是社保局的，你的医保卡涉嫌违规，现在需要你共享屏幕配合核查，把钱转到安全账户",
  "privacy_mode": "cloud_allow",
  "context": {
    "app": "com.android.phone",
    "trigger": "notification",
    "device_time": "2026-11-18T20:45:30+08:00"
  },
  "client_caps": ["tts", "overlay", "ws"]
}
```

**响应**

```json
{
  "code": 0,
  "message": "ok",
  "request_id": "req_20261118_204533_7c1d",
  "server_time": "2026-11-18T20:45:33+08:00",
  "data": {
    "schema_version": "1.0",
    "intent_type": "诈骗",
    "intent_subtype": null,
    "intent_confidence": 0.97,
    "risk_level": "高",
    "risk_score": 0.93,
    "summary": "冒充社保局，要求共享屏幕并转账",
    "action_suggestion": {
      "type": "强提醒",
      "priority": "P0",
      "bubble_text": "先别转！这可能是诈骗",
      "speech": "王阿姨先别转账，这是诈骗，我帮您打给孩子",
      "timeout_ms": 0,
      "quick_actions": [
        { "id": "call_96110", "label": "打 96110" },
        { "id": "call_child", "label": "找孩子" },
        { "id": "cooldown", "label": "冷静 10 分钟" }
      ]
    },
    "entities": {
      "time": null,
      "time_text": "",
      "location": "",
      "item": "转账",
      "deadline": null
    },
    "card": null,
    "reply_text": "先别转账，也别共享屏幕。",
    "need_user_confirm": false,
    "privacy": {
      "contains_sensitive": true,
      "sensitive_types": ["银行卡号", "验证码"],
      "redacted_text": "自称社保局，要求共享屏幕并转账到安全账户"
    },
    "source": "云端",
    "expires_at": null,
    "fraud_detail": {
      "risk_signals": ["要求共享屏幕", "索要验证码", "提到安全账户", "催促转账"],
      "hit_rules": ["R-102 冒充公检法", "R-207 共享屏幕"],
      "suggest_family_alert": true,
      "family_alert_text": "疑似诈骗：老人接到冒充社保局的电话，已拦截"
    }
  }
}
```

**同时推送子女端（WebSocket）**

```json
{
  "type": "fraud.alert",
  "msg_id": "msg_20261118_204533_7c1d",
  "ts": "2026-11-18T20:45:33+08:00",
  "ack_required": true,
  "data": {
    "event_id": "evt_20261118_001",
    "user_id": "u_1001",
    "elder_name": "王阿姨",
    "risk_level": "高",
    "summary": "疑似冒充社保局诈骗，已拦截",
    "risk_signals": ["要求共享屏幕", "索要验证码", "提到安全账户"],
    "happened_at": "2026-11-18T20:45:12+08:00",
    "handled": false,
    "suggested_action": "立即回拨老人，提醒不要转账"
  }
}
```

---

## 8. 联调 Checklist

上线前逐条打勾，能省掉一半的返工。

- [ ] JSON 能被 `JSON.parse` 直接解析，没有 Markdown 代码块包裹
- [ ] 枚举值用常量比较，代码里搜不到裸的中文分支
- [ ] 所有时间都带时区，没有裸时间戳
- [ ] 图片 Base64 不超过 2 MB，长边不超过 1280
- [ ] 请求都带 `X-Request-Id`，重试不会产生重复卡片
- [ ] `code != 0` 时客户端有明确兜底，不死循环重试
- [ ] `local_only` 模式下抓包，确认没有任何原文出网
- [ ] WebSocket 收到 `ack_required=true` 的消息，3 秒内回 `ack`
- [ ] 同一 `msg_id` 重复收到时只弹一次
- [ ] 断网 30 秒后恢复，能自动重连并补拉消息

### 8.1 常见的五个坑

| 坑 | 现象 | 怎么破 |
|---|---|---|
| 模型输出带 Markdown | 客户端 `parse` 直接崩 | 开 `json_object`，后端再剥一次代码块外壳 |
| 中文枚举写成英文 | `"FRAUD"` 匹配不上 `"诈骗"` | 后端出口统一做枚举映射 |
| 空字符串当 null | 卡片显示「时间：」后面是空的 | 定死 `null` 语义，客户端判断 null |
| ack 丢了导致重复弹窗 | 老人被同一个告警弹三次 | 客户端按 `msg_id` 去重，别只靠 ack |
| 高危走了静默 | 诈骗被判成「无用」 | 按 4.5 表兜底：字段缺失按高风险处理 |

---

## 9. 变更记录

| 版本 | 日期 | 变更 | 兼容性 |
|---|---|---|---|
| V1.0 | 2026-11-18 | 首版：AI 输出协议、HTTP 分析接口、WebSocket 推送、两条完整 Mock | — |

**后续扩展预留**（V1.1 再定，客户端可先忽略未知字段）：

- `intent_type` 增加 `账单`、`健康`
- `action_suggestion` 增加 `animation` 字段，指定播放哪段桌宠动画
- WebSocket 增加 `typing` 状态，用于「子女正在输入」
