"""鉴权模块：支持标准 HS256 JWT，并兼容原型联调 token（elder.u_1001 / family.u_2002）。

不强依赖第三方 JWT 库，使用标准库 hmac + hashlib + base64 实现 RFC 7519 HS256：
- 签发：``POST /v1/auth/token`` 返回标准 JWT（含 sub / role / name / iat / exp）；
- 校验：优先按 JWT 验签与检查过期；若开启 ``allow_legacy_token``，同时兼容旧版明文格式。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import time
from dataclasses import dataclass
from typing import Any

from fastapi import Header, Request

from .config import Settings
from .errors import ApiError

_LEGACY_TOKEN_RE = re.compile(r"^(elder|family)\.([A-Za-z0-9_\-]{1,64})$")
_USER_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")


class AuthError(Exception):
    pass


@dataclass(frozen=True)
class Principal:
    user_id: str
    role: str
    display_name: str | None = None
    auth_type: str = "legacy"


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(segment: str) -> bytes:
    padding = "=" * (-len(segment) % 4)
    return base64.urlsafe_b64decode(segment + padding)


def issue_jwt(
    *,
    user_id: str,
    role: str,
    secret: str,
    ttl_seconds: int = 86400 * 7,
    display_name: str | None = None,
) -> tuple[str, int]:
    """签发 HS256 JWT，返回 (token, expires_in)。"""
    if role not in ("elder", "family"):
        raise AuthError("role 只能是 elder 或 family")
    if not _USER_ID_RE.match(user_id):
        raise AuthError("user_id 格式不合法")

    now_ts = int(time.time())
    exp_ts = now_ts + max(60, int(ttl_seconds))
    header = {"alg": "HS256", "typ": "JWT"}
    payload: dict[str, Any] = {
        "sub": user_id,
        "role": role,
        "iat": now_ts,
        "exp": exp_ts,
    }
    if display_name:
        payload["name"] = display_name[:32]

    header_b64 = _b64url_encode(
        json.dumps(header, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    payload_b64 = _b64url_encode(
        json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    )
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    signature = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    token = f"{header_b64}.{payload_b64}.{_b64url_encode(signature)}"
    return token, exp_ts - now_ts


def _verify_jwt(token: str, secret: str) -> Principal:
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("JWT 格式无效")
    header_b64, payload_b64, sig_b64 = parts

    try:
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise AuthError("JWT 解码失败") from exc

    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise AuthError("不支持的 JWT 算法")

    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(provided_sig, expected_sig):
        raise AuthError("JWT 签名校验失败")

    if not isinstance(payload, dict):
        raise AuthError("JWT payload 无效")

    exp = payload.get("exp")
    if exp is not None:
        try:
            if int(exp) < int(time.time()):
                raise AuthError("token 已过期")
        except (TypeError, ValueError) as exc:
            raise AuthError("JWT exp 字段无效") from exc

    user_id = str(payload.get("sub") or "")
    role = str(payload.get("role") or "")
    if role not in ("elder", "family") or not _USER_ID_RE.match(user_id):
        raise AuthError("JWT 缺少有效的 sub / role")

    display_name = payload.get("name")
    return Principal(
        user_id=user_id,
        role=role,
        display_name=str(display_name) if display_name else None,
        auth_type="jwt",
    )


def parse_token(
    raw: str | None,
    *,
    secret: str | None = None,
    allow_legacy: bool = True,
) -> Principal:
    if not raw or not raw.strip():
        raise AuthError("缺少 token")
    token = raw.strip()
    if token.lower().startswith("bearer "):
        token = token[7:].strip()

    # 3 段点分隔视为 JWT
    if token.count(".") == 2:
        if not secret:
            raise AuthError("服务端未配置 JWT 密钥")
        return _verify_jwt(token, secret)

    if not allow_legacy:
        raise AuthError("仅接受 JWT token，请先调用 POST /v1/auth/token 获取")

    match = _LEGACY_TOKEN_RE.match(token)
    if not match:
        raise AuthError("token 格式应为 JWT 或 elder.<user_id> / family.<user_id>")
    role, user_id = match.group(1), match.group(2)
    return Principal(user_id=user_id, role=role, auth_type="legacy")


async def require_principal(
    request: Request,
    authorization: str | None = Header(default=None),
) -> Principal:
    """HTTP 路由依赖：解析 Authorization，失败返回协议错误码 1002。"""
    settings: Settings = request.app.state.settings
    try:
        return parse_token(
            authorization,
            secret=settings.jwt_secret,
            allow_legacy=settings.allow_legacy_token,
        )
    except AuthError as exc:
        raise ApiError(1002, 401, f"token 无效：{exc}") from exc
