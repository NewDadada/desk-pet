"""一键端到端演示脚本：对运行中的后端走完完整比赛演示流程。

用法::

    # 先启动服务: python run.py
    python tools/demo_flow.py http://127.0.0.1:8000
"""

from __future__ import annotations

import asyncio
import json
import sys
from uuid import uuid4

import httpx
import websockets


async def run_demo(base_url: str) -> None:
    base_url = base_url.rstrip("/")
    ws_base = base_url.replace("http://", "ws://").replace("https://", "wss://")

    async with httpx.AsyncClient(base_url=base_url, timeout=10) as client:
        # 1. 签发标准 HS256 JWT
        elder_tok = (
            await client.post(
                "/v1/auth/token",
                json={"user_id": "u_1001", "role": "elder", "display_name": "王阿姨"},
            )
        ).json()["data"]["access_token"]
        family_tok = (
            await client.post(
                "/v1/auth/token",
                json={"user_id": "u_2002", "role": "family", "display_name": "女儿"},
            )
        ).json()["data"]["access_token"]
        print("[1/6] JWT 签发成功（elder + family）")

        elder_hdr = {"Authorization": f"Bearer {elder_tok}"}
        family_hdr = {"Authorization": f"Bearer {family_tok}"}

        # 2. 绑定账号
        await client.post(
            "/v1/family/bind",
            headers=family_hdr,
            json={"elder_user_id": "u_1001", "family_user_id": "u_2002"},
        )
        print("[2/6] 绑定成功：u_1001 <-> u_2002")

        # 3. 老人端与子女端同时建立 WS 长连接
        async with (
            websockets.connect(
                f"{ws_base}/v1/ws?token={elder_tok}&device_id=cli_elder"
            ) as elder_ws,
            websockets.connect(
                f"{ws_base}/v1/ws?token={family_tok}&device_id=cli_family"
            ) as family_ws,
        ):
            # 4. 老人端分析高危诈骗 -> 自动推送脱敏 fraud.alert 给子女端
            ana = (
                await client.post(
                    "/v1/analyze",
                    headers={**elder_hdr, "X-Request-Id": f"demo_{uuid4().hex[:8]}"},
                    json={
                        "user_id": "u_1001",
                        "text": "我是社保局的，你的医保卡异常，请共享屏幕把钱转到安全账户",
                        "privacy_mode": "cloud_allow",
                    },
                )
            ).json()["data"]
            print(
                f"[3/6] /v1/analyze 命中：{ana['intent_type']} / {ana['risk_level']} / {ana['action_suggestion']['priority']}"
            )

            alert = json.loads(await asyncio.wait_for(family_ws.recv(), timeout=5))
            await family_ws.send(
                json.dumps(
                    {"type": "ack", "msg_id": alert["msg_id"], "data": {"status": "ok"}}
                )
            )
            event_id = alert["data"]["event_id"]
            print(
                f"[4/6] 子女端实时收到 {alert['type']}（脱敏无原文），已自动回 ack，event_id={event_id}"
            )

            # 5. 子女标记已处置并给老人发一条关怀留言
            await client.patch(
                f"/v1/events/fraud/{event_id}",
                headers=family_hdr,
                json={"handled": True, "handled_action": "call_elder"},
            )
            await client.post(
                "/v1/family/messages",
                headers=family_hdr,
                json={
                    "elder_user_id": "u_1001",
                    "from_name": "女儿",
                    "text": "妈，刚才那是骗子，别转钱！晚上我回家看您",
                    "display_style": "气泡提示",
                },
            )
            care = json.loads(await asyncio.wait_for(elder_ws.recv(), timeout=5))
            await elder_ws.send(
                json.dumps(
                    {"type": "ack", "msg_id": care["msg_id"], "data": {"status": "ok"}}
                )
            )
            print(f"[5/6] 老人端实时收到子女留言：{care['data']['text']}")

            # 6. 拉取子女端脱敏安心日报
            report = (
                await client.get(
                    "/v1/family/daily-report?elder_user_id=u_1001",
                    headers=family_hdr,
                )
            ).json()["data"]
            print(f"[6/6] 安心日报状态={report['status']}：{report['headline']}")


if __name__ == "__main__":
    target = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    asyncio.run(run_demo(target))
