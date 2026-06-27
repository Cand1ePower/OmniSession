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
