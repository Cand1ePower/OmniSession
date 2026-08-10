from __future__ import annotations

import json
import sqlite3
from pathlib import Path


SCHEMA = """
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    name TEXT NOT NULL,
    original_path TEXT,
    file_hash TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(kind, file_hash)
);

CREATE TABLE IF NOT EXISTS import_tasks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    total_items INTEGER NOT NULL DEFAULT 0,
    processed_items INTEGER NOT NULL DEFAULT 0,
    imported_items INTEGER NOT NULL DEFAULT 0,
    skipped_items INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS conversations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id INTEGER NOT NULL,
    source_kind TEXT NOT NULL,
    source_conversation_id TEXT,
    platform TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'manual_import',
    title TEXT NOT NULL,
    original_title TEXT NOT NULL DEFAULT '',
    created_at TEXT,
    updated_at TEXT,
    message_count INTEGER NOT NULL DEFAULT 0,
    user_message_count INTEGER NOT NULL DEFAULT 0,
    assistant_message_count INTEGER NOT NULL DEFAULT 0,
    content_hash TEXT NOT NULL,
    raw_content TEXT NOT NULL DEFAULT '',
    clean_content TEXT NOT NULL DEFAULT '',
    tags_json TEXT NOT NULL DEFAULT '[]',
    project TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    analysis_status TEXT NOT NULL DEFAULT 'pending',
    analysis_error TEXT,
    import_status TEXT NOT NULL DEFAULT 'normalized',
    import_error TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    raw_json TEXT,
    imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(source_id) REFERENCES sources(id) ON DELETE CASCADE,
    UNIQUE(source_kind, content_hash)
);

CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    source_message_id TEXT,
    ordinal INTEGER NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    created_at TEXT,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    raw_json TEXT,
    content_hash TEXT NOT NULL,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE,
    UNIQUE(conversation_id, ordinal, content_hash)
);

CREATE TABLE IF NOT EXISTS projects (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    summary TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversation_analyses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL UNIQUE,
    generated_title TEXT NOT NULL DEFAULT '',
    summary TEXT NOT NULL DEFAULT '',
    topics_json TEXT NOT NULL DEFAULT '[]',
    tags_json TEXT NOT NULL DEFAULT '[]',
    project_suggestion TEXT NOT NULL DEFAULT '',
    intent TEXT NOT NULL DEFAULT '',
    key_points_json TEXT NOT NULL DEFAULT '[]',
    decisions_json TEXT NOT NULL DEFAULT '[]',
    todo_items_json TEXT NOT NULL DEFAULT '[]',
    reusable_knowledge_json TEXT NOT NULL DEFAULT '[]',
    risk_notes_json TEXT NOT NULL DEFAULT '[]',
    model_name TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT '',
    token_usage_json TEXT NOT NULL DEFAULT '{}',
    output_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS analysis_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    model_name TEXT NOT NULL DEFAULT '',
    prompt_version TEXT NOT NULL DEFAULT 'conversation_analysis_v1',
    error_message TEXT,
    token_usage_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS prompt_versions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    prompt_text TEXT NOT NULL,
    schema_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL DEFAULT '{}',
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS review_reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    report_type TEXT NOT NULL,
    period_start TEXT NOT NULL,
    period_end TEXT NOT NULL,
    title TEXT NOT NULL,
    markdown TEXT NOT NULL,
    source_conversation_ids_json TEXT NOT NULL DEFAULT '[]',
    stats_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE(report_type, period_start, period_end)
);

CREATE TABLE IF NOT EXISTS watched_downloads (
    path TEXT PRIMARY KEY,
    mtime_ns INTEGER NOT NULL,
    size INTEGER NOT NULL,
    detected_kind TEXT NOT NULL,
    status TEXT NOT NULL,
    task_id INTEGER,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS extension_sync_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    cursor_before TEXT,
    cursor_after TEXT,
    imported_items INTEGER NOT NULL DEFAULT 0,
    skipped_items INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    requested_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS embedding_index (
    conversation_id INTEGER PRIMARY KEY,
    content_hash TEXT NOT NULL,
    chunk_text TEXT NOT NULL,
    vector_json TEXT NOT NULL,
    token_count INTEGER NOT NULL DEFAULT 0,
    model_name TEXT NOT NULL DEFAULT 'local-hashing-v1',
    indexed_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY(conversation_id) REFERENCES conversations(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_conversations_updated_at ON conversations(updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_source_kind ON conversations(source_kind);
CREATE INDEX IF NOT EXISTS idx_messages_conversation_id ON messages(conversation_id, ordinal);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_status ON analysis_jobs(status, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_analysis_jobs_conversation ON analysis_jobs(conversation_id);
CREATE INDEX IF NOT EXISTS idx_review_reports_period ON review_reports(report_type, period_start, period_end);
CREATE INDEX IF NOT EXISTS idx_embedding_index_model ON embedding_index(model_name, indexed_at DESC);

CREATE VIRTUAL TABLE IF NOT EXISTS message_fts USING fts5(
    content,
    role UNINDEXED,
    title UNINDEXED,
    conversation_id UNINDEXED,
    message_id UNINDEXED
);
"""


def init_db(connection: sqlite3.Connection) -> None:
    connection.executescript(SCHEMA)
    _migrate_conversations(connection)
    _seed_prompt_versions(connection)


def _migrate_conversations(connection: sqlite3.Connection) -> None:
    existing = {row["name"] for row in connection.execute("PRAGMA table_info(conversations)").fetchall()}
    migrations = {
        "platform": "ALTER TABLE conversations ADD COLUMN platform TEXT NOT NULL DEFAULT ''",
        "source_type": "ALTER TABLE conversations ADD COLUMN source_type TEXT NOT NULL DEFAULT 'manual_import'",
        "original_title": "ALTER TABLE conversations ADD COLUMN original_title TEXT NOT NULL DEFAULT ''",
        "user_message_count": "ALTER TABLE conversations ADD COLUMN user_message_count INTEGER NOT NULL DEFAULT 0",
        "assistant_message_count": "ALTER TABLE conversations ADD COLUMN assistant_message_count INTEGER NOT NULL DEFAULT 0",
        "raw_content": "ALTER TABLE conversations ADD COLUMN raw_content TEXT NOT NULL DEFAULT ''",
        "clean_content": "ALTER TABLE conversations ADD COLUMN clean_content TEXT NOT NULL DEFAULT ''",
        "tags_json": "ALTER TABLE conversations ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'",
        "project": "ALTER TABLE conversations ADD COLUMN project TEXT NOT NULL DEFAULT ''",
        "summary": "ALTER TABLE conversations ADD COLUMN summary TEXT NOT NULL DEFAULT ''",
        "analysis_status": "ALTER TABLE conversations ADD COLUMN analysis_status TEXT NOT NULL DEFAULT 'pending'",
        "analysis_error": "ALTER TABLE conversations ADD COLUMN analysis_error TEXT",
        "import_status": "ALTER TABLE conversations ADD COLUMN import_status TEXT NOT NULL DEFAULT 'normalized'",
        "import_error": "ALTER TABLE conversations ADD COLUMN import_error TEXT",
        "starred": "ALTER TABLE conversations ADD COLUMN starred INTEGER NOT NULL DEFAULT 0",
    }
    for column, statement in migrations.items():
        if column not in existing:
            connection.execute(statement)

    connection.execute("UPDATE conversations SET platform = source_kind WHERE platform = ''")
    connection.execute("UPDATE conversations SET platform = 'ChatGPT' WHERE platform = 'chatgpt'")
    connection.execute("UPDATE conversations SET platform = 'Gemini' WHERE platform = 'gemini'")
    connection.execute("UPDATE conversations SET platform = 'DeepSeek' WHERE platform = 'deepseek'")
    connection.execute("UPDATE conversations SET platform = 'Claude' WHERE platform = 'claude'")
    connection.execute("UPDATE conversations SET platform = 'Codex' WHERE platform = 'codex'")
    connection.execute("UPDATE conversations SET platform = 'Claude Code' WHERE platform = 'claude_code'")
    connection.execute("UPDATE conversations SET platform = 'Antigravity' WHERE platform = 'antigravity'")
    connection.execute("UPDATE conversations SET platform = 'Grok CLI' WHERE platform = 'grok'")
    connection.execute("UPDATE conversations SET original_title = title WHERE original_title = ''")
    connection.execute("UPDATE conversations SET source_type = 'web_export' WHERE source_type = 'manual_import' AND source_kind IN ('chatgpt', 'gemini', 'deepseek', 'claude')")
    connection.execute("UPDATE conversations SET source_type = 'local_file' WHERE source_kind IN ('codex', 'claude_code', 'antigravity', 'grok')")
    connection.execute(
        """
        UPDATE conversations
        SET user_message_count = (
            SELECT COUNT(*) FROM messages
            WHERE messages.conversation_id = conversations.id
                AND lower(messages.role) IN ('user', 'human')
        )
        WHERE user_message_count = 0
        """
    )
    connection.execute(
        """
        UPDATE conversations
        SET assistant_message_count = (
            SELECT COUNT(*) FROM messages
            WHERE messages.conversation_id = conversations.id
                AND lower(messages.role) IN ('assistant', 'ai', 'bot', 'model', 'gemini', 'deepseek')
        )
        WHERE assistant_message_count = 0
        """
    )
    connection.execute(
        """
        UPDATE conversations
        SET clean_content = COALESCE((
            SELECT GROUP_CONCAT(role || ': ' || content, char(10) || char(10))
            FROM (
                SELECT role, content
                FROM messages
                WHERE messages.conversation_id = conversations.id
                ORDER BY ordinal
            )
        ), '')
        WHERE clean_content = ''
        """
    )
    _backfill_tags(connection)
    _backfill_agent_projects(connection)
    connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_platform ON conversations(platform)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_created_at ON conversations(created_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_imported_at ON conversations(imported_at)")
    connection.execute("CREATE INDEX IF NOT EXISTS idx_conversations_analysis_status ON conversations(analysis_status)")


def _backfill_agent_projects(connection: sqlite3.Connection) -> None:
    """Codex / Claude Code 存量会话:没有项目归属的,按 metadata.cwd 的末级目录补上。

    只跑一次(app_settings 打标):否则用户刻意清空某个会话的项目会在每次启动被重新填回。
    """
    marker = connection.execute(
        "SELECT 1 FROM app_settings WHERE key = 'agent_project_backfill_v1'"
    ).fetchone()
    if marker is not None:
        return
    from app.core.normalize import project_from_cwd

    rows = connection.execute(
        """
        SELECT id, metadata_json FROM conversations
        WHERE project = '' AND source_kind IN ('codex', 'claude_code')
        """
    ).fetchall()
    project_names: set[str] = set()
    for row in rows:
        try:
            metadata = json.loads(row["metadata_json"] or "{}")
        except json.JSONDecodeError:
            continue
        leaf = project_from_cwd(str(metadata.get("cwd") or ""))
        if not leaf:
            continue
        connection.execute("UPDATE conversations SET project = ? WHERE id = ?", (leaf, row["id"]))
        project_names.add(leaf)
    for name in project_names:
        connection.execute("INSERT OR IGNORE INTO projects(name) VALUES (?)", (name,))
    connection.execute(
        "INSERT OR REPLACE INTO app_settings(key, value_json, updated_at) VALUES ('agent_project_backfill_v1', '{}', CURRENT_TIMESTAMP)"
    )


def _seed_prompt_versions(connection: sqlite3.Connection) -> None:
    prompts = {
        "conversation_analysis_v1": "Analyze one imported AI conversation. Return structured JSON with title, summary, topics, tags, project suggestion, intent, key points, decisions, todo items, reusable knowledge, and risk notes. Preserve traceability to the original conversation.",
        "project_summary_v1": "Summarize conversations that belong to one project. Return project progress, key decisions, open tasks, and reusable knowledge as JSON.",
        "weekly_report_v1": "Generate a weekly review from analyzed conversations and local statistics. Cite source conversations in every claim.",
        "monthly_report_v1": "Generate a monthly review from analyzed conversations and local statistics. Mention incomplete analysis coverage when applicable.",
    }
    for name, prompt_text in prompts.items():
        connection.execute(
            """
            INSERT OR IGNORE INTO prompt_versions(name, prompt_text, schema_json)
            VALUES (?, ?, ?)
            """,
            (name, prompt_text, "{}"),
        )


def _backfill_tags(connection: sqlite3.Connection) -> None:
    rules = _load_tag_rules()
    rows = connection.execute(
        """
        SELECT id, title, clean_content, tags_json
        FROM conversations
        WHERE tags_json IN ('[]', '{}', '')
        """
    ).fetchall()
    for row in rows:
        text = f"{row['title']} {row['clean_content']}".casefold()
        tags = []
        for rule in rules:
            if any(str(keyword).casefold() in text for keyword in rule.get("keywords", [])):
                tag = str(rule.get("tag", "")).strip()
                if tag:
                    tags.append(tag)
        if not tags:
            tags = ["其他"]
        connection.execute(
            "UPDATE conversations SET tags_json = ? WHERE id = ?",
            (json.dumps(sorted(set(tags)), ensure_ascii=False, separators=(",", ":")), row["id"]),
        )


def _load_tag_rules() -> list[dict]:
    path = Path(__file__).resolve().parents[1] / "core" / "tag_rules.json"
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [{"tag": "其他", "keywords": []}]
    return value if isinstance(value, list) else [{"tag": "其他", "keywords": []}]
