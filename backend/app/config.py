"""运行配置。

所有配置都可以用环境变量覆盖，方便本地开发和容器化部署。
原型阶段用 SQLite；换成 PostgreSQL 时只需要替换 db.py。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """服务端配置。"""

    db_path: Path = BACKEND_DIR / "data" / "xiaoban.db"
    # 原文（text / ocr_image_base64 / ocr_text）保留时长，到点清空，只留结论
    retention_hours: int = 24
    max_text_chars: int = 2000
    max_image_base64_chars: int = 2 * 1024 * 1024
    ai_timeout_ms: int = 8000
    ai_provider: str = "mock"
    ai_api_key: str = ""
    ai_base_url: str = "https://api.deepseek.com/v1/chat/completions"
    ai_model: str = "deepseek-chat"
    jwt_secret: str = "xiaoban-dev-secret-change-in-prod"
    jwt_ttl_seconds: int = 86400 * 7
    allow_legacy_token: bool = True
    rate_limit_per_min: int = 120
    reminder_poll_seconds: int = 15
    enable_ocr: bool = True
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        api_key = os.getenv("XIAOBAN_AI_API_KEY") or os.getenv("DEEPSEEK_API_KEY") or ""
        base_url = (
            os.getenv("XIAOBAN_AI_BASE_URL")
            or os.getenv("DEEPSEEK_BASE_URL")
            or "https://api.deepseek.com/v1/chat/completions"
        )
        model = (
            os.getenv("XIAOBAN_AI_MODEL")
            or os.getenv("DEEPSEEK_MODEL")
            or "deepseek-chat"
        )
        allow_legacy = os.getenv("XIAOBAN_ALLOW_LEGACY_TOKEN", "true").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        enable_ocr = os.getenv("XIAOBAN_ENABLE_OCR", "true").strip().lower() not in (
            "0",
            "false",
            "no",
        )
        return cls(
            db_path=Path(os.getenv("XIAOBAN_DB_PATH", str(BACKEND_DIR / "data" / "xiaoban.db"))),
            retention_hours=_env_int("XIAOBAN_RETENTION_HOURS", 24),
            max_text_chars=_env_int("XIAOBAN_MAX_TEXT_CHARS", 2000),
            max_image_base64_chars=_env_int("XIAOBAN_MAX_IMAGE_B64", 2 * 1024 * 1024),
            ai_timeout_ms=_env_int("XIAOBAN_AI_TIMEOUT_MS", 8000),
            ai_provider=os.getenv("XIAOBAN_AI_PROVIDER", "mock").strip().lower() or "mock",
            ai_api_key=api_key.strip(),
            ai_base_url=base_url.strip(),
            ai_model=model.strip(),
            jwt_secret=os.getenv("XIAOBAN_JWT_SECRET", "xiaoban-dev-secret-change-in-prod"),
            jwt_ttl_seconds=_env_int("XIAOBAN_JWT_TTL_SECONDS", 86400 * 7),
            allow_legacy_token=allow_legacy,
            rate_limit_per_min=_env_int("XIAOBAN_RATE_LIMIT_PER_MIN", 120),
            reminder_poll_seconds=_env_int("XIAOBAN_REMINDER_POLL_SECONDS", 15),
            enable_ocr=enable_ocr,
            log_level=os.getenv("XIAOBAN_LOG_LEVEL", "INFO").upper(),
        )
