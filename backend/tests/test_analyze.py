from __future__ import annotations

import base64

ELDER_AUTH = {"Authorization": "Bearer elder.u_1001"}
FAMILY_AUTH = {"Authorization": "Bearer family.u_2002"}


def _analyze(client, request_id: str, **body):
    payload = {"user_id": "u_1001", "privacy_mode": "cloud_allow", **body}
    return client.post(
        "/v1/analyze",
        headers={**ELDER_AUTH, "X-Request-Id": request_id},
        json=payload,
    )


def test_analyze_schedule_text(client, db):
    response = _analyze(
        client,
        "req_schedule_1",
        session_id="s_20261118_02",
        text="妈，晚上八点记得吃降压药，一片，饭后吃",
        context={
            "app": "com.tencent.mm",
            "trigger": "manual",
            "device_time": "2026-11-18T20:45:00+08:00",
        },
        client_caps=["tts", "overlay", "ws"],
    )

    assert response.status_code == 200
    assert response.headers["X-Request-Id"] == "req_schedule_1"
    body = response.json()
    assert body["code"] == 0
    assert body["request_id"] == "req_schedule_1"

    data = body["data"]
    assert data["schema_version"] == "1.0"
    assert data["intent_type"] == "日程"
    assert data["intent_subtype"] == "用药"
    assert data["risk_level"] == "低"
    assert data["action_suggestion"]["type"] == "气泡提示"
    assert data["action_suggestion"]["priority"] == "P1"
    assert data["action_suggestion"]["timeout_ms"] == 8000
    assert data["entities"]["item"] == "降压药"
    assert data["entities"]["time"].endswith("+08:00")
    assert data["need_user_confirm"] is True

    stored = db.get_analyze_request("req_schedule_1")
    assert stored is not None
    assert stored["user_id"] == "u_1001"
    assert stored["text"] == "妈，晚上八点记得吃降压药，一片，饭后吃"
    assert stored["privacy_mode"] == "cloud_allow"
    assert db.get_analysis_result("req_schedule_1")["intent_type"] == "日程"


def test_analyze_fraud_text_is_high_risk(client):
    response = _analyze(
        client,
        "req_fraud_text_1",
        text="我是社保局的，你的医保卡涉嫌违规，现在需要你共享屏幕配合核查，把钱转到安全账户",
    )
    assert response.status_code == 200
    data = response.json()["data"]

    assert data["intent_type"] == "诈骗"
    assert data["risk_level"] == "高"
    assert data["action_suggestion"]["type"] == "强提醒"
    assert data["action_suggestion"]["priority"] == "P0"
    assert data["action_suggestion"]["timeout_ms"] == 0  # P0 不允许自动收起
    assert data["fraud_detail"] is not None
    assert len(data["fraud_detail"]["risk_signals"]) >= 2
    assert data["fraud_detail"]["suggest_family_alert"] is True
    assert data["card"] is None


def test_analyze_image_base64_is_stored(client, db):
    image = base64.b64encode(b"fake-jpeg-bytes" * 8).decode("ascii")
    response = _analyze(client, "req_image_1", text="", ocr_image_base64=image)

    assert response.status_code == 200
    assert response.json()["data"]["intent_type"] == "无用"
    stored = db.get_analyze_request("req_image_1")
    assert stored["ocr_image_base64"] == image
    assert stored["text"] == ""


def test_analyze_is_idempotent(client, db):
    first = _analyze(client, "req_idem_1", text="帮我取一下快递")
    second = _analyze(client, "req_idem_1", text="帮我取一下快递")

    assert first.status_code == 200
    assert second.status_code == 409
    assert second.json()["code"] == 4001
    assert second.json()["data"] == first.json()["data"]
    assert db.stats()["analyze_requests"] == 1


def test_analyze_rejects_empty_input(client):
    response = _analyze(client, "req_empty_1", text="", ocr_image_base64="")
    assert response.status_code == 400
    assert response.json()["code"] == 1001


def test_analyze_rejects_invalid_base64(client):
    response = _analyze(client, "req_bad_b64_1", ocr_image_base64="!!!not-base64!!!")
    assert response.status_code == 400
    assert response.json()["code"] == 1001


def test_analyze_rejects_too_long_text(client):
    response = _analyze(client, "req_long_1", text="字" * 2001)
    assert response.status_code == 400
    assert response.json()["code"] == 1001


def test_analyze_generates_request_id_when_header_missing(client):
    response = client.post(
        "/v1/analyze",
        headers=ELDER_AUTH,
        json={"user_id": "u_1001", "text": "帮我取快递"},
    )
    assert response.status_code == 200
    assert response.json()["request_id"].startswith("req_")
    assert response.headers["X-Request-Id"] == response.json()["request_id"]
