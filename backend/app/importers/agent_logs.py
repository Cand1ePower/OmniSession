from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from app.db.repository import ImportedConversation
from app.importers.common import (
    ImportParseResult,
    hash_json,
    hash_text,
    make_message,
    safe_text,
    timestamp_to_iso,
    title_from_messages,
)


class AgentLogImportError(RuntimeError):
    pass


def parse_agent_logs(root: Path, *, source_kind: str) -> ImportParseResult:
    if not root.exists():
        raise AgentLogImportError(f"目录不存在: {root}")
    files = sorted(root.rglob("*.jsonl")) if root.is_dir() else [root]
    if not files:
        raise AgentLogImportError(f"没有找到 JSONL 会话文件: {root}")

    session_titles = _load_session_titles(root, source_kind=source_kind)
    conversations: list[ImportedConversation] = []
    errors: list[str] = []
    for file_path in files:
        try:
            conversation = _parse_jsonl_session(file_path, source_kind=source_kind, session_titles=session_titles)
            if conversation.messages:
                conversations.append(conversation)
        except Exception as exc:  # noqa: BLE001 - one corrupt session should not fail the scan
            errors.append(f"{file_path}: {exc}")

    file_fingerprint = hash_json([(str(file), file.stat().st_mtime_ns, file.stat().st_size) for file in files])
    return ImportParseResult(
        conversations=conversations,
        errors=errors,
        file_hash=file_fingerprint,
        source_metadata={
            "format": f"{source_kind}_jsonl",
            "root": str(root),
            "file_count": len(files),
            "parse_errors": errors,
        },
    )


def _load_session_titles(root: Path, *, source_kind: str) -> dict[str, str]:
    """会话真实标题:Codex 在 ~/.codex/session_index.jsonl(thread_name),
    Claude Code 在 ~/.claude/sessions/*.json(name)。找不到就回退首句标题。"""
    titles: dict[str, str] = {}
    bases = {root.parent, root.parent.parent}
    if source_kind == "codex":
        bases.add(Path.home() / ".codex")
        for base in bases:
            index = base / "session_index.jsonl"
            if not index.is_file():
                continue
            try:
                lines = index.read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                continue
            for line in lines:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if not isinstance(record, dict):
                    continue
                session_id = safe_text(record.get("id"))
                name = safe_text(record.get("thread_name"))
                if session_id and name:
                    titles[session_id] = name
    elif source_kind == "claude_code":
        bases.add(Path.home() / ".claude")
        for base in bases:
            sessions_dir = base / "sessions"
            if not sessions_dir.is_dir():
                continue
            for file in sessions_dir.glob("*.json"):
                try:
                    record = json.loads(file.read_text(encoding="utf-8", errors="replace"))
                except (OSError, json.JSONDecodeError):
                    continue
                if not isinstance(record, dict):
                    continue
                session_id = safe_text(record.get("sessionId"))
                name = safe_text(record.get("name"))
                if session_id and name:
                    titles[session_id] = name
    return titles


def _parse_jsonl_session(
    path: Path,
    *,
    source_kind: str,
    session_titles: dict[str, str] | None = None,
) -> ImportedConversation:
    messages = []
    metadata: dict[str, Any] = {"file": str(path)}
    session_id = path.stem
    created_at = None
    updated_at = None

    for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            # 单行损坏(写入被截断等)不该废掉整场会话,跳过继续。
            continue
        if not isinstance(raw, dict):
            continue
        if source_kind == "codex":
            extracted_list, meta = _codex_record_to_messages(raw, len(messages))
        else:
            extracted_list, meta = _claude_code_record_to_messages(raw, len(messages))
        if meta:
            metadata.update({key: value for key, value in meta.items() if value not in (None, "")})
            session_id = safe_text(meta.get("session_id")) or session_id
            created_at = created_at or timestamp_to_iso(meta.get("created_at"))
        if extracted_list:
            for extracted in extracted_list:
                messages.append(extracted)
                created_at = created_at or extracted.created_at
                updated_at = extracted.created_at or updated_at
        elif raw.get("timestamp"):
            updated_at = timestamp_to_iso(raw.get("timestamp")) or updated_at
        metadata.setdefault("line_count", line_number)

    if source_kind == "codex":
        _promote_codex_event_dialogue(messages)

    # 优先用会话索引里的真实标题(Codex thread_name / Claude Code session name),
    # 没有再回退到首句消息。
    real_title = (session_titles or {}).get(session_id, "")
    title = real_title or _agent_title_from_messages(messages, fallback=f"{source_kind} {session_id}")
    return ImportedConversation(
        source_kind=source_kind,
        source_conversation_id=session_id,
        title=title,
        created_at=created_at,
        updated_at=updated_at,
        metadata=metadata,
        raw={"file": str(path)},
        content_hash=hash_json(
            {
                "source_kind": source_kind,
                "file": str(path),
                "mtime": path.stat().st_mtime_ns,
                "title": title,  # 标题变化(如索引里补了真实标题)也要触发重扫替换
                "messages": [(message.role, message.content, message.created_at) for message in messages],
            }
        ),
        messages=messages,
    )


def _codex_record_to_messages(raw: dict[str, Any], ordinal: int):
    timestamp = timestamp_to_iso(raw.get("timestamp"))
    payload = raw.get("payload") if isinstance(raw.get("payload"), dict) else {}
    record_type = safe_text(raw.get("type"))
    if record_type == "session_meta":
        return [], {
            "session_id": payload.get("id"),
            "created_at": payload.get("timestamp"),
            "cwd": payload.get("cwd"),
            "model": payload.get("model"),
            "model_provider": payload.get("model_provider"),
            "originator": payload.get("originator"),
        }
    if record_type == "response_item":
        item = payload
        role = _normalize_agent_role(safe_text(item.get("role")) or safe_text(item.get("type")))
        content = _content_to_text(item.get("content") or item.get("arguments") or item)
        # 环境上下文/权限说明等注入型 user 消息不是用户真实输入,归为系统过程记录。
        if role == "user" and _looks_like_internal_context(_strip_agent_prefix(content)):
            role = "system"
        return [_agent_message(raw, ordinal, role=role, content=content, created_at=timestamp)], {}
    if record_type == "event_msg":
        event_type = safe_text(payload.get("type")) or "event"
        content = _content_to_text(payload)
        return [_agent_message(raw, ordinal, role=f"event:{event_type}", content=content, created_at=timestamp)], {}
    return [], {}


def _promote_codex_event_dialogue(messages: list) -> None:
    """老格式 Codex 会话可能只有 event_msg 没有 response_item:
    如果整场没有 user/assistant 主线消息,把 user_message/agent_message 事件提升为对话主线。"""
    if any(message.role in ("user", "assistant") for message in messages):
        return
    promoted_roles = {"event:user_message": "user", "event:agent_message": "assistant"}
    for index, message in enumerate(messages):
        promoted = promoted_roles.get(message.role)
        if promoted:
            messages[index] = replace(message, role=promoted)


# Claude Code 消息内容块 → 角色:工具调用/结果与思考过程都不是"给用户看的对话",单独归类以便前端折叠。
_TOOL_BLOCK_TYPES = {"tool_use", "server_tool_use", "mcp_tool_use"}
_TOOL_RESULT_BLOCK_TYPES = {"tool_result", "mcp_tool_result", "web_search_tool_result", "code_execution_tool_result"}
_THINKING_BLOCK_TYPES = {"thinking", "redacted_thinking"}


def _block_role(block_type: str, base_role: str) -> str:
    if block_type in _TOOL_BLOCK_TYPES:
        return "tool"
    if block_type in _TOOL_RESULT_BLOCK_TYPES:
        return "tool_result"
    if block_type in _THINKING_BLOCK_TYPES:
        return "reasoning"
    return base_role


def _split_content_by_role(value: Any, base_role: str) -> list[tuple[str, str]]:
    """把一条记录的内容按块类型拆成 (role, text) 片段:同类相邻块合并,顺序保持。"""
    if not isinstance(value, list):
        return [(base_role, _content_to_text(value))]
    parts: list[tuple[str, list[Any]]] = []
    for item in value:
        role = _block_role(safe_text(item.get("type")), base_role) if isinstance(item, dict) else base_role
        if parts and parts[-1][0] == role:
            parts[-1][1].append(item)
        else:
            parts.append((role, [item]))
    return [(role, _content_to_text(items)) for role, items in parts]


def _claude_code_record_to_messages(raw: dict[str, Any], ordinal: int):
    timestamp = timestamp_to_iso(raw.get("timestamp"))
    record_type = safe_text(raw.get("type"))
    meta = {
        "session_id": raw.get("sessionId"),
        "cwd": raw.get("cwd"),
        "git_branch": raw.get("gitBranch"),
    }
    if record_type in {"mode", "permission-mode", "file-history-snapshot"}:
        return [], meta
    if record_type in {"user", "assistant", "system", "summary"}:
        message = raw.get("message") if isinstance(raw.get("message"), dict) else raw
        base_role = _normalize_agent_role(safe_text(message.get("role")) or record_type)
        sidechain = bool(raw.get("isSidechain"))
        is_meta = bool(raw.get("isMeta"))
        extracted = []
        for suffix, (role, content) in enumerate(_split_content_by_role(message.get("content") or raw.get("content") or raw, base_role)):
            if not content:
                continue
            if role in ("user", "assistant"):
                # 命令回显/系统注入不是用户真实输入;子代理(sidechain)对话属于执行过程。
                if is_meta or _looks_like_internal_context(content):
                    role = "system"
                elif sidechain:
                    role = "sidechain"
            extracted.append(
                _agent_message(raw, ordinal + len(extracted), role=role, content=content, created_at=timestamp, id_suffix=suffix)
            )
        return extracted, meta
    content = _content_to_text(raw)
    return [_agent_message(raw, ordinal, role=f"event:{record_type or 'unknown'}", content=content, created_at=timestamp)], meta


def _agent_message(raw: dict[str, Any], ordinal: int, *, role: str, content: str, created_at: str | None, id_suffix: int = 0):
    source_id = safe_text(raw.get("uuid") or raw.get("id") or raw.get("turn_id")) or hash_text(json.dumps(raw, sort_keys=True))[:24]
    return make_message(
        source_message_id=source_id if not id_suffix else f"{source_id}#{id_suffix}",
        ordinal=ordinal,
        role=role,
        content=content,
        created_at=created_at,
        metadata={
            "record_type": raw.get("type"),
            "is_sidechain": raw.get("isSidechain"),
            "cwd": raw.get("cwd"),
        },
        raw=raw,
    )


def _content_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        parts = []
        for item in value:
            if isinstance(item, dict):
                item_type = safe_text(item.get("type"))
                text = safe_text(item.get("text") or item.get("content") or item.get("name") or item.get("input"))
                if text:
                    if item_type in {"input_text", "output_text", "text"}:
                        parts.append(text)
                    else:
                        parts.append(f"{item_type}: {text}" if item_type else text)
                else:
                    parts.append(json.dumps(item, ensure_ascii=False))
            else:
                parts.append(_content_to_text(item))
        return "\n\n".join(part for part in parts if part).strip()
    if isinstance(value, dict):
        for key in ("text", "content", "message", "summary", "command", "output", "error"):
            text = _content_to_text(value.get(key))
            if text:
                return text
        return json.dumps(value, ensure_ascii=False)
    return safe_text(value)


def _normalize_agent_role(role: str) -> str:
    lowered = role.lower()
    if lowered in {"assistant", "user", "system"}:
        return lowered
    if lowered in {"function_call", "tool_call", "tool_use", "web_search_call"} or lowered.endswith("_call"):
        return "tool"
    if lowered in {"function_call_output", "tool_result"} or lowered.endswith("_call_output") or lowered.endswith("_output"):
        return "tool_result"
    return lowered or "event"


def _agent_title_from_messages(messages: list, *, fallback: str) -> str:
    for message in messages:
        if message.role != "user":
            continue
        content = _strip_agent_prefix(_extract_objective(message.content) or message.content)
        if _looks_like_internal_context(content):
            continue
        title = _compact_title(content)
        if title:
            return title
    return title_from_messages(messages, fallback=fallback)


def _extract_objective(text: str) -> str:
    match = re.search(r"(?is)<objective>\s*(.*?)\s*</objective>", text)
    if match:
        return match.group(1)
    marker = "## My request for Codex:"
    if marker in text:
        return text.split(marker, 1)[1]
    return ""


def _looks_like_internal_context(text: str) -> bool:
    stripped = text.strip().lower()
    internal_prefixes = (
        "<environment_context",
        "<permissions instructions",
        "<app-context",
        "<codex_internal_context",
        "<collaboration_mode",
        "<skills_instructions",
        "<local-command-caveat",
        "<command-message",
        "<command-name",
        "<system-reminder",
        "<task-notification",
        "<user_instructions",
        "<user-memories",
        "caveat: the messages below",
        "base directory for this skill:",
    )
    return stripped.startswith(internal_prefixes)


def _compact_title(text: str) -> str:
    cleaned = re.sub(r"(?s)<[^>]+>", " ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" -:：\n\t")
    return cleaned[:80]


def _strip_agent_prefix(text: str) -> str:
    return re.sub(r"(?i)^(input_text|output_text):\s*", "", text).strip()
