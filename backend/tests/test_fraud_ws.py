from __future__ import annotations

import time

ELDER_AUTH = {"Authorization": "Bearer elder.u_1001"}
FAMILY_AUTH = {"Authorization": "Bearer family.u_2002"}


def _bind(client) -> None:
    response = client.post(
        "/v1/family/bind",
        headers=FAMILY_AUTH,
        json={"elder_user_id": "u_1001", "family_user_id": "u_2002"},
    )
    assert response.status_code == 200
    assert response.json()["code"] == 0


def _fraud_payload(**extra):
    payload = {
        "user_id": "u_1001",
        "risk_level": "高",
        "risk_signals": ["要求共享屏幕", "索要验证码"],
        "summary": "疑似冒充社保局诈骗",
        "notify_family": True,
    }
    payload.update(extra)
    return payload


def test_fraud_event_pushes_to_bound_family_and_elder(client):
    _bind(client)

    with client.websocket_connect(
        "/v1/ws?token=family.u_2002&device_id=dev_family"
    ) as family_ws:
        with client.websocket_connect(
            "/v1/ws?token=elder.u_1001&device_id=dev_elder"
        ) as elder_ws:
            response = client.post(
                "/v1/events/fraud",
                headers={**ELDER_AUTH, "X-Request-Id": "req_fraud_1"},
                json=_fraud_payload(),
            )
            assert response.status_code == 200
            body = response.json()
            assert body["code"] == 0
            assert body["data"]["family"]["bound_users"] == ["u_2002"]

            family_msg = family_ws.receive_json()
            assert family_msg["type"] == "fraud.alert"
            assert family_msg["ack_required"] is True
            assert family_msg["data"]["risk_level"] == "高"
            assert family_msg["data"]["event_id"] == body["data"]["event_id"]
            # 协议 6.4：子女端只拿结论，没有原文
            assert "text" not in family_msg["data"]

            elder_msg = elder_ws.receive_json()
            assert elder_msg["type"] == "risk.alert"
            assert elder_msg["data"]["risk_level"] == "高"
            assert elder_msg["data"]["event_id"] == body["data"]["event_id"]

            family_ws.send_json(
                {"type": "ack", "msg_id": family_msg["msg_id"], "data": {"status": "ok"}}
            )
            elder_ws.send_json(
                {"type": "ack", "msg_id": elder_msg["msg_id"], "data": {"status": "ok"}}
            )
            time.sleep(0.2)

    pending = client.get("/v1/messages/pending", headers=FAMILY_AUTH).json()
    assert pending["data"]["count"] == 0


def test_ws_ping_pong(client):
    with client.websocket_connect(
        "/v1/ws?token=elder.u_1001&device_id=dev_ping"
    ) as ws:
        ws.send_json({"type": "ping", "msg_id": "ping_1", "data": {}})
        pong = ws.receive_json()
        assert pong["type"] == "pong"
        assert pong["data"]["echo_msg_id"] == "ping_1"


def test_ws_inbound_fraud_alert_is_relayed_to_family(client):
    _bind(client)

    with client.websocket_connect(
        "/v1/ws?token=family.u_2002&device_id=dev_family"
    ) as family_ws:
        with client.websocket_connect(
            "/v1/ws?token=elder.u_1001&device_id=dev_elder"
        ) as elder_ws:
            elder_ws.send_json(
                {
                    "type": "fraud.alert",
                    "data": {
                        "risk_level": "高",
                        "risk_signals": ["索要验证码", "要求共享屏幕"],
                        "summary": "老人接到可疑电话",
                    },
                }
            )

            family_msg = family_ws.receive_json()
            assert family_msg["type"] == "fraud.alert"
            assert family_msg["data"]["risk_level"] == "高"

            risk_msg = elder_ws.receive_json()
            assert risk_msg["type"] == "risk.alert"

            notice = elder_ws.receive_json()
            assert notice["type"] == "system.notice"
            assert "已收到预警" in notice["data"]["text"]


def test_offline_family_can_pull_pending_messages(client):
    _bind(client)

    response = client.post(
        "/v1/events/fraud",
        headers={**ELDER_AUTH, "X-Request-Id": "req_fraud_offline"},
        json=_fraud_payload(),
    )
    assert response.status_code == 200
    assert response.json()["data"]["offline_hint"]

    pending = client.get("/v1/messages/pending", headers=FAMILY_AUTH).json()
    assert pending["data"]["count"] == 1
    message = pending["data"]["messages"][0]
    assert message["type"] == "fraud.alert"
    assert message["ack_required"] is True
    assert message["data"]["risk_level"] == "高"


def test_fraud_requires_token(client):
    response = client.post("/v1/events/fraud", json=_fraud_payload())
    assert response.status_code == 401
    assert response.json()["code"] == 1002


def test_unbound_family_cannot_report(client):
    response = client.post(
        "/v1/events/fraud",
        headers={"Authorization": "Bearer family.u_9999"},
        json=_fraud_payload(),
    )
    assert response.status_code == 403
    assert response.json()["code"] == 1001


def test_elder_cannot_report_for_another_user(client):
    response = client.post(
        "/v1/events/fraud",
        headers=ELDER_AUTH,
        json=_fraud_payload(user_id="u_8888"),
    )
    assert response.status_code == 403
    assert response.json()["code"] == 1001
