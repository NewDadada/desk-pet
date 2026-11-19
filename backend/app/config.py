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
    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "Settings":
        return cls(
            db_path=Path(os.getenv("XIAOBAN_DB_PATH", str(BACKEND_DIR / "data" / "xiaoban.db"))),
            retention_hours=_env_int("XIAOBAN_RETENTION_HOURS", 24),
            max_text_chars=_env_int("XIAOBAN_MAX_TEXT_CHARS", 2000),
            max_image_base64_chars=_env_int("XIAOBAN_MAX_IMAGE_B64", 2 * 1024 * 1024),
            ai_timeout_ms=_env_int("XIAOBAN_AI_TIMEOUT_MS", 8000),
            log_level=os.getenv("XIAOBAN_LOG_LEVEL", "INFO").upper(),
        )
