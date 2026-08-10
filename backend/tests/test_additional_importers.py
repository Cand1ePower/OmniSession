from __future__ import annotations

import json
from pathlib import Path

from app.importers.agent_logs import parse_agent_logs
from app.importers.antigravity import parse_antigravity_sessions
from app.importers.grok import parse_grok_sessions
from app.importers.vendor_files import parse_vendor_export


def test_parse_antigravity_workspace_chat_store(tmp_path: Path) -> None:
    import sqlite3

    workspace = tmp_path / "workspaceStorage" / "workspace-one"
    workspace.mkdir(parents=True)
    (workspace / "workspace.json").write_text(json.dumps({"folder": r"Y:\LLM\ALL-ai-in"}), encoding="utf-8")
    connection = sqlite3.connect(workspace / "state.vscdb")
    connection.execute("CREATE TABLE ItemTable (key TEXT PRIMARY KEY, value BLOB)")
    connection.execute(
        "INSERT INTO ItemTable(key, value) VALUES (?, ?)",
        (
            "chat.ChatSessionStore.session-one",
            json.dumps(
                {
                    "id": "session-one",
                    "title": "检查 Antigravity 导入",
                    "createdAt": "2026-07-30T08:00:00Z",
                    "messages": [
                        {"id": "u1", "role": "user", "content": "读取本地会话"},
                        {"id": "a1", "role": "assistant", "content": "已找到工作区"},
                    ],
                },
                ensure_ascii=False,
            ),
        ),
    )
    connection.commit()
    connection.close()

    result = parse_antigravity_sessions(tmp_path / "workspaceStorage")

    assert len(result.conversations) == 1
    conversation = result.conversations[0]
    assert conversation.source_kind == "antigravity"
    assert conversation.title == "检查 Antigravity 导入"
    assert conversation.metadata["cwd"] == r"Y:\LLM\ALL-ai-in"
    assert [message.content for message in conversation.messages] == ["读取本地会话", "已找到工作区"]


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


def test_parse_deepseek_message_export_splits_by_chat_id(tmp_path: Path) -> None:
    export = tmp_path / "deepseek.json"
    export.write_text(
        json.dumps(
            {
                "messages": [
                    {"chat_id": "chat-1", "role": "user", "content": "第一场问题"},
                    {"chat_id": "chat-1", "role": "assistant", "content": "第一场回答"},
                    {"chat_id": "chat-2", "role": "user", "content": "第二场问题"},
                    {"chat_id": "chat-2", "role": "assistant", "content": "第二场回答"},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 2
    assert [conversation.source_conversation_id for conversation in result.conversations] == ["chat-1", "chat-2"]
    assert [message.content for message in result.conversations[0].messages] == ["第一场问题", "第一场回答"]
    assert [message.content for message in result.conversations[1].messages] == ["第二场问题", "第二场回答"]


def test_parse_deepseek_sessions_and_messages_export(tmp_path: Path) -> None:
    export = tmp_path / "deepseek-sessions.json"
    export.write_text(
        json.dumps(
            {
                "sessions": [
                    {"id": "s-1", "title": "导入 DeepSeek"},
                    {"id": "s-2", "title": "整理项目"},
                ],
                "messages": [
                    {"chat_session_id": "s-1", "role": "USER", "content": "怎么导出？"},
                    {"chat_session_id": "s-1", "role": "ASSISTANT", "content": "去数据管理下载。"},
                    {"chat_session_id": "s-2", "role": "USER", "content": "列一下任务。"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 2
    assert [conversation.title for conversation in result.conversations] == ["导入 DeepSeek", "整理项目"]
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant"]


def test_parse_deepseek_prompt_response_pairs(tmp_path: Path) -> None:
    export = tmp_path / "deepseek-pairs.json"
    export.write_text(
        json.dumps(
            {
                "id": "pair-1",
                "title": "DeepSeek 成对消息",
                "history": [
                    {"prompt": "第一问", "response": "第一答"},
                    {"prompt": "第二问", "response": "第二答"},
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 1
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant", "user", "assistant"]
    assert [message.content for message in result.conversations[0].messages] == ["第一问", "第一答", "第二问", "第二答"]


def test_parse_deepseek_question_answer_list(tmp_path: Path) -> None:
    export = tmp_path / "deepseek-qa.json"
    export.write_text(
        json.dumps(
            [
                {"conversation_id": "qa-1", "question": "怎么导入？", "answer": "拖入导出的文件。"},
                {"conversation_id": "qa-1", "question": "怎么搜索？", "answer": "在顶部输入关键词。"},
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 1
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant", "user", "assistant"]
    assert result.conversations[0].messages[0].content == "怎么导入？"
    assert result.conversations[0].messages[1].content == "拖入导出的文件。"


def test_parse_deepseek_wrapped_message_objects(tmp_path: Path) -> None:
    export = tmp_path / "deepseek-wrapped.json"
    export.write_text(
        json.dumps(
            {
                "chat_messages": [
                    {"chat_session_id": "wrap-1", "message": {"role": "user", "content": "用户消息"}},
                    {"chat_session_id": "wrap-1", "message": {"role": "assistant", "content": "助手消息"}},
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 1
    assert result.conversations[0].source_conversation_id == "wrap-1"
    assert [message.role for message in result.conversations[0].messages] == ["user", "assistant"]
    assert [message.content for message in result.conversations[0].messages] == ["用户消息", "助手消息"]


def test_parse_deepseek_official_mapping_export(tmp_path: Path) -> None:
    export = tmp_path / "conversations.json"
    export.write_text(
        json.dumps(
            [
                {
                    "id": "official-1",
                    "title": "官方 DeepSeek 导出",
                    "inserted_at": "2026-04-02T21:48:24.388000+08:00",
                    "updated_at": "2026-04-02T21:48:44.204000+08:00",
                    "mapping": {
                        "root": {"id": "root", "parent": None, "children": ["1"], "message": None},
                        "1": {
                            "id": "1",
                            "parent": "root",
                            "children": ["2"],
                            "message": {
                                "model": "deepseek-chat",
                                "inserted_at": "2026-04-02T21:48:24.388000+08:00",
                                "fragments": [{"type": "REQUEST", "content": "用户第一问"}],
                            },
                        },
                        "2": {
                            "id": "2",
                            "parent": "1",
                            "children": [],
                            "message": {
                                "model": "deepseek-chat",
                                "inserted_at": "2026-04-02T21:48:24.389000+08:00",
                                "fragments": [
                                    {"type": "SEARCH", "results": [{"title": "不应进入主消息"}]},
                                    {"type": "THINK", "content": "简短推理"},
                                    {"type": "RESPONSE", "content": "助手第一答"},
                                ],
                            },
                        },
                    },
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    result = parse_vendor_export(export, source_kind="deepseek")

    assert result.errors == []
    assert len(result.conversations) == 1
    assert result.conversations[0].source_conversation_id == "official-1"
    assert result.conversations[0].title == "官方 DeepSeek 导出"
    assert [message.role for message in result.conversations[0].messages] == ["user", "reasoning", "assistant"]
    assert [message.content for message in result.conversations[0].messages] == ["用户第一问", "简短推理", "助手第一答"]


def test_agent_sessions_use_real_titles_from_index(tmp_path: Path) -> None:
    # Codex:~/.codex/session_index.jsonl 的 thread_name 是会话列表里的真实标题。
    codex_home = tmp_path / "codex-home"
    sessions_root = codex_home / "sessions"
    sessions_root.mkdir(parents=True)
    (codex_home / "session_index.jsonl").write_text(
        json.dumps({"id": "codex-title-1", "thread_name": "全面了解项目", "updated_at": "2026-07-26T00:00:00Z"}, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    (sessions_root / "s.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"timestamp": "2026-07-26T01:00:00Z", "type": "session_meta", "payload": {"id": "codex-title-1", "cwd": "Y:\\LLM"}}),
                json.dumps(
                    {
                        "timestamp": "2026-07-26T01:01:00Z",
                        "type": "response_item",
                        "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "第一句话不是标题"}]},
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )
    result = parse_agent_logs(sessions_root, source_kind="codex")
    assert result.conversations[0].title == "全面了解项目"

    # Claude Code:~/.claude/sessions/*.json 的 name 是会话名。
    claude_home = tmp_path / "claude-home"
    projects_root = claude_home / "projects" / "Y--proj"
    projects_root.mkdir(parents=True)
    (claude_home / "sessions").mkdir()
    (claude_home / "sessions" / "12345.json").write_text(
        json.dumps({"sessionId": "cc-title-1", "cwd": "Y:\\LLM", "name": "all-ai-in-ad"}, ensure_ascii=False),
        encoding="utf-8",
    )
    (projects_root / "cc-title-1.jsonl").write_text(
        json.dumps(
            {
                "type": "user",
                "sessionId": "cc-title-1",
                "timestamp": "2026-07-26T01:00:00Z",
                "message": {"role": "user", "content": "随便说点什么"},
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    # 扫描根是 projects 目录:sessions 索引在 projects 的上一级(claude-home)。
    result = parse_agent_logs(claude_home / "projects", source_kind="claude_code")
    assert result.conversations[0].title == "all-ai-in-ad"


def test_project_from_cwd_guards() -> None:
    from app.core.normalize import project_from_cwd

    assert project_from_cwd("Y:\\LLM\\ALL-ai-in") == "ALL-ai-in"
    assert project_from_cwd("/home/user/myproj") == "myproj"
    # 无信息量的路径不应变成项目名:盘符根、用户主目录、空值。
    assert project_from_cwd("C:\\") == ""
    assert project_from_cwd("C:") == ""
    assert project_from_cwd("C:\\Users\\Foo") == ""
    assert project_from_cwd("/home/foo") == ""
    assert project_from_cwd("") == ""


def test_agent_sessions_auto_project_from_cwd(tmp_path: Path) -> None:
    from app.core.normalize import normalize_conversation

    codex_dir = tmp_path / "sessions"
    codex_dir.mkdir()
    (codex_dir / "s.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"timestamp": "2026-07-26T01:00:00Z", "type": "session_meta", "payload": {"id": "cwd-1", "cwd": "Y:\\LLM\\ALL-ai-in"}}),
                json.dumps(
                    {
                        "timestamp": "2026-07-26T01:01:00Z",
                        "type": "response_item",
                        "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "干活"}]},
                    },
                    ensure_ascii=False,
                ),
            ]
        ),
        encoding="utf-8",
    )
    result = parse_agent_logs(codex_dir, source_kind="codex")
    normalized = normalize_conversation(result.conversations[0], tag_rules=[], project_rules=[])
    # cwd 末级目录即项目;Windows 与 POSIX 分隔符都要能切。
    assert normalized.project == "ALL-ai-in"

    posix = normalize_conversation(
        result.conversations[0],
        tag_rules=[],
        project_rules=[],
    )
    assert posix.project == "ALL-ai-in"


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
    assert result.conversations[0].created_at == "2026-06-27T02:00:00Z"
    assert result.conversations[0].messages[0].content == "扫描 Claude Code"


def test_parse_grok_cli_updates_and_chat_history(tmp_path: Path) -> None:
    sessions = tmp_path / "grok" / "sessions" / "Y%3A%5CLLM%5CALL-ai-in" / "grok-session-1"
    sessions.mkdir(parents=True)
    (sessions / "summary.json").write_text(
        json.dumps(
            {
                "info": {"id": "grok-session-1", "cwd": r"Y:\LLM\ALL-ai-in"},
                "generated_title": "Grok 导入测试",
                "created_at": "2026-08-10T10:00:00Z",
                "updated_at": "2026-08-10T10:01:00Z",
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    updates = [
        {"timestamp": 1786356000, "method": "session/update", "params": {"update": {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "请读取"}}}},
        {"timestamp": 1786356000, "method": "session/update", "params": {"update": {"sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": " Grok CLI"}}}},
        {"timestamp": 1786356001, "method": "session/update", "params": {"update": {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "internal"}}}},
        {"timestamp": 1786356002, "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "已找到"}}}},
        {"timestamp": 1786356002, "method": "session/update", "params": {"update": {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "本地会话。"}}}},
        {"timestamp": 1786356003, "method": "session/update", "params": {"update": {"sessionUpdate": "turn_completed"}}},
    ]
    (sessions / "updates.jsonl").write_text(
        "\n".join(json.dumps(item, ensure_ascii=False) for item in updates),
        encoding="utf-8",
    )

    result = parse_grok_sessions(tmp_path / "grok" / "sessions")

    assert result.errors == []
    assert len(result.conversations) == 1
    conversation = result.conversations[0]
    assert conversation.source_kind == "grok"
    assert conversation.source_conversation_id == "grok-session-1"
    assert conversation.title == "Grok 导入测试"
    assert conversation.metadata["cwd"] == r"Y:\LLM\ALL-ai-in"
    assert [message.role for message in conversation.messages] == ["user", "assistant"]
    assert [message.content for message in conversation.messages] == ["请读取 Grok CLI", "已找到本地会话。"]


def test_parse_grok_cli_falls_back_to_chat_history(tmp_path: Path) -> None:
    session = tmp_path / "sessions" / "workspace" / "grok-session-2"
    session.mkdir(parents=True)
    (session / "summary.json").write_text(
        json.dumps({"info": {"id": "grok-session-2"}}, ensure_ascii=False),
        encoding="utf-8",
    )
    (session / "chat_history.jsonl").write_text(
        "\n".join(
            [
                json.dumps({"type": "system", "content": "ignore"}),
                json.dumps({"type": "user", "content": [{"type": "text", "text": "旧格式问题"}]}, ensure_ascii=False),
                json.dumps({"type": "assistant", "content": "旧格式回答"}, ensure_ascii=False),
            ]
        ),
        encoding="utf-8",
    )

    result = parse_grok_sessions(tmp_path / "sessions")

    assert len(result.conversations) == 1
    assert [message.content for message in result.conversations[0].messages] == ["旧格式问题", "旧格式回答"]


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
