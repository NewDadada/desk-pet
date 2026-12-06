"""SQLite 持久层。

原型阶段用标准库 sqlite3：

- 每次操作单独开连接，避免 FastAPI 线程池 / 协程切换带来的 check_same_thread 问题；
- 开 WAL，读写并发不互相阻塞；
- 表结构保持扁平，后续换 PostgreSQL 时按方法逐个替换即可。

隐私约定：``analysis_results`` 只存结论和 ``redacted_text``；
``analyze_requests`` 暂存原文用于联调，超过 ``retention_hours`` 由后台任务清空。
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterator

from .utils import now, now_iso, to_json

SCHEMA = """
CREATE TABLE IF NOT EXISTS analyze_requests (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id        TEXT NOT NULL UNIQUE,
    user_id           TEXT NOT NULL,
    session_id        TEXT,
    text              TEXT NOT NULL DEFAULT '',
    ocr_image_base64  TEXT NOT NULL DEFAULT '',
    ocr_text          TEXT NOT NULL DEFAULT '',
    privacy_mode      TEXT NOT NULL DEFAULT 'cloud_allow',
    context_json      TEXT,
    created_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analyze_requests_user
    ON analyze_requests(user_id, created_at);

CREATE TABLE IF NOT EXISTS analysis_results (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id     TEXT NOT NULL,
    intent_type    TEXT NOT NULL,
    risk_level     TEXT NOT NULL,
    risk_score     REAL NOT NULL DEFAULT 0,
    summary        TEXT NOT NULL DEFAULT '',
    action_type    TEXT NOT NULL DEFAULT '',
    priority       TEXT NOT NULL DEFAULT '',
    redacted_text  TEXT NOT NULL DEFAULT '',
    source         TEXT NOT NULL DEFAULT '云端',
    result_json    TEXT NOT NULL,
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_analysis_results_request
    ON analysis_results(request_id);

CREATE TABLE IF NOT EXISTS devices (
    device_id     TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('elder', 'family')),
    display_name  TEXT,
    created_at    TEXT NOT NULL,
    last_seen_at  TEXT
);
CREATE INDEX IF NOT EXISTS idx_devices_user ON devices(user_id, role);

CREATE TABLE IF NOT EXISTS bindings (
    elder_user_id    TEXT NOT NULL,
    family_user_id   TEXT NOT NULL,
    created_at       TEXT NOT NULL,
    PRIMARY KEY (elder_user_id, family_user_id)
);

CREATE TABLE IF NOT EXISTS ws_messages (
    msg_id        TEXT PRIMARY KEY,
    user_id       TEXT NOT NULL,
    role          TEXT NOT NULL,
    type          TEXT NOT NULL,
    payload_json  TEXT NOT NULL,
    ack_required  INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    acked_at      TEXT,
    ack_status    TEXT
);
CREATE INDEX IF NOT EXISTS idx_ws_messages_pending
    ON ws_messages(user_id, role, acked_at, created_at);

CREATE TABLE IF NOT EXISTS feedbacks (
    feedback_id    TEXT PRIMARY KEY,
    request_id     TEXT NOT NULL,
    user_id        TEXT NOT NULL,
    feedback       TEXT NOT NULL,
    correct_intent TEXT,
    note           TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_feedbacks_user
    ON feedbacks(user_id, created_at);

CREATE TABLE IF NOT EXISTS fraud_events (
    event_id          TEXT PRIMARY KEY,
    user_id           TEXT NOT NULL,
    risk_level        TEXT NOT NULL,
    summary           TEXT NOT NULL,
    risk_signals_json TEXT NOT NULL,
    handled           INTEGER NOT NULL DEFAULT 0,
    handled_action    TEXT,
    source            TEXT NOT NULL DEFAULT 'report',
    created_at        TEXT NOT NULL,
    updated_at        TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_fraud_events_user_date
    ON fraud_events(user_id, created_at);

CREATE TABLE IF NOT EXISTS cards (
    card_id            TEXT PRIMARY KEY,
    user_id            TEXT NOT NULL,
    request_id         TEXT,
    title              TEXT NOT NULL,
    time_text          TEXT NOT NULL DEFAULT '',
    place_text         TEXT NOT NULL DEFAULT '',
    note               TEXT NOT NULL DEFAULT '',
    remind_at_json     TEXT NOT NULL DEFAULT '[]',
    reminded_slots_json TEXT NOT NULL DEFAULT '[]',
    status             TEXT NOT NULL DEFAULT 'pending',
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cards_user_status
    ON cards(user_id, status, created_at);
"""


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)

    # ------------------------------------------------------------------ 基础
    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 5000")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(ws_messages)").fetchall()
            }
            if "ack_status" not in cols:
                conn.execute("ALTER TABLE ws_messages ADD COLUMN ack_status TEXT")
            card_cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(cards)").fetchall()
            }
            if "reminded_slots_json" not in card_cols:
                conn.execute(
                    "ALTER TABLE cards ADD COLUMN reminded_slots_json TEXT NOT NULL DEFAULT '[]'"
                )

    # ------------------------------------------------------- analyze 请求 / 结果
    def save_analyze_request(
        self,
        *,
        request_id: str,
        user_id: str,
        session_id: str | None,
        text: str,
        image_base64: str,
        ocr_text: str,
        privacy_mode: str,
        context: dict[str, Any] | None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO analyze_requests
                    (request_id, user_id, session_id, text, ocr_image_base64,
                     ocr_text, privacy_mode, context_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    user_id,
                    session_id,
                    text,
                    image_base64,
                    ocr_text,
                    privacy_mode,
                    to_json(context) if context else None,
                    now_iso(),
                ),
            )

    def get_analyze_request(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM analyze_requests WHERE request_id = ?",
                (request_id,),
            ).fetchone()
        return dict(row) if row else None

    def get_analysis_result(self, request_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT result_json FROM analysis_results
                WHERE request_id = ? ORDER BY id DESC LIMIT 1
                """,
                (request_id,),
            ).fetchone()
        if not row:
            return None
        return json.loads(row["result_json"])

    def save_analysis_result(self, *, request_id: str, result: dict[str, Any]) -> None:
        action = result.get("action_suggestion") or {}
        privacy = result.get("privacy") or {}
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO analysis_results
                    (request_id, intent_type, risk_level, risk_score, summary,
                     action_type, priority, redacted_text, source, result_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    result.get("intent_type", "无用"),
                    result.get("risk_level", "低"),
                    float(result.get("risk_score") or 0),
                    result.get("summary", ""),
                    action.get("type", ""),
                    action.get("priority", ""),
                    privacy.get("redacted_text", ""),
                    result.get("source", "云端"),
                    to_json(result),
                    now_iso(),
                ),
            )

    # --------------------------------------------------------------- 设备 / 绑定
    def register_device(
        self,
        *,
        device_id: str,
        user_id: str,
        role: str,
        display_name: str | None = None,
    ) -> None:
        stamp = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO devices
                    (device_id, user_id, role, display_name, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(device_id) DO UPDATE SET
                    user_id = excluded.user_id,
                    role = excluded.role,
                    display_name = COALESCE(excluded.display_name, devices.display_name),
                    last_seen_at = excluded.last_seen_at
                """,
                (device_id, user_id, role, display_name, stamp, stamp),
            )

    def upsert_binding(self, *, elder_user_id: str, family_user_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO bindings
                    (elder_user_id, family_user_id, created_at)
                VALUES (?, ?, ?)
                """,
                (elder_user_id, family_user_id, now_iso()),
            )

    def list_family_user_ids(self, elder_user_id: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT family_user_id FROM bindings WHERE elder_user_id = ?",
                (elder_user_id,),
            ).fetchall()
        return [row["family_user_id"] for row in rows]

    def list_elder_user_ids(self, family_user_id: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT elder_user_id FROM bindings WHERE family_user_id = ?",
                (family_user_id,),
            ).fetchall()
        return [row["elder_user_id"] for row in rows]

    def is_bound(self, *, elder_user_id: str, family_user_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT 1 FROM bindings
                WHERE elder_user_id = ? AND family_user_id = ?
                """,
                (elder_user_id, family_user_id),
            ).fetchone()
        return row is not None

    def delete_binding(self, *, elder_user_id: str, family_user_id: str) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                DELETE FROM bindings
                WHERE elder_user_id = ? AND family_user_id = ?
                """,
                (elder_user_id, family_user_id),
            )
        return cursor.rowcount > 0

    # --------------------------------------------------------------- WS 消息
    def save_ws_message(
        self,
        *,
        msg_id: str,
        user_id: str,
        role: str,
        type: str,
        payload: dict[str, Any],
        ack_required: bool,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO ws_messages
                    (msg_id, user_id, role, type, payload_json, ack_required, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    msg_id,
                    user_id,
                    role,
                    type,
                    to_json(payload),
                    1 if ack_required else 0,
                    now_iso(),
                ),
            )

    def ack_ws_message(
        self,
        *,
        msg_id: str,
        user_id: str,
        status: str = "ok",
    ) -> bool:
        """只允许消息的目标用户确认；重复 ack 返回 False。"""
        clean_status = status if status in ("ok", "ignored", "expired") else "ok"
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE ws_messages
                SET acked_at = ?, ack_status = ?
                WHERE msg_id = ? AND user_id = ? AND acked_at IS NULL
                """,
                (now_iso(), clean_status, msg_id, user_id),
            )
        return cursor.rowcount > 0

    def pending_ws_messages(
        self,
        *,
        user_id: str,
        role: str,
        since: str | None = None,
    ) -> list[dict[str, Any]]:
        """断线重连补拉：只返回目标用户、未 ack 的消息，最多 100 条。"""
        since = since or "1970-01-01T00:00:00+08:00"
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM ws_messages
                WHERE user_id = ? AND role = ? AND acked_at IS NULL
                  AND created_at >= ?
                ORDER BY created_at ASC
                LIMIT 100
                """,
                (user_id, role, since),
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]

    # --------------------------------------------------------------- 反馈 / 事件 / 卡片
    def save_feedback(
        self,
        *,
        feedback_id: str,
        request_id: str,
        user_id: str,
        feedback: str,
        correct_intent: str | None,
        note: str,
    ) -> dict[str, Any]:
        stamp = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO feedbacks
                    (feedback_id, request_id, user_id, feedback, correct_intent, note, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (feedback_id, request_id, user_id, feedback, correct_intent, note, stamp),
            )
        return {
            "feedback_id": feedback_id,
            "request_id": request_id,
            "user_id": user_id,
            "feedback": feedback,
            "correct_intent": correct_intent,
            "note": note,
            "created_at": stamp,
        }

    def list_feedbacks(self, *, user_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM feedbacks
                WHERE user_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def upsert_fraud_event(
        self,
        *,
        event_id: str,
        user_id: str,
        risk_level: str,
        summary: str,
        risk_signals: list[str],
        handled: bool,
        handled_action: str | None = None,
        source: str = "report",
    ) -> None:
        stamp = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO fraud_events
                    (event_id, user_id, risk_level, summary, risk_signals_json,
                     handled, handled_action, source, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(event_id) DO UPDATE SET
                    risk_level = excluded.risk_level,
                    summary = excluded.summary,
                    risk_signals_json = excluded.risk_signals_json,
                    handled = excluded.handled,
                    handled_action = COALESCE(excluded.handled_action, fraud_events.handled_action),
                    updated_at = excluded.updated_at
                """,
                (
                    event_id,
                    user_id,
                    risk_level,
                    summary,
                    to_json(risk_signals),
                    1 if handled else 0,
                    handled_action,
                    source,
                    stamp,
                    stamp,
                ),
            )

    def get_fraud_event(self, event_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM fraud_events WHERE event_id = ?",
                (event_id,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["risk_signals"] = json.loads(item.pop("risk_signals_json"))
        item["handled"] = bool(item["handled"])
        return item

    def mark_fraud_event_handled(
        self,
        *,
        event_id: str,
        handled: bool = True,
        handled_action: str | None = None,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE fraud_events
                SET handled = ?, handled_action = COALESCE(?, handled_action), updated_at = ?
                WHERE event_id = ?
                """,
                (1 if handled else 0, handled_action, now_iso(), event_id),
            )
        if cursor.rowcount == 0:
            return None
        return self.get_fraud_event(event_id)

    def list_fraud_events(
        self,
        *,
        user_id: str,
        date_prefix: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if date_prefix:
                rows = conn.execute(
                    """
                    SELECT * FROM fraud_events
                    WHERE user_id = ? AND created_at LIKE ?
                    ORDER BY created_at DESC
                    """,
                    (user_id, f"{date_prefix}%"),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM fraud_events
                    WHERE user_id = ?
                    ORDER BY created_at DESC
                    LIMIT 50
                    """,
                    (user_id,),
                ).fetchall()
        events: list[dict[str, Any]] = []
        for row in rows:
            item = dict(row)
            item["risk_signals"] = json.loads(item.pop("risk_signals_json"))
            item["handled"] = bool(item["handled"])
            events.append(item)
        return events

    def daily_analysis_counts(
        self,
        *,
        user_id: str,
        date_prefix: str,
    ) -> dict[str, int]:
        """按日期统计老人的脱敏分析结论计数（绝不读取原始文本）。"""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT r.intent_type, r.risk_level, COUNT(*) AS n
                FROM analysis_results r
                INNER JOIN analyze_requests q ON q.request_id = r.request_id
                WHERE q.user_id = ? AND r.created_at LIKE ?
                GROUP BY r.intent_type, r.risk_level
                """,
                (user_id, f"{date_prefix}%"),
            ).fetchall()

        counts = {
            "total": 0,
            "schedule": 0,
            "express": 0,
            "fraud": 0,
            "fraud_high": 0,
            "useless": 0,
        }
        for row in rows:
            n = int(row["n"])
            counts["total"] += n
            intent = row["intent_type"]
            if intent == "日程":
                counts["schedule"] += n
            elif intent == "快递":
                counts["express"] += n
            elif intent == "诈骗":
                counts["fraud"] += n
                if row["risk_level"] == "高":
                    counts["fraud_high"] += n
            else:
                counts["useless"] += n
        return counts

    def create_card(
        self,
        *,
        card_id: str,
        user_id: str,
        request_id: str | None,
        title: str,
        time_text: str,
        place_text: str,
        note: str,
        remind_at: list[str],
    ) -> dict[str, Any]:
        stamp = now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO cards
                    (card_id, user_id, request_id, title, time_text, place_text,
                     note, remind_at_json, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (
                    card_id,
                    user_id,
                    request_id,
                    title,
                    time_text,
                    place_text,
                    note,
                    to_json(remind_at),
                    stamp,
                    stamp,
                ),
            )
        return self.get_card(card_id)  # type: ignore[return-value]

    @staticmethod
    def _row_to_card(row: sqlite3.Row) -> dict[str, Any]:
        item = dict(row)
        item["remind_at"] = json.loads(item.pop("remind_at_json"))
        item["reminded_slots"] = json.loads(item.pop("reminded_slots_json", "[]") or "[]")
        return item

    def list_pending_cards_with_reminders(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM cards
                WHERE status = 'pending' AND remind_at_json <> '[]'
                ORDER BY created_at ASC
                LIMIT 200
                """
            ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def mark_card_reminder_sent(self, *, card_id: str, slot: str) -> None:
        card = self.get_card(card_id)
        if not card:
            return
        slots = list(card.get("reminded_slots") or [])
        if slot not in slots:
            slots.append(slot)
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE cards
                SET reminded_slots_json = ?, updated_at = ?
                WHERE card_id = ?
                """,
                (to_json(slots), now_iso(), card_id),
            )

    def get_card(self, card_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM cards WHERE card_id = ?",
                (card_id,),
            ).fetchone()
        return self._row_to_card(row) if row else None

    def list_cards(
        self,
        *,
        user_id: str,
        status: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if status:
                rows = conn.execute(
                    """
                    SELECT * FROM cards
                    WHERE user_id = ? AND status = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (user_id, status, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM cards
                    WHERE user_id = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (user_id, limit),
                ).fetchall()
        return [self._row_to_card(row) for row in rows]

    def update_card_status(
        self,
        *,
        card_id: str,
        user_id: str,
        status: str,
    ) -> dict[str, Any] | None:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE cards SET status = ?, updated_at = ?
                WHERE card_id = ? AND user_id = ?
                """,
                (status, now_iso(), card_id, user_id),
            )
        if cursor.rowcount == 0:
            return None
        return self.get_card(card_id)

    # ------------------------------------------------------------------- 清理
    def purge_raw_inputs(self, retention_hours: int) -> int:
        """清空超期的原文，只保留分析结论。"""
        cutoff = (now() - timedelta(hours=retention_hours)).isoformat(timespec="seconds")
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE analyze_requests
                SET text = '', ocr_image_base64 = '', ocr_text = ''
                WHERE created_at < ?
                  AND (text <> '' OR ocr_image_base64 <> '' OR ocr_text <> '')
                """,
                (cutoff,),
            )
        return cursor.rowcount

    # --------------------------------------------------------------- 调试辅助
    def stats(self) -> dict[str, int]:
        with self._connect() as conn:
            return {
                "analyze_requests": conn.execute(
                    "SELECT COUNT(*) AS n FROM analyze_requests"
                ).fetchone()["n"],
                "analysis_results": conn.execute(
                    "SELECT COUNT(*) AS n FROM analysis_results"
                ).fetchone()["n"],
                "devices": conn.execute("SELECT COUNT(*) AS n FROM devices").fetchone()["n"],
                "bindings": conn.execute("SELECT COUNT(*) AS n FROM bindings").fetchone()["n"],
                "ws_messages": conn.execute(
                    "SELECT COUNT(*) AS n FROM ws_messages"
                ).fetchone()["n"],
                "feedbacks": conn.execute(
                    "SELECT COUNT(*) AS n FROM feedbacks"
                ).fetchone()["n"],
                "fraud_events": conn.execute(
                    "SELECT COUNT(*) AS n FROM fraud_events"
                ).fetchone()["n"],
                "cards": conn.execute("SELECT COUNT(*) AS n FROM cards").fetchone()["n"],
            }
