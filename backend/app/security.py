"""极简鉴权：把 token 解析成 (role, user_id)。

协议 5.2 要求 ``Authorization: Bearer <token>``，token 里带角色。
原型阶段不引入 JWT 依赖，约定 token 形如::

    elder.u_1001      # 老人端
    family.u_2002     # 子女端

生产环境把 ``parse_token`` 换成 ``jwt.decode`` 即可，其余代码不用动。
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from fastapi import Header

from .errors import ApiError

_TOKEN_RE = re.compile(r"^(elder|family)\.([A-Za-z0-9_\-]{1,64})$")


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str


def parse_token(raw: str | None) -> Principal:
    if not raw or not raw.strip():
        raise AuthError("缺少 token")
    token = raw.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    match = _TOKEN_RE.match(token)
    if not match:
        raise AuthError("token 格式应为 elder.<user_id> 或 family.<user_id>")
    role, user_id = match.group(1), match.group(2)
    return Principal(user_id=user_id, role=role)


async def require_principal(
    authorization: str | None = Header(default=None),
) -> Principal:
    """HTTP 路由依赖：解析 Authorization，失败返回协议错误码 1002。"""
    try:
        return parse_token(authorization)
    except AuthError as exc:
        raise ApiError(1002, 401, f"token 无效：{exc}") from exc
