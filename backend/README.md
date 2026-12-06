# 小伴后端 · 基础服务（FastAPI）

按 [`docs/API-Protocol.md`](../docs/API-Protocol.md) V1.0 落地的后端原型，覆盖 4 号方向（后端与多端协同）的第一块：

- **分析链路**：Android 传来文本 / 图片 Base64 → 先落 SQLite → 调用可切换的 AI 引擎（默认 Mock，可切 DeepSeek / OpenAI 兼容端点）→ 返回协议 JSON，命中高危诈骗时自动向绑定的子女端推送脱敏 `fraud.alert`；
- **推送链路**：反诈预警、子女关怀留言（`child.message`）、待办到点提醒（`reminder.due`）均通过 WebSocket 主动推送到绑定的老人端 / 子女端；
- **多端协同的底座**：设备注册、账号绑定/解绑、安心日报（`GET /v1/family/daily-report`）、用户纠错反馈（`POST /v1/feedback`）、待办卡片管理（`/v1/cards`）、消息落库、ack 状态记录、断线重连补拉、幂等。

> 默认 `XIAOBAN_AI_PROVIDER=mock`，离线即可跑通全部接口；联调真实大模型只需设置 `XIAOBAN_AI_PROVIDER=deepseek` 和 `DEEPSEEK_API_KEY`，解析和路由都不用动。

---

## 1. 目录结构

```
backend/
├── app/
│   ├── main.py            # FastAPI 入口：限流中间件、异常处理、定时清理与提醒调度、/demo 演示台
│   ├── config.py          # 环境变量配置（DB / AI Provider / JWT / 限流 / OCR / 调度）
│   ├── db.py              # SQLite 8 张表结构与读写（含安全字段迁移）
│   ├── schemas.py         # 请求体 / AI 结果 / WS 信封的 Pydantic 模型
│   ├── security.py        # 标准 HS256 JWT 签发与校验（兼容旧版 elder.u_1001 联调格式）
│   ├── rate_limit.py      # 滑动窗口限流器（429 + code=1004）
│   ├── ocr.py             # 懒加载 RapidOCR 截图文字提取兜底
│   ├── ai_client.py       # 可切换 AI 适配层（mock / deepseek / openai_compatible）
│   ├── mock_ai.py         # 关键词规则模拟大模型，输出协议 JSON
│   ├── ai_parser.py       # 剥 Markdown、英文枚举映射、枚举兜底、判定表校正、Schema 校验
│   ├── services.py        # 反诈分发、子女关怀留言、安心日报聚合、卡片到点提醒与调度
│   ├── ws_manager.py      # 连接管理、按 role 推送、写锁
│   ├── ws_messages.py     # 消息信封构造
│   ├── static/
│   │   └── demo.html      # 零外链双端实时联调与比赛答辩演示台（GET /demo）
│   └── routers/
│       ├── auth.py        # POST /v1/auth/token（HS256 JWT 签发）
│       ├── analyze.py     # POST /v1/analyze（含 OCR 兜底与高危自动联动推送子女）
│       ├── cards.py       # /v1/cards 待办卡片 CRUD + /remind 到点推送
│       ├── family.py      # 绑定管理 + GET /v1/family/daily-report + POST /v1/family/messages
│       ├── feedback.py    # POST/GET /v1/feedback 用户误报/漏报纠正
│       ├── fraud.py       # POST /v1/events/fraud + PATCH /v1/events/fraud/{event_id} 处置
│       ├── messages.py    # GET  /v1/messages/pending
│       └── ws.py          # WS   /v1/ws（JWT/旧 token 握手、ping/pong、ack、fraud.alert、child.message）
├── tests/                 # 38 个接口 / WebSocket / 协同 / 鉴权 / 限流 / OCR / 调度测试
├── tools/
│   ├── ws_client.py       # 带自动 ack、定时 ping 的 WS 演示客户端
│   └── demo_flow.py       # 一键端到端演示脚本（JWT -> 绑定 -> 反诈推子女 -> 处置 -> 留言 -> 日报）
├── .env.example           # 完整环境变量配置模板
├── Dockerfile             # 容器化一键部署文件
├── requirements.txt
├── pytest.ini
└── run.py                 # python run.py 等价于 uvicorn
```

---

## 2. 快速开始

要求 Python 3.10+。

```bash
cd backend
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
python run.py
# 或者: uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

打开 <http://127.0.0.1:8000/demo> 可直接进入**双端实时联调与比赛答辩演示台**（老人端桌宠 + 子女端安心守护 + 实时协议流）；打开 <http://127.0.0.1:8000/docs> 可直接在 Swagger 里调试全部接口。

也可在另开终端执行一键端到端命令行演示：

```bash
python tools/demo_flow.py http://127.0.0.1:8000
```

数据库默认在 `backend/data/xiaoban.db`，可用环境变量覆盖：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `XIAOBAN_DB_PATH` | `backend/data/xiaoban.db` | SQLite 文件路径 |
| `XIAOBAN_RETENTION_HOURS` | `24` | 原文保留时长，超时清空 |
| `XIAOBAN_MAX_TEXT_CHARS` | `2000` | 文本上限 |
| `XIAOBAN_MAX_IMAGE_B64` | `2097152` | 图片 Base64 上限（2 MB） |
| `XIAOBAN_AI_TIMEOUT_MS` | `8000` | 模型超时设置（超时返回 `2001` / HTTP 504） |
| `XIAOBAN_AI_PROVIDER` | `mock` | AI 引擎：`mock` / `deepseek` / `openai_compatible` |
| `XIAOBAN_AI_API_KEY` | 空 | 真实模型 Key（未设时回退读 `DEEPSEEK_API_KEY`） |
| `XIAOBAN_AI_BASE_URL` | `https://api.deepseek.com/v1/chat/completions` | OpenAI 兼容 Chat Completions 端点 |
| `XIAOBAN_AI_MODEL` | `deepseek-chat` | 模型名称（未设时回退读 `DEEPSEEK_MODEL`） |
| `XIAOBAN_LOG_LEVEL` | `INFO` | 日志级别 |

### 鉴权（标准 HS256 JWT + 联调兼容）

1. **标准 JWT（推荐，比赛与正式联调）**：调用 `POST /v1/auth/token` 签发，HTTP 请求头带 `Authorization: Bearer <jwt>`，WebSocket 用 `?token=<jwt>`；
2. **原型联调格式（向后兼容）**：当 `XIAOBAN_ALLOW_LEGACY_TOKEN=true`（默认）时，仍可直接用 `elder.u_1001` / `family.u_2002` 快捷调试；生产环境将 `XIAOBAN_ALLOW_LEGACY_TOKEN=false` 即可强制仅接受有效签名的未过期 JWT。

---

## 3. 接口一：`POST /v1/analyze`

接收文本和 / 或图片 Base64，先落库，再调用 Mock AI，返回协议 4.3 的 JSON。

### 3.1 文本请求

```bash
curl -X POST http://127.0.0.1:8000/v1/analyze \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer elder.u_1001" \
  -H "X-Request-Id: req_20261119_0001" \
  -d '{
    "user_id": "u_1001",
    "session_id": "s_20261119_01",
    "text": "妈，晚上八点记得吃降压药，一片，饭后吃",
    "privacy_mode": "cloud_allow",
    "context": {
      "app": "com.tencent.mm",
      "trigger": "manual",
      "device_time": "2026-11-19T17:00:00+08:00"
    },
    "client_caps": ["tts", "overlay", "ws"]
  }'
```

返回（节选）：

```json
{
  "code": 0,
  "message": "ok",
  "request_id": "req_20261119_0001",
  "server_time": "2026-11-19T17:00:12+08:00",
  "data": {
    "schema_version": "1.0",
    "intent_type": "日程",
    "intent_subtype": "用药",
    "intent_confidence": 0.86,
    "risk_level": "低",
    "risk_score": 0.02,
    "summary": "今晚8点降压药",
    "action_suggestion": {
      "type": "气泡提示",
      "priority": "P1",
      "bubble_text": "您今晚8点该吃降压药了，别忘了",
      "speech": "提醒您，今晚8点降压药",
      "timeout_ms": 8000,
      "quick_actions": [
        { "id": "done", "label": "吃了" },
        { "id": "later", "label": "等会儿" }
      ]
    },
    "entities": {
      "time": "2026-11-19T20:00:00+08:00",
      "time_text": "今晚8点",
      "location": "",
      "item": "降压药",
      "deadline": null
    },
    "card": {
      "title": "降压药",
      "time_text": "今晚8点",
      "place_text": "",
      "note": "",
      "remind_at": ["2026-11-19T19:55:00+08:00"]
    },
    "reply_text": "好，我记下了，到点提醒您。",
    "need_user_confirm": true,
    "privacy": {
      "contains_sensitive": false,
      "sensitive_types": [],
      "redacted_text": "妈，晚上八点记得吃降压药，一片，饭后吃"
    },
    "source": "云端",
    "expires_at": "2026-11-19T22:00:00+08:00",
    "fraud_detail": null
  }
}
```

### 3.2 图片请求

`ocr_image_base64` 放纯 Base64（不带 `data:image/...;base64,` 前缀，带了也会自动去掉）：

```json
{
  "user_id": "u_1001",
  "text": "",
  "ocr_image_base64": "/9j/4AAQSkZJRgABAQAAAQABAAD...",
  "privacy_mode": "cloud_allow"
}
```

图片上限按协议：Base64 字符串 ≤ 2 MB；超了返回 `1003`，Base64 不合法返回 `1001`。

### 3.3 幂等

同一个 `X-Request-Id` 重复请求，服务端不重复落库、不重复分析，直接返回上次结果：

```json
{
  "code": 4001,
  "message": "幂等命中：直接使用返回的 data",
  "data": { "...": "与第一次完全相同" }
}
```

HTTP 状态码是 `409`，客户端拿到后直接用 `data` 渲染，不要重复弹窗。

### 3.4 错误码

| code | HTTP | 场景 |
|---|---|---|
| `0` | 200 | 成功 |
| `1001` | 400 | 三个输入字段全空、文本超 2000 字、Base64 不合法、参数类型错 |
| `1002` | 401 | 需要 token 的接口 token 缺失 / 格式错 |
| `1003` | 413 | 图片 Base64 超过 2 MB |
| `2002` | 502 | 模型返回非法 JSON（Mock 不会触发，真模型会） |
| `4001` | 409 | 幂等命中 |

`code != 0` 时客户端要按协议 5.5 做兜底，不要死循环重试。

### 3.5 落库顺序

1. `analyze_requests` 存原始 `text`、`ocr_image_base64`、`ocr_text`、来源、上下文；
2. 调用 Mock AI；
3. `analysis_results` 存结论、`action_type`、`priority`、`redacted_text`、完整 `result_json`。

这样即使模型调用失败，也能从数据库看到「客户端确实发过这条请求」。

---

## 4. 接口二：反诈预警 + WebSocket 推送

### 4.1 先把子女账号和老人账号绑定

```bash
curl -X POST http://127.0.0.1:8000/v1/family/bind \
  -H "Authorization: Bearer family.u_2002" \
  -H "Content-Type: application/json" \
  -d '{"elder_user_id":"u_1001","family_user_id":"u_2002"}'
```

只有绑定过的子女账号，才会收到 `u_1001` 的 `fraud.alert`。

### 4.2 两端分别连 WebSocket

老人端：

```text
ws://127.0.0.1:8000/v1/ws?token=elder.u_1001&device_id=dev_android_01
```

子女端：

```text
ws://127.0.0.1:8000/v1/ws?token=family.u_2002&device_id=dev_family_01
```

用仓库里的演示客户端最省事：

```bash
python tools/ws_client.py "ws://127.0.0.1:8000/v1/ws?token=elder.u_1001&device_id=dev_demo"
```

它会自动打印收到的消息，并对 `ack_required=true` 的消息回 ack。

### 4.3 触发一次高危预警

```bash
curl -X POST http://127.0.0.1:8000/v1/events/fraud \
  -H "Authorization: Bearer elder.u_1001" \
  -H "Content-Type: application/json" \
  -H "X-Request-Id: req_fraud_0001" \
  -d '{
    "user_id": "u_1001",
    "risk_level": "高",
    "risk_signals": ["要求共享屏幕", "索要验证码", "提到安全账户"],
    "summary": "疑似冒充社保局诈骗",
    "handled": false
  }'
```

服务端会做三件事：

1. 给每个绑定的子女账号推 `fraud.alert`（脱敏，只有结论）；
2. 给老人自己的在线设备推 `risk.alert`（高危二次提醒）；
3. 两条消息都先写 `ws_messages`，对方不在线也能重连补拉。

子女端收到的帧：

```json
{
  "type": "fraud.alert",
  "msg_id": "msg_20261119_171012_7c1d",
  "ts": "2026-11-19T17:10:12+08:00",
  "ack_required": true,
  "data": {
    "event_id": "evt_20261119_171012_a1b2",
    "user_id": "u_1001",
    "elder_name": "老人",
    "risk_level": "高",
    "summary": "疑似冒充社保局诈骗",
    "risk_signals": ["要求共享屏幕", "索要验证码", "提到安全账户"],
    "happened_at": "2026-11-19T17:10:12+08:00",
    "handled": false,
    "suggested_action": "立即回拨老人，提醒不要转账"
  }
}
```

老人端收到的帧：

```json
{
  "type": "risk.alert",
  "msg_id": "msg_20261119_171012_b3c4",
  "ts": "2026-11-19T17:10:12+08:00",
  "ack_required": true,
  "data": {
    "event_id": "evt_20261119_171012_a1b2",
    "user_id": "u_1001",
    "risk_level": "高",
    "summary": "疑似冒充社保局诈骗",
    "bubble_text": "先别转！这可能是诈骗",
    "quick_actions": [
      { "id": "call_96110", "label": "打 96110" },
      { "id": "call_child", "label": "找孩子" },
      { "id": "cooldown", "label": "冷静 10 分钟" }
    ],
    "happened_at": "2026-11-19T17:10:12+08:00"
  }
}
```

> `data` 里没有短信原文、没有通话内容、没有金额。不是前端过滤掉的，是后端根本不下发。

### 4.4 客户端回 ack

收到 `ack_required=true` 的消息后 3 秒内：

```json
{
  "type": "ack",
  "msg_id": "msg_20261119_171012_7c1d",
  "ts": "2026-11-19T17:10:14+08:00",
  "data": { "status": "ok" }
}
```

服务端把 `ws_messages.acked_at` 写上，之后不再补拉。`status` 可取值 `ok` / `ignored` / `expired`（当前只记录，不改变重推逻辑）。

### 4.5 老人端也可以直接在 WS 上报预警

老年桌宠端本地规则命中后，不必再走 HTTP，直接在 WS 上发：

```json
{
  "type": "fraud.alert",
  "data": {
    "risk_level": "高",
    "risk_signals": ["索要验证码", "要求共享屏幕"],
    "summary": "老人接到可疑电话"
  }
}
```

服务端会转发给绑定的子女端，并给上报设备回一条：

```json
{
  "type": "system.notice",
  "msg_id": "msg_...",
  "ts": "...",
  "ack_required": false,
  "data": { "text": "已收到预警，正在通知家人", "event_id": "evt_..." }
}
```

### 4.6 心跳与断线重连

- 客户端每 30 秒发 `{"type":"ping","msg_id":"..."}`，服务端回 `pong`；
- 断线后按 1/2/4/8/16 秒退避重连（最多 5 次，客户端实现）；
- 重连成功后调：

```bash
curl "http://127.0.0.1:8000/v1/messages/pending?since=2026-11-19T17:00:00%2B08:00" \
  -H "Authorization: Bearer family.u_2002"
```

返回按当前 token 角色过滤的未 ack 消息，最多 100 条；客户端按 `msg_id` 去重。

### 4.7 HTTP 返回

```json
{
  "code": 0,
  "message": "ok",
  "request_id": "req_fraud_0001",
  "server_time": "2026-11-19T17:10:12+08:00",
  "data": {
    "event_id": "evt_20261119_171012_a1b2",
    "risk_level": "高",
    "happened_at": "2026-11-19T17:10:12+08:00",
    "family": {
      "bound_users": ["u_2002"],
      "messages": [
        { "user_id": "u_2002", "msg_id": "msg_...", "devices": ["dev_family_01"] }
      ]
    },
    "elder": {
      "user_id": "u_1001",
      "msg_id": "msg_...",
      "devices": ["dev_android_01"]
    },
    "offline_hint": null
  }
}
```

`devices` 为空、`offline_hint` 非空，表示对方不在线；消息已落库，重连后补拉即可。

---

## 5. 数据库表

| 表 | 作用 |
|---|---|
| `analyze_requests` | 原始请求：`text`、`ocr_image_base64`、`ocr_text`、`privacy_mode`、`context_json` |
| `analysis_results` | 分析结论：`intent_type`、`risk_level`、`action_type`、`redacted_text`、完整 `result_json` |
| `devices` | WS 连接时登记的设备：`device_id`、`user_id`、`role`、`last_seen_at` |
| `bindings` | 老人账号 ↔ 子女账号 |
| `ws_messages` | 推送出去的消息，`acked_at` 为空表示待补拉，`ack_status` 记录确认状态 |
| `feedbacks` | 用户误报 / 漏报 / 正确 / 不关心纠正记录（不存原文） |
| `fraud_events` | 反诈事件脱敏记录与处置状态，供安心日报聚合 |
| `cards` | 老人确认保存的日程 / 快递待办卡片，支持 `reminder.due` 推送 |

`text` / `ocr_image_base64` / `ocr_text` 超过 `XIAOBAN_RETENTION_HOURS` 后由后台任务每小时清空一次；`analysis_results` 里的结论和脱敏文本保留。

---

## 6. AI 结果的防御式解析

`app/ai_parser.py` 按协议 4.5 / 4.6 做了这几层兜底（都有单测）：

| 情况 | 处理 |
|---|---|
| 返回被 ```json 包裹 | 自动剥壳，取第一个 `{` 到最后一个 `}` |
| 不是合法 JSON | 抛 `AIFormatError`，路由重试 1 次后返回 `2002` |
| `intent_type` 不在字典 | 按「无用」处理并记录 `parse_warnings` |
| `risk_level` 缺失 / 未知 | 按「高」处理（安全优先） |
| `intent=诈骗` 但 `risk=低` | 强制提升为「中」，走 P1 气泡 |
| action / priority 与判定表不一致 | 按 intent × risk 判定表校正；P0 的 `timeout_ms` 强制为 0 |
| `summary` / `bubble_text` 超长 | 按协议截断（40 / 30 字） |

`parse_warnings` 是附加字段，客户端可忽略；它只用于联调时看模型哪里跑偏。

---

## 7. 测试

```bash
cd backend
python -m pytest
```

覆盖：

- 文本 / 图片分析、落库、幂等、参数校验、错误码；
- 绑定后 HTTP 触发推送，子女端与老人端各自收到正确帧；
- WS 上报预警转发、ping/pong、ack 后不再补拉、离线补拉；
- 未绑定子女、越权老人、缺 token 的权限分支；
- AI 解析的 Markdown 剥壳、枚举兜底、判定表校正。

---

## 8. Android 接入要点

老人端最小改动：

```kotlin
// 1) 分析
val body = """{"user_id":"u_1001","text":"$text","privacy_mode":"cloud_allow"}"""
val request = Request.Builder()
    .url("http://10.0.2.2:8000/v1/analyze")          // 真机换成电脑局域网 IP
    .addHeader("Authorization", "Bearer elder.u_1001")
    .addHeader("X-Request-Id", UUID.randomUUID().toString())
    .post(body.toRequestBody("application/json".toMediaType()))
    .build()

// 2) 长连接
val wsUrl = "ws://10.0.2.2:8000/v1/ws?token=elder.u_1001&device_id=dev_android_01"
val webSocket = OkHttpClient().newWebSocket(
    Request.Builder().url(wsUrl).build(),
    object : WebSocketListener() {
        override fun onMessage(webSocket: WebSocket, text: String) {
            // 解析 type：risk.alert -> 全屏强提醒；fraud.alert -> 只出现在子女端
            // ack_required=true 时 3 秒内回 ack
        }
    }
)
```

注意事项：

- 模拟器访问宿主机用 `10.0.2.2`，真机用电脑局域网 IP，并确认 Windows 防火墙放行 8000；
- `WebSocket` 断线重连后调用 `/v1/messages/pending`，按 `msg_id` 去重；
- Android 9+ 默认禁止明文 HTTP，调试时在 `network_security_config` 放行局域网地址，或后端上 HTTPS。

---

## 9. 与大规模生产部署的边界

| 项 | 当前成品实现 | 大规模生产扩展 |
|---|---|---|
| 鉴权 | 标准 HS256 JWT（`/v1/auth/token` 签发 + 验签 + 过期校验）+ 可关闭的联调兼容 | 接入外部用户中心 / Refresh Token 轮换 |
| AI 与 OCR | 可切换 Mock / DeepSeek / OpenAI 兼容 + RapidOCR 截图文字兜底 + 8s 超时(2001)/重试(2002) | 独立 GPU OCR / 多模态推理服务 |
| 限流 | 滑动窗口限流（429 + `code=1004` + `Retry-After`） | 分布式 Redis 限流 |
| 数据库 | SQLite WAL 8 张表 + 自动字段迁移 + 超期原文清理 | PostgreSQL / Redis（多实例共享状态） |
| 推送与调度 | 内存连接池 + SQLite 离线补拉 + 后台到点提醒自动调度器 | 多实例 + Redis Pub/Sub 或消息队列 |
| 演示与部署 | 内置 `/demo` 双端实时答辩台 + `demo_flow.py` + `Dockerfile` + `.env.example` | K8s / 云服务器 HTTPS + WSS |
