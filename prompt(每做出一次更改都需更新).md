# 桌宠项目 · 提示词文档

以后每做出一次更改都要更新新的提示词。

目前该项目分成四块，分别由 1 号（产品/项目经理），2 号（Android 端），3 号（AI 算法引擎）和 4 号（后端与多端协同）完成。

**每做出一次更改，都要更新提示词，标明步数和执行角色（1，2，3，4 号）。**

## 前置提示词

- **1 号**：我们正在开发一个桌宠软件，你作为 1 号（产品/项目经理）准备好接受我的提示词开始工作
- **2 号**：我们正在开发一个桌宠软件，你作为 2 号（Android 端），准备好接受我的提示词开始工作
- **3 号**：我们正在开发一个桌宠软件，你作为 3 号（AI 算法引擎），准备好接受我的提示词开始工作
- **4 号**：我们正在开发一个桌宠软件，你作为 4 号（后端与多端协同）准备好接受我的提示词开始工作

**格式： 步数· 执行人：提示词**

## 当前提示词顺序

### 1· 1号

我正在参加大学生软件创新大赛，项目是一个面向老年人和日常信息整理的 AI 桌宠（悬浮窗形式）。请帮我写一份精简版的产品需求文档（PRD），包含：

1. 核心用户画像与痛点；
2. 三大核心场景（信息整理、反诈拦截、子女关怀）的用户流程图；
3. 设计隐私安全机制（如何不打扰用户）。

另外，请帮我生成 5 个可以用于 Midjourney 的提示词，用来生成风格统一的 3D 桌宠（包含：正常待机、认真思考、警报闪烁、温馨互动四种状态）。

### 2· 1号

结合刚才的 PRD，现在需要你作为系统架构师，帮我制定一份《前后端与 AI 模块对接数据协议（V1.0 版）》。

要求：

- **AI 输出协议**：大模型分析用户输入后，必须严格返回 JSON。请定义具体的字段，必须包含：intent_type（如：日程、快递、诈骗、无用）、risk_level（高/中/低）、summary（摘要）、action_suggestion（桌宠动作建议，如：弹出气泡、报警、播放语音）。
- **Android 与后端通信协议**：定义标准的 HTTP POST 请求格式（包含用户 ID、文本内容、OCR 图片 Base64），以及 WebSocket 推送格式（用于子女端主动发消息或反诈强提醒）。

请给出一份完整的 JSON 示例（Mock 数据），包含一条正常的“吃药提醒”和一条“疑似诈骗”的返回数据。语言要通俗易懂，方便大学生团队直接照着写代码。

### 3· 2号

请用 Kotlin 写一个 Android 桌面悬浮窗（WindowManager）的完整基础代码。要求：

1. 可以在桌面自由拖动，松手后边缘自动吸附；
2. 点击悬浮窗时，弹出一个半透明气泡卡片展示文字（先用假数据测试）；
3. 请提供完整的 AndroidManifest.xml 权限配置和核心 Service 代码。

遇到权限报错，请告诉我具体的配置方法。

### 4· 3号

我要开发一个 AI 意图识别模块。请帮我写一个 System Prompt，要求大模型严格输出 JSON 格式。输入是一段杂乱的手机通知或聊天记录，模型需要判断其意图（日程、快递、诈骗风险、无用信息）。必须包含四个字段：intent_type、risk_level（高/中/低）、summary（一句话摘要）、action_suggestion。请确保大模型只输出 JSON 格式，不要输出任何多余解释。顺便帮我用 Python 写一个解析这个 JSON 的测试脚本。

### 5· 4号

请用 Python FastAPI 框架写一个基础后端。包含两个接口：

1. 接收 Android 端传来的文本和图片 Base64，先存入 SQLite 数据库，并调用 mock 的 AI 接口返回一段 JSON；
2. 实现一个简单的 WebSocket 服务。要求：当收到特定的“诈骗预警”请求时，通过 WebSocket 主动向绑定的 Android 端推送一条高风险的 JSON 消息。

请给出完整的 FastAPI 路由和 WebSocket 代码。

### 6· 4号

按《前后端与 AI 模块对接数据协议（V1.0）》补齐后端完整闭环与多端协同能力：

1. SQLite 新增 `feedbacks`、`fraud_events`、`cards` 表，以及 `ws_messages.ack_status` 兼容迁移；
2. 新增可切换 AI 适配层（`XIAOBAN_AI_PROVIDER=mock|deepseek|openai_compatible`），支持 8 秒超时返回 `2001`、上游不可用返回 `3001`，并在 `ai_parser` 补充英文枚举别名映射；
3. `POST /v1/analyze` 按协议优先采用 `ocr_text`，日志脱敏不打印原文，命中高危诈骗时自动向绑定的子女端推送脱敏 `fraud.alert`；
4. 补齐 `POST/GET /v1/feedback`、`GET /v1/family/bindings`、`DELETE /v1/family/bind`、`GET /v1/family/daily-report`（脱敏安心日报，支持可选 WS 推送）、`POST /v1/family/messages` 与 WS 上行 `child.message`、以及 `/v1/cards` 待办卡片 CRUD 与 `reminder.due` 到点提醒推送；
5. 补齐对应 pytest 测试并完成全量测试与 Uvicorn 启动冒烟验证。

### 7· 4号

将后端由联调原型升级为可参赛答辩的成品版本：

1. 实现标准 HS256 JWT 签发与校验（`POST /v1/auth/token`，支持 HTTP 与 WebSocket 握手，同时可通过 `XIAOBAN_ALLOW_LEGACY_TOKEN` 兼容旧版联调 token）；
2. 实现滑动窗口限流中间件（按协议 5.5 返回 HTTP 429 + `code=1004` + `Retry-After`）；
3. 新增懒加载 RapidOCR 截图文字提取模块（`app/ocr.py`），仅上传截图 Base64 时自动提取文字送入 AI 分析，失败优雅降级；
4. 实现后台定时提醒调度器（自动扫描 `cards.remind_at` 并防重复推送 `reminder.due`）与反诈事件处置接口（`PATCH /v1/events/fraud/{event_id}`，联动更新安心日报状态）；
5. 新增零外链内置双端实时演示台（`GET /demo`）、一键演示脚本（`tools/demo_flow.py`）、`.env.example`、`Dockerfile` 及 7 条新测试（全量 38 条测试通过）。
