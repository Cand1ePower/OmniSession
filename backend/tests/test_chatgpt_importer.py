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
