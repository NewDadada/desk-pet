"""比赛成品级特性测试：HS256 JWT、限流 429/1004、定时提醒调度、反诈处置、截图 OCR 与演示台。"""

from __future__ import annotations

import asyncio
import base64
import io
from datetime import timedelta

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.security import issue_jwt
from app.services import dispatch_due_reminders
from app.utils import now


def test_jwt_issue_verify_http_and_ws(tmp_path):
    app = create_app(
        Settings(
            db_path=tmp_path / "jwt.db",
            jwt_secret="unit-test-secret",
            allow_legacy_token=False,
        )
    )
    with TestClient(app) as client:
        # 签发老人与子女 JWT
        e_resp = client.post(
            "/v1/auth/token",
            json={"user_id": "u_1001", "role": "elder", "display_name": "王阿姨"},
        )
        f_resp = client.post(
            "/v1/auth/token",
            json={"user_id": "u_2002", "role": "family", "display_name": "女儿"},
        )
        assert e_resp.status_code == 200
        assert f_resp.status_code == 200
        elder_jwt = e_resp.json()["data"]["access_token"]
        family_jwt = f_resp.json()["data"]["access_token"]

        # 关闭 legacy 时，明文 token 被拒绝（401 / 1002）
        rejected = client.get(
            "/v1/family/bindings",
            headers={"Authorization": "Bearer family.u_2002"},
        )
        assert rejected.status_code == 401
        assert rejected.json()["code"] == 1002

        # 篡改 JWT 签名被拒绝
        tampered = elder_jwt[:-2] + ("aa" if not elder_jwt.endswith("aa") else "bb")
        bad_sig = client.get(
            "/v1/cards",
            headers={"Authorization": f"Bearer {tampered}"},
        )
        assert bad_sig.status_code == 401
        assert bad_sig.json()["code"] == 1002

        # 合法 JWT 可正常访问 HTTP 与 WebSocket
        bind = client.post(
            "/v1/family/bind",
            headers={"Authorization": f"Bearer {family_jwt}"},
            json={"elder_user_id": "u_1001", "family_user_id": "u_2002"},
        )
        assert bind.status_code == 200

        with client.websocket_connect(
            f"/v1/ws?token={elder_jwt}&device_id=dev_jwt"
        ) as ws:
            ws.send_json({"type": "ping", "msg_id": "p_jwt"})
            pong = ws.receive_json()
            assert pong["type"] == "pong"


def test_jwt_expired_is_rejected(tmp_path, monkeypatch):
    app = create_app(
        Settings(db_path=tmp_path / "exp.db", jwt_secret="exp-secret")
    )
    # 模拟签发于 2 小时前、有效期 60 秒的过期 token
    monkeypatch.setattr("app.security.time.time", lambda: 1_700_000_000)
    expired_token, _ = issue_jwt(
        user_id="u_1001", role="elder", secret="exp-secret", ttl_seconds=60
    )
    monkeypatch.setattr("app.security.time.time", lambda: 1_700_007_200)

    with TestClient(app) as client:
        resp = client.get(
            "/v1/cards",
            headers={"Authorization": f"Bearer {expired_token}"},
        )
        assert resp.status_code == 401
        assert resp.json()["code"] == 1002


def test_rate_limiter_returns_429_and_code_1004(tmp_path):
    app = create_app(
        Settings(db_path=tmp_path / "rl.db", rate_limit_per_min=3)
    )
    headers = {"Authorization": "Bearer elder.u_1001"}
    with TestClient(app) as client:
        for _ in range(3):
            assert client.get("/v1/cards", headers=headers).status_code == 200

        blocked = client.get("/v1/cards", headers=headers)
        assert blocked.status_code == 429
        assert blocked.json()["code"] == 1004
        assert "Retry-After" in blocked.headers

        # /health 和 /demo 不受限流影响
        assert client.get("/health").status_code == 200
        assert client.get("/demo").status_code == 200


def test_due_card_reminder_scheduler_fires_once(app, client, db):
    past_slot = (now() - timedelta(minutes=2)).isoformat(timespec="seconds")
    future_slot = (now() + timedelta(hours=2)).isoformat(timespec="seconds")

    created = client.post(
        "/v1/cards",
        headers={"Authorization": "Bearer elder.u_1001"},
        json={
            "user_id": "u_1001",
            "title": "吃降压药",
            "time_text": "现在",
            "remind_at": [past_slot, future_slot],
        },
    )
    assert created.status_code == 200

    first_run = asyncio.run(
        dispatch_due_reminders(db=db, manager=app.state.manager)
    )
    assert len(first_run) == 1
    assert first_run[0]["slot"] == past_slot

    # 同一时间槽不重复推送
    second_run = asyncio.run(
        dispatch_due_reminders(db=db, manager=app.state.manager)
    )
    assert second_run == []

    # 老人离线补拉能拿到这条自动调度的 reminder.due
    pending = client.get(
        "/v1/messages/pending",
        headers={"Authorization": "Bearer elder.u_1001"},
    ).json()
    assert pending["data"]["count"] == 1
    assert pending["data"]["messages"][0]["type"] == "reminder.due"


def test_fraud_event_handle_updates_daily_report_status(client):
    elder_h = {"Authorization": "Bearer elder.u_1001"}
    family_h = {"Authorization": "Bearer family.u_2002"}

    client.post(
        "/v1/family/bind",
        headers=family_h,
        json={"elder_user_id": "u_1001", "family_user_id": "u_2002"},
    )
    fraud = client.post(
        "/v1/events/fraud",
        headers=elder_h,
        json={
            "user_id": "u_1001",
            "risk_level": "高",
            "risk_signals": ["要求共享屏幕"],
            "summary": "疑似冒充客服",
            "handled": False,
        },
    ).json()["data"]
    event_id = fraud["event_id"]

    before = client.get(
        "/v1/family/daily-report?elder_user_id=u_1001", headers=family_h
    ).json()["data"]
    assert before["status"] == "attention"

    handled = client.patch(
        f"/v1/events/fraud/{event_id}",
        headers=family_h,
        json={"handled": True, "handled_action": "call_elder"},
    )
    assert handled.status_code == 200
    assert handled.json()["data"]["handled"] is True

    after = client.get(
        "/v1/family/daily-report?elder_user_id=u_1001", headers=family_h
    ).json()["data"]
    assert after["status"] == "guarded"
    assert after["summary_counts"]["fraud_handled_count"] == 1


def test_analyze_image_ocr_extracts_text(client, db, monkeypatch):
    # 生成一张合法 PNG 并通过 monkeypatch 验证 OCR 接线与落库链路
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 32), color=(255, 255, 255)).save(buf, format="PNG")
    img_b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    async def _fake_ocr(_b64: str) -> str:
        return "社区医院通知：周五上午9点免费体检"

    monkeypatch.setattr("app.routers.analyze.extract_text_from_base64", _fake_ocr)
    resp = client.post(
        "/v1/analyze",
        headers={
            "Authorization": "Bearer elder.u_1001",
            "X-Request-Id": "req_ocr_live_1",
        },
        json={"user_id": "u_1001", "text": "", "ocr_image_base64": img_b64},
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["intent_type"] == "日程"
    assert db.get_analyze_request("req_ocr_live_1")["ocr_text"] == "社区医院通知：周五上午9点免费体检"


def test_demo_page_and_health_metadata(client):
    demo = client.get("/demo")
    assert demo.status_code == 200
    assert "小伴 · 双端实时协同与答辩演示台" in demo.text

    health = client.get("/health").json()
    assert health["status"] == "ok"
    assert health["ai_provider"] == "mock"
    assert "ocr_enabled" in health
