from __future__ import annotations

import json
import hashlib
import math
import sqlite3
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from app.core.embedding_provider import build_embedding_provider
from app.core.rules import apply_project_rules, apply_tag_rules, clean_project_rules, clean_tag_rules, load_default_tag_rules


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
    platform: str = ""
    source_type: str = ""
    original_title: str = ""
    raw_content: str = ""
    clean_content: str = ""
    user_message_count: int = 0
    assistant_message_count: int = 0
    tags: list[str] | None = None
    project: str = ""
    summary: str = ""
    analysis_status: str = "pending"
    analysis_error: str | None = None
    import_status: Literal["imported", "normalized", "failed", "duplicate", "skipped"] = "normalized"
    import_error: str | None = None


def _json(value: dict | list | None) -> str:
    if value is None:
        value = {}
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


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
    if conversation.source_kind in {"codex", "claude_code", "antigravity", "grok", "deepseek"} and conversation.source_conversation_id:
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

    existing = connection.execute(
        """
        SELECT id FROM conversations
        WHERE platform = ? AND title = ? AND COALESCE(created_at, '') = COALESCE(?, '')
            AND content_hash = ?
        """,
        (
            conversation.platform or conversation.source_kind,
            conversation.title,
            conversation.created_at,
            conversation.content_hash,
        ),
    ).fetchone()
    if existing is not None:
        return False

    cursor = connection.execute(
        """
        INSERT OR IGNORE INTO conversations(
            source_id, source_kind, source_conversation_id, title, created_at,
            updated_at, message_count, user_message_count, assistant_message_count,
            content_hash, platform, source_type, original_title, raw_content, clean_content,
            tags_json, project, summary, analysis_status, analysis_error, import_status,
            import_error, metadata_json, raw_json
        )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source_id,
            conversation.source_kind,
            conversation.source_conversation_id,
            conversation.title,
            conversation.created_at,
            conversation.updated_at,
            len(conversation.messages),
            conversation.user_message_count,
            conversation.assistant_message_count,
            conversation.content_hash,
            conversation.platform or conversation.source_kind,
            conversation.source_type or "manual_import",
            conversation.original_title or conversation.title,
            conversation.raw_content,
            conversation.clean_content,
            _json(conversation.tags or []),
            conversation.project,
            conversation.summary,
            conversation.analysis_status,
            conversation.analysis_error,
            conversation.import_status,
            conversation.import_error,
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
    # 保留用户已设置的项目与收藏:重扫替换只更新内容,不覆盖人工归档。
    existing = connection.execute(
        "SELECT project FROM conversations WHERE id = ?", (conversation_id,)
    ).fetchone()
    incoming_project = conversation.project
    if existing is not None and existing["project"]:
        incoming_project = existing["project"]
    connection.execute(
        """
        UPDATE conversations
        SET source_id = ?, title = ?, created_at = ?, updated_at = ?, message_count = ?,
            user_message_count = ?, assistant_message_count = ?, content_hash = ?,
            platform = ?, source_type = ?, original_title = ?, raw_content = ?, clean_content = ?,
            tags_json = ?, project = ?, summary = ?, analysis_status = ?, analysis_error = ?,
            import_status = ?, import_error = ?, metadata_json = ?, raw_json = ?,
            imported_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (
            source_id,
            conversation.title,
            conversation.created_at,
            conversation.updated_at,
            len(conversation.messages),
            conversation.user_message_count,
            conversation.assistant_message_count,
            conversation.content_hash,
            conversation.platform or conversation.source_kind,
            conversation.source_type or "manual_import",
            conversation.original_title or conversation.title,
            conversation.raw_content,
            conversation.clean_content,
            _json(conversation.tags or []),
            incoming_project,
            conversation.summary,
            conversation.analysis_status,
            conversation.analysis_error,
            conversation.import_status,
            conversation.import_error,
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
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    project_missing: bool = False,
    workspace_path: str | None = None,
    analysis_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    query: str | None = None,
    starred: bool | None = None,
    sort: str = "activity_desc",
    limit: int = 100,
    offset: int = 0,
) -> list[sqlite3.Row]:
    where, params = _conversation_filter_sql(
        source_kind=source_kind,
        platform=platform,
        tag=tag,
        project=project,
        project_missing=project_missing,
        workspace_path=workspace_path,
        analysis_status=analysis_status,
        start_date=start_date,
        end_date=end_date,
        query=query,
        starred=starred,
    )
    order_by = {
        "created_desc": "COALESCE(created_at, imported_at) DESC, id DESC",
        "created_asc": "COALESCE(created_at, imported_at) ASC, id ASC",
        "imported_desc": "imported_at DESC, id DESC",
        "updated_desc": "COALESCE(updated_at, created_at, imported_at) DESC, id DESC",
        "message_desc": "message_count DESC, id DESC",
        "message_asc": "message_count ASC, id ASC",
    }.get(sort, "COALESCE(updated_at, created_at, imported_at) DESC, id DESC")
    params.extend([limit, offset])
    return list(
        connection.execute(
            f"""
            SELECT id, source_kind, platform, source_type, title, original_title,
                created_at, updated_at, imported_at, message_count,
                user_message_count, assistant_message_count, tags_json, project, metadata_json,
                summary, analysis_status, analysis_error, import_status, import_error, starred
            FROM conversations
            {where}
            ORDER BY {order_by}
            LIMIT ? OFFSET ?
            """,
            params,
        )
    )


def count_conversations(
    connection: sqlite3.Connection,
    *,
    source_kind: str | None = None,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    project_missing: bool = False,
    workspace_path: str | None = None,
    analysis_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    query: str | None = None,
    starred: bool | None = None,
) -> int:
    where, params = _conversation_filter_sql(
        source_kind=source_kind,
        platform=platform,
        tag=tag,
        project=project,
        project_missing=project_missing,
        workspace_path=workspace_path,
        analysis_status=analysis_status,
        start_date=start_date,
        end_date=end_date,
        query=query,
        starred=starred,
    )
    row = connection.execute(f"SELECT COUNT(*) AS count FROM conversations {where}", params).fetchone()
    return int(row["count"] if row is not None else 0)


def conversation_project_groups(
    connection: sqlite3.Connection,
    *,
    source_kind: str | None = None,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    project_missing: bool = False,
    workspace_path: str | None = None,
    analysis_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    query: str | None = None,
    starred: bool | None = None,
) -> list[dict]:
    """按当前筛选口径统计本地 Agent 会话的项目分组。

    分组计数独立于列表分页，前端折叠栏显示的是完整数量，不会随滚动加载跳变。
    """
    where, params = _conversation_filter_sql(
        source_kind=source_kind,
        platform=platform,
        tag=tag,
        project=project,
        project_missing=project_missing,
        workspace_path=workspace_path,
        analysis_status=analysis_status,
        start_date=start_date,
        end_date=end_date,
        query=query,
        starred=starred,
    )
    local_agent_clause = "source_kind IN ('codex', 'claude_code', 'antigravity', 'grok')"
    where = f"{where} AND {local_agent_clause}" if where else f"WHERE {local_agent_clause}"
    groups: dict[str, dict] = {}
    for row in connection.execute(
        f"""
        SELECT metadata_json, COALESCE(updated_at, created_at, imported_at) AS activity_at
        FROM conversations
        {where}
        """,
        params,
    ):
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
        except (TypeError, json.JSONDecodeError):
            metadata = {}
        cwd = str(metadata.get("cwd") or "").strip().rstrip("\\/")
        key = cwd.casefold()
        group = groups.setdefault(
            key,
            {
                "project": _workspace_name(cwd),
                "workspace_path": cwd,
                "conversation_count": 0,
                "last_updated_at": None,
            },
        )
        group["conversation_count"] += 1
        activity_at = row["activity_at"]
        if activity_at and (not group["last_updated_at"] or activity_at > group["last_updated_at"]):
            group["last_updated_at"] = activity_at
    return sorted(
        groups.values(),
        key=lambda item: (item["last_updated_at"] or "", item["workspace_path"].casefold()),
        reverse=True,
    )


def _workspace_name(workspace_path: str) -> str:
    parts = [part for part in re.split(r"[\\/]+", workspace_path) if part]
    if not parts or (len(parts) == 1 and re.fullmatch(r"[A-Za-z]:", parts[0])):
        return ""
    return parts[-1]


def _conversation_filter_sql(
    *,
    source_kind: str | None = None,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    project_missing: bool = False,
    workspace_path: str | None = None,
    analysis_status: str | None = None,
    start_date: str | None = None,
    end_date: str | None = None,
    query: str | None = None,
    starred: bool | None = None,
) -> tuple[str, list[object]]:
    params: list[object] = []
    clauses: list[str] = []
    if starred:
        clauses.append("starred = 1")
    if source_kind:
        clauses.append("source_kind = ?")
        params.append(source_kind)
    if platform:
        clauses.append("platform = ?")
        params.append(platform)
    if tag:
        clauses.append("tags_json LIKE ?")
        params.append(f'%"{tag}"%')
    if project:
        clauses.append("project = ?")
        params.append(project)
    elif project_missing:
        clauses.append("COALESCE(TRIM(project), '') = ''")
    if workspace_path is not None:
        clauses.append("LOWER(RTRIM(COALESCE(json_extract(metadata_json, '$.cwd'), ''), '\\/')) = LOWER(?)")
        params.append(workspace_path.strip().rstrip("\\/"))
    if analysis_status:
        clauses.append("analysis_status = ?")
        params.append(analysis_status)
    if start_date:
        clauses.append("COALESCE(created_at, imported_at) >= ?")
        params.append(start_date)
    if end_date:
        clauses.append("COALESCE(created_at, imported_at) <= ?")
        params.append(end_date)
    if query:
        escaped = query.strip().replace("%", r"\%").replace("_", r"\_")
        if escaped:
            clauses.append(
                "(title LIKE ? ESCAPE '\\' OR clean_content LIKE ? ESCAPE '\\' OR tags_json LIKE ? ESCAPE '\\' OR project LIKE ? ESCAPE '\\' OR summary LIKE ? ESCAPE '\\')"
            )
            like = f"%{escaped}%"
            params.extend([like, like, like, like, like])
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where, params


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

    # 反斜杠必须最先转义(顺序敏感),否则含 \ 的查询会被 LIKE 的 ESCAPE 吞掉。
    escaped = query.strip().replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")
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


def enhanced_search(
    connection: sqlite3.Connection,
    *,
    query: str,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    days: int | None = None,
    limit: int = 100,
) -> list[dict]:
    needle = query.casefold().strip()
    if not needle:
        return []
    # 多关键词 AND:空格分隔的每个词都必须命中(中文子串匹配本就支持,这里补组合查询能力)。
    terms = [term for term in needle.split() if term]
    clauses: list[str] = []
    params: list[object] = []
    if platform:
        clauses.append("conversations.platform = ?")
        params.append(platform)
    if project:
        clauses.append("conversations.project = ?")
        params.append(project)
    if tag:
        clauses.append("conversations.tags_json LIKE ?")
        params.append(f'%"{tag}"%')
    if days and days > 0:
        clauses.append("date(COALESCE(conversations.created_at, conversations.imported_at)) >= date('now', ?)")
        params.append(f"-{int(days)} days")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = connection.execute(
        f"""
        SELECT conversations.id, conversations.title, conversations.platform, conversations.project,
            conversations.created_at, conversations.updated_at, conversations.imported_at,
            conversations.clean_content, conversations.raw_content, conversations.summary,
            conversations.tags_json, conversations.analysis_status,
            conversation_analyses.generated_title, conversation_analyses.topics_json,
            conversation_analyses.key_points_json, conversation_analyses.decisions_json,
            conversation_analyses.todo_items_json, conversation_analyses.reusable_knowledge_json,
            conversation_analyses.risk_notes_json
        FROM conversations
        LEFT JOIN conversation_analyses ON conversation_analyses.conversation_id = conversations.id
        {where}
        ORDER BY COALESCE(conversations.updated_at, conversations.created_at, conversations.imported_at) DESC
        LIMIT 5000
        """,
        params,
    ).fetchall()
    results: list[dict] = []
    for row in rows:
        fields = [
            ("title", row["title"], 40),
            ("generated_title", row["generated_title"], 36),
            ("summary", row["summary"], 34),
            ("project", row["project"], 30),
            ("tags", " ".join(_json_list(row["tags_json"])), 28),
            ("clean_content", row["clean_content"], 18),
            ("raw_content", row["raw_content"], 10),
            ("topics", " ".join(_json_list(row["topics_json"])), 26),
            ("key_points", " ".join(_json_list(row["key_points_json"])), 24),
            ("decisions", " ".join(_json_list(row["decisions_json"])), 24),
            ("todo_items", " ".join(_text_item(item) for item in _json_list(row["todo_items_json"])), 24),
            ("reusable_knowledge", " ".join(_text_item(item) for item in _json_list(row["reusable_knowledge_json"])), 24),
            ("risk_notes", " ".join(_text_item(item) for item in _json_list(row["risk_notes_json"])), 20),
        ]
        matches = []
        for match_type, value, weight in fields:
            text = str(value or "")
            folded = text.casefold()
            if all(term in folded for term in terms):
                score = weight + sum(folded.count(term) for term in terms)
                matches.append((score, match_type, _snippet(text, terms[0])))
        if not matches:
            continue
        score, match_type, snippet = sorted(matches, key=lambda item: item[0], reverse=True)[0]
        # 内容命中时定位到第一条命中消息,前端可以直接滚动到那句话。
        # 用 Python casefold 扫描而不是 LIKE:避开 LIKE 的反斜杠转义坑与非 ASCII 大小写问题,
        # 与上面的匹配判定保持同一套语义。
        message_id = None
        if match_type in ("clean_content", "raw_content"):
            for message_row in connection.execute(
                "SELECT id, content FROM messages WHERE conversation_id = ? ORDER BY ordinal",
                (row["id"],),
            ):
                if terms[0] in str(message_row["content"] or "").casefold():
                    message_id = int(message_row["id"])
                    break
        results.append(
            {
                "conversation_id": row["id"],
                "message_id": message_id,
                "title": row["title"],
                "platform": row["platform"],
                "project": row["project"],
                "created_at": row["created_at"] or row["imported_at"],
                "updated_at": row["updated_at"],
                "match_type": match_type,
                "snippet": snippet,
                "score": score,
                "tags": _json_list(row["tags_json"]),
                "analysis_status": row["analysis_status"],
            }
        )
    return sorted(results, key=lambda item: (-item["score"], item["updated_at"] or ""))[:limit]


def embedding_index_status(connection: sqlite3.Connection) -> dict:
    settings = get_embedding_settings_private(connection)
    model_name = str(settings.get("model") or "local-hashing-v1")
    summary = connection.execute(
        """
        SELECT
            (SELECT COUNT(*) FROM conversations) AS total_conversations,
            (SELECT COUNT(*) FROM embedding_index WHERE model_name = ?) AS indexed_conversations,
            (SELECT MAX(indexed_at) FROM embedding_index WHERE model_name = ?) AS latest_indexed_at
        """,
        (model_name, model_name),
    ).fetchone()
    return {
        "model_name": model_name,
        "provider": str(settings.get("provider") or "local_hashing"),
        "total_conversations": int(summary["total_conversations"] or 0),
        "indexed_conversations": int(summary["indexed_conversations"] or 0),
        "pending_conversations": int(summary["total_conversations"] or 0) - int(summary["indexed_conversations"] or 0),
        "latest_indexed_at": summary["latest_indexed_at"],
    }


def debug_snapshot(connection: sqlite3.Connection, *, limit: int = 30) -> dict:
    import_tasks = [
        {
            "category": "import",
            "status": row["status"],
            "message": (
                f"{row['kind']}: processed {row['processed_items']}/{row['total_items']}, "
                f"imported {row['imported_items']}, skipped {row['skipped_items']}"
                + (f"; {row['error_message']}" if row["error_message"] else "")
            ),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in connection.execute(
            """
            SELECT kind, status, total_items, processed_items, imported_items, skipped_items,
                error_message, created_at, updated_at
            FROM import_tasks
            ORDER BY updated_at DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]
    analysis_jobs = [
        {
            "category": "analysis",
            "status": row["status"],
            "message": (
                f"#{row['conversation_id']} {row['title']} / {row['prompt_version']} / "
                f"{row['model_name'] or 'default model'}"
                + (f"; {row['error_message']}" if row["error_message"] else "")
            ),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in connection.execute(
            """
            SELECT analysis_jobs.conversation_id, analysis_jobs.status, analysis_jobs.model_name,
                analysis_jobs.prompt_version, analysis_jobs.error_message, analysis_jobs.created_at,
                analysis_jobs.updated_at, conversations.title
            FROM analysis_jobs
            JOIN conversations ON conversations.id = analysis_jobs.conversation_id
            ORDER BY analysis_jobs.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]
    llm_calls = [
        {
            "category": "llm",
            "status": "completed",
            "message": f"#{row['conversation_id']} {row['title']} / {row['model_name']} / {row['prompt_version']} / tokens {row['token_usage_json']}",
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
        for row in connection.execute(
            """
            SELECT conversation_analyses.conversation_id, conversation_analyses.model_name,
                conversation_analyses.prompt_version, conversation_analyses.token_usage_json,
                conversation_analyses.created_at, conversation_analyses.updated_at, conversations.title
            FROM conversation_analyses
            JOIN conversations ON conversations.id = conversation_analyses.conversation_id
            ORDER BY conversation_analyses.updated_at DESC
            LIMIT ?
            """,
            (limit,),
        )
    ]
    errors = [entry for entry in import_tasks + analysis_jobs if entry["status"] in {"failed", "partial"} or ";" in entry["message"]]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "import_tasks": import_tasks,
        "analysis_jobs": analysis_jobs,
        "llm_calls": llm_calls,
        "errors": errors[:limit],
        "embedding_index": embedding_index_status(connection),
    }


_MOJIBAKE_MARKERS = (
    "\u00c3",
    "\u00c2",
    "\u00e2",
    "\u00e6",
    "\u00e5",
    "\u00e7",
    "\u00e8",
    "\u00e9",
    "\u00e4",
)


def _mojibake_score(value: str) -> int:
    c1_controls = sum(1 for char in value if 0x80 <= ord(char) <= 0x9F)
    marker_hits = sum(value.count(marker) for marker in _MOJIBAKE_MARKERS)
    return c1_controls * 3 + marker_hits


def _repair_mojibake_text(value: str) -> str:
    if not value or _mojibake_score(value) < 2:
        return value
    try:
        repaired = value.encode("latin1").decode("utf-8")
    except UnicodeError:
        return value
    if repaired == value:
        return value
    if _mojibake_score(repaired) >= _mojibake_score(value):
        return value
    return repaired


def _repair_mojibake_string_list(value: list[str]) -> list[str]:
    repaired: list[str] = []
    for item in value:
        repaired.append(_repair_mojibake_text(item) if isinstance(item, str) else item)
    return repaired


def _mojibake_changes_for_row(row: sqlite3.Row) -> list[dict]:
    changes: list[dict] = []
    for field in ("title", "original_title", "summary"):
        before = row[field] or ""
        after = _repair_mojibake_text(before)
        if after != before:
            changes.append({"field": field, "before": before, "after": after})

    try:
        tags = json.loads(row["tags_json"] or "[]")
    except json.JSONDecodeError:
        tags = []
    if isinstance(tags, list):
        text_tags = [str(tag) for tag in tags if isinstance(tag, str) and tag.strip()]
        repaired_tags = _repair_mojibake_string_list(text_tags)
        if repaired_tags != text_tags:
            changes.append(
                {
                    "field": "tags",
                    "before": json.dumps(text_tags, ensure_ascii=False),
                    "after": json.dumps(repaired_tags, ensure_ascii=False),
                    "value": repaired_tags,
                }
            )
    return changes


def preview_mojibake_repair(connection: sqlite3.Connection, *, sample_limit: int = 50) -> dict:
    rows = connection.execute(
        """
        SELECT id, title, original_title, summary, tags_json
        FROM conversations
        ORDER BY id ASC
        """
    ).fetchall()
    affected_ids: set[int] = set()
    affected_fields = 0
    samples: list[dict] = []
    for row in rows:
        changes = _mojibake_changes_for_row(row)
        if not changes:
            continue
        affected_ids.add(int(row["id"]))
        affected_fields += len(changes)
        for change in changes:
            if len(samples) >= sample_limit:
                continue
            samples.append(
                {
                    "conversation_id": int(row["id"]),
                    "field": change["field"],
                    "before": change["before"],
                    "after": change["after"],
                }
            )
    return {
        "scanned_conversations": len(rows),
        "affected_conversations": len(affected_ids),
        "affected_fields": affected_fields,
        "samples": samples,
    }


def repair_mojibake_metadata(connection: sqlite3.Connection, *, limit: int = 500, dry_run: bool = True) -> dict:
    rows = connection.execute(
        """
        SELECT id, title, original_title, summary, tags_json
        FROM conversations
        ORDER BY id ASC
        """
    ).fetchall()
    changed_conversations = 0
    changed_fields = 0
    samples: list[dict] = []
    for row in rows:
        if changed_conversations >= limit:
            break
        changes = _mojibake_changes_for_row(row)
        if not changes:
            continue
        changed_conversations += 1
        changed_fields += len(changes)
        values = {change["field"]: change for change in changes}
        for change in changes:
            if len(samples) < 50:
                samples.append(
                    {
                        "conversation_id": int(row["id"]),
                        "field": change["field"],
                        "before": change["before"],
                        "after": change["after"],
                    }
                )
        if dry_run:
            continue
        fields: list[str] = []
        params: list[object] = []
        for field in ("title", "original_title", "summary"):
            change = values.get(field)
            if change:
                fields.append(f"{field} = ?")
                params.append(change["after"])
        tags_change = values.get("tags")
        if tags_change:
            fields.append("tags_json = ?")
            params.append(_json(_clean_string_list(tags_change["value"])))
        if not fields:
            continue
        fields.append("updated_at = CURRENT_TIMESTAMP")
        params.append(int(row["id"]))
        connection.execute(f"UPDATE conversations SET {', '.join(fields)} WHERE id = ?", params)
        title_change = values.get("title")
        if title_change:
            connection.execute(
                "UPDATE message_fts SET title = ? WHERE conversation_id = ?",
                (title_change["after"], int(row["id"])),
            )

    return {
        "dry_run": dry_run,
        "changed_conversations": changed_conversations,
        "changed_fields": changed_fields,
        "report": {
            "scanned_conversations": len(rows),
            "affected_conversations": changed_conversations,
            "affected_fields": changed_fields,
            "samples": samples,
        },
    }


def rebuild_embedding_index(connection: sqlite3.Connection, *, limit: int = 1000, force: bool = False) -> dict:
    provider = build_embedding_provider(get_embedding_settings_private(connection))
    provider.validate_config()
    rows = connection.execute(
        """
        SELECT conversations.id, conversations.title, conversations.platform, conversations.project,
            conversations.clean_content, conversations.raw_content, conversations.summary,
            conversations.tags_json, conversations.content_hash,
            conversation_analyses.generated_title, conversation_analyses.summary AS analysis_summary,
            conversation_analyses.topics_json, conversation_analyses.key_points_json,
            conversation_analyses.decisions_json, conversation_analyses.todo_items_json,
            conversation_analyses.reusable_knowledge_json, conversation_analyses.risk_notes_json,
            embedding_index.content_hash AS indexed_hash,
            embedding_index.model_name AS indexed_model
        FROM conversations
        LEFT JOIN conversation_analyses ON conversation_analyses.conversation_id = conversations.id
        LEFT JOIN embedding_index ON embedding_index.conversation_id = conversations.id
        ORDER BY COALESCE(conversations.updated_at, conversations.created_at, conversations.imported_at) DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    indexed = 0
    skipped = 0
    for row in rows:
        index_hash = _embedding_content_hash(row)
        if not force and row["indexed_hash"] == index_hash and row["indexed_model"] == provider.model:
            skipped += 1
            continue
        chunk_text = _embedding_text(row)
        vector = provider.embed(chunk_text)
        connection.execute(
            """
            INSERT INTO embedding_index(conversation_id, content_hash, chunk_text, vector_json, token_count, model_name, indexed_at)
            VALUES (?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
            ON CONFLICT(conversation_id) DO UPDATE SET
                content_hash = excluded.content_hash,
                chunk_text = excluded.chunk_text,
                vector_json = excluded.vector_json,
                token_count = excluded.token_count,
                model_name = excluded.model_name,
                indexed_at = CURRENT_TIMESTAMP
            """,
            (row["id"], index_hash, chunk_text[:12000], _json(vector), provider.estimate_tokens(chunk_text), provider.model),
        )
        indexed += 1
    status = embedding_index_status(connection)
    status.update({"indexed_now": indexed, "skipped_items": skipped})
    return status


def semantic_search(
    connection: sqlite3.Connection,
    *,
    query: str,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    limit: int = 50,
) -> list[dict]:
    provider = build_embedding_provider(get_embedding_settings_private(connection))
    provider.validate_config()
    query_vector = provider.embed(query)
    rows = _embedding_rows(connection, platform=platform, tag=tag, project=project, exclude_conversation_id=None, model_name=provider.model)
    results: list[dict] = []
    for row in rows:
        score = _cosine(query_vector, _vector_from_json(row["vector_json"]))
        if score <= 0:
            continue
        results.append(_semantic_result(row, score=score, snippet=_best_semantic_snippet(row["chunk_text"], query)))
    return sorted(results, key=lambda item: item["score"], reverse=True)[:limit]


def similar_conversations(connection: sqlite3.Connection, *, conversation_id: int, limit: int = 8) -> list[dict]:
    provider = build_embedding_provider(get_embedding_settings_private(connection))
    source = connection.execute(
        """
        SELECT embedding_index.vector_json, embedding_index.chunk_text
        FROM embedding_index
        WHERE conversation_id = ?
            AND model_name = ?
        """,
        (conversation_id, provider.model),
    ).fetchone()
    if source is None:
        row = connection.execute(
            """
            SELECT conversations.id, conversations.title, conversations.platform, conversations.project,
                conversations.clean_content, conversations.raw_content, conversations.summary,
                conversations.tags_json, conversations.content_hash,
                conversation_analyses.generated_title, conversation_analyses.summary AS analysis_summary,
                conversation_analyses.topics_json, conversation_analyses.key_points_json,
                conversation_analyses.decisions_json, conversation_analyses.todo_items_json,
                conversation_analyses.reusable_knowledge_json, conversation_analyses.risk_notes_json,
                NULL AS indexed_hash
            FROM conversations
            LEFT JOIN conversation_analyses ON conversation_analyses.conversation_id = conversations.id
            WHERE conversations.id = ?
            """,
            (conversation_id,),
        ).fetchone()
        if row is None:
            return []
        chunk_text = _embedding_text(row)
        provider.validate_config()
        source_vector = provider.embed(chunk_text)
    else:
        chunk_text = source["chunk_text"]
        source_vector = _vector_from_json(source["vector_json"])
    rows = _embedding_rows(connection, exclude_conversation_id=conversation_id, model_name=provider.model)
    results: list[dict] = []
    for row in rows:
        score = _cosine(source_vector, _vector_from_json(row["vector_json"]))
        if score <= 0:
            continue
        reason = _similar_reason(chunk_text, row["chunk_text"])
        results.append(_semantic_result(row, score=score, snippet=reason))
    return sorted(results, key=lambda item: item["score"], reverse=True)[:limit]


_CONVERSATION_ACTIVITY_SQL = "COALESCE(created_at, updated_at, imported_at)"


def dashboard_summary(connection: sqlite3.Connection, platform: str | None = None) -> sqlite3.Row:
    where_sql = "WHERE platform = ?" if platform else ""
    params = (platform,) if platform else ()
    return connection.execute(
        f"""
        SELECT
            COUNT(*) AS total_conversations,
            COALESCE(SUM(message_count), 0) AS total_messages,
            COALESCE(SUM(user_message_count), 0) AS user_messages,
            COALESCE(SUM(assistant_message_count), 0) AS assistant_messages,
            COUNT(DISTINCT platform) AS platform_count,
            MIN({_CONVERSATION_ACTIVITY_SQL}) AS earliest_conversation_at,
            MAX(COALESCE(updated_at, created_at, imported_at)) AS latest_conversation_at,
            MAX(imported_at) AS latest_imported_at,
            SUM(CASE WHEN date({_CONVERSATION_ACTIVITY_SQL}) >= date('now', '-6 days') THEN 1 ELSE 0 END) AS conversations_this_week,
            SUM(CASE WHEN strftime('%Y-%m', {_CONVERSATION_ACTIVITY_SQL}) = strftime('%Y-%m', 'now') THEN 1 ELSE 0 END) AS conversations_this_month
        FROM conversations
        {where_sql}
        """ ,
        params,
    ).fetchone()


def platform_statistics(connection: sqlite3.Connection, platform: str | None = None) -> list[sqlite3.Row]:
    where_sql = "WHERE platform = ?" if platform else ""
    params = (platform,) if platform else ()
    return list(
        connection.execute(
            f"""
            SELECT
                platform,
                COUNT(*) AS conversation_count,
                COALESCE(SUM(message_count), 0) AS message_count,
                COALESCE(SUM(user_message_count), 0) AS user_message_count,
                COALESCE(SUM(assistant_message_count), 0) AS assistant_message_count,
                MAX(COALESCE(updated_at, created_at, imported_at)) AS last_used_at
            FROM conversations
            {where_sql}
            GROUP BY platform
            ORDER BY conversation_count DESC, message_count DESC, platform ASC
            """,
            params,
        )
    )


KNOWN_SOURCE_KINDS = ("chatgpt", "gemini", "deepseek", "claude", "codex", "claude_code", "antigravity", "grok")


def source_sync_status(connection: sqlite3.Connection) -> list[dict]:
    """每个来源的同步状态:最近一次成功/部分成功导入任务 + 对话统计。"""
    task_rows = connection.execute(
        """
        SELECT t.kind, t.status, t.updated_at, t.imported_items, t.skipped_items
        FROM import_tasks t
        JOIN (
            SELECT kind, MAX(id) AS max_id
            FROM import_tasks
            WHERE status IN ('success', 'partial')
            GROUP BY kind
        ) latest ON latest.max_id = t.id
        """
    ).fetchall()
    conversation_rows = connection.execute(
        """
        SELECT source_kind, COUNT(*) AS conversation_count, MAX(imported_at) AS last_imported_at
        FROM conversations
        GROUP BY source_kind
        """
    ).fetchall()

    tasks = {row["kind"]: row for row in task_rows}
    conversations = {row["source_kind"]: row for row in conversation_rows}
    kinds = list(KNOWN_SOURCE_KINDS) + sorted(
        (set(tasks) | set(conversations)) - set(KNOWN_SOURCE_KINDS)
    )

    now = datetime.now(UTC)
    results: list[dict] = []
    for kind in kinds:
        task = tasks.get(kind)
        conversation = conversations.get(kind)
        last_sync_at = task["updated_at"] if task else None
        days_since_sync = None
        if last_sync_at:
            try:
                synced = datetime.strptime(str(last_sync_at), "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
                days_since_sync = max(0, (now - synced).days)
            except ValueError:
                days_since_sync = None
        results.append(
            {
                "kind": kind,
                "last_sync_at": last_sync_at,
                "last_sync_status": task["status"] if task else None,
                "last_imported_items": task["imported_items"] if task else 0,
                "last_skipped_items": task["skipped_items"] if task else 0,
                "conversation_count": conversation["conversation_count"] if conversation else 0,
                "last_imported_at": conversation["last_imported_at"] if conversation else None,
                "days_since_sync": days_since_sync,
            }
        )
    return results


def time_trend_statistics(
    connection: sqlite3.Connection,
    *,
    bucket: str,
    platform: str | None = None,
) -> list[sqlite3.Row]:
    if bucket == "12m":
        first_period_sql = "strftime('%Y-%m', date('now', 'start of month', '-11 months'))"
        next_period_sql = "strftime('%Y-%m', date(period || '-01', '+1 month'))"
        last_period_sql = "strftime('%Y-%m', 'now')"
        period_sql = f"strftime('%Y-%m', {_CONVERSATION_ACTIVITY_SQL})"
        range_sql = "date('now', 'start of month', '-11 months')"
    elif bucket == "30d":
        first_period_sql = "date('now', '-29 days')"
        next_period_sql = "date(period, '+1 day')"
        last_period_sql = "date('now')"
        range_sql = "date('now', '-29 days')"
        period_sql = f"date({_CONVERSATION_ACTIVITY_SQL})"
    else:
        first_period_sql = "date('now', '-6 days')"
        next_period_sql = "date(period, '+1 day')"
        last_period_sql = "date('now')"
        range_sql = "date('now', '-6 days')"
        period_sql = f"date({_CONVERSATION_ACTIVITY_SQL})"
    platform_sql = " AND platform = ?" if platform else ""
    params = (platform,) if platform else ()
    return list(
        connection.execute(
            f"""
            WITH RECURSIVE periods(period) AS (
                SELECT {first_period_sql}
                UNION ALL
                SELECT {next_period_sql}
                FROM periods
                WHERE period < {last_period_sql}
            ),
            totals AS (
                SELECT
                    {period_sql} AS period,
                    COUNT(*) AS conversation_count,
                    COALESCE(SUM(user_message_count), 0) AS user_message_count,
                    COALESCE(SUM(assistant_message_count), 0) AS assistant_message_count
                FROM conversations
                WHERE date({_CONVERSATION_ACTIVITY_SQL}) >= {range_sql}{platform_sql}
                GROUP BY period
            )
            SELECT
                periods.period,
                COALESCE(totals.conversation_count, 0) AS conversation_count,
                COALESCE(totals.user_message_count, 0) AS user_message_count,
                COALESCE(totals.assistant_message_count, 0) AS assistant_message_count
            FROM periods
            LEFT JOIN totals ON totals.period = periods.period
            ORDER BY periods.period ASC
            """,
            params,
        )
    )


def tag_statistics(connection: sqlite3.Connection) -> list[dict]:
    rows = connection.execute(
        """
        SELECT id, tags_json, COALESCE(updated_at, created_at, imported_at) AS activity_at
        FROM conversations
        """
    ).fetchall()
    stats: dict[str, dict] = {}
    for row in rows:
        try:
            tags = json.loads(row["tags_json"] or "[]")
        except json.JSONDecodeError:
            tags = []
        if not isinstance(tags, list):
            continue
        for tag in tags:
            if not isinstance(tag, str) or not tag:
                continue
            item = stats.setdefault(tag, {"tag": tag, "conversation_count": 0, "last_seen_at": None, "monthly_counts": {}})
            item["conversation_count"] += 1
            activity_at = row["activity_at"]
            if activity_at and (item["last_seen_at"] is None or activity_at > item["last_seen_at"]):
                item["last_seen_at"] = activity_at
            month = _month_key(activity_at)
            if month:
                item["monthly_counts"][month] = item["monthly_counts"].get(month, 0) + 1
    return sorted(stats.values(), key=lambda item: (-item["conversation_count"], item["tag"]))


def create_project(connection: sqlite3.Connection, *, name: str, summary: str = "", status: str = "active") -> sqlite3.Row:
    connection.execute(
        """
        INSERT INTO projects(name, summary, status)
        VALUES (?, ?, ?)
        ON CONFLICT(name) DO UPDATE SET summary = excluded.summary, status = excluded.status, updated_at = CURRENT_TIMESTAMP
        """,
        (name, summary, status),
    )
    row = connection.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
    if row is None:
        raise RuntimeError("project was not created")
    return row


def assign_conversation_project(connection: sqlite3.Connection, *, conversation_id: int, project: str) -> bool:
    cursor = connection.execute(
        "UPDATE conversations SET project = ? WHERE id = ?",
        (project, conversation_id),
    )
    if cursor.rowcount and project:
        create_project(connection, name=project)
    return bool(cursor.rowcount)


def update_conversation_fields(
    connection: sqlite3.Connection,
    *,
    conversation_id: int,
    title: str | None = None,
    summary: str | None = None,
    tags: list[str] | None = None,
    project: str | None = None,
    starred: bool | None = None,
) -> bool:
    fields: list[str] = []
    params: list[object] = []
    if starred is not None:
        fields.append("starred = ?")
        params.append(1 if starred else 0)
    if title is not None:
        clean_title = title.strip()
        if clean_title:
            fields.append("title = ?")
            params.append(clean_title)
    if summary is not None:
        fields.append("summary = ?")
        params.append(summary.strip())
    if tags is not None:
        fields.append("tags_json = ?")
        params.append(_json(_clean_string_list(tags)))
    if project is not None:
        project = project.strip()
        fields.append("project = ?")
        params.append(project)
    if not fields:
        return get_conversation(connection, conversation_id) is not None
    # 仅切换收藏不属于内容变化,不 bump updated_at,避免"最近活动"排序被打乱。
    content_changed = any(value is not None for value in (title, summary, tags, project))
    if content_changed:
        fields.append("updated_at = CURRENT_TIMESTAMP")
    params.append(conversation_id)
    cursor = connection.execute(
        f"UPDATE conversations SET {', '.join(fields)} WHERE id = ?",
        params,
    )
    if cursor.rowcount and project:
        create_project(connection, name=project)
    if cursor.rowcount and title is not None and title.strip():
        connection.execute(
            "UPDATE message_fts SET title = ? WHERE conversation_id = ?",
            (title.strip(), conversation_id),
        )
    return bool(cursor.rowcount)


def list_project_summaries(connection: sqlite3.Connection) -> list[dict]:
    project_rows = connection.execute("SELECT * FROM projects ORDER BY updated_at DESC, name ASC").fetchall()
    explicit_names = {row["name"] for row in project_rows}
    implicit_rows = connection.execute(
        """
        SELECT DISTINCT project AS name
        FROM conversations
        WHERE project <> ''
        ORDER BY project ASC
        """
    ).fetchall()
    names = [row["name"] for row in project_rows] + [row["name"] for row in implicit_rows if row["name"] not in explicit_names]
    projects = []
    for name in names:
        meta = next((row for row in project_rows if row["name"] == name), None)
        conversations = connection.execute(
            """
            SELECT platform, created_at, updated_at, imported_at, tags_json
            FROM conversations
            WHERE project = ?
            """,
            (name,),
        ).fetchall()
        projects.append(_project_summary_from_rows(name, meta, conversations))
    return projects


def get_project_detail(connection: sqlite3.Connection, *, name: str) -> dict | None:
    meta = connection.execute("SELECT * FROM projects WHERE name = ?", (name,)).fetchone()
    conversations = connection.execute(
        """
        SELECT id, source_kind, platform, source_type, title, original_title,
            created_at, updated_at, imported_at, message_count, user_message_count,
            assistant_message_count, tags_json, project, summary, analysis_status,
            analysis_error, import_status, import_error
        FROM conversations
        WHERE project = ?
        ORDER BY COALESCE(updated_at, created_at, imported_at) DESC, id DESC
        """,
        (name,),
    ).fetchall()
    if meta is None and not conversations:
        return None
    summary = _project_summary_from_rows(name, meta, conversations)
    summary["conversations"] = conversations
    analyses = connection.execute(
        """
        SELECT conversation_analyses.*
        FROM conversation_analyses
        JOIN conversations ON conversations.id = conversation_analyses.conversation_id
        WHERE conversations.project = ?
        ORDER BY conversation_analyses.updated_at DESC
        """,
        (name,),
    ).fetchall()
    summary["analyses"] = analyses
    return summary


def enqueue_analysis_jobs(
    connection: sqlite3.Connection,
    *,
    conversation_ids: list[int],
    model_name: str = "",
    prompt_version: str = "conversation_analysis_v1",
) -> tuple[int, int]:
    created = 0
    skipped = 0
    for conversation_id in sorted(set(conversation_ids)):
        exists = connection.execute("SELECT id FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        if exists is None:
            skipped += 1
            continue
        pending = connection.execute(
            """
            SELECT id FROM analysis_jobs
            WHERE conversation_id = ? AND status IN ('pending', 'analyzing')
            """,
            (conversation_id,),
        ).fetchone()
        if pending is not None:
            skipped += 1
            continue
        connection.execute(
            """
            INSERT INTO analysis_jobs(conversation_id, status, model_name, prompt_version)
            VALUES (?, 'pending', ?, ?)
            """,
            (conversation_id, model_name, prompt_version),
        )
        connection.execute("UPDATE conversations SET analysis_status = 'pending', analysis_error = NULL WHERE id = ?", (conversation_id,))
        created += 1
    return created, skipped


def list_analysis_jobs(connection: sqlite3.Connection, *, status: str | None = None, limit: int = 100) -> list[sqlite3.Row]:
    params: list[object] = []
    where = ""
    if status:
        where = "WHERE analysis_jobs.status = ?"
        params.append(status)
    params.append(limit)
    return list(
        connection.execute(
            f"""
            SELECT analysis_jobs.*, conversations.title, conversations.platform
            FROM analysis_jobs
            JOIN conversations ON conversations.id = analysis_jobs.conversation_id
            {where}
            ORDER BY
                CASE analysis_jobs.status
                    WHEN 'analyzing' THEN 0
                    WHEN 'pending' THEN 1
                    WHEN 'failed' THEN 2
                    ELSE 3
                END,
                analysis_jobs.updated_at DESC
            LIMIT ?
            """,
            params,
        )
    )


def analysis_queue_summary(connection: sqlite3.Connection) -> dict:
    rows = connection.execute(
        """
        SELECT status, COUNT(*) AS count
        FROM analysis_jobs
        GROUP BY status
        """
    ).fetchall()
    summary = {status: 0 for status in ("pending", "analyzing", "completed", "failed", "skipped", "paused")}
    for row in rows:
        summary[str(row["status"])] = int(row["count"] or 0)
    summary["total"] = sum(summary.values())
    return summary


def list_next_analysis_jobs(connection: sqlite3.Connection, *, status: str = "pending", limit: int = 5) -> list[sqlite3.Row]:
    return list_analysis_jobs(connection, status=status, limit=limit)


def bulk_update_analysis_job_status(
    connection: sqlite3.Connection,
    *,
    from_status: str,
    to_status: str,
    limit: int = 500,
    error_message: str | None = None,
) -> int:
    rows = connection.execute(
        """
        SELECT id
        FROM analysis_jobs
        WHERE status = ?
        ORDER BY updated_at ASC, id ASC
        LIMIT ?
        """,
        (from_status, limit),
    ).fetchall()
    changed = 0
    for row in rows:
        if update_analysis_job_status(connection, job_id=int(row["id"]), status=to_status, error_message=error_message):
            changed += 1
    return changed


def get_analysis_job(connection: sqlite3.Connection, *, job_id: int) -> sqlite3.Row | None:
    return connection.execute(
        """
        SELECT analysis_jobs.*, conversations.title, conversations.platform
        FROM analysis_jobs
        JOIN conversations ON conversations.id = analysis_jobs.conversation_id
        WHERE analysis_jobs.id = ?
        """,
        (job_id,),
    ).fetchone()


def get_analysis_for_conversation(connection: sqlite3.Connection, *, conversation_id: int) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM conversation_analyses WHERE conversation_id = ?",
        (conversation_id,),
    ).fetchone()


def save_conversation_analysis(
    connection: sqlite3.Connection,
    *,
    conversation_id: int,
    analysis: dict,
    model_name: str,
    prompt_version: str,
    token_usage: dict | None = None,
) -> sqlite3.Row:
    connection.execute(
        """
        INSERT INTO conversation_analyses(
            conversation_id, generated_title, summary, topics_json, tags_json,
            project_suggestion, intent, key_points_json, decisions_json, todo_items_json,
            reusable_knowledge_json, risk_notes_json, model_name, prompt_version,
            token_usage_json, output_json
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(conversation_id) DO UPDATE SET
            generated_title = excluded.generated_title,
            summary = excluded.summary,
            topics_json = excluded.topics_json,
            tags_json = excluded.tags_json,
            project_suggestion = excluded.project_suggestion,
            intent = excluded.intent,
            key_points_json = excluded.key_points_json,
            decisions_json = excluded.decisions_json,
            todo_items_json = excluded.todo_items_json,
            reusable_knowledge_json = excluded.reusable_knowledge_json,
            risk_notes_json = excluded.risk_notes_json,
            model_name = excluded.model_name,
            prompt_version = excluded.prompt_version,
            token_usage_json = excluded.token_usage_json,
            output_json = excluded.output_json,
            updated_at = CURRENT_TIMESTAMP
        """,
        (
            conversation_id,
            str(analysis.get("generated_title") or ""),
            str(analysis.get("summary") or ""),
            _json(_list_value(analysis.get("topics"))),
            _json(_list_value(analysis.get("tags"))),
            str(analysis.get("project_suggestion") or ""),
            str(analysis.get("intent") or ""),
            _json(_list_value(analysis.get("key_points"))),
            _json(_list_value(analysis.get("decisions"))),
            _json(_list_value(analysis.get("todo_items"))),
            _json(_list_value(analysis.get("reusable_knowledge"))),
            _json(_list_value(analysis.get("risk_notes"))),
            model_name,
            prompt_version,
            _json(token_usage or {}),
            _json(analysis),
        ),
    )
    connection.execute(
        """
        UPDATE conversations
        SET summary = COALESCE(NULLIF(?, ''), summary),
            analysis_status = 'completed',
            analysis_error = NULL,
            project = CASE WHEN project = '' THEN ? ELSE project END,
            tags_json = CASE WHEN ? <> '[]' THEN ? ELSE tags_json END
        WHERE id = ?
        """,
        (
            str(analysis.get("summary") or ""),
            str(analysis.get("project_suggestion") or ""),
            _json(_list_value(analysis.get("tags"))),
            _json(_list_value(analysis.get("tags"))),
            conversation_id,
        ),
    )
    row = get_analysis_for_conversation(connection, conversation_id=conversation_id)
    if row is None:
        raise RuntimeError("analysis was not saved")
    return row


def update_conversation_analysis_fields(
    connection: sqlite3.Connection,
    *,
    conversation_id: int,
    summary: str | None = None,
    tags: list[str] | None = None,
    project_suggestion: str | None = None,
    key_points: list[str] | None = None,
    decisions: list[str] | None = None,
    todo_items: list | None = None,
    reusable_knowledge: list[str] | None = None,
    risk_notes: list[str] | None = None,
) -> sqlite3.Row | None:
    row = get_analysis_for_conversation(connection, conversation_id=conversation_id)
    if row is None:
        return None
    values = {
        "summary": row["summary"],
        "tags": _json_list(row["tags_json"]),
        "project_suggestion": row["project_suggestion"],
        "key_points": _json_list(row["key_points_json"]),
        "decisions": _json_list(row["decisions_json"]),
        "todo_items": _json_list(row["todo_items_json"]),
        "reusable_knowledge": _json_list(row["reusable_knowledge_json"]),
        "risk_notes": _json_list(row["risk_notes_json"]),
    }
    updates = {
        "summary": summary.strip() if summary is not None else None,
        "tags": _clean_string_list(tags) if tags is not None else None,
        "project_suggestion": project_suggestion.strip() if project_suggestion is not None else None,
        "key_points": _clean_string_list(key_points) if key_points is not None else None,
        "decisions": _clean_string_list(decisions) if decisions is not None else None,
        "todo_items": todo_items if todo_items is not None else None,
        "reusable_knowledge": _clean_string_list(reusable_knowledge) if reusable_knowledge is not None else None,
        "risk_notes": _clean_string_list(risk_notes) if risk_notes is not None else None,
    }
    for key, value in updates.items():
        if value is not None:
            values[key] = value

    try:
        output_json = json.loads(row["output_json"] or "{}")
    except json.JSONDecodeError:
        output_json = {}
    if not isinstance(output_json, dict):
        output_json = {}
    output_json.update(values)

    connection.execute(
        """
        UPDATE conversation_analyses
        SET summary = ?,
            tags_json = ?,
            project_suggestion = ?,
            key_points_json = ?,
            decisions_json = ?,
            todo_items_json = ?,
            reusable_knowledge_json = ?,
            risk_notes_json = ?,
            output_json = ?,
            updated_at = CURRENT_TIMESTAMP
        WHERE conversation_id = ?
        """,
        (
            values["summary"],
            _json(values["tags"]),
            values["project_suggestion"],
            _json(values["key_points"]),
            _json(values["decisions"]),
            _json(values["todo_items"]),
            _json(values["reusable_knowledge"]),
            _json(values["risk_notes"]),
            _json(output_json),
            conversation_id,
        ),
    )
    if summary is not None or tags is not None or project_suggestion is not None:
        connection.execute(
            """
            UPDATE conversations
            SET summary = CASE WHEN ? IS NOT NULL THEN ? ELSE summary END,
                tags_json = CASE WHEN ? IS NOT NULL THEN ? ELSE tags_json END,
                project = CASE WHEN project = '' AND ? <> '' THEN ? ELSE project END,
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
            """,
            (
                values["summary"] if summary is not None else None,
                values["summary"],
                _json(values["tags"]) if tags is not None else None,
                _json(values["tags"]),
                values["project_suggestion"],
                values["project_suggestion"],
                conversation_id,
            ),
        )
        if values["project_suggestion"]:
            create_project(connection, name=values["project_suggestion"])
    return get_analysis_for_conversation(connection, conversation_id=conversation_id)


def update_todo_item(
    connection: sqlite3.Connection,
    *,
    todo_id: str,
    content: str | None = None,
    status: str | None = None,
) -> dict | None:
    parsed = _parse_todo_id(todo_id)
    if parsed is None:
        return None
    conversation_id, index = parsed
    row = get_analysis_for_conversation(connection, conversation_id=conversation_id)
    if row is None:
        return None
    todos = _json_list(row["todo_items_json"])
    if index < 0 or index >= len(todos):
        return None
    current_content, current_status = _content_status(todos[index])
    next_content = content.strip() if content is not None else current_content
    next_status = status.strip() if status is not None else current_status
    if next_status not in {"open", "doing", "done", "ignored"}:
        next_status = current_status or "open"
    todos[index] = {"content": next_content, "status": next_status or "open"}
    update_conversation_analysis_fields(connection, conversation_id=conversation_id, todo_items=todos)
    updated = list_todo_items(connection, limit=1000)
    return next((item for item in updated if item["id"] == todo_id), None)


def update_analysis_job_status(
    connection: sqlite3.Connection,
    *,
    job_id: int,
    status: str,
    error_message: str | None = None,
    token_usage: dict | None = None,
) -> bool:
    cursor = connection.execute(
        """
        UPDATE analysis_jobs
        SET status = ?, error_message = ?, token_usage_json = ?, updated_at = CURRENT_TIMESTAMP
        WHERE id = ?
        """,
        (status, error_message, _json(token_usage or {}), job_id),
    )
    row = connection.execute("SELECT conversation_id FROM analysis_jobs WHERE id = ?", (job_id,)).fetchone()
    if row is not None:
        connection.execute(
            "UPDATE conversations SET analysis_status = ?, analysis_error = ? WHERE id = ?",
            (status if status != "completed" else "completed", error_message, row["conversation_id"]),
        )
    return bool(cursor.rowcount)


def list_todo_items(
    connection: sqlite3.Connection,
    *,
    project: str | None = None,
    platform: str | None = None,
    status: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> list[dict]:
    rows = _analysis_projection_rows(connection, project=project, platform=platform)
    items: list[dict] = []
    needle = query.casefold().strip() if query else ""
    for row in rows:
        tags = _json_list(row["tags_json"])
        for index, raw_item in enumerate(_json_list(row["todo_items_json"])):
            content, item_status = _content_status(raw_item)
            if not content:
                continue
            item_status = item_status or "open"
            if status and item_status != status:
                continue
            if needle and needle not in content.casefold() and needle not in row["title"].casefold():
                continue
            items.append(
                {
                    "id": f"{row['conversation_id']}:todo:{index}",
                    "content": content,
                    "status": item_status,
                    "conversation_id": row["conversation_id"],
                    "conversation_title": row["title"],
                    "platform": row["platform"],
                    "project": row["project"],
                    "created_at": row["conversation_created_at"] or row["imported_at"],
                    "analysis_updated_at": row["analysis_updated_at"],
                    "tags": tags,
                }
            )
    return sorted(items, key=lambda item: item["analysis_updated_at"] or "", reverse=True)[:limit]


def list_knowledge_items(
    connection: sqlite3.Connection,
    *,
    project: str | None = None,
    platform: str | None = None,
    tag: str | None = None,
    query: str | None = None,
    limit: int = 200,
) -> list[dict]:
    rows = _analysis_projection_rows(connection, project=project, platform=platform)
    items: list[dict] = []
    needle = query.casefold().strip() if query else ""
    for row in rows:
        tags = _json_list(row["tags_json"])
        if tag and tag not in tags:
            continue
        for index, raw_item in enumerate(_json_list(row["reusable_knowledge_json"])):
            content = _text_item(raw_item)
            if not content:
                continue
            if needle and needle not in content.casefold() and needle not in row["title"].casefold():
                continue
            items.append(
                {
                    "id": f"{row['conversation_id']}:knowledge:{index}",
                    "content": content,
                    "conversation_id": row["conversation_id"],
                    "conversation_title": row["title"],
                    "platform": row["platform"],
                    "project": row["project"],
                    "created_at": row["conversation_created_at"] or row["imported_at"],
                    "analysis_updated_at": row["analysis_updated_at"],
                    "tags": tags,
                }
            )
    return sorted(items, key=lambda item: item["analysis_updated_at"] or "", reverse=True)[:limit]


def timeline_items(connection: sqlite3.Connection, *, grain: str = "day", limit: int = 90) -> list[dict]:
    rows = connection.execute(
        """
        SELECT conversations.id, conversations.title, conversations.platform, conversations.project,
            conversations.summary, conversations.tags_json, conversations.analysis_status,
            conversations.created_at, conversations.updated_at, conversations.imported_at,
            conversation_analyses.todo_items_json, conversation_analyses.reusable_knowledge_json,
            conversation_analyses.decisions_json
        FROM conversations
        LEFT JOIN conversation_analyses ON conversation_analyses.conversation_id = conversations.id
        ORDER BY COALESCE(conversations.created_at, conversations.imported_at) DESC, conversations.id DESC
        LIMIT ?
        """,
        (limit * 20,),
    ).fetchall()
    groups: dict[str, dict] = {}
    for row in rows:
        activity_at = row["created_at"] or row["imported_at"]
        period = _period_key(activity_at, grain=grain)
        if not period:
            continue
        tags = _json_list(row["tags_json"])
        group = groups.setdefault(
            period,
            {
                "period": period,
                "conversation_count": 0,
                "platforms": set(),
                "projects": set(),
                "tag_counts": {},
                "todo_count": 0,
                "knowledge_count": 0,
                "decision_count": 0,
                "conversations": [],
            },
        )
        group["conversation_count"] += 1
        if row["platform"]:
            group["platforms"].add(row["platform"])
        if row["project"]:
            group["projects"].add(row["project"])
        for tag in tags:
            group["tag_counts"][tag] = group["tag_counts"].get(tag, 0) + 1
        group["todo_count"] += len(_json_list(row["todo_items_json"]))
        group["knowledge_count"] += len(_json_list(row["reusable_knowledge_json"]))
        group["decision_count"] += len(_json_list(row["decisions_json"]))
        if len(group["conversations"]) < 10:
            group["conversations"].append(
                {
                    "id": row["id"],
                    "title": row["title"],
                    "platform": row["platform"],
                    "project": row["project"],
                    "summary": row["summary"],
                    "tags": tags,
                    "analysis_status": row["analysis_status"],
                    "created_at": row["created_at"] or row["imported_at"],
                    "updated_at": row["updated_at"],
                }
            )
    items = []
    for group in groups.values():
        tag_counts = group.pop("tag_counts")
        group["platforms"] = sorted(group["platforms"])
        group["projects"] = sorted(group["projects"])
        group["top_tags"] = [tag for tag, _count in sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:8]]
        items.append(group)
    return sorted(items, key=lambda item: item["period"], reverse=True)[:limit]


def generate_review_report(
    connection: sqlite3.Connection,
    *,
    report_type: str,
    period_start: str | None = None,
    period_end: str | None = None,
) -> sqlite3.Row:
    start, end = _report_period(report_type, period_start=period_start, period_end=period_end)
    rows = connection.execute(
        """
        SELECT conversations.id, conversations.title, conversations.platform, conversations.project,
            conversations.summary, conversations.tags_json, conversations.analysis_status,
            conversations.created_at, conversations.updated_at, conversations.imported_at,
            conversations.message_count, conversations.user_message_count, conversations.assistant_message_count,
            conversation_analyses.generated_title, conversation_analyses.topics_json,
            conversation_analyses.key_points_json, conversation_analyses.decisions_json,
            conversation_analyses.todo_items_json, conversation_analyses.reusable_knowledge_json,
            conversation_analyses.risk_notes_json
        FROM conversations
        LEFT JOIN conversation_analyses ON conversation_analyses.conversation_id = conversations.id
        WHERE date(COALESCE(conversations.created_at, conversations.imported_at)) BETWEEN date(?) AND date(?)
        ORDER BY COALESCE(conversations.created_at, conversations.imported_at) ASC, conversations.id ASC
        """,
        (start, end),
    ).fetchall()
    prev_start, prev_end = _previous_period(start, end)
    previous_rows = connection.execute(
        """
        SELECT platform, tags_json
        FROM conversations
        WHERE date(COALESCE(created_at, imported_at)) BETWEEN date(?) AND date(?)
        """,
        (prev_start, prev_end),
    ).fetchall()
    stats = _report_stats(rows, previous_rows=previous_rows, prev_start=prev_start, prev_end=prev_end)
    title = _report_title(report_type, start, end)
    markdown = _review_markdown(report_type=report_type, title=title, period_start=start, period_end=end, rows=rows, stats=stats)
    source_ids = [int(row["id"]) for row in rows]
    connection.execute(
        """
        INSERT INTO review_reports(report_type, period_start, period_end, title, markdown, source_conversation_ids_json, stats_json)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(report_type, period_start, period_end) DO UPDATE SET
            title = excluded.title,
            markdown = excluded.markdown,
            source_conversation_ids_json = excluded.source_conversation_ids_json,
            stats_json = excluded.stats_json,
            updated_at = CURRENT_TIMESTAMP
        """,
        (report_type, start, end, title, markdown, _json(source_ids), _json(stats)),
    )
    row = connection.execute(
        """
        SELECT * FROM review_reports
        WHERE report_type = ? AND period_start = ? AND period_end = ?
        """,
        (report_type, start, end),
    ).fetchone()
    if row is None:
        raise RuntimeError("review report was not saved")
    return row


def maybe_generate_weekly_report(connection: sqlite3.Connection) -> sqlite3.Row | None:
    """偏好开启「每周自动」且本周还没有周报时,生成一份(纯 SQL,启动时调用)。"""
    preferences = get_app_preferences(connection)
    if not preferences.get("auto_weekly_report"):
        return None
    start, end = _report_period("weekly", period_start=None, period_end=None)
    existing = connection.execute(
        "SELECT id FROM review_reports WHERE report_type = 'weekly' AND period_start = ? AND period_end = ?",
        (start, end),
    ).fetchone()
    if existing is not None:
        return None
    return generate_review_report(connection, report_type="weekly")


def list_review_reports(connection: sqlite3.Connection, *, report_type: str | None = None, limit: int = 50) -> list[sqlite3.Row]:
    params: list[object] = []
    where = ""
    if report_type:
        where = "WHERE report_type = ?"
        params.append(report_type)
    params.append(limit)
    return list(
        connection.execute(
            f"""
            SELECT * FROM review_reports
            {where}
            ORDER BY period_end DESC, updated_at DESC
            LIMIT ?
            """,
            params,
        )
    )


def get_review_report(connection: sqlite3.Connection, *, report_id: int) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM review_reports WHERE id = ?", (report_id,)).fetchone()


def conversation_markdown(connection: sqlite3.Connection, *, conversation_id: int) -> str | None:
    row = get_conversation(connection, conversation_id)
    if row is None:
        return None
    messages = list_messages(connection, conversation_id)
    analysis = get_analysis_for_conversation(connection, conversation_id=conversation_id)
    tags = _json_list(row["tags_json"])
    lines = [
        f"# {row['title']}",
        "",
        f"- 来源平台：{row['platform']}",
        f"- 来源类型：{row['source_type']}",
        f"- 创建时间：{row['created_at'] or '无'}",
        f"- 更新时间：{row['updated_at'] or '无'}",
        f"- 导入时间：{row['imported_at'] or '无'}",
        f"- 消息数：{row['message_count']}",
        f"- 项目：{row['project'] or '未归档'}",
        f"- 标签：{', '.join(tags) if tags else '无'}",
        f"- 内部引用：conversation:{conversation_id}",
        "",
    ]
    if analysis is not None:
        lines.extend(
            [
                "## AI 分析",
                f"- 生成标题：{analysis['generated_title'] or '无'}",
                f"- 意图：{analysis['intent'] or '无'}",
                f"- 项目建议：{analysis['project_suggestion'] or '无'}",
                "",
                analysis["summary"] or row["summary"] or "暂无摘要。",
                "",
                "### 关键点",
                *_plain_section_items(analysis["key_points_json"], empty="- 无"),
                "",
                "### 决策",
                *_plain_section_items(analysis["decisions_json"], empty="- 无"),
                "",
                "### 待办",
                *_plain_section_items(analysis["todo_items_json"], empty="- 无"),
                "",
                "### 可复用知识",
                *_plain_section_items(analysis["reusable_knowledge_json"], empty="- 无"),
                "",
                "### 风险提示",
                *_plain_section_items(analysis["risk_notes_json"], empty="- 无"),
                "",
            ]
        )
    elif row["summary"]:
        lines.extend(["## 摘要", row["summary"], ""])
    lines.append("## 原始对话")
    for message in messages:
        lines.extend(
            [
                "",
                f"### {message['ordinal']}. {message['role']}",
                "",
                str(message["content"] or ""),
            ]
        )
    return "\n".join(lines).strip() + "\n"


def todo_markdown(connection: sqlite3.Connection) -> str:
    items = list_todo_items(connection, limit=1000)
    lines = ["# 待办列表", ""]
    if not items:
        lines.append("- 暂无待办。")
    for item in items:
        lines.append(f"- [{item['status']}] {item['content']}（来源 [#{item['conversation_id']}] {item['conversation_title']}）")
    return "\n".join(lines).strip() + "\n"


def knowledge_markdown(connection: sqlite3.Connection) -> str:
    items = list_knowledge_items(connection, limit=1000)
    lines = ["# 知识沉淀", ""]
    if not items:
        lines.append("- 暂无知识沉淀。")
    for item in items:
        tag_text = ", ".join(item["tags"]) if item["tags"] else "无标签"
        lines.append(f"- {item['content']}（来源 [#{item['conversation_id']}] {item['conversation_title']}；标签：{tag_text}）")
    return "\n".join(lines).strip() + "\n"


def project_markdown(connection: sqlite3.Connection, *, name: str) -> str | None:
    detail = get_project_detail(connection, name=name)
    if detail is None:
        return None
    conversations = detail["conversations"]
    analyses = detail["analyses"]
    todos = list_todo_items(connection, project=name, limit=1000)
    knowledge = list_knowledge_items(connection, project=name, limit=1000)
    lines = [
        f"# 项目复盘：{detail['name']}",
        "",
        f"- 状态：{detail['status']}",
        f"- 摘要：{detail['summary'] or '暂无项目摘要。'}",
        f"- 对话数：{detail['conversation_count']}",
        f"- 平台：{', '.join(detail['platforms']) if detail['platforms'] else '无'}",
        f"- 起始时间：{detail['started_at'] or '无'}",
        f"- 最近更新：{detail['last_updated_at'] or '无'}",
        f"- 主要标签：{', '.join(detail['top_tags']) if detail['top_tags'] else '无'}",
        "",
        "## 相关对话",
        "",
    ]
    if not conversations:
        lines.append("- 暂无相关对话。")
    for row in conversations:
        tags = _json_list(row["tags_json"])
        lines.append(
            f"- [#{row['id']}] {row['title']}（{row['platform']}，{row['message_count']} 条消息，"
            f"标签：{', '.join(tags) if tags else '无'}，引用：conversation:{row['id']}）"
        )
    lines.extend(["", "## 项目摘要", ""])
    summaries = [row["summary"] for row in analyses if row["summary"]]
    if summaries:
        for summary in summaries[:20]:
            lines.append(f"- {summary}")
    else:
        lines.append("- 暂无 AI 摘要。")
    lines.extend(["", "## 关键决策", ""])
    decisions: list[tuple[int, str]] = []
    for row in analyses:
        for decision in _json_list(row["decisions_json"]):
            text = _text_item(decision)
            if text:
                decisions.append((row["conversation_id"], text))
    if decisions:
        for conversation_id, decision in decisions[:100]:
            lines.append(f"- {decision}（来源 conversation:{conversation_id}）")
    else:
        lines.append("- 暂无关键决策。")
    lines.extend(["", "## 待办", ""])
    if todos:
        for item in todos:
            lines.append(f"- [{item['status']}] {item['content']}（来源 conversation:{item['conversation_id']}）")
    else:
        lines.append("- 暂无待办。")
    lines.extend(["", "## 可复用知识", ""])
    if knowledge:
        for item in knowledge:
            tag_text = ", ".join(item["tags"]) if item["tags"] else "无标签"
            lines.append(f"- {item['content']}（来源 conversation:{item['conversation_id']}；标签：{tag_text}）")
    else:
        lines.append("- 暂无可复用知识。")
    return "\n".join(lines).strip() + "\n"


def list_prompt_versions(connection: sqlite3.Connection) -> list[sqlite3.Row]:
    return list(connection.execute("SELECT * FROM prompt_versions ORDER BY name ASC"))


def get_prompt_version(connection: sqlite3.Connection, *, name: str) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM prompt_versions WHERE name = ?", (name,)).fetchone()


def get_llm_settings_private(connection: sqlite3.Connection) -> dict:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'llm_provider'").fetchone()
    if row is None:
        return {
            "provider": "openai_compatible",
            "base_url": "",
            "model": "",
            "temperature": 0.2,
            "max_output_tokens": 1200,
            "timeout_seconds": 60,
            "api_key": "",
        }
    try:
        value = json.loads(row["value_json"] or "{}")
    except json.JSONDecodeError:
        value = {}
    return {
        "provider": value.get("provider") or "openai_compatible",
        "base_url": value.get("base_url") or "",
        "model": value.get("model") or "",
        "temperature": value.get("temperature", 0.2),
        "max_output_tokens": value.get("max_output_tokens", 1200),
        "timeout_seconds": value.get("timeout_seconds", 60),
        "api_key": value.get("api_key") or "",
    }


def get_llm_settings(connection: sqlite3.Connection) -> dict:
    value = get_llm_settings_private(connection)
    value["api_key_configured"] = bool(value.get("api_key"))
    value.pop("api_key", None)
    return value


def save_llm_settings(connection: sqlite3.Connection, *, value: dict, clear_api_key: bool = False) -> dict:
    current = get_llm_settings_private(connection)
    to_store = {**current, **value}
    to_store.pop("api_key_configured", None)
    to_store.pop("clear_api_key", None)
    if value.get("api_key") == "":
        to_store["api_key"] = current.get("api_key", "")
    if clear_api_key:
        to_store["api_key"] = ""
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('llm_provider', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(to_store),),
    )
    return get_llm_settings(connection)


def get_embedding_settings_private(connection: sqlite3.Connection) -> dict:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'embedding_provider'").fetchone()
    if row is None:
        return {
            "provider": "local_hashing",
            "base_url": "",
            "model": "local-hashing-v1",
            "timeout_seconds": 60,
            "dimensions": 0,
            "api_key": "",
        }
    try:
        value = json.loads(row["value_json"] or "{}")
    except json.JSONDecodeError:
        value = {}
    provider = value.get("provider") or "local_hashing"
    return {
        "provider": provider,
        "base_url": value.get("base_url") or "",
        "model": value.get("model") or ("local-hashing-v1" if provider == "local_hashing" else ""),
        "timeout_seconds": value.get("timeout_seconds", 60),
        "dimensions": value.get("dimensions", 0),
        "api_key": value.get("api_key") or "",
    }


def get_embedding_settings(connection: sqlite3.Connection) -> dict:
    value = get_embedding_settings_private(connection)
    value["api_key_configured"] = bool(value.get("api_key"))
    value.pop("api_key", None)
    return value


def save_embedding_settings(connection: sqlite3.Connection, *, value: dict, clear_api_key: bool = False) -> dict:
    current = get_embedding_settings_private(connection)
    to_store = {**current, **value}
    to_store.pop("api_key_configured", None)
    to_store.pop("clear_api_key", None)
    if to_store.get("provider") == "local_hashing":
        to_store["base_url"] = ""
        to_store["model"] = "local-hashing-v1"
        to_store["api_key"] = ""
        to_store["dimensions"] = 0
    elif value.get("api_key") == "":
        to_store["api_key"] = current.get("api_key", "")
    if clear_api_key:
        to_store["api_key"] = ""
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('embedding_provider', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(to_store),),
    )
    return get_embedding_settings(connection)


def get_app_preferences(connection: sqlite3.Connection) -> dict:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'app_preferences'").fetchone()
    if row is None:
        value = {}
    else:
        try:
            value = json.loads(row["value_json"] or "{}")
        except json.JSONDecodeError:
            value = {}
    return {
        "analysis_concurrency": max(1, min(int(value.get("analysis_concurrency", 1) or 1), 10)),
        "backup_reminder_enabled": bool(value.get("backup_reminder_enabled", True)),
        "auto_weekly_report": bool(value.get("auto_weekly_report", False)),
        "auto_backup_enabled": bool(value.get("auto_backup_enabled", False)),
        "backup_dir": str(value.get("backup_dir", "") or ""),
    }


def save_app_preferences(connection: sqlite3.Connection, *, value: dict) -> dict:
    current = get_app_preferences(connection)
    analysis_concurrency = int(value.get("analysis_concurrency", current["analysis_concurrency"]) or 1)
    to_store = {
        "analysis_concurrency": max(1, min(analysis_concurrency, 10)),
        "backup_reminder_enabled": bool(value.get("backup_reminder_enabled", current["backup_reminder_enabled"])),
        "auto_weekly_report": bool(value.get("auto_weekly_report", current["auto_weekly_report"])),
        "auto_backup_enabled": bool(value.get("auto_backup_enabled", current["auto_backup_enabled"])),
        "backup_dir": str(value.get("backup_dir", current["backup_dir"]) or "").strip(),
    }
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('app_preferences', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(to_store),),
    )
    return to_store


# --- 浏览器扩展(Phase 4):token 配对 + 同步任务 + 增量游标 ---

def get_extension_token(connection: sqlite3.Connection) -> str | None:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'extension_token'").fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row["value_json"] or "{}")
    except json.JSONDecodeError:
        return None
    token = str(value.get("token") or "")
    return token or None


def set_extension_token(connection: sqlite3.Connection, token: str) -> None:
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('extension_token', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json({"token": token}),),
    )


def get_extension_cursors(connection: sqlite3.Connection) -> dict[str, str]:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'extension_cursors'").fetchone()
    if row is None:
        return {}
    try:
        value = json.loads(row["value_json"] or "{}")
    except json.JSONDecodeError:
        return {}
    return {str(key): str(item) for key, item in value.items()} if isinstance(value, dict) else {}


def set_extension_cursor(connection: sqlite3.Connection, *, platform: str, cursor: str) -> None:
    cursors = get_extension_cursors(connection)
    cursors[platform] = cursor
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('extension_cursors', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(cursors),),
    )


def get_extension_runtime(connection: sqlite3.Connection) -> dict:
    """扩展运行时状态(最近心跳时间、版本),用于"是否已安装"检测。"""
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'extension_runtime'").fetchone()
    if row is None:
        return {}
    try:
        value = json.loads(row["value_json"] or "{}")
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def record_extension_heartbeat(connection: sqlite3.Connection, *, version: str) -> None:
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('extension_runtime', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json({"last_seen_at": datetime.now(UTC).isoformat(timespec="seconds"), "version": version}),),
    )


def touch_extension_last_seen(connection: sqlite3.Connection) -> None:
    """内容脚本轮询任务本身就证明扩展活着:顺带刷新 last_seen,比只靠定时心跳可靠。"""
    runtime = get_extension_runtime(connection)
    runtime["last_seen_at"] = datetime.now(UTC).isoformat(timespec="seconds")
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('extension_runtime', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(runtime),),
    )


def expire_stale_extension_requests(connection: sqlite3.Connection, *, max_age_minutes: int = 30) -> int:
    """把超时未完成的任务标记失败,避免"一直拉取中/执行中"卡死后续登记。"""
    cursor = connection.execute(
        """
        UPDATE extension_sync_requests
        SET status = 'failed',
            error_message = COALESCE(error_message, '超时未完成,已自动标记失败(浏览器可能未打开或扩展未安装)'),
            updated_at = CURRENT_TIMESTAMP
        WHERE status IN ('pending', 'running')
            AND updated_at < datetime('now', ?)
        """,
        (f"-{max_age_minutes} minutes",),
    )
    return cursor.rowcount


def create_extension_sync_request(connection: sqlite3.Connection, *, platform: str) -> sqlite3.Row:
    """登记同步任务;同平台已有 pending/running 的直接复用,避免重复排队。"""
    expire_stale_extension_requests(connection)
    existing = connection.execute(
        "SELECT * FROM extension_sync_requests WHERE platform = ? AND status IN ('pending', 'running') ORDER BY id LIMIT 1",
        (platform,),
    ).fetchone()
    if existing is not None:
        return existing
    cursor = get_extension_cursors(connection).get(platform)
    connection.execute(
        "INSERT INTO extension_sync_requests(platform, status, cursor_before) VALUES (?, 'pending', ?)",
        (platform, cursor),
    )
    row = connection.execute(
        "SELECT * FROM extension_sync_requests WHERE platform = ? AND status = 'pending' ORDER BY id DESC LIMIT 1",
        (platform,),
    ).fetchone()
    if row is None:
        raise RuntimeError("extension sync request was not created")
    return row


def next_pending_extension_request(connection: sqlite3.Connection, *, platform: str) -> sqlite3.Row | None:
    return connection.execute(
        "SELECT * FROM extension_sync_requests WHERE platform = ? AND status IN ('pending', 'running') ORDER BY id LIMIT 1",
        (platform,),
    ).fetchone()


def get_extension_sync_request(connection: sqlite3.Connection, request_id: int) -> sqlite3.Row | None:
    return connection.execute("SELECT * FROM extension_sync_requests WHERE id = ?", (request_id,)).fetchone()


def update_extension_sync_request(
    connection: sqlite3.Connection,
    request_id: int,
    *,
    status: str | None = None,
    cursor_after: str | None = None,
    add_imported: int = 0,
    add_skipped: int = 0,
    error_message: str | None = None,
) -> None:
    sets = ["updated_at = CURRENT_TIMESTAMP"]
    params: list[object] = []
    if status is not None:
        sets.append("status = ?")
        params.append(status)
    if cursor_after is not None:
        sets.append("cursor_after = ?")
        params.append(cursor_after)
    if add_imported:
        sets.append("imported_items = imported_items + ?")
        params.append(add_imported)
    if add_skipped:
        sets.append("skipped_items = skipped_items + ?")
        params.append(add_skipped)
    if error_message is not None:
        sets.append("error_message = ?")
        params.append(error_message)
    params.append(request_id)
    connection.execute(f"UPDATE extension_sync_requests SET {', '.join(sets)} WHERE id = ?", params)


def list_extension_sync_requests(connection: sqlite3.Connection, *, limit: int = 10) -> list[sqlite3.Row]:
    return list(
        connection.execute(
            "SELECT * FROM extension_sync_requests ORDER BY id DESC LIMIT ?",
            (limit,),
        )
    )


def get_tag_rules(connection: sqlite3.Connection) -> list[dict]:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'tag_rules'").fetchone()
    if row is None:
        return load_default_tag_rules()
    try:
        value = json.loads(row["value_json"] or "[]")
    except json.JSONDecodeError:
        value = []
    return clean_tag_rules(value) or load_default_tag_rules()


def save_tag_rules(connection: sqlite3.Connection, *, rules: list[dict]) -> list[dict]:
    cleaned = clean_tag_rules(rules)
    if not cleaned:
        cleaned = load_default_tag_rules()
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('tag_rules', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(cleaned),),
    )
    return cleaned


def get_project_rules(connection: sqlite3.Connection) -> list[dict]:
    row = connection.execute("SELECT value_json FROM app_settings WHERE key = 'project_rules'").fetchone()
    if row is None:
        return []
    try:
        value = json.loads(row["value_json"] or "[]")
    except json.JSONDecodeError:
        value = []
    return clean_project_rules(value)


def save_project_rules(connection: sqlite3.Connection, *, rules: list[dict]) -> list[dict]:
    cleaned = clean_project_rules(rules)
    connection.execute(
        """
        INSERT INTO app_settings(key, value_json, updated_at)
        VALUES ('project_rules', ?, CURRENT_TIMESTAMP)
        ON CONFLICT(key) DO UPDATE SET value_json = excluded.value_json, updated_at = CURRENT_TIMESTAMP
        """,
        (_json(cleaned),),
    )
    return cleaned


def apply_conversation_rules(
    connection: sqlite3.Connection,
    *,
    limit: int = 5000,
    overwrite_tags: bool = False,
    overwrite_project: bool = False,
) -> dict:
    tag_rules = get_tag_rules(connection)
    project_rules = get_project_rules(connection)
    rows = connection.execute(
        """
        SELECT id, title, clean_content, summary, project, tags_json
        FROM conversations
        ORDER BY id ASC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    updated_conversations = 0
    updated_tags = 0
    updated_projects = 0
    for row in rows:
        text = " ".join([row["title"] or "", row["clean_content"] or "", row["summary"] or "", row["project"] or ""])
        current_tags = _json_list(row["tags_json"])
        rule_tags = apply_tag_rules(text, tag_rules)
        if rule_tags == ["其他"] and current_tags and not overwrite_tags:
            rule_tags = []
        next_tags = rule_tags if overwrite_tags else sorted(set([*current_tags, *rule_tags]))
        next_project = row["project"] or ""
        rule_project = apply_project_rules(text, project_rules)
        if rule_project and (overwrite_project or not next_project):
            next_project = rule_project

        fields: list[str] = []
        params: list[object] = []
        if next_tags != current_tags:
            fields.append("tags_json = ?")
            params.append(_json(_clean_string_list(next_tags)))
            updated_tags += 1
        if next_project != (row["project"] or ""):
            fields.append("project = ?")
            params.append(next_project)
            updated_projects += 1
        if not fields:
            continue
        fields.append("updated_at = CURRENT_TIMESTAMP")
        params.append(int(row["id"]))
        connection.execute(f"UPDATE conversations SET {', '.join(fields)} WHERE id = ?", params)
        if next_project:
            create_project(connection, name=next_project)
        updated_conversations += 1
    return {
        "scanned_conversations": len(rows),
        "updated_conversations": updated_conversations,
        "updated_tags": updated_tags,
        "updated_projects": updated_projects,
    }


def _project_summary_from_rows(name: str, meta: sqlite3.Row | None, rows: list[sqlite3.Row]) -> dict:
    platforms = sorted({row["platform"] for row in rows if row["platform"]})
    created_values = [row["created_at"] or row["imported_at"] for row in rows if row["created_at"] or row["imported_at"]]
    updated_values = [row["updated_at"] or row["created_at"] or row["imported_at"] for row in rows if row["updated_at"] or row["created_at"] or row["imported_at"]]
    tag_counts: dict[str, int] = {}
    for row in rows:
        try:
            tags = json.loads(row["tags_json"] or "[]")
        except json.JSONDecodeError:
            tags = []
        if isinstance(tags, list):
            for tag in tags:
                if isinstance(tag, str):
                    tag_counts[tag] = tag_counts.get(tag, 0) + 1
    top_tags = [tag for tag, _count in sorted(tag_counts.items(), key=lambda item: (-item[1], item[0]))[:8]]
    return {
        "name": name,
        "summary": meta["summary"] if meta is not None else "",
        "status": meta["status"] if meta is not None else "active",
        "conversation_count": len(rows),
        "platforms": platforms,
        "started_at": min(created_values) if created_values else None,
        "last_updated_at": max(updated_values) if updated_values else (meta["updated_at"] if meta is not None else None),
        "top_tags": top_tags,
    }


def _analysis_projection_rows(
    connection: sqlite3.Connection,
    *,
    project: str | None = None,
    platform: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[object] = []
    if project:
        clauses.append("conversations.project = ?")
        params.append(project)
    if platform:
        clauses.append("conversations.platform = ?")
        params.append(platform)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        connection.execute(
            f"""
            SELECT conversation_analyses.conversation_id,
                conversation_analyses.todo_items_json,
                conversation_analyses.reusable_knowledge_json,
                conversation_analyses.updated_at AS analysis_updated_at,
                conversations.title,
                conversations.platform,
                conversations.project,
                conversations.tags_json,
                conversations.created_at AS conversation_created_at,
                conversations.imported_at
            FROM conversation_analyses
            JOIN conversations ON conversations.id = conversation_analyses.conversation_id
            {where}
            ORDER BY conversation_analyses.updated_at DESC
            """,
            params,
        )
    )


def _embedding_rows(
    connection: sqlite3.Connection,
    *,
    platform: str | None = None,
    tag: str | None = None,
    project: str | None = None,
    exclude_conversation_id: int | None = None,
    model_name: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[object] = []
    if platform:
        clauses.append("conversations.platform = ?")
        params.append(platform)
    if tag:
        clauses.append("conversations.tags_json LIKE ?")
        params.append(f'%"{tag}"%')
    if project:
        clauses.append("conversations.project = ?")
        params.append(project)
    if exclude_conversation_id is not None:
        clauses.append("conversations.id <> ?")
        params.append(exclude_conversation_id)
    if model_name:
        clauses.append("embedding_index.model_name = ?")
        params.append(model_name)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        connection.execute(
            f"""
            SELECT embedding_index.conversation_id, embedding_index.chunk_text, embedding_index.vector_json,
                conversations.title, conversations.platform, conversations.project,
                conversations.created_at, conversations.updated_at, conversations.imported_at,
                conversations.tags_json, conversations.analysis_status, conversations.summary
            FROM embedding_index
            JOIN conversations ON conversations.id = embedding_index.conversation_id
            {where}
            """,
            params,
        )
    )


def _embedding_text(row) -> str:
    parts = [
        str(row["title"] or ""),
        str(row["generated_title"] or ""),
        str(row["summary"] or ""),
        str(row["analysis_summary"] or ""),
        str(row["project"] or ""),
        " ".join(_json_list(row["tags_json"])),
        str(row["clean_content"] or row["raw_content"] or ""),
        " ".join(_json_list(row["topics_json"])),
        " ".join(_json_list(row["key_points_json"])),
        " ".join(_json_list(row["decisions_json"])),
        " ".join(_text_item(item) for item in _json_list(row["todo_items_json"])),
        " ".join(_text_item(item) for item in _json_list(row["reusable_knowledge_json"])),
        " ".join(_text_item(item) for item in _json_list(row["risk_notes_json"])),
    ]
    return "\n".join(part for part in parts if part).strip()


def _embedding_content_hash(row) -> str:
    digest = hashlib.sha256(_embedding_text(row).encode("utf-8", errors="ignore")).hexdigest()
    return f"{row['content_hash']}:{digest}"


def _vector_from_json(value: str) -> dict[str, float] | list[float]:
    try:
        parsed = json.loads(value or "{}")
    except json.JSONDecodeError:
        return {}
    if isinstance(parsed, list):
        return [float(raw) for raw in parsed if isinstance(raw, (int, float))]
    if not isinstance(parsed, dict):
        return {}
    return {str(key): float(raw) for key, raw in parsed.items() if isinstance(raw, (int, float))}


def _cosine(left: dict[str, float] | list[float], right: dict[str, float] | list[float]) -> float:
    if not left or not right:
        return 0.0
    if isinstance(left, list) and isinstance(right, list):
        size = min(len(left), len(right))
        if size == 0:
            return 0.0
        numerator = sum(left[index] * right[index] for index in range(size))
        left_norm = math.sqrt(sum(value * value for value in left[:size])) or 1.0
        right_norm = math.sqrt(sum(value * value for value in right[:size])) or 1.0
        return round(numerator / (left_norm * right_norm), 6)
    if isinstance(left, list) or isinstance(right, list):
        return 0.0
    if len(left) > len(right):
        left, right = right, left
    score = sum(value * right.get(key, 0.0) for key, value in left.items())
    return round(score, 6)


def _tokenize(text: str) -> list[str]:
    normalized = text.casefold()
    words = re.findall(r"[a-z0-9_#+.-]{2,}|[\u4e00-\u9fff]", normalized)
    grams: list[str] = []
    chinese_chars = [word for word in words if len(word) == 1 and "\u4e00" <= word <= "\u9fff"]
    for index in range(len(chinese_chars) - 1):
        grams.append("".join(chinese_chars[index : index + 2]))
    stop_tokens = {"user", "assistant", "system", "tool", "一个", "这个", "那个", "可以", "需要", "怎么", "什么"}
    return [token for token in words + grams if token not in stop_tokens]


def _semantic_result(row, *, score: float, snippet: str) -> dict:
    return {
        "conversation_id": row["conversation_id"],
        "title": row["title"],
        "platform": row["platform"],
        "project": row["project"],
        "created_at": row["created_at"] or row["imported_at"],
        "updated_at": row["updated_at"],
        "score": score,
        "snippet": snippet,
        "tags": _json_list(row["tags_json"]),
        "analysis_status": row["analysis_status"],
    }


def _best_semantic_snippet(text: str, query: str) -> str:
    query_tokens = set(_tokenize(query))
    sentences = [item.strip() for item in re.split(r"[\n。！？.!?]+", text) if item.strip()]
    if not sentences:
        return text[:220]
    scored = []
    for sentence in sentences[:80]:
        tokens = set(_tokenize(sentence))
        scored.append((len(tokens & query_tokens), sentence))
    best = sorted(scored, key=lambda item: item[0], reverse=True)[0][1]
    return best[:260]


def _similar_reason(left_text: str, right_text: str) -> str:
    overlap = sorted((set(_tokenize(left_text)) & set(_tokenize(right_text))), key=len, reverse=True)
    useful = [token for token in overlap if len(token) >= 2][:8]
    if useful:
        return "相似原因：" + "、".join(useful)
    return _best_semantic_snippet(right_text, left_text)


def _report_period(report_type: str, *, period_start: str | None, period_end: str | None) -> tuple[str, str]:
    if period_start and period_end:
        return period_start[:10], period_end[:10]
    today = date.today()
    if report_type == "weekly":
        start = today - timedelta(days=today.weekday())
        end = start + timedelta(days=6)
    elif report_type == "monthly":
        start = today.replace(day=1)
        next_month = date(today.year + int(today.month == 12), 1 if today.month == 12 else today.month + 1, 1)
        end = next_month - timedelta(days=1)
    else:
        start = today
        end = today
    return start.isoformat(), end.isoformat()


def _report_title(report_type: str, start: str, end: str) -> str:
    names = {"daily": "今日复盘", "weekly": "本周复盘", "monthly": "月度复盘"}
    name = names.get(report_type, "复盘报告")
    return f"{name} {start}" if start == end else f"{name} {start} 至 {end}"


def _report_stats(
    rows: list[sqlite3.Row],
    *,
    previous_rows: list[sqlite3.Row] | None = None,
    prev_start: str = "",
    prev_end: str = "",
) -> dict:
    platform_counts: dict[str, int] = {}
    project_counts: dict[str, int] = {}
    tag_counts: dict[str, int] = {}
    analyzed = 0
    todo_count = 0
    knowledge_count = 0
    decision_count = 0
    for row in rows:
        platform = row["platform"] or "Unknown"
        platform_counts[platform] = platform_counts.get(platform, 0) + 1
        if row["project"]:
            project_counts[row["project"]] = project_counts.get(row["project"], 0) + 1
        for tag in _json_list(row["tags_json"]):
            tag_counts[tag] = tag_counts.get(tag, 0) + 1
        if row["generated_title"] is not None:
            analyzed += 1
        todo_count += len(_json_list(row["todo_items_json"]))
        knowledge_count += len(_json_list(row["reusable_knowledge_json"]))
        decision_count += len(_json_list(row["decisions_json"]))

    prev_platform_counts: dict[str, int] = {}
    prev_tag_counts: dict[str, int] = {}
    for row in previous_rows or []:
        platform = row["platform"] or "Unknown"
        prev_platform_counts[platform] = prev_platform_counts.get(platform, 0) + 1
        for tag in _json_list(row["tags_json"]):
            prev_tag_counts[tag] = prev_tag_counts.get(tag, 0) + 1

    return {
        "conversation_count": len(rows),
        "analyzed_count": analyzed,
        "platform_counts": platform_counts,
        "project_counts": project_counts,
        "tag_counts": tag_counts,
        "todo_count": todo_count,
        "knowledge_count": knowledge_count,
        "decision_count": decision_count,
        "daily_counts": _daily_counts(rows),
        "heatmap": _activity_heatmap(rows),
        "keywords": _top_keywords(rows),
        "previous_period": {"start": prev_start, "end": prev_end, "conversation_count": len(previous_rows or [])},
        "prev_platform_counts": prev_platform_counts,
        "new_tags": sorted(set(tag_counts) - set(prev_tag_counts)),
        "gone_tags": sorted(set(prev_tag_counts) - set(tag_counts)),
    }


def _previous_period(start: str, end: str) -> tuple[str, str]:
    """紧邻本期之前、等长的上一期(用于环比)。"""
    try:
        start_date = date.fromisoformat(start[:10])
        end_date = date.fromisoformat(end[:10])
    except ValueError:
        return start, end
    length = (end_date - start_date).days + 1
    prev_end = start_date - timedelta(days=1)
    prev_start = prev_end - timedelta(days=length - 1)
    return prev_start.isoformat(), prev_end.isoformat()


def _row_moment(row: sqlite3.Row) -> tuple[str, int] | None:
    """(日期, 小时);时间格式宽容处理(ISO 'T' 或 SQLite 空格分隔),解析不了返回 None。"""
    value = str(row["created_at"] or row["imported_at"] or "")
    if len(value) < 10:
        return None
    day = value[:10]
    hour = 0
    if len(value) >= 13 and value[10] in ("T", " "):
        try:
            hour = max(0, min(23, int(value[11:13])))
        except ValueError:
            hour = 0
    try:
        date.fromisoformat(day)
    except ValueError:
        return None
    return day, hour


def _daily_counts(rows: list[sqlite3.Row]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for row in rows:
        moment = _row_moment(row)
        if moment:
            counts[moment[0]] = counts.get(moment[0], 0) + 1
    return dict(sorted(counts.items()))


_HEATMAP_SEGMENTS = ("凌晨 0-6", "上午 6-12", "下午 12-18", "晚上 18-24")
_WEEKDAY_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


def _activity_heatmap(rows: list[sqlite3.Row]) -> dict[str, list[int]]:
    """星期 × 四个时段的对话数。"""
    grid = {name: [0, 0, 0, 0] for name in _WEEKDAY_NAMES}
    for row in rows:
        moment = _row_moment(row)
        if not moment:
            continue
        day, hour = moment
        weekday = _WEEKDAY_NAMES[date.fromisoformat(day).weekday()]
        grid[weekday][min(hour // 6, 3)] += 1
    return grid


_KEYWORD_STOPWORDS = {
    "the", "and", "for", "with", "how", "what", "why", "this", "that", "from", "into",
    "help", "make", "need", "want", "use", "using", "can", "not", "you", "your",
}


def _top_keywords(rows: list[sqlite3.Row], *, limit: int = 12) -> list[tuple[str, int]]:
    """高频主题词:标题里的拉丁词(标签系统已下线,不再参与)。"""
    counts: dict[str, int] = {}
    for row in rows:
        for token in re.findall(r"[A-Za-z][A-Za-z0-9_+.#-]{1,}", str(row["title"] or "")):
            word = token.casefold()
            if len(word) >= 3 and word not in _KEYWORD_STOPWORDS:
                counts[word] = counts.get(word, 0) + 1
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    return ranked[:limit]


def _highlight_conversations(rows: list[sqlite3.Row]) -> dict[str, list[sqlite3.Row]]:
    longest = sorted(rows, key=lambda row: -(row["message_count"] or 0))[:3]
    roundtrips = sorted(
        rows,
        key=lambda row: -min(row["user_message_count"] or 0, row["assistant_message_count"] or 0),
    )[:3]
    return {"longest": longest, "roundtrips": roundtrips}


def _review_markdown(*, report_type: str, title: str, period_start: str, period_end: str, rows: list[sqlite3.Row], stats: dict) -> str:
    lines = [
        f"# {title}",
        "",
        f"- 时间范围：{period_start} 至 {period_end}",
        f"- 对话数：{stats['conversation_count']}",
        f"- 已分析：{stats['analyzed_count']} / {stats['conversation_count']}",
        f"- 新增待办：{stats['todo_count']}",
        f"- 知识沉淀：{stats['knowledge_count']}",
        f"- 关键决策：{stats['decision_count']}",
        "",
        "## AI 使用总览",
        _counts_sentence("平台", stats["platform_counts"]),
        _counts_sentence("项目", stats["project_counts"]),
        "",
        "## 平台环比",
    ]
    previous = stats.get("previous_period") or {}
    prev_total = int(previous.get("conversation_count") or 0)
    delta = stats["conversation_count"] - prev_total
    delta_text = f"+{delta}" if delta > 0 else str(delta)
    lines.append(
        f"- 本期 {stats['conversation_count']} 场,上期({previous.get('start', '?')} 至 {previous.get('end', '?')}){prev_total} 场,环比 {delta_text}。"
    )
    prev_platforms = stats.get("prev_platform_counts") or {}
    for platform in sorted(set(stats["platform_counts"]) | set(prev_platforms)):
        now_count = stats["platform_counts"].get(platform, 0)
        before = prev_platforms.get(platform, 0)
        platform_delta = now_count - before
        marker = f"+{platform_delta}" if platform_delta > 0 else str(platform_delta)
        lines.append(f"- {platform}:{now_count}(上期 {before},{marker})")

    daily = stats.get("daily_counts") or {}
    if daily:
        lines.extend(["", "## 每日节奏"])
        peak = max(daily.values())
        for day, count in daily.items():
            bar = "▇" * max(1, round(count / peak * 12))
            lines.append(f"- {day} {bar} {count}")

    heatmap = stats.get("heatmap") or {}
    if any(sum(cells) for cells in heatmap.values()):
        lines.extend(["", "## 活跃时段", "", "| | " + " | ".join(_HEATMAP_SEGMENTS) + " |", "|---|---|---|---|---|"])
        for weekday in _WEEKDAY_NAMES:
            cells = heatmap.get(weekday, [0, 0, 0, 0])
            lines.append(f"| {weekday} | " + " | ".join(str(cell) if cell else "·" for cell in cells) + " |")

    keywords = stats.get("keywords") or []
    if keywords:
        lines.extend(["", "## 高频主题词"])
        lines.append("- " + "、".join(f"{word}({count})" for word, count in keywords))

    highlights = _highlight_conversations(rows)
    if rows:
        lines.extend(["", "## 亮点对话"])
        for row in highlights["longest"]:
            lines.append(f"- 最长:[#{row['id']}] {row['title']}({row['message_count']} 条消息)")
        for row in highlights["roundtrips"]:
            turns = min(row["user_message_count"] or 0, row["assistant_message_count"] or 0)
            lines.append(f"- 来回最多:[#{row['id']}] {row['title']}({turns} 轮往返)")

    lines.extend(["", "## 主要推进"])
    if rows:
        for row in rows[:20]:
            summary = row["summary"] or _first_text(_json_list(row["key_points_json"])) or "暂无摘要"
            lines.append(f"- [#{row['id']}] {row['title']}：{summary}")
    else:
        lines.append("- 当前时间范围没有导入对话。")
    lines.extend(["", "## 新增待办"])
    lines.extend(_section_items(rows, "todo_items_json", empty="- 暂无已提取待办。"))
    lines.extend(["", "## 关键决策"])
    lines.extend(_section_items(rows, "decisions_json", empty="- 暂无已提取决策。"))
    lines.extend(["", "## 可复用知识"])
    lines.extend(_section_items(rows, "reusable_knowledge_json", empty="- 暂无已提取知识。"))
    lines.extend(["", "## 风险和数据完整性"])
    if stats["conversation_count"] and stats["analyzed_count"] < stats["conversation_count"]:
        lines.append(f"- 仍有 {stats['conversation_count'] - stats['analyzed_count']} 场对话未完成分析，本报告可能不完整。")
    else:
        lines.append("- 当前范围内对话均已完成分析，报告覆盖较完整。")
    if report_type in {"weekly", "monthly"}:
        lines.append("- 后续建议优先处理 open 状态待办，并回看高频项目的未完成决策。")
    return "\n".join(lines).strip() + "\n"


def _counts_sentence(label: str, counts: dict[str, int]) -> str:
    if not counts:
        return f"- {label}：暂无"
    pairs = sorted(counts.items(), key=lambda item: (-item[1], item[0]))[:8]
    return f"- {label}：" + "、".join(f"{name} {count}" for name, count in pairs)


def _section_items(rows: list[sqlite3.Row], column: str, *, empty: str) -> list[str]:
    lines: list[str] = []
    for row in rows:
        for item in _json_list(row[column]):
            content = _text_item(item)
            if content:
                lines.append(f"- {content}（来源 [#{row['id']}] {row['title']}）")
    return lines or [empty]


def _plain_section_items(value, *, empty: str) -> list[str]:
    lines = [f"- {_text_item(item)}" for item in _json_list(value) if _text_item(item)]
    return lines or [empty]


def _snippet(text: str, needle: str, *, size: int = 160) -> str:
    if not text:
        return ""
    lower = text.casefold()
    index = lower.find(needle)
    if index < 0:
        return text[:size]
    start = max(0, index - size // 3)
    end = min(len(text), index + len(needle) + size)
    prefix = "..." if start > 0 else ""
    suffix = "..." if end < len(text) else ""
    return f"{prefix}{text[start:end]}{suffix}"


def _first_text(items: list) -> str:
    for item in items:
        text = _text_item(item)
        if text:
            return text
    return ""


def _month_key(value: str | None) -> str | None:
    if not value:
        return None
    try:
        normalized = value.replace("Z", "+00:00")
        return datetime.fromisoformat(normalized).astimezone(UTC).strftime("%Y-%m")
    except ValueError:
        return value[:7] if len(value) >= 7 else None


def _period_key(value: str | None, *, grain: str) -> str | None:
    if not value:
        return None
    try:
        date = datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return value[:7] if grain == "month" and len(value) >= 7 else value[:10]
    if grain == "month":
        return date.strftime("%Y-%m")
    if grain == "week":
        year, week, _weekday = date.isocalendar()
        return f"{year}-W{week:02d}"
    return date.strftime("%Y-%m-%d")


def _json_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    try:
        parsed = json.loads(value)
    except (TypeError, json.JSONDecodeError):
        return []
    return parsed if isinstance(parsed, list) else []


def _text_item(value) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, dict):
        for key in ("content", "text", "title", "description"):
            if value.get(key):
                return str(value[key]).strip()
    return ""


def _content_status(value) -> tuple[str, str]:
    if isinstance(value, dict):
        return _text_item(value), str(value.get("status") or "open")
    return _text_item(value), "open"


def _list_value(value) -> list:
    return value if isinstance(value, list) else []


def _clean_string_list(value: list[str] | None) -> list[str]:
    if not value:
        return []
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in value:
        text = str(item).strip()
        if not text or text in seen:
            continue
        cleaned.append(text)
        seen.add(text)
    return cleaned


def _parse_todo_id(value: str) -> tuple[int, int] | None:
    prefix, separator, suffix = value.partition(":todo:")
    if not separator:
        return None
    try:
        return int(prefix), int(suffix)
    except ValueError:
        return None


def _to_fts_query(query: str) -> str:
    terms = [term.strip() for term in query.split() if term.strip()]
    quoted_terms = []
    for term in terms:
        quoted_terms.append(f'"{term.replace(chr(34), chr(34) * 2)}"')
    return " ".join(quoted_terms)

