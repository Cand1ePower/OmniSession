from __future__ import annotations

import json
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from fastapi.testclient import TestClient

from app.config import settings
from app.core.llm_provider import LLMResult
from app.db.connection import get_connection
from app.db.repository import ImportedConversation, ImportedMessage, insert_conversation
from app.db.schema import init_db
from app.main import app, create_app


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

    page_response = client.get("/api/conversations/page", params={"limit": 1, "offset": 0})
    assert page_response.status_code == 200
    page = page_response.json()
    assert page["total"] == 1
    assert page["limit"] == 1
    assert page["offset"] == 0
    assert page["has_more"] is False
    assert page["items"][0]["title"] == "Local memory"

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

    # 收藏:打星 → 详情/列表可见 → 仅收藏过滤生效 → 取消后过滤为空。
    conversation_id = conversations[0]["id"]
    starred = client.patch(f"/api/conversations/{conversation_id}", json={"starred": True})
    assert starred.status_code == 200
    assert starred.json()["starred"] is True
    starred_page = client.get("/api/conversations/page", params={"starred": True}).json()
    assert starred_page["total"] == 1
    assert starred_page["items"][0]["starred"] is True
    unstarred = client.patch(f"/api/conversations/{conversation_id}", json={"starred": False})
    assert unstarred.json()["starred"] is False
    assert client.get("/api/conversations/page", params={"starred": True}).json()["total"] == 0


def test_local_agent_project_groups_use_full_filtered_counts(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "agent-project-groups.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (1, 'codex', 'Codex', '', 'codex-source')"
        )
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (2, 'claude_code', 'Claude Code', '', 'claude-source')"
        )

        def add_agent_conversation(
            source_id: int,
            source_kind: str,
            platform: str,
            source_id_suffix: str,
            project: str,
            cwd: str,
        ) -> None:
            conversation = ImportedConversation(
                source_kind=source_kind,
                source_conversation_id=f"{source_kind}-{source_id_suffix}",
                title=f"{platform} {source_id_suffix}",
                created_at=f"2026-07-{20 + int(source_id_suffix)}T10:00:00+00:00",
                updated_at=f"2026-07-{20 + int(source_id_suffix)}T10:00:00+00:00",
                metadata={"cwd": cwd},
                raw={},
                content_hash=f"{source_kind}-{source_id_suffix}-hash",
                platform=platform,
                source_type="local_agent",
                project=project,
                messages=[
                    ImportedMessage(
                        None,
                        0,
                        "user",
                        f"{platform} message {source_id_suffix}",
                        None,
                        {},
                        {},
                        f"{source_kind}-{source_id_suffix}-message",
                    )
                ],
            )
            assert insert_conversation(connection, source_id=source_id, conversation=conversation)

        add_agent_conversation(1, "codex", "Codex", "1", "legacy-rule-name", r"Y:\LLM\ALL-ai-in")
        add_agent_conversation(1, "codex", "Codex", "2", "legacy-rule-name", r"Y:\LLM\ALL-ai-in")
        add_agent_conversation(1, "codex", "Codex", "3", "same-leaf", r"C:\Archive\ALL-ai-in")
        add_agent_conversation(2, "claude_code", "Claude Code", "4", "wrong-project", r"Y:\CandlePower\flight")
        connection.commit()

    client = TestClient(app)
    codex_page = client.get("/api/conversations/page", params={"platform": "Codex", "limit": 1}).json()
    assert codex_page["total"] == 3
    assert len(codex_page["items"]) == 1
    assert {
        row["workspace_path"]: (row["project"], row["conversation_count"])
        for row in codex_page["project_groups"]
    } == {
        r"Y:\LLM\ALL-ai-in": ("ALL-ai-in", 2),
        r"C:\Archive\ALL-ai-in": ("ALL-ai-in", 1),
    }
    assert codex_page["items"][0]["workspace_path"]

    selected_directory = client.get(
        "/api/conversations/page",
        params={"platform": "Codex", "workspace_path": r"Y:\LLM\ALL-ai-in"},
    ).json()
    assert selected_directory["total"] == 2
    assert all(item["workspace_path"] == r"Y:\LLM\ALL-ai-in" for item in selected_directory["items"])

    claude_page = client.get("/api/conversations/page", params={"platform": "Claude Code"}).json()
    assert claude_page["total"] == 1
    assert claude_page["project_groups"][0]["project"] == "flight"
    assert claude_page["project_groups"][0]["workspace_path"] == r"Y:\CandlePower\flight"


def test_source_sync_status_reports_recent_import(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "sync-status.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(app)

    # 尚未导入任何来源:所有已知来源都返回"从未同步"。
    empty = client.get("/api/sources/status")
    assert empty.status_code == 200
    empty_rows = {row["kind"]: row for row in empty.json()}
    assert set(empty_rows) == {"chatgpt", "gemini", "deepseek", "claude", "codex", "claude_code", "antigravity", "grok"}
    assert all(row["last_sync_at"] is None and row["conversation_count"] == 0 for row in empty_rows.values())

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-sync",
                        "title": "Sync status check",
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["hello"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["world"]}},
                        ],
                    }
                ]
            ),
        )
    with zip_path.open("rb") as file:
        import_response = client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})
    assert import_response.status_code == 200

    response = client.get("/api/sources/status")
    assert response.status_code == 200
    rows = {row["kind"]: row for row in response.json()}
    chatgpt = rows["chatgpt"]
    assert chatgpt["last_sync_at"] is not None
    assert chatgpt["last_sync_status"] == "success"
    assert chatgpt["last_imported_items"] == 1
    assert chatgpt["conversation_count"] == 1
    assert chatgpt["days_since_sync"] == 0
    # 未导入过的来源仍然是"从未同步"。
    assert rows["codex"]["last_sync_at"] is None
    assert rows["codex"]["days_since_sync"] is None


def test_grok_scan_waits_for_another_scan_before_touching_sqlite(tmp_path: Path) -> None:
    from app.api import routes

    settings.database_path = tmp_path / "grok-scan-lock.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    session_dir = tmp_path / "sessions" / "session-1"
    session_dir.mkdir(parents=True)
    (session_dir / "summary.json").write_text(
        json.dumps({"info": {"id": "session-1"}, "generated_title": "锁测试"}),
        encoding="utf-8",
    )
    (session_dir / "updates.jsonl").write_text(
        "\n".join(
            [
                json.dumps(
                    {
                        "params": {
                            "update": {"sessionUpdate": "user_message_chunk", "content": "用户消息"}
                        }
                    }
                ),
                json.dumps({"params": {"update": {"sessionUpdate": "turn_completed"}}}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )

    routes._DATABASE_WRITE_LOCK.acquire()
    try:
        with ThreadPoolExecutor(max_workers=1) as executor:
            future = executor.submit(routes._scan_grok, path=session_dir.parent)
            time.sleep(0.1)
            assert not future.done()
            routes._DATABASE_WRITE_LOCK.release()
            result = future.result(timeout=5)
    finally:
        if routes._DATABASE_WRITE_LOCK.locked():
            routes._DATABASE_WRITE_LOCK.release()

    assert result.status == "success"
    assert result.imported_items == 1


def test_enhanced_search_message_locating_terms_and_days(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "search-upgrade.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    import time as time_module
    from datetime import date, timedelta
    from datetime import datetime as datetime_module

    recent_epoch = time_module.time() - 3600
    old_epoch = datetime_module.fromisoformat((date.today() - timedelta(days=400)).isoformat()).timestamp()

    zip_path = tmp_path / "search.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-search-0",
                        "title": "本地记忆系统设计",
                        "create_time": recent_epoch,
                        "update_time": recent_epoch,
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["先聊聊架构"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["记忆系统的核心是检索速度"]}},
                            {"id": "m3", "role": "user", "content": {"parts": ["好的"]}},
                        ],
                    },
                    {
                        "id": "conv-search-1",
                        "title": "一年前的记忆讨论",
                        "create_time": old_epoch,
                        "update_time": old_epoch,
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["记忆系统旧话题"]}},
                        ],
                    },
                ],
                ensure_ascii=False,
            ),
        )

    client = TestClient(app)
    with zip_path.open("rb") as file:
        import_response = client.post("/api/imports/chatgpt", files={"file": ("search.zip", file, "application/zip")})
    assert import_response.status_code == 200
    assert import_response.json()["imported_items"] == 2

    # 中文子串 + 内容命中返回具体消息 id(前端据此滚动定位)。
    rows = client.get("/api/search/enhanced", params={"q": "检索速度"}).json()
    assert len(rows) == 1
    assert rows[0]["match_type"] == "clean_content"
    assert rows[0]["message_id"] is not None
    with get_connection(settings.database_path) as connection:
        content = connection.execute("SELECT content FROM messages WHERE id = ?", (rows[0]["message_id"],)).fetchone()["content"]
    assert "检索速度" in content

    # 多关键词 AND:两个词都命中才返回。
    assert len(client.get("/api/search/enhanced", params={"q": "记忆 检索"}).json()) == 1
    assert client.get("/api/search/enhanced", params={"q": "记忆 不存在词"}).json() == []

    # 时间过滤:days=30 排除一年前的对话。
    all_rows = client.get("/api/search/enhanced", params={"q": "记忆"}).json()
    assert len(all_rows) == 2
    recent_rows = client.get("/api/search/enhanced", params={"q": "记忆", "days": 30}).json()
    assert len(recent_rows) == 1
    assert recent_rows[0]["title"] == "本地记忆系统设计"


def test_mojibake_data_quality_preview_and_repair(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "mojibake.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-mojibake",
                        "title": "Original title",
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["批量获取企业文档"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["可以先做 data quality scan。"]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )

    client = TestClient(app)
    with zip_path.open("rb") as file:
        import_response = client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})
    assert import_response.status_code == 200
    conversation_id = client.get("/api/conversations").json()[0]["id"]

    bad_title = "æ¹éè·åä¼ä¸ææ¡£"
    bad_tag = "ç¼ç¨å¼å"
    with get_connection(settings.database_path) as connection:
        connection.execute(
            "UPDATE conversations SET title = ?, original_title = ?, tags_json = ? WHERE id = ?",
            (bad_title, bad_title, json.dumps([bad_tag], ensure_ascii=False), conversation_id),
        )
        connection.execute("UPDATE message_fts SET title = ? WHERE conversation_id = ?", (bad_title, conversation_id))

    preview = client.get("/api/data-quality/mojibake", params={"limit": 10})
    assert preview.status_code == 200
    preview_json = preview.json()
    assert preview_json["affected_conversations"] == 1
    assert any(sample["after"] == "批量获取企业文档" for sample in preview_json["samples"])

    dry_run = client.post("/api/data-quality/mojibake/repair", json={"limit": 10, "dry_run": True})
    assert dry_run.status_code == 200
    assert dry_run.json()["changed_conversations"] == 1
    assert client.get(f"/api/conversations/{conversation_id}").json()["title"] == bad_title

    repair = client.post("/api/data-quality/mojibake/repair", json={"limit": 10, "dry_run": False})
    assert repair.status_code == 200
    assert repair.json()["changed_conversations"] == 1
    detail = client.get(f"/api/conversations/{conversation_id}").json()
    assert detail["title"] == "批量获取企业文档"
    assert detail["original_title"] == "批量获取企业文档"
    assert detail["tags"] == ["编程开发"]
    assert client.get("/api/search", params={"q": "scan"}).json()[0]["title"] == "批量获取企业文档"


def test_rule_settings_apply_to_imports_and_existing_conversations(tmp_path: Path, monkeypatch) -> None:
    # 标签系统已随产品决策下线(UI 摘除 + 端点降级),规则能力保留在进阶模式下验证。
    monkeypatch.setattr(settings, "enable_advanced", True)
    settings.database_path = tmp_path / "rules.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(create_app())
    tag_rules = [
        {"tag": "本地规则标签", "keywords": ["AcmeMemory"]},
        {"tag": "代码调试", "keywords": ["traceback"]},
    ]
    tag_response = client.put("/api/settings/tag-rules", json=tag_rules)
    assert tag_response.status_code == 200
    assert client.get("/api/settings/tag-rules").json()[0]["tag"] == "本地规则标签"

    zip_path = tmp_path / "rules.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-rules",
                        "title": "AcmeMemory import",
                        "messages": [
                            {"id": "r1", "role": "user", "content": {"parts": ["请规划 AcmeMemory 的设置页"]}},
                            {"id": "r2", "role": "assistant", "content": {"parts": ["可以先做规则配置。"]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )
    with zip_path.open("rb") as file:
        import_response = client.post("/api/imports/chatgpt", files={"file": ("rules.zip", file, "application/zip")})
    assert import_response.status_code == 200
    imported = client.get("/api/conversations").json()[0]
    assert imported["tags"] == ["本地规则标签"]
    assert imported["project"] == ""

    with get_connection(settings.database_path) as connection:
        connection.execute(
            "UPDATE conversations SET title = ?, clean_content = ?, tags_json = ?, project = ? WHERE id = ?",
            ("traceback debug", "traceback in local worker", "[]", "", imported["id"]),
        )
    apply_response = client.post("/api/settings/rules/apply", json={"limit": 100, "overwrite_tags": True, "overwrite_project": False})
    assert apply_response.status_code == 200
    assert apply_response.json()["updated_conversations"] == 1
    detail = client.get(f"/api/conversations/{imported['id']}").json()
    assert detail["tags"] == ["代码调试"]
    assert detail["project"] == ""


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


def test_dashboard_and_enhanced_list_use_normalized_fields(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "dashboard.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-dashboard",
                        "title": "FastAPI RAG dashboard",
                        "create_time": 1700000000,
                        "update_time": 1700000100,
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["用 FastAPI 做 RAG Dashboard"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["可以先做统计看板"]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )

    client = TestClient(app)
    with zip_path.open("rb") as file:
        response = client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})
    assert response.status_code == 200
    with get_connection(settings.database_path) as connection:
        connection.execute("UPDATE conversations SET created_at = datetime('now'), updated_at = datetime('now')")
        connection.commit()

    dashboard = client.get("/api/dashboard")
    assert dashboard.status_code == 200
    dashboard_json = dashboard.json()
    assert dashboard_json["total_conversations"] == 1
    assert dashboard_json["total_messages"] == 2
    assert dashboard_json["user_messages"] == 1
    assert dashboard_json["assistant_messages"] == 1
    assert dashboard_json["platforms"][0]["platform"] == "ChatGPT"
    assert len(dashboard_json["trend_7d"]) == 7
    assert len(dashboard_json["trend_30d"]) == 30
    assert len(dashboard_json["trend_12m"]) == 12
    assert dashboard_json["trend_7d"][-1]["conversation_count"] == 1
    assert dashboard_json["trend_7d"][-1]["user_message_count"] == 1
    assert dashboard_json["trend_7d"][-1]["assistant_message_count"] == 1
    assert all(point["conversation_count"] == 0 for point in dashboard_json["trend_7d"][:-1])

    list_response = client.get("/api/conversations", params={"platform": "ChatGPT", "tag": "AI / RAG / Agent", "q": "FastAPI"})
    assert list_response.status_code == 200
    conversations = list_response.json()
    assert len(conversations) == 1
    assert conversations[0]["platform"] == "ChatGPT"
    assert "编程开发" in conversations[0]["tags"]
    assert "AI / RAG / Agent" in conversations[0]["tags"]


def test_dashboard_uses_updated_at_when_created_at_is_missing(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "dashboard-activity-fallback.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (1, 'claude_code', 'Claude Code', '', 'claude-code-source')"
        )
        for index, updated_at in enumerate(("2026-07-26T10:00:00Z", "2026-08-04T10:00:00Z")):
            conversation = ImportedConversation(
                source_kind="claude_code",
                source_conversation_id=f"claude-activity-{index}",
                title=f"Claude Code activity {index}",
                created_at=None,
                updated_at=updated_at,
                metadata={},
                raw={},
                content_hash=f"claude-activity-hash-{index}",
                messages=[],
                platform="Claude Code",
                source_type="local_agent",
            )
            assert insert_conversation(connection, source_id=1, conversation=conversation)
        connection.commit()

    dashboard = TestClient(app).get("/api/dashboard", params={"platform": "Claude Code"})

    assert dashboard.status_code == 200
    dashboard_json = dashboard.json()
    assert dashboard_json["earliest_conversation_at"].startswith("2026-07-26")
    trend_30d = dashboard_json["trend_30d"]
    assert sum(point["conversation_count"] for point in trend_30d) == 2
    assert next(point for point in trend_30d if point["period"] == "2026-07-26")["conversation_count"] == 1
    assert next(point for point in trend_30d if point["period"] == "2026-08-04")["conversation_count"] == 1


def test_tags_projects_analysis_queue_prompts_and_llm_settings(tmp_path: Path, monkeypatch) -> None:
    # 进阶接口(分析队列/待办/知识/prompts/语义)只在 AIMEM_ADVANCED=1 时挂载,
    # 模块级 app 是 import 时构建的,这里必须重新 create_app()。
    monkeypatch.setattr(settings, "enable_advanced", True)
    settings.database_path = tmp_path / "batch-two.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    zip_path = tmp_path / "chatgpt.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-batch-two",
                        "title": "LangGraph 项目规划",
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": ["用 LangGraph 规划项目路线图"]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["先建立项目管理页面"]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )

    client = TestClient(create_app())
    with zip_path.open("rb") as file:
        import_response = client.post("/api/imports/chatgpt", files={"file": ("chatgpt.zip", file, "application/zip")})
    assert import_response.status_code == 200

    conversations = client.get("/api/conversations").json()
    conversation_id = conversations[0]["id"]

    tag_response = client.get("/api/tags")
    assert tag_response.status_code == 200
    tag_names = {item["tag"] for item in tag_response.json()}
    assert "AI / RAG / Agent" in tag_names
    assert "项目规划" in tag_names

    project_create = client.post("/api/projects", json={"name": "AI 对话复盘系统", "summary": "第二批功能"})
    assert project_create.status_code == 200
    assert project_create.json()["name"] == "AI 对话复盘系统"

    assign_response = client.patch(
        f"/api/conversations/{conversation_id}/project",
        json={"project": "AI 对话复盘系统"},
    )
    assert assign_response.status_code == 200
    assert assign_response.json()["project"] == "AI 对话复盘系统"

    project_detail = client.get("/api/projects/AI 对话复盘系统")
    assert project_detail.status_code == 200
    assert project_detail.json()["conversation_count"] == 1
    assert project_detail.json()["conversations"][0]["id"] == conversation_id

    enqueue_response = client.post("/api/analysis/enqueue", json={"conversation_ids": [conversation_id]})
    assert enqueue_response.status_code == 200
    assert enqueue_response.json() == {"created_jobs": 1, "skipped_items": 0}

    jobs_response = client.get("/api/analysis/jobs")
    assert jobs_response.status_code == 200
    jobs = jobs_response.json()
    assert jobs[0]["conversation_id"] == conversation_id
    assert jobs[0]["status"] == "pending"

    queue_response = client.get("/api/analysis-queue")
    assert queue_response.status_code == 200
    assert queue_response.json()["pending"] == 1

    pause_response = client.post("/api/analysis-queue/control", json={"action": "pause_pending"})
    assert pause_response.status_code == 200
    assert pause_response.json()["changed_jobs"] == 1
    assert pause_response.json()["queue"]["paused"] == 1

    paused_run = client.post(f"/api/analysis/jobs/{jobs[0]['id']}/run")
    assert paused_run.status_code == 409

    resume_response = client.post("/api/analysis-queue/control", json={"action": "resume_paused"})
    assert resume_response.status_code == 200
    assert resume_response.json()["changed_jobs"] == 1
    assert resume_response.json()["queue"]["pending"] == 1

    prompts_response = client.get("/api/prompts")
    assert prompts_response.status_code == 200
    assert "conversation_analysis_v1" in {item["name"] for item in prompts_response.json()}

    llm_validate_missing = client.post("/api/settings/llm/validate")
    assert llm_validate_missing.status_code == 200
    assert llm_validate_missing.json()["ok"] is False
    assert "base_url" in llm_validate_missing.json()["message"]

    settings_response = client.put(
        "/api/settings/llm",
        json={
            "provider": "openai_compatible",
            "base_url": "https://example.test/v1",
            "model": "demo-model",
            "api_key": "secret",
            "temperature": 0.1,
            "max_output_tokens": 800,
            "timeout_seconds": 30,
        },
    )
    assert settings_response.status_code == 200
    settings_json = settings_response.json()
    assert settings_json["api_key_configured"] is True
    assert "api_key" not in settings_json or settings_json["api_key"] is None
    llm_validate = client.post("/api/settings/llm/validate")
    assert llm_validate.status_code == 200
    assert llm_validate.json()["ok"] is True
    assert llm_validate.json()["model"] == "demo-model"

    settings_update = client.put(
        "/api/settings/llm",
        json={
            "provider": "openai_compatible",
            "base_url": "https://example.test/v1",
            "model": "changed-model",
            "temperature": 0.1,
            "max_output_tokens": 800,
            "timeout_seconds": 30,
        },
    )
    assert settings_update.status_code == 200
    assert settings_update.json()["api_key_configured"] is True

    embedding_settings = client.put(
        "/api/settings/embedding",
        json={
            "provider": "openai_compatible",
            "base_url": "https://example.test/v1",
            "model": "text-embedding-demo",
            "api_key": "embedding-secret",
            "timeout_seconds": 20,
            "dimensions": 256,
        },
    )
    assert embedding_settings.status_code == 200
    embedding_json = embedding_settings.json()
    assert embedding_json["provider"] == "openai_compatible"
    assert embedding_json["model"] == "text-embedding-demo"
    assert embedding_json["api_key_configured"] is True
    assert "api_key" not in embedding_json or embedding_json["api_key"] is None

    preferences = client.put(
        "/api/settings/app/preferences",
        json={"analysis_concurrency": 3, "backup_reminder_enabled": False},
    )
    assert preferences.status_code == 200
    assert preferences.json() == {
        "analysis_concurrency": 3,
        "backup_reminder_enabled": False,
        "auto_weekly_report": False,
        "auto_backup_enabled": False,
        "backup_dir": "",
    }

    app_settings = client.get("/api/settings/app")
    assert app_settings.status_code == 200
    assert app_settings.json()["embedding_provider"] == "openai_compatible"
    assert app_settings.json()["embedding_model"] == "text-embedding-demo"
    assert app_settings.json()["analysis_concurrency"] == 3
    assert app_settings.json()["backup_reminder_enabled"] is False

    reset_embedding = client.put("/api/settings/embedding", json={"provider": "local_hashing"})
    assert reset_embedding.status_code == 200
    assert reset_embedding.json()["model"] == "local-hashing-v1"
    embedding_validate = client.post("/api/settings/embedding/validate")
    assert embedding_validate.status_code == 200
    assert embedding_validate.json()["ok"] is True

    class FakeProvider:
        def generate_json(self, prompt: str, schema: dict | None = None) -> LLMResult:
            assert "Conversation metadata JSON" in prompt
            return LLMResult(
                output={
                    "generated_title": "AI 对话复盘路线",
                    "summary": "讨论 LangGraph 项目规划和项目管理页面。",
                    "topics": ["AI 对话管理", "项目规划"],
                    "tags": ["AI / RAG / Agent", "项目规划"],
                    "project_suggestion": "AI 对话复盘系统",
                    "intent": "功能规划",
                    "key_points": ["先建立项目管理页面"],
                    "decisions": ["先做本地统计闭环"],
                    "todo_items": ["实现分析队列执行"],
                    "reusable_knowledge": ["分析结果必须回溯原始对话"],
                    "risk_notes": ["不要导入时同步调用大模型"],
                },
                model_name="fake-model",
                token_usage={"prompt_tokens": 10, "completion_tokens": 20},
            )

    monkeypatch.setattr("app.api.routes.build_llm_provider", lambda value: FakeProvider())
    run_response = client.post(f"/api/analysis/jobs/{jobs[0]['id']}/run")
    assert run_response.status_code == 200
    run_json = run_response.json()
    assert run_json["job"]["status"] == "completed"
    assert run_json["analysis"]["summary"] == "讨论 LangGraph 项目规划和项目管理页面。"
    assert run_json["analysis"]["todo_items"] == ["实现分析队列执行"]

    analysis_response = client.get(f"/api/analysis/{conversation_id}")
    assert analysis_response.status_code == 200
    assert analysis_response.json()["model_name"] == "fake-model"

    detail_after_analysis = client.get(f"/api/conversations/{conversation_id}")
    assert detail_after_analysis.status_code == 200
    assert detail_after_analysis.json()["analysis_status"] == "completed"
    assert detail_after_analysis.json()["summary"] == "讨论 LangGraph 项目规划和项目管理页面。"
    assert detail_after_analysis.json()["analysis"]["decisions"] == ["先做本地统计闭环"]

    todos_response = client.get("/api/todos")
    assert todos_response.status_code == 200
    todos = todos_response.json()
    assert todos[0]["content"] == "实现分析队列执行"
    assert todos[0]["status"] == "open"
    assert todos[0]["conversation_id"] == conversation_id

    manual_update = client.patch(
        f"/api/conversations/{conversation_id}",
        json={
            "title": "手动修正标题",
            "summary": "人工确认后的摘要。",
            "tags": ["人工复核", "AI / RAG / Agent"],
            "project": "人工归档项目",
        },
    )
    assert manual_update.status_code == 200
    manual_json = manual_update.json()
    assert manual_json["title"] == "手动修正标题"
    assert manual_json["summary"] == "人工确认后的摘要。"
    assert manual_json["project"] == "人工归档项目"
    assert manual_json["tags"] == ["人工复核", "AI / RAG / Agent"]

    analysis_update = client.patch(
        f"/api/analysis/{conversation_id}",
        json={
            "summary": "分析摘要人工修正。",
            "todo_items": ["补齐手动编辑入口", "复查待办状态"],
            "risk_notes": ["人工修正不能覆盖原始对话"],
        },
    )
    assert analysis_update.status_code == 200
    assert analysis_update.json()["todo_items"] == ["补齐手动编辑入口", "复查待办状态"]

    todo_update = client.patch(
        f"/api/todos/{conversation_id}:todo:0",
        json={"content": "补齐待办状态编辑", "status": "doing"},
    )
    assert todo_update.status_code == 200
    assert todo_update.json()["content"] == "补齐待办状态编辑"
    assert todo_update.json()["status"] == "doing"

    updated_todos = client.get("/api/todos", params={"status": "doing"}).json()
    assert updated_todos[0]["content"] == "补齐待办状态编辑"
    assert updated_todos[0]["conversation_title"] == "手动修正标题"

    knowledge_response = client.get("/api/knowledge", params={"tag": "AI / RAG / Agent"})
    assert knowledge_response.status_code == 200
    knowledge = knowledge_response.json()
    assert knowledge[0]["content"] == "分析结果必须回溯原始对话"
    assert knowledge[0]["conversation_id"] == conversation_id

    timeline_response = client.get("/api/timeline", params={"grain": "day"})
    assert timeline_response.status_code == 200
    timeline = timeline_response.json()
    assert timeline[0]["conversation_count"] == 1
    assert timeline[0]["todo_count"] == 2
    assert timeline[0]["knowledge_count"] == 1
    assert timeline[0]["decision_count"] == 1
    assert timeline[0]["conversations"][0]["id"] == conversation_id

    report_response = client.post("/api/reports/generate", json={"report_type": "daily"})
    assert report_response.status_code == 200
    report = report_response.json()
    assert report["report_type"] == "daily"
    assert report["source_conversation_ids"] == [conversation_id]
    assert "补齐待办状态编辑" in report["markdown"]
    assert f"[#{conversation_id}]" in report["markdown"]

    reports_response = client.get("/api/reports")
    assert reports_response.status_code == 200
    assert reports_response.json()[0]["id"] == report["id"]

    markdown_response = client.get(f"/api/reports/{report['id']}/markdown")
    assert markdown_response.status_code == 200
    assert markdown_response.text == report["markdown"]

    enhanced_search = client.get("/api/search/enhanced", params={"q": "回溯原始对话"})
    assert enhanced_search.status_code == 200
    assert enhanced_search.json()[0]["conversation_id"] == conversation_id
    assert enhanced_search.json()[0]["match_type"] == "reusable_knowledge"

    semantic_rebuild = client.post("/api/semantic/index/rebuild", params={"force": True})
    assert semantic_rebuild.status_code == 200
    assert semantic_rebuild.json()["indexed_conversations"] == 1

    semantic_search = client.get("/api/semantic/search", params={"q": "分析结果回溯原始对话"})
    assert semantic_search.status_code == 200
    assert semantic_search.json()[0]["conversation_id"] == conversation_id

    similar_zip = tmp_path / "similar.zip"
    with zipfile.ZipFile(similar_zip, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": "conv-similar",
                        "title": "分析结果回溯策略",
                        "messages": [
                            {"id": "s1", "role": "user", "content": {"parts": ["分析结果必须回溯原始对话并沉淀知识"]}},
                            {"id": "s2", "role": "assistant", "content": {"parts": ["可以用来源对话 ID 保持可追踪。"]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )
    with similar_zip.open("rb") as file:
        similar_import = client.post("/api/imports/chatgpt", files={"file": ("similar.zip", file, "application/zip")})
    assert similar_import.status_code == 200
    similar_id = next(item["id"] for item in client.get("/api/conversations").json() if item["title"] == "分析结果回溯策略")
    similar_enqueue = client.post("/api/analysis/enqueue", json={"conversation_ids": [similar_id]})
    assert similar_enqueue.status_code == 200
    batch_run = client.post("/api/analysis-queue/run", json={"limit": 1})
    assert batch_run.status_code == 200
    assert batch_run.json()["attempted_jobs"] == 1
    assert batch_run.json()["completed_jobs"] == 1

    worker_start = client.post("/api/analysis-queue/worker/start", json={"interval_seconds": 0.5})
    assert worker_start.status_code == 200
    assert worker_start.json()["running"] is True
    assert worker_start.json()["batch_size"] == 3

    worker_status = client.get("/api/analysis-queue/worker")
    assert worker_status.status_code == 200
    assert worker_status.json()["running"] is True

    worker_stop = client.post("/api/analysis-queue/worker/stop")
    assert worker_stop.status_code == 200
    assert worker_stop.json()["running"] is False

    client.post("/api/semantic/index/rebuild", params={"force": True})
    similar_response = client.get(f"/api/semantic/similar/{conversation_id}")
    assert similar_response.status_code == 200
    assert similar_response.json()[0]["conversation_id"] == similar_id

    debug_response = client.get("/api/debug/logs")
    assert debug_response.status_code == 200
    debug_json = debug_response.json()
    assert debug_json["embedding_index"]["indexed_conversations"] == 2
    assert debug_json["import_tasks"]
    assert debug_json["analysis_jobs"]
    assert debug_json["llm_calls"][0]["status"] == "completed"

    conversation_markdown = client.get(f"/api/exports/conversations/{conversation_id}/markdown")
    assert conversation_markdown.status_code == 200
    assert "## AI 分析" in conversation_markdown.text
    assert "conversation:" in conversation_markdown.text

    todos_markdown = client.get("/api/exports/todos/markdown")
    assert todos_markdown.status_code == 200
    assert "补齐待办状态编辑" in todos_markdown.text

    project_markdown = client.get(f"/api/exports/projects/{quote('人工归档项目')}/markdown")
    assert project_markdown.status_code == 200
    assert "# 项目复盘：人工归档项目" in project_markdown.text
    assert "先做本地统计闭环" in project_markdown.text
    assert "补齐待办状态编辑" in project_markdown.text
    assert "分析结果必须回溯原始对话" in project_markdown.text
    assert f"conversation:{conversation_id}" in project_markdown.text

    backup_response = client.get("/api/backup/export")
    assert backup_response.status_code == 200
    assert backup_response.headers["content-type"] == "application/zip"
    backup_info_response = client.get("/api/backup/info")
    assert backup_info_response.status_code == 200
    assert backup_info_response.json()["latest_backup_at"]

    delete_response = client.post("/api/conversations/delete", json={"conversation_ids": [conversation_id]})
    assert delete_response.status_code == 200
    remaining_after_delete = client.get("/api/conversations").json()
    assert {item["id"] for item in remaining_after_delete} == {similar_id}

    restore_response = client.post(
        "/api/backup/restore",
        files={"file": ("backup.zip", backup_response.content, "application/zip")},
    )
    assert restore_response.status_code == 200
    restored = client.get("/api/conversations").json()
    assert conversation_id in {item["id"] for item in restored}


def _write_codex_session(path: Path, *, extra_message: str | None = None) -> None:
    lines = [
        json.dumps(
            {
                "timestamp": "2026-06-27T01:00:00Z",
                "type": "session_meta",
                "payload": {"id": "codex-auto-1", "cwd": "Y:\\LLM", "model": "gpt-5"},
            }
        ),
        json.dumps(
            {
                "timestamp": "2026-06-27T01:01:00Z",
                "type": "response_item",
                "payload": {"type": "message", "role": "user", "content": [{"type": "input_text", "text": "自动重扫测试"}]},
            },
            ensure_ascii=False,
        ),
    ]
    if extra_message:
        lines.append(
            json.dumps(
                {
                    "timestamp": "2026-06-27T01:02:00Z",
                    "type": "response_item",
                    "payload": {"type": "message", "role": "assistant", "content": [{"type": "output_text", "text": extra_message}]},
                },
                ensure_ascii=False,
            )
        )
    path.write_text("\n".join(lines), encoding="utf-8")


def test_auto_rescan_detects_changes_incrementally(tmp_path: Path, monkeypatch) -> None:
    from app.core import auto_rescan

    settings.database_path = tmp_path / "auto-rescan.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    codex_dir = tmp_path / "codex-sessions"
    codex_dir.mkdir()
    session = codex_dir / "session.jsonl"
    _write_codex_session(session)

    # 隔离模块级状态,避免污染其他测试。
    monkeypatch.setitem(auto_rescan._state, "sources", {})
    dirs = {"codex": codex_dir}

    # 第一轮:无历史指纹 → 必然重扫(等价于启动时自动重扫)。
    first = auto_rescan.check_and_rescan_once(dirs)
    assert first[0]["changed"] is True
    assert first[0]["status"] == "success"
    assert first[0]["imported_items"] == 1

    # 第二轮:目录没变 → 跳过,不产生新导入任务。
    second = auto_rescan.check_and_rescan_once(dirs)
    assert second[0]["changed"] is False
    assert second[0]["status"] == "unchanged"

    # 文件追加内容 → 指纹变化 → 重扫,同一会话被替换而不是重复。
    _write_codex_session(session, extra_message="新增回复")
    third = auto_rescan.check_and_rescan_once(dirs)
    assert third[0]["changed"] is True
    assert third[0]["status"] == "success"

    client = TestClient(app)
    conversations = client.get("/api/conversations").json()
    assert len(conversations) == 1
    assert conversations[0]["message_count"] == 2

    # 缺失目录:标记 missing,不报错。
    missing = auto_rescan.check_and_rescan_once({"claude_code": tmp_path / "not-there"})
    assert missing[0]["exists"] is False
    assert missing[0]["status"] == "missing"

    status_response = client.get("/api/imports/auto-rescan/status")
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["interval_seconds"] >= 1
    kinds = {source["kind"] for source in body["sources"]}
    assert {"codex", "claude_code"} <= kinds


def _write_chatgpt_export_zip(path: Path, *, conversation_id: str, title: str, text: str) -> None:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "id": conversation_id,
                        "title": title,
                        "messages": [
                            {"id": "m1", "role": "user", "content": {"parts": [text]}},
                            {"id": "m2", "role": "assistant", "content": {"parts": ["回复:" + text]}},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )


def test_download_watcher_imports_only_new_export_packages(tmp_path: Path) -> None:
    from app.core import download_watch

    settings.database_path = tmp_path / "download-watch.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    watch_dir = tmp_path / "downloads"
    watch_dir.mkdir()

    # 启动前就存在的导出包:记 baseline,不自动导入。
    old_zip = watch_dir / "old-export.zip"
    _write_chatgpt_export_zip(old_zip, conversation_id="conv-old", title="旧导出", text="旧内容")
    assert download_watch.record_baseline(watch_dir) == 1
    assert download_watch.check_once(watch_dir, min_age_seconds=0) == []

    client = TestClient(app)
    assert client.get("/api/conversations").json() == []

    # 启动后新落地的 ChatGPT 导出包:自动识别并导入。
    new_zip = watch_dir / "chatgpt-export-2026.zip"
    _write_chatgpt_export_zip(new_zip, conversation_id="conv-new", title="新导出", text="新内容")
    events = download_watch.check_once(watch_dir, min_age_seconds=0)
    assert len(events) == 1
    assert events[0]["kind"] == "chatgpt"
    assert events[0]["status"] == "imported"

    conversations = client.get("/api/conversations").json()
    assert len(conversations) == 1
    assert conversations[0]["title"] == "新导出"

    # 同一文件不重复导入。
    assert download_watch.check_once(watch_dir, min_age_seconds=0) == []

    # 无关 zip(没有 conversations.json、名字也不匹配)不导入。
    with zipfile.ZipFile(watch_dir / "random.zip", "w") as archive:
        archive.writestr("readme.txt", "nothing")
    assert download_watch.check_once(watch_dir, min_age_seconds=0) == []
    assert len(client.get("/api/conversations").json()) == 1

    # 识别规则:takeout 名字 → gemini(按名字判定,在打开 zip 之前);deepseek/claude 名字同理。
    assert download_watch.detect_kind(Path("takeout-20260726.zip")) == "gemini"
    assert download_watch.detect_kind(Path("deepseek-chat-history.zip")) == "deepseek"
    assert download_watch.detect_kind(Path("claude-data-2026.zip")) == "claude"
    assert download_watch.detect_kind(Path("setup.exe")) is None

    # ChatGPT 与 Claude 的导出包都含 conversations.json:按 users.json/projects.json 区分。
    claude_zip = watch_dir / "data-2026-07-26.zip"
    with zipfile.ZipFile(claude_zip, "w") as archive:
        archive.writestr("conversations.json", "[]")
        archive.writestr("users.json", "[]")
        archive.writestr("projects.json", "[]")
    assert download_watch.detect_kind(claude_zip) == "claude"

    status_response = client.get("/api/downloads/watch/status")
    assert status_response.status_code == 200
    body = status_response.json()
    assert body["interval_seconds"] >= 1
    statuses = {item["file_name"]: item["status"] for item in body["recent"]}
    assert statuses["old-export.zip"] == "baseline"
    assert statuses["chatgpt-export-2026.zip"] == "imported"


def test_review_report_v1_contains_statistics_sections(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "review-v1.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)
        connection.execute(
            "INSERT INTO sources(id, kind, name, original_path, file_hash) VALUES (1, 'chatgpt', 'test', 'test', 'hash-review')",
        )
        # 本周三场(不同日期/时段/长度),上周一场(用于环比与话题变化)。
        from datetime import date, timedelta

        monday = date.today() - timedelta(days=date.today().weekday())
        samples = [
            (monday.isoformat() + "T09:15:00Z", "LangGraph 路线图", ["AI / RAG / Agent"], 6, 3, 3),
            (monday.isoformat() + "T21:40:00Z", "FastAPI deploy 问题", ["编程开发"], 2, 1, 1),
            ((monday + timedelta(days=1)).isoformat() + "T14:05:00Z", "周报 pipeline 设计", ["编程开发"], 10, 5, 5),
        ]
        last_week = (monday - timedelta(days=3)).isoformat() + "T10:00:00Z"
        samples.append((last_week, "旧话题:旅行规划", ["生活"], 4, 2, 2))
        for index, (created_at, title, tags, total, users, assistants) in enumerate(samples):
            conversation = ImportedConversation(
                source_kind="chatgpt",
                source_conversation_id=f"conv-review-{index}",
                title=title,
                created_at=created_at,
                updated_at=created_at,
                metadata={},
                raw={},
                content_hash=f"review-hash-{index}",
                messages=[
                    ImportedMessage(None, ordinal, "user" if ordinal % 2 == 0 else "assistant", f"{title} 内容 {ordinal}", created_at, {}, {}, f"review-msg-{index}-{ordinal}")
                    for ordinal in range(total)
                ],
            )
            assert insert_conversation(connection, source_id=1, conversation=conversation)
            connection.execute(
                "UPDATE conversations SET tags_json = ?, user_message_count = ?, assistant_message_count = ? WHERE source_conversation_id = ?",
                (json.dumps(tags, ensure_ascii=False), users, assistants, f"conv-review-{index}"),
            )
        connection.commit()

    client = TestClient(app)
    response = client.post("/api/reports/generate", json={"report_type": "weekly"})
    assert response.status_code == 200
    markdown = response.json()["markdown"]

    # 统计版复盘的板块全部存在(话题变化已随标签系统下线)。
    for section in ("## 平台环比", "## 每日节奏", "## 活跃时段", "## 高频主题词", "## 亮点对话"):
        assert section in markdown, f"missing section {section}"
    assert "周报 pipeline 设计" in markdown  # 亮点对话:最长
    # 没配置 LLM key:不出现叙事段落。
    assert "## AI 叙事总结" not in markdown
    stats = response.json()["stats"]
    assert stats["daily_counts"]
    assert stats["keywords"]

    # 偏好开关往返 + 自动周报。
    put = client.put(
        "/api/settings/app/preferences",
        json={"analysis_concurrency": 1, "backup_reminder_enabled": True, "auto_weekly_report": True},
    )
    assert put.status_code == 200
    assert put.json()["auto_weekly_report"] is True
    with get_connection(settings.database_path) as connection:
        connection.execute("DELETE FROM review_reports")
        connection.commit()
        from app.db.repository import maybe_generate_weekly_report

        generated = maybe_generate_weekly_report(connection)
        assert generated is not None
        # 本周已有周报:不重复生成。
        assert maybe_generate_weekly_report(connection) is None
        connection.commit()


def test_extension_pull_flow(tmp_path: Path, monkeypatch) -> None:
    # 拉取模型已被产品方向放弃,端点降级到进阶模式(代码保留)。
    monkeypatch.setattr(settings, "enable_advanced", True)
    settings.database_path = tmp_path / "extension.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(create_app())

    # 未配对:扩展侧接口一律 401。
    assert client.get("/api/extension/tasks", params={"platform": "chatgpt"}).status_code == 401

    # 应用侧:生成配对码、登记同步任务(重复登记复用同一条)。
    token = client.post("/api/extension/token").json()["token"]
    assert len(token) > 20
    first = client.post("/api/extension/sync-requests", json={"platform": "chatgpt"})
    assert first.status_code == 200
    again = client.post("/api/extension/sync-requests", json={"platform": "chatgpt"})
    assert again.json()["id"] == first.json()["id"]
    assert client.post("/api/extension/sync-requests", json={"platform": "notion"}).status_code == 400

    status = client.get("/api/extension/status").json()
    assert status["paired"] is True
    assert status["requests"][0]["status"] == "pending"

    headers = {"X-AIMem-Token": token}
    bad_headers = {"X-AIMem-Token": "wrong"}
    assert client.get("/api/extension/tasks", params={"platform": "chatgpt"}, headers=bad_headers).status_code == 401

    # 扩展侧:领取任务。
    tasks = client.get("/api/extension/tasks", params={"platform": "chatgpt"}, headers=headers).json()
    task_id = tasks["task"]["id"]
    assert tasks["cursor"] is None
    claimed = client.post(f"/api/extension/tasks/{task_id}/claim", headers=headers)
    assert claimed.json()["status"] == "running"

    # 回传内部 API 格式(mapping 树)的对话。
    mapping_conversation = {
        "conversation_id": "ext-conv-1",
        "title": "扩展拉取的对话",
        "create_time": 1750000000,
        "update_time": 1750000600,
        "mapping": {
            "root": {"id": "root", "parent": None, "children": ["m1"]},
            "m1": {
                "id": "m1",
                "parent": "root",
                "children": ["m2"],
                "message": {
                    "id": "m1",
                    "author": {"role": "user"},
                    "content": {"content_type": "text", "parts": ["扩展同步测试问题"]},
                    "create_time": 1750000000,
                },
            },
            "m2": {
                "id": "m2",
                "parent": "m1",
                "children": [],
                "message": {
                    "id": "m2",
                    "author": {"role": "assistant"},
                    "content": {"content_type": "text", "parts": ["扩展同步测试回答"]},
                    "create_time": 1750000100,
                },
            },
        },
    }
    ingest = client.post(
        "/api/extension/ingest",
        json={"task_id": task_id, "platform": "chatgpt", "conversations": [mapping_conversation], "cursor": "1750000600"},
        headers=headers,
    )
    assert ingest.status_code == 200
    assert ingest.json() == {"imported": 1, "skipped": 0, "errors": []}

    conversations = client.get("/api/conversations").json()
    assert len(conversations) == 1
    detail = client.get(f"/api/conversations/{conversations[0]['id']}").json()
    assert detail["source_kind"] == "chatgpt"
    assert [message["content"] for message in detail["messages"]] == ["扩展同步测试问题", "扩展同步测试回答"]

    # 同一对话再次回传:内容没变 → skipped,不产生重复。
    repeat = client.post(
        "/api/extension/ingest",
        json={"task_id": task_id, "platform": "chatgpt", "conversations": [mapping_conversation], "cursor": "1750000600"},
        headers=headers,
    )
    assert repeat.json()["imported"] == 0
    assert repeat.json()["skipped"] == 1
    assert len(client.get("/api/conversations").json()) == 1

    # 完结任务;游标已推进,下一次任务会带上。
    finish = client.post(f"/api/extension/tasks/{task_id}/finish", json={"status": "done"}, headers=headers)
    assert finish.json()["status"] == "done"
    assert finish.json()["imported_items"] == 1

    second_request = client.post("/api/extension/sync-requests", json={"platform": "chatgpt"}).json()
    assert second_request["id"] != task_id
    assert second_request["cursor_before"] == "1750000600"
    next_tasks = client.get("/api/extension/tasks", params={"platform": "chatgpt"}, headers=headers).json()
    assert next_tasks["cursor"] == "1750000600"

    # 扩展拉取也计入来源同步状态(上次同步 = 今天)。
    sync_rows = {row["kind"]: row for row in client.get("/api/sources/status").json()}
    assert sync_rows["chatgpt"]["days_since_sync"] == 0


def test_extension_heartbeat_and_install_guide(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "ext-detect.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(app)

    # 从未有心跳:online=False,last_seen 为空。
    status = client.get("/api/extension/status").json()
    assert status["online"] is False
    assert status["last_seen_at"] is None

    # 心跳免 token(只记录"装了"),记录版本;online 翻转为 True。
    beat = client.post("/api/extension/heartbeat", json={"version": "0.1.0"})
    assert beat.status_code == 200
    assert beat.json()["paired"] is False
    status = client.get("/api/extension/status").json()
    assert status["online"] is True
    assert status["extension_version"] == "0.1.0"
    assert status["last_seen_at"] is not None

    # 安装引导页:HTML、含 chrome://extensions 与扩展目录说明;新模型免配对,页面不出现配对步骤。
    guide = client.get("/api/extension/install-guide")
    assert guide.status_code == 200
    assert guide.headers["content-type"].startswith("text/html")
    page = guide.text
    assert "chrome://extensions" in page
    assert "extension" in page
    assert "配对码" not in page


def test_import_claude_export_zip(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "claude-import.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    # Claude 官方导出结构:conversations.json(uuid/name/chat_messages/sender/text)+ users.json + projects.json。
    zip_path = tmp_path / "data-2026-07-26.zip"
    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr(
            "conversations.json",
            json.dumps(
                [
                    {
                        "uuid": "claude-conv-1",
                        "name": "记忆系统讨论",
                        "created_at": "2026-07-20T10:00:00Z",
                        "updated_at": "2026-07-20T10:30:00Z",
                        "chat_messages": [
                            {"uuid": "m1", "sender": "human", "text": "帮我设计一个本地记忆系统", "created_at": "2026-07-20T10:00:00Z"},
                            {"uuid": "m2", "sender": "assistant", "text": "可以从聚合、备份、检索三个环节入手。", "created_at": "2026-07-20T10:01:00Z"},
                        ],
                    }
                ],
                ensure_ascii=False,
            ),
        )
        archive.writestr("users.json", "[]")
        archive.writestr("projects.json", "[]")

    client = TestClient(app)
    with zip_path.open("rb") as file:
        response = client.post("/api/imports/claude", files={"file": ("data-2026-07-26.zip", file, "application/zip")})
    assert response.status_code == 200
    assert response.json()["imported_items"] == 1

    conversations = client.get("/api/conversations").json()
    assert len(conversations) == 1
    assert conversations[0]["title"] == "记忆系统讨论"
    assert conversations[0]["source_kind"] == "claude"
    detail = client.get(f"/api/conversations/{conversations[0]['id']}").json()
    assert [message["content"] for message in detail["messages"]] == [
        "帮我设计一个本地记忆系统",
        "可以从聚合、备份、检索三个环节入手。",
    ]


def test_extension_export_task_flow(tmp_path: Path) -> None:
    settings.database_path = tmp_path / "ext-export.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    client = TestClient(app)

    # 应用登记导出任务(免 token,重复登记复用)。
    created = client.post("/api/extension/sync-requests", json={"platform": "deepseek"})
    assert created.status_code == 200
    task_id = created.json()["id"]
    assert client.post("/api/extension/sync-requests", json={"platform": "deepseek"}).json()["id"] == task_id

    # 扩展侧领取(免 token)→ running → done。
    tasks = client.get("/api/extension/export-tasks", params={"platform": "deepseek"}).json()
    assert tasks["task"]["id"] == task_id
    running = client.post(f"/api/extension/export-tasks/{task_id}/status", json={"status": "running"})
    assert running.json()["status"] == "running"
    done = client.post(
        f"/api/extension/export-tasks/{task_id}/status",
        json={"status": "done", "error_message": "已触发导出"},
    )
    assert done.json()["status"] == "done"
    assert client.get("/api/extension/export-tasks", params={"platform": "deepseek"}).json()["task"] is None
    assert client.post(f"/api/extension/export-tasks/{task_id}/status", json={"status": "bogus"}).status_code == 400

    # 卡死处理:pending/running 超过 30 分钟自动标失败,不再"一直拉取中"。
    with get_connection(settings.database_path) as connection:
        connection.execute(
            "INSERT INTO extension_sync_requests(platform, status, updated_at) VALUES ('chatgpt', 'running', datetime('now', '-2 hours'))",
        )
        connection.commit()
    stale = client.get("/api/extension/export-tasks", params={"platform": "chatgpt"}).json()
    assert stale["task"] is None
    statuses = [item["status"] for item in client.get("/api/extension/status").json()["requests"] if item["platform"] == "chatgpt"]
    assert "failed" in statuses


def test_auto_backup_creates_rolls_and_respects_interval(tmp_path: Path) -> None:
    from app.core import auto_backup

    settings.database_path = tmp_path / "auto-backup.sqlite3"
    with get_connection(settings.database_path) as connection:
        init_db(connection)

    backup_dir = tmp_path / "backups"
    client = TestClient(app)

    # 默认关闭:不产生备份。
    assert auto_backup.maybe_auto_backup() is None

    put = client.put(
        "/api/settings/app/preferences",
        json={
            "analysis_concurrency": 1,
            "backup_reminder_enabled": True,
            "auto_weekly_report": False,
            "auto_backup_enabled": True,
            "backup_dir": str(backup_dir),
        },
    )
    assert put.status_code == 200
    assert put.json()["auto_backup_enabled"] is True

    created = auto_backup.maybe_auto_backup()
    assert created is not None and created.exists()
    assert created.parent == backup_dir
    with zipfile.ZipFile(created) as archive:
        assert "conversations.sqlite3" in archive.namelist()
        assert "metadata.json" in archive.namelist()

    # 7 天间隔:同日再跑不重复备份。
    assert auto_backup.maybe_auto_backup() is None

    # 滚动保留:预置 6 份旧备份 + 清掉间隔标记后再备份一次 → 只留最近 5 份。
    for index in range(6):
        (backup_dir / f"{auto_backup.BACKUP_PREFIX}2026010{index}-000000.zip").write_bytes(b"old")
    with get_connection(settings.database_path) as connection:
        connection.execute("DELETE FROM app_settings WHERE key = 'auto_backup_last'")
        connection.commit()
    assert auto_backup.maybe_auto_backup() is not None
    remaining = sorted(backup_dir.glob(f"{auto_backup.BACKUP_PREFIX}*.zip"))
    assert len(remaining) == auto_backup.AUTO_BACKUP_KEEP

    # 手动导出接口仍工作(共享同一构建函数)。
    export = client.get("/api/backup/export")
    assert export.status_code == 200
    assert export.headers["content-type"] == "application/zip"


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

