"""解析层的单元测试：把「大模型可能吐出来的各种脏数据」逐个钉死。

运行：
    python ai/test_parse.py -v
    python -m unittest ai.test_parse -v
"""

from __future__ import annotations

import json
import sys
import unittest

try:  # 支持 `python ai/test_parse.py` 与 `python -m unittest ai.test_parse`
    from .parse import (
        ParseError,
        normalize,
        parse_ai_json,
        validate_result,
    )
except ImportError:  # pragma: no cover
    from parse import ParseError, normalize, parse_ai_json, validate_result

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def make_payload(**overrides) -> dict:
    """一份合法的「日程」结果，测试里只改需要改的字段。"""
    data = {
        "intent_type": "日程",
        "risk_level": "低",
        "summary": "周五 9 点社区医院体检",
        "action_suggestion": {
            "type": "气泡提示",
            "priority": "P1",
            "bubble_text": "周五上午 9 点有免费体检，要记下吗？",
        },
    }
    data.update(overrides)
    return data


class ParseValidTest(unittest.TestCase):
    def test_valid_schedule(self):
        out = parse_ai_json(json.dumps(make_payload(), ensure_ascii=False))
        self.assertEqual(out.data["intent_type"], "日程")
        self.assertEqual(out.data["risk_level"], "低")
        self.assertEqual(out.data["action_suggestion"]["type"], "气泡提示")
        self.assertEqual(out.data["action_suggestion"]["priority"], "P1")
        self.assertEqual(out.data["action_suggestion"]["timeout_ms"], 8000)
        self.assertEqual(out.issues, ())

    def test_valid_fraud_high_is_p0(self):
        payload = {
            "intent_type": "诈骗",
            "risk_level": "高",
            "summary": "冒充社保局，要求共享屏幕转账",
            "action_suggestion": {
                "type": "强提醒",
                "priority": "P0",
                "bubble_text": "先别转！这可能是诈骗",
            },
        }
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        action = out.data["action_suggestion"]
        self.assertEqual(action["priority"], "P0")
        self.assertEqual(action["timeout_ms"], 0)  # P0 不允许自动收起

    def test_valid_express_is_tray(self):
        payload = {
            "intent_type": "快递",
            "risk_level": "低",
            "summary": "快递到驿站，取件码 8-2-3056",
            "action_suggestion": {"type": "托盘红点", "priority": "P2", "bubble_text": ""},
        }
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["action_suggestion"]["type"], "托盘红点")
        self.assertEqual(out.data["action_suggestion"]["priority"], "P2")

    def test_valid_useless_is_silent(self):
        payload = {
            "intent_type": "无用",
            "risk_level": "低",
            "summary": "养生文章，无实际待办",
            "action_suggestion": {"type": "静默记录", "priority": "P3", "bubble_text": ""},
        }
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["action_suggestion"]["priority"], "P3")
        self.assertEqual(out.data["action_suggestion"]["bubble_text"], "")

    def test_markdown_fence(self):
        raw = "```json\n" + json.dumps(make_payload(), ensure_ascii=False) + "\n```"
        out = parse_ai_json(raw)
        self.assertEqual(out.data["intent_type"], "日程")

    def test_chatter_around_json(self):
        raw = (
            "好的，以下是识别结果：\n"
            + json.dumps(make_payload(), ensure_ascii=False)
            + "\n希望对您有帮助。"
        )
        out = parse_ai_json(raw)
        self.assertEqual(out.data["summary"], "周五 9 点社区医院体检")

    def test_bom_prefix(self):
        raw = "\ufeff" + json.dumps(make_payload(), ensure_ascii=False)
        self.assertEqual(parse_ai_json(raw).data["intent_type"], "日程")

    def test_ascii_escaped_output(self):
        raw = json.dumps(make_payload(), ensure_ascii=True)
        self.assertIn("\\u65e5", raw)
        self.assertEqual(parse_ai_json(raw).data["intent_type"], "日程")


class ParseDefensiveTest(unittest.TestCase):
    def test_missing_risk_defaults_to_high(self):
        payload = make_payload()
        del payload["risk_level"]
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["risk_level"], "高")
        self.assertIn("risk_missing_default_high", out.issues)

    def test_missing_intent_defaults_to_useless(self):
        payload = make_payload()
        del payload["intent_type"]
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["intent_type"], "无用")
        self.assertIn("intent_missing", out.issues)

    def test_unknown_intent_maps_to_useless(self):
        payload = make_payload(intent_type="健康")
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["intent_type"], "无用")
        self.assertTrue(any(i.startswith("intent_unknown:") for i in out.issues))

    def test_english_enum_aliases(self):
        raw = json.dumps(
            {
                "intent_type": "FRAUD",
                "risk_level": "HIGH",
                "summary": "冒充客服要求转账",
                "action_suggestion": {"type": "alert", "priority": "P0", "bubble_text": "先别转"},
            },
            ensure_ascii=False,
        )
        out = parse_ai_json(raw)
        self.assertEqual(out.data["intent_type"], "诈骗")
        self.assertEqual(out.data["risk_level"], "高")
        self.assertEqual(out.data["action_suggestion"]["type"], "强提醒")

    def test_fraud_low_escalated_to_medium(self):
        payload = {
            "intent_type": "诈骗",
            "risk_level": "低",
            "summary": "陌生短信让点链接",
            "action_suggestion": {"type": "气泡提示", "priority": "P1", "bubble_text": "先别点链接"},
        }
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["risk_level"], "中")
        self.assertIn("fraud_low_escalated_to_medium", out.issues)

    def test_model_cannot_force_quiet_action_on_fraud(self):
        payload = {
            "intent_type": "诈骗",
            "risk_level": "高",
            "summary": "要求共享屏幕",
            "action_suggestion": {"type": "静默记录", "priority": "P3", "bubble_text": ""},
        }
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        action = out.data["action_suggestion"]
        self.assertEqual(action["type"], "强提醒")
        self.assertEqual(action["priority"], "P0")
        self.assertTrue(any(i.startswith("action_type_overridden:") for i in out.issues))
        self.assertTrue(any(i.startswith("action_priority_overridden:") for i in out.issues))

    def test_useless_with_high_risk_gets_bubble_not_silent(self):
        payload = {
            "intent_type": "无用",
            "risk_level": "高",
            "summary": "乱七八糟的一条消息",
            "action_suggestion": {"type": "静默记录", "priority": "P3", "bubble_text": ""},
        }
        action = parse_ai_json(json.dumps(payload, ensure_ascii=False)).data["action_suggestion"]
        self.assertEqual(action["type"], "气泡提示")
        self.assertEqual(action["priority"], "P1")

    def test_summary_truncated(self):
        payload = make_payload(summary="吃" * 50)
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertLessEqual(len(out.data["summary"]), 40)
        self.assertTrue(out.data["summary"].endswith("…"))
        self.assertIn("summary_truncated", out.issues)

    def test_summary_missing_filled(self):
        payload = make_payload(summary="   ")
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertTrue(out.data["summary"])
        self.assertIn("summary_missing", out.issues)

    def test_braces_inside_summary_do_not_break_extraction(self):
        payload = make_payload(summary="他说{你好}，明天见")
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["summary"], "他说{你好}，明天见")

    def test_tone_fixed_from_ni_to_nin(self):
        payload = make_payload(
            summary="明天体检",
            action_suggestion={
                "type": "气泡提示",
                "priority": "P1",
                "bubble_text": "你们明天早上记得吃药，你好点了吗",
            },
        )
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["action_suggestion"]["bubble_text"], "您明天早上记得吃药，您好点了吗")
        self.assertIn("bubble_tone_fixed", out.issues)

    def test_action_given_as_string(self):
        payload = make_payload(action_suggestion="气泡提示")
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["action_suggestion"]["type"], "气泡提示")
        self.assertIn("action_given_as_string", out.issues)

    def test_action_missing_filled_by_rule(self):
        payload = make_payload()
        del payload["action_suggestion"]
        action = parse_ai_json(json.dumps(payload, ensure_ascii=False)).data["action_suggestion"]
        self.assertEqual(action["type"], "气泡提示")
        self.assertEqual(action["priority"], "P1")
        self.assertTrue(action["bubble_text"])

    def test_bubble_too_long_is_flagged_not_cut(self):
        payload = make_payload(
            action_suggestion={"type": "气泡提示", "priority": "P1", "bubble_text": "好" * 40}
        )
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(len(out.data["action_suggestion"]["bubble_text"]), 40)
        self.assertIn("bubble_too_long", out.issues)

    def test_bubble_over_hard_limit_truncated(self):
        payload = make_payload(
            action_suggestion={"type": "气泡提示", "priority": "P1", "bubble_text": "好" * 80}
        )
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertLessEqual(len(out.data["action_suggestion"]["bubble_text"]), 60)
        self.assertIn("bubble_truncated", out.issues)

    def test_newline_inside_string_is_tolerated(self):
        raw = (
            '{"intent_type":"日程","risk_level":"低","summary":"第一行\n第二行",'
            '"action_suggestion":{"type":"气泡提示","priority":"P1","bubble_text":"您好"}}'
        )
        out = parse_ai_json(raw)
        self.assertEqual(out.data["intent_type"], "日程")

    def test_invalid_timeout_replaced(self):
        payload = make_payload(
            action_suggestion={
                "type": "气泡提示",
                "priority": "P1",
                "bubble_text": "您好",
                "timeout_ms": "8000",
            }
        )
        out = parse_ai_json(json.dumps(payload, ensure_ascii=False))
        self.assertEqual(out.data["action_suggestion"]["timeout_ms"], 8000)
        self.assertIn("timeout_invalid", out.issues)


class ParseHardFailureTest(unittest.TestCase):
    def test_empty_raises(self):
        with self.assertRaises(ParseError):
            parse_ai_json("   ")

    def test_plain_text_raises(self):
        with self.assertRaises(ParseError):
            parse_ai_json("抱歉，我无法判断这段内容。")

    def test_array_raises(self):
        with self.assertRaises(ParseError):
            parse_ai_json('[{"intent_type": "日程"}]')

    def test_truncated_json_raises(self):
        with self.assertRaises(ParseError):
            parse_ai_json('{"intent_type": "日程", "risk_level": "低"')

    def test_unbalanced_braces_raise(self):
        with self.assertRaises(ParseError):
            parse_ai_json('{"summary": "他说{你好"')

    def test_non_string_input_raises(self):
        with self.assertRaises(ParseError):
            parse_ai_json(None)  # type: ignore[arg-type]


class ValidateTest(unittest.TestCase):
    def test_good_result_has_no_problem(self):
        data, _ = normalize(make_payload())
        self.assertEqual(validate_result(data), [])

    def test_bad_enum_detected(self):
        data, _ = normalize(make_payload())
        data["intent_type"] = "健康"
        self.assertTrue(validate_result(data))

    def test_p0_must_be_fullscreen_and_sticky(self):
        data, _ = normalize(make_payload())
        data["action_suggestion"].update({"type": "气泡提示", "priority": "P0", "timeout_ms": 8000})
        problems = validate_result(data)
        self.assertTrue(any("P0" in p for p in problems))

    def test_missing_field_detected(self):
        data, _ = normalize(make_payload())
        del data["summary"]
        self.assertTrue(validate_result(data))


if __name__ == "__main__":
    unittest.main(verbosity=2)
