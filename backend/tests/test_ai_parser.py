from __future__ import annotations

import json

import pytest
from pydantic import ValidationError

from app.ai_parser import AIFormatError, parse_ai_json
from app.mock_ai import build_result
from app.schemas import AiResult


def test_mock_result_matches_protocol_model():
    result = build_result("社区群通知：本周五上午 9 点，社区医院免费体检")
    AiResult.model_validate(result)

    assert result["intent_type"] == "日程"
    assert result["action_suggestion"]["type"] == "气泡提示"
    assert result["entities"]["time_text"]
    assert result["entities"]["time"].endswith("+08:00")


def test_parser_strips_markdown_fence():
    raw = "```json\n" + json.dumps(build_result("帮我取一下快递"), ensure_ascii=False) + "\n```"
    parsed = parse_ai_json(raw)
    assert parsed["intent_type"] == "快递"
    assert parsed["action_suggestion"]["type"] == "托盘红点"
    assert parsed["action_suggestion"]["priority"] == "P2"


def test_parser_defensive_fallback_for_fraud_low_risk():
    raw = {
        "intent_type": "诈骗",
        "risk_level": "低",
        "summary": "可疑电话",
        "action_suggestion": {
            "type": "静默记录",
            "priority": "P3",
            "timeout_ms": 0,
        },
    }
    parsed = parse_ai_json(raw)

    assert parsed["risk_level"] == "中"
    assert parsed["action_suggestion"]["type"] == "气泡提示"
    assert parsed["action_suggestion"]["priority"] == "P1"
    assert parsed["parse_warnings"]
    AiResult.model_validate(parsed)


def test_parser_treats_unknown_intent_as_useless():
    parsed = parse_ai_json(
        {
            "intent_type": "广告",
            "risk_level": "低",
            "action_suggestion": {
                "type": "静默记录",
                "priority": "P3",
                "timeout_ms": 0,
            },
        }
    )
    assert parsed["intent_type"] == "无用"
    assert parsed["action_suggestion"]["type"] == "静默记录"


def test_parser_missing_risk_defaults_to_high():
    parsed = parse_ai_json(
        {
            "intent_type": "诈骗",
            "action_suggestion": {
                "type": "强提醒",
                "priority": "P0",
                "timeout_ms": 0,
            },
        }
    )
    assert parsed["risk_level"] == "高"
    assert parsed["action_suggestion"]["priority"] == "P0"


def test_parser_rejects_non_json():
    with pytest.raises(AIFormatError):
        parse_ai_json("好的，以下是分类结果")


def test_protocol_model_rejects_bad_enum():
    with pytest.raises(ValidationError):
        AiResult.model_validate(
            {
                "intent_type": "广告",
                "risk_level": "低",
                "action_suggestion": {
                    "type": "静默记录",
                    "priority": "P3",
                    "timeout_ms": 0,
                },
            }
        )
