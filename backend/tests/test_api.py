from __future__ import annotations

import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import settings
from app.db.connection import get_connection
from app.db.repository import ImportedConversation, ImportedMessage, insert_conversation
from app.db.schema import init_db
from app.main import app


def test_import_and_read_conversation(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "test.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-1",
                        "title": "Local memory",
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["Remember this"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["Stored locally"]}},
                        ],
                    }
                ]
            ),
        )

    client = TestClient(app)
    with zip_path.open("rb") as file:
        response = client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})

    assert response.status_code == 200
    assert response.json()["imported_items"] == 1

    list_response = client.get("/api/conversations")
    assert list_response.status_code == 200
    conversations = list_response.json()
    assert len(conversations) == 1
    assert conversations[0]["title"] == "Local memory"

    detail_response = client.get(f"/api/conversations/{conversations[0]['id']}")
    assert detail_response.status_code == 200
    assert [message["content"] for message in detail_response.json()["messages"]] == [
        "Remember this",
        "Stored locally",
    ]

    duplicate_response = client.post(
        "/api/imports/chatgpt",
        files={"file": ("chatgpt.zip", zip_path.read_bytes(), "application/zip")},
    )
    assert duplicate_response.status_code == 200
    assert duplicate_response.json()["skipped_items"] == 1


def test_search_accepts_plain_user_input(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "search.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-search",
                        "title": "Search syntax",
                        "messages": [
                            {
                                "id": "m1",
                                "role": "user",
                                "content": {"parts": ["How do I search for sqlite errors?"]},
                            },
                            {
                                "id": "m2",
                                "role": "assistant",
                                "content": {"parts": ["Use a tolerant fallback for punctuation."]},
                            },
                        ],
                    }
                ]
            ),
        )

    client = TestClient(app)
    with zip_path.open("rb") as file:
        client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})

    response = client.get("/api/search", params={"q": "sqlite errors?"})

    assert response.status_code == 200
    assert response.json()[0]["title"] == "Search syntax"


def test_agent_rescan_replaces_existing_conversation(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "replace.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        source_id = 1
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (?, ?, ?, ?, ?)",
            (source_id, "codex", "codex", "codex", "hash"),
        )
        old = ImportedConversation(
            source_kind="codex",
            source_conversation_id="session-1",
            title="<environment_context>",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="old",
            messages=[
                ImportedMessage(None, 0, "user", "<environment_context>", None, {}, {}, "old-message"),
            ],
        )
        new = ImportedConversation(
            source_kind="codex",
            source_conversation_id="session-1",
            title="真正的用户需求",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="new",
            messages=[
                ImportedMessage(None, 0, "user", "真正的用户需求", None, {}, {}, "new-message"),
            ],
        )

        assert insert_conversation(connection, source_id=source_id, conversation=old)
        assert insert_conversation(connection, source_id=source_id, conversation=new)
        row = connection.execute("SELECT id, title, message_count FROM conversations").fetchone()
        messages = connection.execute("SELECT content FROM messages WHERE conversation_id = ?", (row["id"],)).fetchall()

    assert row["title"] == "真正的用户需求"
    assert row["message_count"] == 1
    assert [message["content"] for message in messages] == ["真正的用户需求"]


def test_vendor_reimport_replaces_existing_conversation_by_source_id(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "replace-vendor.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        source_id = 1
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (?, ?, ?, ?, ?)",
            (source_id, "deepseek", "deepseek", "deepseek", "hash"),
        )
        old = ImportedConversation(
            source_kind="deepseek",
            source_conversation_id="deepseek-1",
            title="旧 DeepSeek",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="old",
            messages=[
                ImportedMessage(None, 0, "document", "用户和助手被合成一条", None, {}, {}, "old-message"),
            ],
        )
        new = ImportedConversation(
            source_kind="deepseek",
            source_conversation_id="deepseek-1",
            title="新 DeepSeek",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="new",
            messages=[
                ImportedMessage(None, 0, "user", "用户消息", None, {}, {}, "new-user"),
                ImportedMessage(None, 1, "assistant", "助手消息", None, {}, {}, "new-assistant"),
            ],
        )

        assert insert_conversation(connection, source_id=source_id, conversation=old)
        assert insert_conversation(connection, source_id=source_id, conversation=new)
        rows = connection.execute("SELECT id, title, message_count FROM conversations").fetchall()
        messages = connection.execute(
            "SELECT role, content FROM messages WHERE conversation_id = ? ORDER BY ordinal",
            (rows[0]["id"],),
        ).fetchall()

    assert len(rows) == 1
    assert rows[0]["title"] == "新 DeepSeek"
    assert rows[0]["message_count"] == 2
    assert [(message["role"], message["content"]) for message in messages] == [
        ("user", "用户消息"),
        ("assistant", "助手消息"),
    ]


def test_delete_conversations_by_source_removes_messages_and_search_rows(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "delete-source.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        source_id = 1
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (?, ?, ?, ?, ?)",
            (source_id, "deepseek", "deepseek", "deepseek", "hash"),
        )
        conversation = ImportedConversation(
            source_kind="deepseek",
            source_conversation_id="delete-me",
            title="待删除 DeepSeek",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="delete-hash",
            messages=[
                ImportedMessage(None, 0, "document", "旧 DeepSeek 单条消息", None, {}, {}, "delete-message"),
            ],
        )
        assert insert_conversation(connection, source_id=source_id, conversation=conversation)

    client = TestClient(app)
    response = client.delete("/api/conversations", params={"source": "deepseek"})

    assert response.status_code == 200
    assert response.json() == {"deleted_conversations": 1, "deleted_messages": 1}
    assert client.get("/api/conversations", params={"source": "deepseek"}).json() == []
    assert client.get("/api/search", params={"q": "DeepSeek"}).json() == []


def test_delete_conversation_selection_uses_post_and_keeps_unselected(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "delete-selection.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        source_id = 1
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (?, ?, ?, ?, ?)",
            (source_id, "deepseek", "deepseek", "deepseek", "hash"),
        )
        first = ImportedConversation(
            source_kind="deepseek",
            source_conversation_id="delete-one",
            title="删除这一条",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="delete-one-hash",
            messages=[
                ImportedMessage(None, 0, "user", "要删除的消息", None, {}, {}, "delete-one-message"),
            ],
        )
        second = ImportedConversation(
            source_kind="deepseek",
            source_conversation_id="keep-one",
            title="保留这一条",
            created_at=None,
            updated_at=None,
            metadata={},
            raw={},
            content_hash="keep-one-hash",
            messages=[
                ImportedMessage(None, 0, "assistant", "保留的消息", None, {}, {}, "keep-one-message"),
            ],
        )
        assert insert_conversation(connection, source_id=source_id, conversation=first)
        assert insert_conversation(connection, source_id=source_id, conversation=second)

    client = TestClient(app)
    conversations = client.get("/api/conversations", params={"source": "deepseek"}).json()
    delete_id = next(conversation["id"] for conversation in conversations if conversation["title"] == "删除这一条")

    response = client.post("/api/conversations/delete", json={"conversation_ids": [delete_id, delete_id]})

    assert response.status_code == 200
    assert response.json() == {"deleted_conversations": 1, "deleted_messages": 1}
    remaining = client.get("/api/conversations", params={"source": "deepseek"}).json()
    assert [conversation["title"] for conversation in remaining] == ["保留这一条"]
    assert client.get("/api/search", params={"q": "要删除"}).json() == []


def test_delete_conversation_selection_rejects_empty_selection(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "delete-empty.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(app)
    response = client.post("/api/conversations/delete", json={"conversation_ids": []})

    assert response.status_code == 400
