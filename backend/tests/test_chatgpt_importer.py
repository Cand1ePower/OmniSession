from __future__ import annotations

import json
import zipfile
from pathlib import Path

from app.importers.chatgpt import parse_chatgpt_export


def test_parse_chatgpt_export_zip(tmp_path: Path) -> None:
    export = [
        {
            "id": "conv-1",
            "title": "Build a parser",
            "create_time": 1700000000,
            "update_time": 1700000100,
            "mapping": {
                "root": {"id": "root", "parent": None, "children": ["msg-1"], "message": None},
                "msg-1": {
                    "id": "msg-1",
                    "parent": "root",
                    "children": ["msg-2"],
                    "message": {
                        "id": "m1",
                        "author": {"role": "user"},
                        "create_time": 1700000001,
                        "content": {"content_type": "text", "parts": ["Please parse this export"]},
                        "metadata": {"foo": "bar"},
                    },
                },
                "msg-2": {
                    "id": "msg-2",
                    "parent": "msg-1",
                    "children": [],
                    "message": {
                        "id": "m2",
                        "author": {"role": "assistant"},
                        "create_time": 1700000002,
                        "content": {"content_type": "text", "parts": ["Sure."]},
                    },
                },
            },
        }
    ]
    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("conversations.json", json.dumps(export))

    result = parse_chatgpt_export(zip_path)

    assert result.errors == []
    assert len(result.conversations) == 1
    assert result.conversations[0].title == "Build a parser"
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant"]
    assert result.conversations[0].messages[0].content == "Please parse this export"


def test_parse_chatgpt_export_nested_split_zip(tmp_path: Path) -> None:
    first_chunk = [
        {
            "conversation_id": "conv-1",
            "title": "First split conversation",
            "create_time": 1700000000,
            "mapping": {
                "root": {"id": "root", "parent": None, "children": ["msg-1"], "message": None},
                "msg-1": {
                    "id": "msg-1",
                    "parent": "root",
                    "children": [],
                    "message": {
                        "id": "m1",
                        "author": {"role": "user"},
                        "content": {"content_type": "text", "parts": ["Split export works"]},
                    },
                },
            },
        }
    ]
    second_chunk = [
        {
            "conversation_id": "conv-2",
            "title": "Second split conversation",
            "messages": [
                {"id": "m2", "role": "user", "content": {"parts": ["Another conversation"]}},
                {"id": "m3", "role": "assistant", "content": {"parts": ["Imported from chunk two"]}},
            ],
        }
    ]

    nested_bytes = tmp_path / "conversations-inner.zip"
    with zipfile.ZipFile(nested_bytes, "w") as nested:
        nested.writestr("chat.html", "<html>ignored</html>")
        nested.writestr("conversation_asset_file_names.json", json.dumps({"file-id": "ignored"}))
        nested.writestr("conversations-001.json", json.dumps(second_chunk))
        nested.writestr("conversations-000.json", json.dumps(first_chunk))

    outer_path = tmp_path / "OpenAI-export.zip"
    with zipfile.ZipFile(outer_path, "w") as outer:
        outer.write(
            nested_bytes,
            "User Online Activity/Conversations__hash-chatgpt-0001.zip",
        )
        outer.writestr("User Profile/Payments Customer Profile.csv", "id,email\ncus_1,user@example.com\n")
        outer.writestr("report.html", "<h2>Hi there!</h2>")

    result = parse_chatgpt_export(outer_path)

    assert result.errors == []
    assert [conversation.source_conversation_id for conversation in result.conversations] == ["conv-1", "conv-2"]
    assert [conversation.title for conversation in result.conversations] == [
        "First split conversation",
        "Second split conversation",
    ]
    assert result.conversations[0].messages[0].content == "Split export works"
    assert result.conversations[1].messages[1].content == "Imported from chunk two"
    assert result.source_metadata["conversation_files"] == [
        "User Online Activity/Conversations__hash-chatgpt-0001.zip!conversations-000.json",
        "User Online Activity/Conversations__hash-chatgpt-0001.zip!conversations-001.json",
    ]


def test_parse_skips_empty_messages(tmp_path: Path) -> None:
    json_path = tmp_path / "conversations.json"
    json_path.write_text(
        json.dumps(
            [
                {
                    "id": "conv-1",
                    "title": "",
                    "messages": [
                        {"role": "user", "content": {"parts": [""]}},
                        {"role": "assistant", "content": {"parts": ["A real answer"]}},
                    ],
                }
            ]
        ),
        encoding="utf-8",
    )

    result = parse_chatgpt_export(json_path)

    assert len(result.conversations) == 1
    assert len(result.conversations[0].messages) == 1
    assert result.conversations[0].title == "Untitled conversation"
