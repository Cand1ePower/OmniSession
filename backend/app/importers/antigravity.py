from __future__ import annotations

import json
import os
import re
import sqlite3
from pathlib import Path
from typing import Any

from app.db.repository import ImportedConversation
from app.importers.common import ImportParseResult, hash_json, make_message, safe_text, timestamp_to_iso, title_from_messages


class AntigravityImportError(RuntimeError):
    pass


def default_workspace_storage() -> Path:
    """Return the current local Antigravity store root."""
    return Path.home() / ".gemini"


def parse_antigravity_sessions(root: Path) -> ImportParseResult:
    """Read local Antigravity & Antigravity IDE chat stores from brain, conversations, and workspaceStorage."""
    if not root.exists():
        raise AntigravityImportError(f"Antigravity 工作区目录不存在: {root}")

    # Gather candidate brain directories
    brain_dirs: list[Path] = []
    if root.name == "brain":
        brain_dirs.append(root)
    else:
        for candidate in [root / "brain", root / "antigravity" / "brain", root / "antigravity-ide" / "brain"]:
            if candidate.exists() and candidate.is_dir():
                brain_dirs.append(candidate)

    transcript_files: list[Path] = []
    for b_dir in brain_dirs:
        for session_dir in sorted(b_dir.iterdir()):
            if session_dir.is_dir():
                full = session_dir / ".system_generated" / "logs" / "transcript_full.jsonl"
                lite = session_dir / ".system_generated" / "logs" / "transcript.jsonl"
                if full.exists():
                    transcript_files.append(full)
                elif lite.exists():
                    transcript_files.append(lite)

    # Gather candidate conversations (.db) directories
    conv_dirs: list[Path] = []
    if root.name == "conversations":
        conv_dirs.append(root)
    else:
        for candidate in [root / "conversations", root / "antigravity" / "conversations", root / "antigravity-ide" / "conversations"]:
            if candidate.exists() and candidate.is_dir():
                conv_dirs.append(candidate)

    trajectory_files: list[Path] = []
    for c_dir in conv_dirs:
        trajectory_files.extend(sorted(c_dir.glob("*.db")))

    # Gather candidate workspaceStorage directories
    ws_dirs: list[Path] = []
    if root.name == "workspaceStorage":
        ws_dirs.append(root)
    else:
        for candidate in [root / "workspaceStorage", root / "Antigravity" / "User" / "workspaceStorage", root / "Antigravity IDE" / "User" / "workspaceStorage"]:
            if candidate.exists() and candidate.is_dir():
                ws_dirs.append(candidate)
        appdata = os.environ.get("APPDATA")
        if appdata:
            for candidate in [Path(appdata) / "Antigravity" / "User" / "workspaceStorage", Path(appdata) / "Antigravity IDE" / "User" / "workspaceStorage"]:
                if candidate.exists() and candidate.is_dir() and candidate not in ws_dirs:
                    ws_dirs.append(candidate)

    workspace_files: list[Path] = []
    for w_dir in ws_dirs:
        workspace_files.extend(sorted(w_dir.glob("*/state.vscdb")))

    files = [*transcript_files, *trajectory_files, *workspace_files]
    if not files:
        raise AntigravityImportError(f"没有找到 Antigravity 工作区状态库: {root}")

    conv_map: dict[str, ImportedConversation] = {}
    errors: list[str] = []

    for path in files:
        try:
            parsed_items: list[ImportedConversation] = []
            if path.name.startswith("transcript"):
                parsed_items = _parse_ide_transcript(path)
            elif path.parent.name == "conversations":
                parsed_items = _parse_trajectory(path)
            else:
                parsed_items = _parse_workspace(path)

            for conv in parsed_items:
                cid = conv.source_conversation_id
                if cid not in conv_map:
                    conv_map[cid] = conv
                else:
                    existing = conv_map[cid]
                    # Keep transcript version or version with more messages
                    existing_is_transcript = existing.metadata.get("format") == "transcript_jsonl" or "transcript" in str(existing.metadata.get("file", ""))
                    new_is_transcript = conv.metadata.get("format") == "transcript_jsonl" or "transcript" in str(conv.metadata.get("file", ""))
                    if (new_is_transcript and not existing_is_transcript) or (len(conv.messages) > len(existing.messages)):
                        conv_map[cid] = conv

        except Exception as exc:  # noqa: BLE001 - one locked/corrupt workspace must not stop a scan
            errors.append(f"{path}: {exc}")

    conversations = list(conv_map.values())
    fingerprint = hash_json([(str(path), path.stat().st_mtime_ns, path.stat().st_size) for path in files])
    return ImportParseResult(
        conversations=conversations,
        errors=errors,
        file_hash=fingerprint,
        source_metadata={
            "format": "antigravity_local_store",
            "root": str(root),
            "conversation_file_count": len(files),
            "parse_errors": errors,
        },
    )


def _parse_ide_transcript(path: Path) -> list[ImportedConversation]:
    session_dir = path.parent.parent.parent
    messages = []
    seen: set[tuple[str, str]] = set()
    workspace = ""
    for line_number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines()):
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        source = safe_text(item.get("source")).upper()
        item_type = safe_text(item.get("type")).upper()
        role = "user" if source == "USER_EXPLICIT" and item_type == "USER_INPUT" else "assistant" if source == "MODEL" and item_type == "PLANNER_RESPONSE" else ""
        content = _transcript_content(item.get("content"), role)
        if not role or not content:
            continue
        if not workspace:
            workspace = _transcript_workspace(safe_text(item.get("content")))
        token = (role, content)
        if token in seen:
            continue
        seen.add(token)
        messages.append(
            make_message(
                source_message_id=f"{session_dir.name}-{line_number}",
                ordinal=len(messages),
                role=role,
                content=content,
                created_at=timestamp_to_iso(item.get("created_at")),
            )
        )
    if not messages:
        return []
    task_file = session_dir / "task.md"
    task_title = safe_text(task_file.read_text(encoding="utf-8", errors="replace").splitlines()[0].lstrip("# ")) if task_file.exists() else ""
    title = task_title or title_from_messages(messages, fallback=f"Antigravity {session_dir.name}")
    stat = path.stat()
    timestamp = timestamp_to_iso(stat.st_mtime)
    return [
        ImportedConversation(
            source_kind="antigravity",
            source_conversation_id=session_dir.name,
            title=title,
            created_at=messages[0].created_at or timestamp,
            updated_at=messages[-1].created_at or timestamp,
            metadata={"file": str(path), "cwd": workspace, "workspace_path": workspace, "store": "antigravity_ide"},
            raw={"file": str(path), "format": "transcript_jsonl"},
            content_hash=hash_json({"file": str(path), "mtime": stat.st_mtime_ns, "size": stat.st_size}),
            messages=messages,
        )
    ]


def _transcript_content(value: Any, role: str) -> str:
    content = safe_text(value)
    if not content:
        return ""
    if role == "user":
        match = re.search(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", content, flags=re.DOTALL)
        content = match.group(1) if match else content.split("<ADDITIONAL_METADATA>", 1)[0]
    return content.strip()


def _transcript_workspace(content: str) -> str:
    match = re.search(r"Active Document:\s*([A-Za-z]:\\[^\r\n]+)", content)
    return str(Path(match.group(1)).parent) if match else ""


def _parse_trajectory(db_path: Path) -> list[ImportedConversation]:
    """Read Antigravity's local trajectory database without decoding or altering protobuf data."""
    connection = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute("SELECT idx, step_type, step_payload FROM steps ORDER BY idx").fetchall()
    finally:
        connection.close()

    messages = []
    seen: set[tuple[str, str]] = set()
    for ordinal, (_index, step_type, payload) in enumerate(rows):
        role = {14: "user", 15: "assistant"}.get(int(step_type or 0))
        if role is None:
            continue
        candidates = _trajectory_text_candidates(bytes(payload or b""))
        if not candidates:
            continue
        content = max(candidates, key=len)
        token = (role, content)
        if token in seen:
            continue
        seen.add(token)
        messages.append(make_message(source_message_id=f"{db_path.stem}-{ordinal}", ordinal=len(messages), role=role, content=content))

    if not messages:
        return []
    task_file = db_path.parent.parent / "brain" / db_path.stem / "task.md"
    task_title = safe_text(task_file.read_text(encoding="utf-8", errors="replace").splitlines()[0].lstrip("# ")) if task_file.exists() else ""
    title = task_title or title_from_messages(messages, fallback=f"Antigravity {db_path.stem}")
    stat = db_path.stat()
    timestamp = timestamp_to_iso(stat.st_mtime)
    return [
        ImportedConversation(
            source_kind="antigravity",
            source_conversation_id=db_path.stem,
            title=title,
            created_at=timestamp,
            updated_at=timestamp,
            metadata={"file": str(db_path), "store": "gemini_antigravity"},
            raw={"file": str(db_path), "step_count": len(rows)},
            content_hash=hash_json({"file": str(db_path), "mtime": stat.st_mtime_ns, "size": stat.st_size}),
            messages=messages,
        )
    ]


def _trajectory_text_candidates(payload: bytes) -> list[str]:
    """Extract human-readable message runs from the binary local trajectory payload."""
    text = payload.decode("utf-8", errors="ignore")
    pieces = re.split(r"[\x00-\x1f]+", text)
    candidates: list[str] = []
    for piece in pieces:
        value = safe_text(piece)
        if len(value) < 12 or value.startswith(("sessionID", "trajectory_id", "file:///", "toolAction", "toolSummary")):
            continue
        if value.startswith(("write_file(", "read_file(", "list_dir(", "mcp(")):
            continue
        if sum(char.isalpha() or "\u4e00" <= char <= "\u9fff" for char in value) < 8:
            continue
        candidates.append(value)
    return candidates


def _parse_workspace(db_path: Path) -> list[ImportedConversation]:
    workspace = _workspace_path(db_path.parent / "workspace.json")
    connection = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            "SELECT key, value FROM ItemTable WHERE key LIKE 'chat.ChatSessionStore.%'"
        ).fetchall()
    finally:
        connection.close()

    sessions: list[tuple[str, dict[str, Any]]] = []
    for key, value in rows:
        payload = _json_value(value)
        if not payload:
            continue
        if key == "chat.ChatSessionStore.index":
            entries = payload.get("entries") if isinstance(payload, dict) else None
            if isinstance(entries, dict):
                sessions.extend((safe_text(session_id), item) for session_id, item in entries.items() if isinstance(item, dict))
        elif isinstance(payload, dict):
            sessions.append((key.rsplit(".", 1)[-1], payload))

    parsed: list[ImportedConversation] = []
    for session_id, session in sessions:
        messages = _session_messages(session)
        if not messages:
            continue
        title = safe_text(session.get("title") or session.get("customTitle") or session.get("name"))
        title = title or title_from_messages(messages, fallback=f"Antigravity {session_id}")
        created_at = timestamp_to_iso(session.get("createdAt") or session.get("creationDate") or session.get("timestamp"))
        updated_at = timestamp_to_iso(session.get("updatedAt") or session.get("lastUpdatedAt") or session.get("timestamp"))
        parsed.append(
            ImportedConversation(
                source_kind="antigravity",
                source_conversation_id=session_id,
                title=title,
                created_at=created_at,
                updated_at=updated_at,
                metadata={"file": str(db_path), "cwd": workspace, "workspace_path": workspace},
                raw={"file": str(db_path), "session": session},
                content_hash=hash_json({"file": str(db_path), "id": session_id, "session": session}),
                messages=messages,
            )
        )
    return parsed


def _json_value(value: Any) -> dict[str, Any] | None:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    if not isinstance(value, str):
        return None
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return None
    return parsed if isinstance(parsed, dict) else None


def _workspace_path(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8", errors="replace"))
    except (OSError, json.JSONDecodeError):
        return ""
    return safe_text(data.get("folder") or data.get("workspace")) if isinstance(data, dict) else ""


def _session_messages(session: dict[str, Any]) -> list:
    found: list[tuple[str, str, str | None, str]] = []
    seen: set[tuple[str, str]] = set()

    def visit(value: Any) -> None:
        if isinstance(value, dict):
            role = safe_text(value.get("role") or value.get("participant") or value.get("author")).lower()
            content = _content(value.get("content") or value.get("message") or value.get("text"))
            normalized = {"human": "user", "ai": "assistant", "model": "assistant"}.get(role, role)
            if normalized in {"user", "assistant", "system"} and content:
                token = (normalized, content)
                if token not in seen:
                    seen.add(token)
                    found.append((normalized, content, timestamp_to_iso(value.get("timestamp") or value.get("createdAt")), safe_text(value.get("id"))))
            for child in value.values():
                if isinstance(child, (dict, list)):
                    visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    visit(session)
    return [
        make_message(source_message_id=message_id or f"{role}-{index}", ordinal=index, role=role, content=content, created_at=created_at)
        for index, (role, content, created_at, message_id) in enumerate(found)
    ]


def _content(value: Any) -> str:
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n\n".join(filter(None, (_content(item) for item in value))).strip()
    if isinstance(value, dict):
        return _content(value.get("value") or value.get("text") or value.get("content"))
    return ""
