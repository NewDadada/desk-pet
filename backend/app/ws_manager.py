"""WebSocket 连接管理。

一个用户可能同时有多台设备在线（老人手机 + 平板 + 子女手机），所以用
``user_id -> [Connection]`` 存连接，推送时按 role 过滤。

发送时每连接一把锁，避免两个协程同时 ``send_json`` 把帧写乱；
发送失败（对方已断开）的连接会在推送结束后统一清理。
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

from fastapi import WebSocket

logger = logging.getLogger(__name__)


@dataclass(eq=False)
class Connection:
    websocket: WebSocket
    user_id: str
    device_id: str
    role: str
    display_name: str | None = None
    send_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class ConnectionManager:
    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._connections: dict[str, list[Connection]] = {}

    async def register(self, conn: Connection) -> None:
        async with self._lock:
            self._connections.setdefault(conn.user_id, []).append(conn)
        logger.info(
            "ws connected user=%s role=%s device=%s",
            conn.user_id,
            conn.role,
            conn.device_id,
        )

    async def unregister(self, conn: Connection) -> None:
        async with self._lock:
            conns = self._connections.get(conn.user_id)
            if conns and conn in conns:
                conns.remove(conn)
            if conns is not None and not conns:
                self._connections.pop(conn.user_id, None)
        logger.info("ws disconnected user=%s device=%s", conn.user_id, conn.device_id)

    async def _send(self, conn: Connection, message: dict[str, Any]) -> bool:
        try:
            async with conn.send_lock:
                await asyncio.wait_for(conn.websocket.send_json(message), timeout=5)
            return True
        except Exception as exc:  # 对方断开 / 网络抖动
            logger.warning("ws send failed user=%s device=%s: %s", conn.user_id, conn.device_id, exc)
            return False

    async def send(self, conn: Connection, message: dict[str, Any]) -> bool:
        """向单条连接发消息（带每连接写锁）。"""
        return await self._send(conn, message)

    async def send_to_user(
        self,
        user_id: str,
        message: dict[str, Any],
        *,
        roles: set[str] | None = None,
    ) -> list[str]:
        """向某个用户的所有（或指定角色的）在线设备推送，返回送达的 device_id。"""
        async with self._lock:
            conns = list(self._connections.get(user_id, []))
        if roles:
            conns = [conn for conn in conns if conn.role in roles]

        delivered: list[str] = []
        dead: list[Connection] = []
        for conn in conns:
            if await self._send(conn, message):
                delivered.append(conn.device_id)
            else:
                dead.append(conn)
        for conn in dead:
            await self.unregister(conn)
        return delivered

    async def broadcast(
        self,
        message: dict[str, Any],
        *,
        roles: set[str] | None = None,
    ) -> list[str]:
        async with self._lock:
            conns = [conn for conns in self._connections.values() for conn in conns]
        if roles:
            conns = [conn for conn in conns if conn.role in roles]
        delivered: list[str] = []
        for conn in conns:
            if await self._send(conn, message):
                delivered.append(conn.device_id)
        return delivered

    async def summary(self) -> dict[str, Any]:
        async with self._lock:
            conns = [conn for conns in self._connections.values() for conn in conns]
        return {
            "connections": len(conns),
            "users": len({conn.user_id for conn in conns}),
            "devices": [
                {
                    "device_id": conn.device_id,
                    "user_id": conn.user_id,
                    "role": conn.role,
                }
                for conn in conns
            ],
        }

    async def close_all(self) -> None:
        async with self._lock:
            conns = [conn for conns in self._connections.values() for conn in conns]
            self._connections.clear()
        for conn in conns:
            try:
                await conn.websocket.close(code=1001)
            except Exception:
                pass
