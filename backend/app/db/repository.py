from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class ImportedMessage:
    source_message_id: str | None
    ordinal: int
    role: str
    content: str
    created_at: str | None
    metadata: dict
    raw: dict | None
    content_hash: str


@dataclass(frozen=True)
class ImportedConversation:
    source_kind: str
    source_conversation_id: str | None
    title: str
    created_at: str | None
    updated_at: str | None
    metadata: dict
    raw: dict | None
    content_hash: str
    messages: list[ImportedMessage]


def _json(value: dict | list | None) -> str:
    return json.dumps(value or {}, ensure_ascii=False, separators=(",", ":"))


def create_import_task(connection: sqlite3.Connection, kind: str) -> int:
    cursor = connection.execute(
        "INSERT INTO import_tasks(kind, status) VALUES (?, ?)",
        (kind, "running"),
    )
    return int(cursor.lastrowid)


def finish_import_task(
    connection: sqlite3.Connection,
    task_id: int,
    *,
    status: str,
    total_items: int,
    processed_items: int,
    imported_items: int,
    skipped_items: int,
    error_message: str | None = None,
    source_id: int | None = None,
) -> None:
    connection.execute(
        """
        UPDATE import_tasks
        SET status = ?, total_items = ?, processed_items = ?, imported_items = ?,
            skipped_items = ?, error_message = ?, source_id = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            status,
            total_items,
            processed_items,
            imported_items,
            skipped_items,
            error_message,
            source_id,
            task_id,
        ),
    )


def create_or_get_source(
    connection: sqlite3.Connection,
    *,
    kind: str,
    name: str,
    original_path: str,
    file_hash: str,
    metadata: dict,
) -> int:
    connection.execute(
        """
        INSERT OR IGNORE INTO sources(kind, name, original_path, file_hash, metadata_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (kind, name, original_path, file_hash, _json(metadata)),
    )
    row = connection.execute(
        "SELECT id FROM sources WHERE kind = ? AND file_hash = ?",
        (kind, file_hash),
    ).fetchone()
    if row is None:
        raise RuntimeError("source was not created")
    return int(row["id"])


def insert_conversation(
    connection: sqlite3.Connection,
    *,
    source_id: int,
    conversation: ImportedConversation,
) -> bool:
    if conversation.source_kind in {"codex", "claude_code", "deepseek"} and conversation.source_conversation_id:
        existing = connection.execute(
            """
            SELECT id FROM conversations
            WHERE source_kind = ? AND source_conversation_id = ?
            """,
            (conversation.source_kind, conversation.source_conversation_id),
        ).fetchone()
        if existing is not None:
            _replace_conversation(connection, int(existing["id"]), source_id=source_id, conversation=conversation)
            return True

    cursor = connection.execute(
        """
        INSERT OR IGNORE INTO conversations(
            source_id, source_kind, source_conversation_id, title, created_at,
            updated_at, message_count, content_hash, metadata_json, raw_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_id,
            conversation.source_kind,
            conversation.source_conversation_id,
            conversation.title,
            conversation.created_at,
            conversation.updated_at,
            len(conversation.messages),
            conversation.content_hash,
            _json(conversation.metadata),
            _json(conversation.raw) if conversation.raw is not None else None,
        ),
    )
    if cursor.rowcount == 0:
        return False

    conversation_id = int(cursor.lastrowid)
    for message in conversation.messages:
        message_cursor = connection.execute(
            """
            INSERT OR IGNORE INTO messages(
                conversation_id, source_message_id, ordinal, role, content,
                created_at, metadata_json, raw_json, content_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                message.source_message_id,
                message.ordinal,
                message.role,
                message.content,
                message.created_at,
                _json(message.metadata),
                _json(message.raw) if message.raw is not None else None,
                message.content_hash,
            ),
        )
        if message_cursor.rowcount:
            message_id = int(message_cursor.lastrowid)
            connection.execute(
                """
                INSERT INTO message_fts(content, role, title, conversation_id, message_id)
                VALUES (?, ?, ?, ?, ?)
                """,
                (message.content, message.role, conversation.title, conversation_id, message_id),
            )
    return True


def _replace_conversation(
    connection: sqlite3.Connection,
    conversation_id: int,
    *,
    source_id: int,
    conversation: ImportedConversation,
) -> None:
    connection.execute(
        """
        UPDATE conversations
        SET source_id = ?, title = ?, created_at = ?, updated_at = ?, message_count = ?,
            content_hash = ?, metadata_json = ?, raw_json = ?, imported_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            source_id,
            conversation.title,
            conversation.created_at,
            conversation.updated_at,
            len(conversation.messages),
            conversation.content_hash,
            _json(conversation.metadata),
            _json(conversation.raw) if conversation.raw is not None else None,
            conversation_id,
        ),
    )
    connection.execute(
        "DELETE FROM message_fts WHERE conversation_id = ?",
        (conversation_id,),
    )
    connection.execute(
        "DELETE FROM messages WHERE conversation_id = ?",
        (conversation_id,),
    )
    for message in conversation.messages:
        message_cursor = connection.execute(
            """
            INSERT INTO messages(
                conversation_id, source_message_id, ordinal, role, content,
                created_at, metadata_json, raw_json, content_hash
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                conversation_id,
                message.source_message_id,
                message.ordinal,
                message.role,
                message.content,
                message.created_at,
                _json(message.metadata),
                _json(message.raw) if message.raw is not None else None,
                message.content_hash,
            ),
        )
        message_id = int(message_cursor.lastrowid)
        connection.execute(
            """
            INSERT INTO message_fts(content, role, title, conversation_id, message_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (message.content, message.role, conversation.title, conversation_id, message_id),
        )


def get_import_task(connection: sqlite3.Connection, task_id: int) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM import_tasks WHERE id = ?", (task_id,)).fetchone()


def list_conversations(
    connection: sqlite3.Connection,
    *,
    source_kind: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[sqlite3.Row]:
    where = ""
    params: list[object] = []
    if source_kind:
        where = "WHERE source_kind = ?"
        params.append(source_kind)
    params.extend([limit, offset])
    return list(
        connection.execute(
            f"""
            SELECT id, source_kind, title, created_at, updated_at, message_count
            FROM conversations
            {where}
            ORDER BY COALESCE(updated_at, created_at, imported_at) DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            params,
        )
    )


def get_conversation(connection: sqlite3.Connection, conversation_id: int) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM conversations WHERE id = ?",
        (conversation_id,),
    ).fetchone()


def list_messages(connection: sqlite3.Connection, conversation_id: int) -> list[sqlite3.Row]:
    return list(
        connection.execute(
            """
            SELECT id, ordinal, role, content, created_at, metadata_json
            FROM messages
            WHERE conversation_id = ?
            ORDER BY ordinal ASC
            """,
            (conversation_id,),
        )
    )


def delete_conversations(
    connection: sqlite3.Connection,
    *,
    source_kind: str | None = None,
    conversation_ids: list[int] | None = None,
) -> tuple[int, int]:
    clauses = []
    params: list[object] = []
    if source_kind:
        clauses.append("source_kind = ?")
        params.append(source_kind)
    if conversation_ids:
        placeholders = ",".join("?" for _ in conversation_ids)
        clauses.append(f"id IN ({placeholders})")
        params.extend(conversation_ids)
    if not clauses:
        raise ValueError("delete_conversations requires source_kind or conversation_ids")

    where = " AND ".join(clauses)
    rows = connection.execute(f"SELECT id FROM conversations WHERE {where}", params).fetchall()
    ids = [int(row["id"]) for row in rows]
    if not ids:
        return 0, 0

    placeholders = ",".join("?" for _ in ids)
    message_count = int(
        connection.execute(
            f"SELECT count(*) AS count FROM messages WHERE conversation_id IN ({placeholders})",
            ids,
        ).fetchone()["count"]
    )
    connection.execute(f"DELETE FROM message_fts WHERE conversation_id IN ({placeholders})", ids)
    connection.execute(f"DELETE FROM messages WHERE conversation_id IN ({placeholders})", ids)
    connection.execute(f"DELETE FROM conversations WHERE id IN ({placeholders})", ids)
    return len(ids), message_count


def search_messages(
    connection: sqlite3.Connection,
    *,
    query: str,
    limit: int = 50,
) -> list[sqlite3.Row]:
    fts_query = _to_fts_query(query)
    if fts_query:
        try:
            return list(
                connection.execute(
                    """
                    SELECT
                        message_fts.conversation_id,
                        message_fts.message_id,
                        message_fts.title,
                        conversations.source_kind,
                        message_fts.role,
                        snippet(message_fts, 0, '[', ']', ' ... ', 12) AS snippet
                    FROM message_fts
                    JOIN conversations ON conversations.id = message_fts.conversation_id
                    WHERE message_fts MATCH ?
                    ORDER BY rank
                    LIMIT ?
                    """,
                    (fts_query, limit),
                )
            )
        except sqlite3.OperationalError:
            pass

    escaped = query.strip().replace("%", r"\%").replace("_", r"\_")
    return list(
        connection.execute(
            """
            SELECT
                messages.conversation_id,
                messages.id AS message_id,
                conversations.title,
                conversations.source_kind,
                messages.role,
                substr(messages.content, 1, 240) AS snippet
            FROM messages
            JOIN conversations ON conversations.id = messages.conversation_id
            WHERE messages.content LIKE ? ESCAPE '\\'
            ORDER BY COALESCE(messages.created_at, conversations.updated_at, conversations.created_at) DESC,
                messages.ordinal ASC
            LIMIT ?
            """,
            (f"%{escaped}%", limit),
        )
    )


def _to_fts_query(query: str) -> str:
    terms = [term.strip() for term in query.split() if term.strip()]
    quoted_terms = []
    for term in terms:
        quoted_terms.append(f'"{term.replace(chr(34), chr(34) * 2)}"')
    return " ".join(quoted_terms)
