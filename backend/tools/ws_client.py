"""WebSocket 客户端演示：连接、收推送、自动 ack、定时 ping。

用法::

    python tools/ws_client.py "ws://127.0.0.1:8000/v1/ws?token=elder.u_1001&device_id=dev_demo"

另开一个终端触发告警::

    curl -X POST http://127.0.0.1:8000/v1/events/fraud ^
      -H "Authorization: Bearer elder.u_1001" ^
      -H "Content-Type: application/json" ^
      -d "{\"user_id\":\"u_1001\",\"risk_level\":\"高\",\"risk_signals\":[\"索要验证码\",\"要求共享屏幕\"],\"summary\":\"疑似冒充社保局\"}"
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
from datetime import datetime, timedelta, timezone

import websockets

TZ = timezone(timedelta(hours=8))


def _now() -> str:
    return datetime.now(TZ).isoformat(timespec="seconds")


async def _heartbeat(ws) -> None:
    while True:
        await asyncio.sleep(25)
        await ws.send(
            json.dumps(
                {
                    "type": "ping",
                    "msg_id": f"ping_{int(time.time() * 1000)}",
                    "ts": _now(),
                    "data": {},
                }
            )
        )


async def main(url: str) -> None:
    async with websockets.connect(url) as ws:
        print(f"[connected] {url}")
        heartbeat = asyncio.create_task(_heartbeat(ws))
        try:
            async for raw in ws:
                message = json.loads(raw)
                print(json.dumps(message, ensure_ascii=False, indent=2))
                if message.get("ack_required"):
                    ack = {
                        "type": "ack",
                        "msg_id": message["msg_id"],
                        "ts": _now(),
                        "data": {"status": "ok"},
                    }
                    await ws.send(json.dumps(ack, ensure_ascii=False))
                    print(f"[ack] {message['msg_id']}")
        finally:
            heartbeat.cancel()


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    try:
        asyncio.run(main(sys.argv[1]))
    except KeyboardInterrupt:
        pass
