from __future__ import annotations

import json
import os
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


class GrokImportError(RuntimeError):
    pass


def default_grok_sessions() -> Path:
    """Return the active Grok CLI session directory, honoring GROK_HOME."""
    grok_home = os.environ.get("GROK_HOME", "").strip()
    base = Path(grok_home).expanduser() if grok_home else Path.home() / ".grok"
    return base / "sessions"


def parse_grok_sessions(root: Path) -> ImportParseResult:
    if not root.exists():
        raise GrokImportError(f"Grok 会话目录不存在: {root}")

    session_dirs = _find_session_dirs(root)
    if not session_dirs:
        raise GrokImportError(f"没有找到 Grok 会话文件: {root}")

    conversations: list[ImportedConversation] = []
    errors: list[str] = []
    source_files: list[Path] = []
    for session_dir in session_dirs:
        source_files.extend(
            path
            for path in (
                session_dir / "summary.json",
                session_dir / "updates.jsonl",
                session_dir / "chat_history.jsonl",
            )
            if path.is_file()
        )
        try:
            conversation = _parse_session(session_dir)
        except Exception as exc:  # noqa: BLE001 - one broken session must not stop the scan
            errors.append(f"{session_dir}: {exc}")
            continue
        if conversation is not None and conversation.messages:
            conversations.append(conversation)

    if not source_files:
        raise GrokImportError(f"没有找到 Grok 会话文件: {root}")

    fingerprint = hash_json(
        [
            (str(path), path.stat().st_mtime_ns, path.stat().st_size)
            for path in sorted(set(source_files))
            if path.exists()
        ]
    )
    return ImportParseResult(
        conversations=conversations,
        errors=errors,
        file_hash=fingerprint,
        source_metadata={
            "format": "grok_cli_sessions",
            "root": str(root),
            "session_count": len(session_dirs),
            "file_count": len(set(source_files)),
            "parse_errors": errors,
        },
    )


def _find_session_dirs(root: Path) -> list[Path]:
    if root.is_file():
        return [root.parent]
    candidates = {
        path.parent
        for name in ("updates.jsonl", "chat_history.jsonl")
        for path in root.rglob(name)
        if path.is_file()
    }
    if (root / "summary.json").is_file():
        candidates.add(root)
    return sorted(candidates, key=lambda path: str(path).lower())


def _parse_session(session_dir: Path) -> ImportedConversation | None:
    summary = _read_json(session_dir / "summary.json")
    info = summary.get("info") if isinstance(summary.get("info"), dict) else {}
    session_id = safe_text(info.get("id") or summary.get("session_id") or session_dir.name)
    cwd = safe_text(info.get("cwd") or summary.get("cwd"))

    updates_path = session_dir / "updates.jsonl"
    if updates_path.is_file():
        messages, parse_errors = _parse_updates(updates_path, session_id=session_id)
        source_format = "updates.jsonl"
    else:
        messages, parse_errors = [], []
        source_format = "chat_history.jsonl"
    if not messages:
        history_path = session_dir / "chat_history.jsonl"
        if history_path.is_file():
            messages, history_errors = _parse_chat_history(history_path, session_id=session_id)
            parse_errors.extend(history_errors)
            source_format = "chat_history.jsonl"

    if not messages:
        return None

    title = safe_text(summary.get("generated_title") or summary.get("session_summary"))
    title = title or title_from_messages(messages, fallback=f"Grok {session_id}")
    metadata = {
        "file": str(session_dir),
        "storage_format": "grok_cli_session",
        "conversation_file": source_format,
        "cwd": cwd,
        "model": safe_text(summary.get("current_model_id")),
        "git_root_dir": safe_text(summary.get("git_root_dir")),
        "git_branch": safe_text(summary.get("head_branch")),
        "parse_errors": parse_errors,
    }
    metadata = {key: value for key, value in metadata.items() if value not in (None, "", [])}
    created_at = timestamp_to_iso(summary.get("created_at"))
    updated_at = timestamp_to_iso(summary.get("updated_at") or summary.get("last_active_at"))
    return ImportedConversation(
        source_kind="grok",
        source_conversation_id=session_id,
        title=title,
        created_at=created_at,
        updated_at=updated_at,
        metadata=metadata,
        raw={"session_dir": str(session_dir), "summary_file": str(session_dir / "summary.json")},
        content_hash=hash_json(
            {
                "source_kind": "grok",
                "source_id": session_id,
                "title": title,
                "messages": [(message.role, message.content, message.created_at) for message in messages],
            }
        ),
        messages=messages,
    )


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return {}
    return raw if isinstance(raw, dict) else {}


def _parse_updates(path: Path, *, session_id: str) -> tuple[list, list[str]]:
    messages = []
    errors: list[str] = []
    pending_role = ""
    pending_parts: list[str] = []
    pending_created_at: str | None = None
    pending_kind = ""

    def flush() -> None:
        nonlocal pending_role, pending_parts, pending_created_at, pending_kind
        content = "".join(pending_parts).strip()
        if content:
            ordinal = len(messages)
            messages.append(
                make_message(
                    source_message_id=hash_text(f"{session_id}:{ordinal}:{pending_role}:{content}")[:32],
                    ordinal=ordinal,
                    role=pending_role,
                    content=content,
                    created_at=pending_created_at,
                    metadata={"session_update": pending_kind, "file": str(path)},
                )
            )
        pending_role = ""
        pending_parts = []
        pending_created_at = None
        pending_kind = ""

    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return [], [f"{path}: {exc}"]
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            errors.append(f"{path}:{line_number}: invalid JSON")
            continue
        if not isinstance(raw, dict):
            continue
        params = raw.get("params") if isinstance(raw.get("params"), dict) else {}
        update = params.get("update") if isinstance(params.get("update"), dict) else {}
        update_kind = safe_text(update.get("sessionUpdate"))
        role = {
            "user_message_chunk": "user",
            "agent_message_chunk": "assistant",
        }.get(update_kind)
        if role:
            content = _chunk_to_text(update.get("content"))
            if not content:
                continue
            if pending_role and pending_role != role:
                flush()
            pending_role = role
            pending_kind = update_kind
            pending_parts.append(content)
            pending_created_at = pending_created_at or timestamp_to_iso(raw.get("timestamp"))
            continue
        if update_kind == "turn_completed":
            flush()
    flush()
    return [message for message in messages if message is not None], errors


def _parse_chat_history(path: Path, *, session_id: str) -> tuple[list, list[str]]:
    messages = []
    errors: list[str] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return [], [f"{path}: {exc}"]
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
        except json.JSONDecodeError:
            # Older Grok builds may write synthetic system-reminder blocks with
            # unescaped Windows paths. They are not user conversation content.
            continue
        if not isinstance(raw, dict):
            continue
        role = safe_text(raw.get("type"))
        if role not in {"user", "assistant"}:
            continue
        content = _content_to_text(raw.get("content"))
        if not content or _looks_like_internal_context(content):
            continue
        ordinal = len(messages)
        message = make_message(
            source_message_id=hash_text(f"{session_id}:{ordinal}:{role}:{content}")[:32],
            ordinal=ordinal,
            role=role,
            content=content,
            metadata={"session_file": "chat_history.jsonl", "line": line_number, "file": str(path)},
        )
        if message is not None:
            messages.append(message)
    return messages, errors


def _content_to_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n\n".join(part for part in (_content_to_text(item) for item in value) if part).strip()
    if isinstance(value, dict):
        for key in ("text", "content", "value", "message"):
            text = _content_to_text(value.get(key))
            if text:
                return text
    return safe_text(value)


def _chunk_to_text(value: Any) -> str:
    """Read ACP stream chunks without stripping whitespace between chunks."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "".join(_chunk_to_text(item) for item in value)
    if isinstance(value, dict):
        for key in ("text", "content", "value", "message"):
            text = _chunk_to_text(value.get(key))
            if text:
                return text
    return safe_text(value)


def _looks_like_internal_context(text: str) -> bool:
    stripped = text.strip().lower()
    return stripped.startswith(
        (
            "<system-reminder",
            "<system>",
            "<user_info>",
            "<environment_context",
            "<permissions instructions",
            "<app-context",
            "<collaboration_mode",
            "<skills_instructions",
            "<user_instructions",
            "<user-memories",
        )
    )
