"""小伴「后端与多端协同」服务端原型。

按 docs/API-Protocol.md V1.0 实现：
- POST /v1/analyze           分析文本 / 截图 Base64，落库后返回统一 AI JSON
- POST /v1/events/fraud      上报反诈事件，向绑定设备做 WebSocket 推送
- POST /v1/family/bind       子女账号绑定老人账号
- GET  /v1/messages/pending  断线重连后补拉未确认消息
- WS   /v1/ws                老人端 / 子女端长连接（心跳、ack、事件上报）
"""

__version__ = "1.0.0"
