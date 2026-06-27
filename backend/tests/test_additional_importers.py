from __future__ import annotations

import json
from pathlib import Path

from app.importers.agent_logs import parse_agent_logs
from app.importers.vendor_files import parse_vendor_export


def test_parse_gemini_json_export(tmp_path: Path) -> None:
    export = tmp_path / "gemini.json"
    export.write_text(
        json.dumps(
            {
                "conversations": [
                    {
                        "id": "g-1",
                        "title": "Gemini plan",
                        "messages": [
                            {"role": "user", "content": "帮我做计划"},
                            {"role": "model", "content": "可以，先拆任务。"},
                        ],
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="gemini")

    assert result.errors == []
    assert len(result.conversations) == 1
    assert result.conversations[0].title == "Gemini plan"
    assert [message.content for message in result.conversations[0].messages] == ["帮我做计划", "可以，先拆任务。"]


def test_parse_deepseek_markdown_transcript(tmp_path: Path) -> None:
    transcript = tmp_path / "deepseek.md"
    transcript.write_text(
        "User: 怎么导入历史？\n\nDeepSeek: 先导出文件，然后拖入。\n",
        encoding="utf-8",
    )

    result = parse_vendor_export(transcript, source_kind="deepseek")

    assert len(result.conversations) == 1
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant"]


def test_parse_codex_jsonl_session(tmp_path: Path) -> None:
    session = tmp_path / "codex.jsonl"
    session.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "timestamp": "2026-06-27T01:00:00Z",
                        "type": "session_meta",
                        "payload": {"id": "codex-1", "cwd": "Y:\\LLM", "model": "gpt-5"},
                    }
                ),
                json.dumps(
                    {
                        "timestamp": "2026-06-27T01:01:00Z",
                        "type": "response_item",
                        "payload": {
                            "type": "message",
                            "role": "user",
                            "content": [
                                {
                                    "type": "input_text",
                                    "text": "<environment_context><cwd>Y:\\LLM</cwd></environment_context>",
                                }
                            ],
                        },
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "timestamp": "2026-06-27T01:02:00Z",
                        "type": "response_item",
                        "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "继续"}]},
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )

    result = parse_agent_logs(tmp_path, source_kind="codex")

    assert len(result.conversations) == 1
    assert result.conversations[0].source_conversation_id == "codex-1"
    assert result.conversations[0].title == "继续"
    assert result.conversations[0].messages[1].content == "继续"


def test_parse_claude_code_jsonl_session(tmp_path: Path) -> None:
    session = tmp_path / "claude.jsonl"
    session.write_text(
        json.dumps(
            {
                "type": "user",
                "sessionId": "claude-1",
                "cwd": "Y:\\",
                "message": {"role": "user", "content": "扫描 Claude Code"},
                "timestamp": "2026-06-27T02:00:00Z",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_agent_logs(tmp_path, source_kind="claude_code")

    assert len(result.conversations) == 1
    assert result.conversations[0].source_conversation_id == "claude-1"
    assert result.conversations[0].messages[0].content == "扫描 Claude Code"


def test_parse_claude_code_skips_command_caveat_for_title(tmp_path: Path) -> None:
    session = tmp_path / "claude-caveat.jsonl"
    session.write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "claude-2",
                        "message": {
                            "role": "user",
                            "content": "<local-command-caveat>Caveat</local-command-caveat>",
                        },
                        "timestamp": "2026-06-27T02:00:00Z",
                    },
                    ensure_ascii=False,
                ),
                json.dumps(
                    {
                        "type": "user",
                        "sessionId": "claude-2",
                        "message": {"role": "user", "content": "真正的 Claude Code 任务"},
                        "timestamp": "2026-06-27T02:01:00Z",
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )

    result = parse_agent_logs(tmp_path, source_kind="claude_code")

    assert len(result.conversations) == 1
    assert result.conversations[0].title == "真正的 Claude Code 任务"
