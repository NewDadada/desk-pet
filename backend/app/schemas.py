"""Pydantic 数据模型：请求体、AI 结果、WebSocket 信封。

AI 结果模型刻意贴近 docs/API-Protocol.md 4.4 的 JSON Schema；
字段缺失的兜底不放在这里，而是放在 ai_parser.normalize（协议 4.5）。
"""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

PrivacyMode = Literal["cloud_allow", "local_only"]
IntentType = Literal["日程", "快递", "诈骗", "无用"]
RiskLevel = Literal["高", "中", "低"]
ActionType = Literal["静默记录", "托盘红点", "气泡提示", "语音播报", "强提醒"]
Priority = Literal["P0", "P1", "P2", "P3"]
Source = Literal["端侧", "云端"]
Role = Literal["elder", "family"]
FeedbackType = Literal["误报", "漏报", "正确", "不关心"]
DisplayStyle = Literal["气泡提示", "语音播报"]
CardStatus = Literal["pending", "done", "later", "dismissed"]


class Context(BaseModel):
    model_config = ConfigDict(extra="ignore")

    app: str | None = None
    trigger: Literal["notification", "clipboard", "manual", "screenshot"] | None = None
    device_time: str | None = None


class AnalyzeRequest(BaseModel):
    """POST /v1/analyze 请求体（协议 5.3）。"""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(min_length=1, max_length=64)
    session_id: str | None = Field(default=None, max_length=64)
    text: str = ""
    ocr_image_base64: str = ""
    ocr_text: str = ""
    privacy_mode: PrivacyMode = "cloud_allow"
    context: Context | None = None
    client_caps: list[str] = Field(default_factory=list)


class QuickAction(BaseModel):
    id: str
    label: str

    model_config = ConfigDict(extra="allow")


class ActionSuggestion(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: ActionType
    priority: Priority
    bubble_text: str = Field(default="", max_length=60)
    speech: str = ""
    timeout_ms: int = Field(default=0, ge=0)
    quick_actions: list[QuickAction] = Field(default_factory=list)


class Entities(BaseModel):
    model_config = ConfigDict(extra="allow")

    time: str | None = None
    time_text: str = ""
    location: str = ""
    item: str = ""
    deadline: str | None = None


class Privacy(BaseModel):
    model_config = ConfigDict(extra="allow")

    contains_sensitive: bool = False
    sensitive_types: list[str] = Field(default_factory=list)
    redacted_text: str = ""


class FraudDetail(BaseModel):
    model_config = ConfigDict(extra="allow")

    risk_signals: list[str] = Field(default_factory=list)
    hit_rules: list[str] = Field(default_factory=list)
    suggest_family_alert: bool = False
    family_alert_text: str = ""


class AiResult(BaseModel):
    """协议 4.3 定义的 AI 输出。"""

    model_config = ConfigDict(extra="allow")

    schema_version: str = "1.0"
    intent_type: IntentType
    intent_subtype: str | None = None
    intent_confidence: float = Field(default=0.5, ge=0, le=1)
    risk_level: RiskLevel
    risk_score: float = Field(default=0.0, ge=0, le=1)
    summary: str = Field(default="", max_length=40)
    action_suggestion: ActionSuggestion
    entities: Entities = Field(default_factory=Entities)
    card: dict[str, Any] | None = None
    reply_text: str = Field(default="", max_length=60)
    need_user_confirm: bool = True
    privacy: Privacy = Field(default_factory=Privacy)
    source: Source = "云端"
    expires_at: str | None = None
    fraud_detail: FraudDetail | None = None


class FraudEventRequest(BaseModel):
    """POST /v1/events/fraud 请求体。

    user_id 是老人账号；老人端自己上报时用自己的 token 即可。
    """

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(min_length=1, max_length=64)
    event_id: str | None = Field(default=None, max_length=64)
    risk_level: RiskLevel = "高"
    risk_signals: list[str] = Field(default_factory=list)
    summary: str | None = None
    elder_name: str | None = None
    handled: bool = False
    handled_action: str | None = None
    notify_family: bool = True


class BindRequest(BaseModel):
    """POST /v1/family/bind 请求体。"""

    model_config = ConfigDict(extra="ignore")

    elder_user_id: str = Field(min_length=1, max_length=64)
    family_user_id: str = Field(min_length=1, max_length=64)


class WsEnvelope(BaseModel):
    """协议 6.2 的消息信封。"""

    type: str
    msg_id: str
    ts: str
    ack_required: bool = False
    data: dict[str, Any] = Field(default_factory=dict)


class WsAck(BaseModel):
    type: Literal["ack"]
    msg_id: str
    data: dict[str, Any] = Field(default_factory=dict)


class FeedbackRequest(BaseModel):
    """POST /v1/feedback 请求体（协议 5.7）。"""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(min_length=1, max_length=64)
    request_id: str = Field(min_length=1, max_length=64)
    feedback: FeedbackType
    correct_intent: IntentType | None = None
    note: str = Field(default="", max_length=200)


class ChildMessageRequest(BaseModel):
    """POST /v1/family/messages 或 WS child.message 请求体（协议 6.5）。"""

    model_config = ConfigDict(extra="ignore")

    elder_user_id: str = Field(min_length=1, max_length=64)
    from_name: str = Field(default="家人", min_length=1, max_length=32)
    text: str = Field(default="", max_length=200)
    voice_url: str = Field(default="", max_length=512)
    display_style: DisplayStyle = "气泡提示"
    expire_at: str | None = None


class CardCreateRequest(BaseModel):
    """POST /v1/cards 请求体（老人确认保存待办卡片）。"""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(min_length=1, max_length=64)
    request_id: str | None = Field(default=None, max_length=64)
    title: str = Field(min_length=1, max_length=60)
    time_text: str = Field(default="", max_length=60)
    place_text: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=120)
    remind_at: list[str] = Field(default_factory=list)


class CardUpdateRequest(BaseModel):
    """PATCH /v1/cards/{card_id} 请求体。"""

    model_config = ConfigDict(extra="ignore")

    status: CardStatus


class TokenIssueRequest(BaseModel):
    """POST /v1/auth/token 请求体。"""

    model_config = ConfigDict(extra="ignore")

    user_id: str = Field(min_length=1, max_length=64)
    role: Role
    display_name: str | None = Field(default=None, max_length=32)


class FraudHandleRequest(BaseModel):
    """PATCH /v1/events/fraud/{event_id} 请求体：标记高危反诈事件处置结果。"""

    model_config = ConfigDict(extra="ignore")

    handled: bool = True
    handled_action: str = Field(default="confirmed", max_length=64)
