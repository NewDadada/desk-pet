"""多端协同全链路测试：高危分析自动推送、反馈、安心日报、子女留言、待办卡片与提醒。"""

from __future__ import annotations

import time

from app import ai_client
from app.ai_parser import parse_ai_json

ELDER_AUTH = {"Authorization": "Bearer elder.u_1001"}
FAMILY_AUTH = {"Authorization": "Bearer family.u_2002"}
OTHER_FAMILY_AUTH = {"Authorization": "Bearer family.u_9999"}


def _bind(client) -> None:
    resp = client.post(
        "/v1/family/bind",
        headers=FAMILY_AUTH,
        json={"elder_user_id": "u_1001", "family_user_id": "u_2002"},
    )
    assert resp.status_code == 200
    assert resp.json()["code"] == 0


def test_analyze_high_risk_auto_pushes_fraud_alert_to_bound_family(client, db):
    _bind(client)

    with client.websocket_connect(
        "/v1/ws?token=family.u_2002&device_id=dev_family"
    ) as family_ws:
        resp = client.post(
            "/v1/analyze",
            headers={**ELDER_AUTH, "X-Request-Id": "req_auto_fraud_1"},
            json={
                "user_id": "u_1001",
                "text": "我是社保局的，你的医保卡涉嫌违规，现在共享屏幕把钱转到安全账户",
                "privacy_mode": "cloud_allow",
            },
        )
        assert resp.status_code == 200
        data = resp.json()["data"]
        assert data["intent_type"] == "诈骗"
        assert data["risk_level"] == "高"

        pushed = family_ws.receive_json()
        assert pushed["type"] == "fraud.alert"
        assert pushed["ack_required"] is True
        assert pushed["data"]["user_id"] == "u_1001"
        assert pushed["data"]["risk_level"] == "高"
        assert "text" not in pushed["data"]

        # 确认 ack 状态写入，不再出现在 pending
        family_ws.send_json(
            {"type": "ack", "msg_id": pushed["msg_id"], "data": {"status": "ignored"}}
        )
        time.sleep(0.15)

    pending = client.get("/v1/messages/pending", headers=FAMILY_AUTH).json()
    assert pending["data"]["count"] == 0
    assert db.stats()["fraud_events"] == 1


def test_analyze_prefers_ocr_text_over_text(client):
    resp = client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": "req_ocr_pref_1"},
        json={
            "user_id": "u_1001",
            "text": "随便聊聊今天天气不错",
            "ocr_text": "您的快递已到菜鸟驿站，取件码 8-2-3056",
            "privacy_mode": "cloud_allow",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["intent_type"] == "快递"


def test_analyze_timeout_and_upstream_error_codes(client, monkeypatch):
    async def _timeout(**kwargs):
        raise ai_client.AITimeoutError("timeout")

    monkeypatch.setattr("app.routers.analyze.call_ai_model", _timeout)
    resp = client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": "req_timeout_1"},
        json={"user_id": "u_1001", "text": "帮我取快递"},
    )
    assert resp.status_code == 504
    assert resp.json()["code"] == 2001

    async def _upstream(**kwargs):
        raise ai_client.AIUpstreamError("missing key")

    monkeypatch.setattr("app.routers.analyze.call_ai_model", _upstream)
    resp2 = client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": "req_upstream_1"},
        json={"user_id": "u_1001", "text": "帮我取快递"},
    )
    assert resp2.status_code == 503
    assert resp2.json()["code"] == 3001


def test_parser_maps_english_enum_aliases():
    parsed = parse_ai_json(
        {
            "intent_type": "FRAUD",
            "risk_level": "HIGH",
            "summary": "冒充客服要求转账",
            "action_suggestion": {
                "type": "强提醒",
                "priority": "P0",
                "bubble_text": "先别转！这可能是诈骗",
                "timeout_ms": 0,
            },
        }
    )
    assert parsed["intent_type"] == "诈骗"
    assert parsed["risk_level"] == "高"
    assert parsed["action_suggestion"]["priority"] == "P0"


def test_feedback_submit_and_list(client):
    _bind(client)
    resp = client.post(
        "/v1/feedback",
        headers=ELDER_AUTH,
        json={
            "user_id": "u_1001",
            "request_id": "req_20261118_001",
            "feedback": "误报",
            "correct_intent": "日程",
            "note": "这是我女儿的电话，不是诈骗",
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["feedback"] == "误报"
    assert body["data"]["correct_intent"] == "日程"

    listed = client.get("/v1/feedback", headers=ELDER_AUTH).json()
    assert listed["data"]["count"] == 1

    # 未绑定子女不能代提反馈
    forbidden = client.post(
        "/v1/feedback",
        headers=OTHER_FAMILY_AUTH,
        json={
            "user_id": "u_1001",
            "request_id": "req_20261118_001",
            "feedback": "正确",
        },
    )
    assert forbidden.status_code == 403


def test_family_bindings_list_and_unbind(client):
    _bind(client)

    fam_list = client.get("/v1/family/bindings", headers=FAMILY_AUTH).json()
    assert fam_list["data"]["elder_user_ids"] == ["u_1001"]

    elder_list = client.get("/v1/family/bindings", headers=ELDER_AUTH).json()
    assert elder_list["data"]["family_user_ids"] == ["u_2002"]

    removed = client.delete(
        "/v1/family/bind?elder_user_id=u_1001&family_user_id=u_2002",
        headers=FAMILY_AUTH,
    ).json()
    assert removed["data"]["removed"] is True

    fam_after = client.get("/v1/family/bindings", headers=FAMILY_AUTH).json()
    assert fam_after["data"]["elder_user_ids"] == []


def test_family_daily_report_is_anonymized_and_pushable(client):
    _bind(client)

    # 先产生一条日程与一条高危诈骗分析
    client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": "req_dr_1"},
        json={"user_id": "u_1001", "text": "妈，晚上八点记得吃降压药，一片，饭后吃"},
    )
    client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": "req_dr_2"},
        json={
            "user_id": "u_1001",
            "text": "我是社保局的，你的医保卡异常，请共享屏幕转账到安全账户",
        },
    )

    with client.websocket_connect(
        "/v1/ws?token=family.u_2002&device_id=dev_family"
    ) as family_ws:
        resp = client.get(
            "/v1/family/daily-report?elder_user_id=u_1001&push=true",
            headers=FAMILY_AUTH,
        )
        assert resp.status_code == 200
        report = resp.json()["data"]
        assert report["user_id"] == "u_1001"
        assert report["status"] == "attention"
        assert report["summary_counts"]["schedule_count"] == 1
        assert report["summary_counts"]["fraud_high_count"] == 1
        assert len(report["fraud_alerts"]) == 1
        # 绝不泄露原文
        assert "医保卡异常" not in str(report)

        ws_report = family_ws.receive_json()
        assert ws_report["type"] == "family.daily-report"
        assert ws_report["ack_required"] is False
        assert ws_report["data"]["user_id"] == "u_1001"

    # 未绑定子女禁止查看
    forbidden = client.get(
        "/v1/family/daily-report?elder_user_id=u_1001",
        headers=OTHER_FAMILY_AUTH,
    )
    assert forbidden.status_code == 403


def test_child_message_via_http_and_ws_and_offline_pending(client):
    _bind(client)

    # 1) 老人在线，子女通过 HTTP 留言
    with client.websocket_connect(
        "/v1/ws?token=elder.u_1001&device_id=dev_elder"
    ) as elder_ws:
        resp = client.post(
            "/v1/family/messages",
            headers=FAMILY_AUTH,
            json={
                "elder_user_id": "u_1001",
                "from_name": "女儿",
                "text": "妈，明天我过来，想吃啥？",
                "display_style": "气泡提示",
            },
        )
        assert resp.status_code == 200
        assert resp.json()["data"]["devices"] == ["dev_elder"]

        msg = elder_ws.receive_json()
        assert msg["type"] == "child.message"
        assert msg["ack_required"] is True
        assert msg["data"]["from_name"] == "女儿"
        assert msg["data"]["display_style"] == "气泡提示"

        elder_ws.send_json(
            {"type": "ack", "msg_id": msg["msg_id"], "data": {"status": "ok"}}
        )
        time.sleep(0.1)

        # 2) 子女通过 WS 直接发送 child.message
        with client.websocket_connect(
            "/v1/ws?token=family.u_2002&device_id=dev_family"
        ) as family_ws:
            family_ws.send_json(
                {
                    "type": "child.message",
                    "data": {
                        "elder_user_id": "u_1001",
                        "from_name": "女儿",
                        "text": "晚上天冷多穿点",
                        "display_style": "语音播报",
                    },
                }
            )
            msg2 = elder_ws.receive_json()
            assert msg2["type"] == "child.message"
            assert msg2["data"]["display_style"] == "语音播报"
            receipt = family_ws.receive_json()
            assert receipt["type"] == "system.notice"
            assert "已发送" in receipt["data"]["text"]

            elder_ws.send_json(
                {"type": "ack", "msg_id": msg2["msg_id"], "data": {"status": "ok"}}
            )
            time.sleep(0.1)

    # 3) 老人离线时留言入库待补拉
    offline_resp = client.post(
        "/v1/family/messages",
        headers=FAMILY_AUTH,
        json={
            "elder_user_id": "u_1001",
            "from_name": "女儿",
            "text": "周末带您去公园",
        },
    )
    assert offline_resp.status_code == 200
    assert offline_resp.json()["data"]["offline_hint"]

    pending = client.get("/v1/messages/pending", headers=ELDER_AUTH).json()
    assert pending["data"]["count"] == 1
    assert pending["data"]["messages"][0]["type"] == "child.message"


def test_cards_crud_and_reminder_due_push(client):
    _bind(client)

    created = client.post(
        "/v1/cards",
        headers=ELDER_AUTH,
        json={
            "user_id": "u_1001",
            "request_id": "req_card_1",
            "title": "吃降压药",
            "time_text": "今晚 20:00",
            "place_text": "家里",
            "note": "1 片，饭后",
            "remind_at": ["2026-11-18T19:55:00+08:00"],
        },
    )
    assert created.status_code == 200
    card_id = created.json()["data"]["card_id"]

    # 老人可查，子女不可偷看待办明细
    assert client.get("/v1/cards", headers=ELDER_AUTH).json()["data"]["count"] == 1
    assert client.get("/v1/cards", headers=FAMILY_AUTH).status_code == 403

    # 触发到点提醒 -> WS 推送 reminder.due
    with client.websocket_connect(
        "/v1/ws?token=elder.u_1001&device_id=dev_elder"
    ) as elder_ws:
        rem = client.post(f"/v1/cards/{card_id}/remind", headers=ELDER_AUTH)
        assert rem.status_code == 200
        frame = elder_ws.receive_json()
        assert frame["type"] == "reminder.due"
        assert frame["ack_required"] is True
        assert frame["data"]["card_id"] == card_id
        assert frame["data"]["title"] == "吃降压药"

    # 更新状态为 done
    updated = client.patch(
        f"/v1/cards/{card_id}",
        headers=ELDER_AUTH,
        json={"status": "done"},
    )
    assert updated.status_code == 200
    assert updated.json()["data"]["status"] == "done"
