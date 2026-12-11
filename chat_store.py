"""PostgreSQL persistence for agent conversations.

Stores a human-readable log of each planner conversation (one row per thread in
``conversations`` and one row per turn in ``messages``). The full LangGraph agent
state is also checkpointed in the same database when ``DATABASE_URL`` is set.

All writes are best-effort: if the database is unavailable the planner keeps
working, and the planner API reports persistence errors without crashing.
"""

from __future__ import annotations

import atexit
import os
import uuid
from typing import Any

from dotenv import load_dotenv
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

CREATE_CONVERSATIONS = """
CREATE TABLE IF NOT EXISTS conversations (
    id         TEXT PRIMARY KEY,
    user_id    TEXT NOT NULL,
    title      TEXT NOT NULL DEFAULT 'New trip',
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

CREATE_CONVERSATIONS_INDEX = """
CREATE INDEX IF NOT EXISTS idx_conversations_user_updated
    ON conversations (user_id, updated_at DESC);
"""

CREATE_MESSAGES = """
CREATE TABLE IF NOT EXISTS messages (
    id              TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    metadata        JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""

CREATE_MESSAGES_INDEX = """
CREATE INDEX IF NOT EXISTS idx_messages_conversation_created
    ON messages (conversation_id, created_at);
"""

_pool: ConnectionPool | None = None


def _get_pool() -> ConnectionPool:
    global _pool
    if _pool is not None:
        return _pool
    if not DATABASE_URL:
        raise RuntimeError(
            "DATABASE_URL is not set. A PostgreSQL database is required to store chats."
        )
    pool = ConnectionPool(
        DATABASE_URL,
        min_size=1,
        max_size=4,
        kwargs={"row_factory": dict_row},
    )
    pool.open()
    pool.wait(timeout=10)
    with pool.connection() as conn:
        conn.execute(CREATE_CONVERSATIONS)
        conn.execute(CREATE_CONVERSATIONS_INDEX)
        conn.execute(CREATE_MESSAGES)
        conn.execute(CREATE_MESSAGES_INDEX)
    _pool = pool
    return pool


def close_pool() -> None:
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


def ensure_conversation(thread_id: str, user_id: str, title: str | None = None) -> None:
    with _get_pool().connection() as conn:
        exists = conn.execute(
            "SELECT 1 FROM conversations WHERE id = %s", (thread_id,)
        ).fetchone()
        if exists:
            conn.execute(
                "UPDATE conversations SET updated_at = now() WHERE id = %s",
                (thread_id,),
            )
        else:
            conn.execute(
                "INSERT INTO conversations (id, user_id, title) VALUES (%s, %s, %s)",
                (thread_id, user_id, _title_from(title)),
            )


def add_message(
    conversation_id: str,
    role: str,
    content: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    content = (content or "").strip()
    if not content:
        return
    with _get_pool().connection() as conn:
        conn.execute(
            """
            INSERT INTO messages (id, conversation_id, role, content, metadata)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (str(uuid.uuid4()), conversation_id, role, content, Jsonb(metadata or {})),
        )
        conn.execute(
            "UPDATE conversations SET updated_at = now() WHERE id = %s",
            (conversation_id,),
        )


def list_conversations(user_id: str, limit: int = 15) -> list[dict[str, Any]]:
    with _get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE user_id = %s
            ORDER BY updated_at DESC
            LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()
    return list(rows or [])


def get_conversation(conversation_id: str, user_id: str) -> dict[str, Any] | None:
    with _get_pool().connection() as conn:
        return conn.execute(
            """
            SELECT id, title, created_at, updated_at
            FROM conversations
            WHERE id = %s AND user_id = %s
            """,
            (conversation_id, user_id),
        ).fetchone()


def delete_conversation(conversation_id: str, user_id: str) -> bool:
    with _get_pool().connection() as conn:
        result = conn.execute(
            "DELETE FROM conversations WHERE id = %s AND user_id = %s",
            (conversation_id, user_id),
        )
    return result.rowcount > 0


def get_messages(conversation_id: str, limit: int = 200) -> list[dict[str, Any]]:
    with _get_pool().connection() as conn:
        rows = conn.execute(
            """
            SELECT role, content, metadata, created_at
            FROM messages
            WHERE conversation_id = %s
            ORDER BY created_at ASC
            LIMIT %s
            """,
            (conversation_id, limit),
        ).fetchall()
    return list(rows or [])


def get_user(user_id: str) -> dict[str, Any] | None:
    """Look up the signed-in user for display. Returns None if unavailable."""
    try:
        with _get_pool().connection() as conn:
            return conn.execute(
                "SELECT id, name, email FROM users WHERE id = %s", (user_id,)
            ).fetchone()
    except Exception:
        return None


def _title_from(text: str | None) -> str:
    title = (text or "").strip().replace("\n", " ")
    if not title:
        return "New trip"
    return title[:60]


atexit.register(close_pool)
