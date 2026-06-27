from __future__ import annotations

import json
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.db.repository import ImportedConversation, ImportedMessage
from app.importers.common import hash_file, hash_json, safe_text, timestamp_to_iso


class ChatGPTImportError(RuntimeError):
    pass


@dataclass
class ChatGPTParseResult:
    conversations: list[ImportedConversation]
    errors: list[str] = field(default_factory=list)
    file_hash: str = ""
    source_metadata: dict[str, Any] = field(default_factory=dict)


def parse_chatgpt_export(path: Path) -> ChatGPTParseResult:
    file_hash = hash_file(path)
    with tempfile.TemporaryDirectory(prefix="aimem-chatgpt-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        if path.suffix.lower() == ".zip":
            _extract_zip(path, tmp_path)
            conversations_file = _find_conversations_file(tmp_path)
        else:
            conversations_file = path

        try:
            raw = json.loads(conversations_file.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ChatGPTImportError(f"Invalid JSON in {conversations_file}: {exc}") from exc

        if isinstance(raw, dict) and isinstance(raw.get("conversations"), list):
            raw_conversations = raw["conversations"]
        elif isinstance(raw, list):
            raw_conversations = raw
        else:
            raise ChatGPTImportError("Could not find a conversations list in the export")

        conversations: list[ImportedConversation] = []
        errors: list[str] = []
        for index, item in enumerate(raw_conversations):
            try:
                conversation = _parse_conversation(item)
            except Exception as exc:  # noqa: BLE001 - importers must isolate malformed records
                errors.append(f"conversation[{index}] failed: {exc}")
                continue
            if conversation.messages:
                conversations.append(conversation)

        return ChatGPTParseResult(
            conversations=conversations,
            errors=errors,
            file_hash=file_hash,
            source_metadata={
                "conversation_file": str(conversations_file),
                "format": "chatgpt_export",
                "parse_errors": errors,
            },
        )


def _extract_zip(path: Path, target: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                member_path = target / member.filename
                resolved = member_path.resolve()
                if not str(resolved).startswith(str(target.resolve())):
                    raise ChatGPTImportError(f"Unsafe ZIP path: {member.filename}")
            archive.extractall(target)
    except zipfile.BadZipFile as exc:
        raise ChatGPTImportError(f"Invalid ZIP file: {path}") from exc


def _find_conversations_file(root: Path) -> Path:
    candidates = [
        path
        for path in root.rglob("*.json")
        if path.name.lower() in {"conversations.json", "conversation.json"}
    ]
    if not candidates:
        candidates = list(root.rglob("*.json"))
    if not candidates:
        raise ChatGPTImportError("ZIP did not contain any JSON files")
    candidates.sort(key=lambda item: (item.name.lower() != "conversations.json", len(str(item))))
    return candidates[0]


def _parse_conversation(raw: Any) -> ImportedConversation:
    if not isinstance(raw, dict):
        raise ValueError("conversation item is not an object")

    mapping = raw.get("mapping")
    messages = _messages_from_mapping(mapping) if isinstance(mapping, dict) else _messages_from_list(raw)
    title = safe_text(raw.get("title")) or _title_from_messages(messages) or "Untitled conversation"
    source_id = safe_text(raw.get("id") or raw.get("conversation_id"))
    created_at = timestamp_to_iso(raw.get("create_time") or raw.get("created_at"))
    updated_at = timestamp_to_iso(raw.get("update_time") or raw.get("updated_at"))
    content_hash = hash_json(
        {
            "source_id": source_id,
            "title": title,
            "messages": [(message.role, message.content, message.created_at) for message in messages],
        }
    )
    metadata = {
        "current_node": raw.get("current_node"),
        "plugin_ids": raw.get("plugin_ids"),
        "conversation_template_id": raw.get("conversation_template_id"),
    }
    return ImportedConversation(
        source_kind="chatgpt",
        source_conversation_id=source_id,
        title=title,
        created_at=created_at,
        updated_at=updated_at,
        metadata={key: value for key, value in metadata.items() if value is not None},
        raw=raw,
        content_hash=content_hash,
        messages=messages,
    )


def _messages_from_mapping(mapping: dict[str, Any]) -> list[ImportedMessage]:
    ordered_nodes = _ordered_mapping_nodes(mapping)
    messages: list[ImportedMessage] = []
    for ordinal, node in enumerate(ordered_nodes):
        message = node.get("message") if isinstance(node, dict) else None
        parsed = _parse_message(message, ordinal)
        if parsed is not None:
            messages.append(parsed)
    return messages


def _ordered_mapping_nodes(mapping: dict[str, Any]) -> list[dict[str, Any]]:
    children_by_parent: dict[str | None, list[str]] = {}
    for node_id, node in mapping.items():
        parent = node.get("parent") if isinstance(node, dict) else None
        children_by_parent.setdefault(parent, []).append(node_id)

    visited: set[str] = set()
    ordered: list[dict[str, Any]] = []

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        visited.add(node_id)
        node = mapping.get(node_id)
        if isinstance(node, dict):
            ordered.append(node)
        for child_id in children_by_parent.get(node_id, []):
            visit(child_id)

    roots = children_by_parent.get(None, []) or [
        node_id for node_id, node in mapping.items() if isinstance(node, dict) and not node.get("parent")
    ]
    for root_id in roots:
        visit(root_id)
    for node_id in mapping:
        visit(node_id)

    return ordered


def _messages_from_list(raw: dict[str, Any]) -> list[ImportedMessage]:
    candidates = raw.get("messages")
    if not isinstance(candidates, list):
        return []
    messages: list[ImportedMessage] = []
    for ordinal, item in enumerate(candidates):
        parsed = _parse_message(item, ordinal)
        if parsed is not None:
            messages.append(parsed)
    return messages


def _parse_message(raw: Any, ordinal: int) -> ImportedMessage | None:
    if not isinstance(raw, dict):
        return None
    author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
    role = safe_text(author.get("role") or raw.get("role")) or "unknown"
    content = _extract_content(raw.get("content"))
    if not content:
        return None
    created_at = timestamp_to_iso(raw.get("create_time") or raw.get("created_at"))
    metadata = raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {}
    source_message_id = safe_text(raw.get("id") or raw.get("message_id"))
    content_hash = hash_json(
        {
            "source_message_id": source_message_id,
            "role": role,
            "content": content,
            "created_at": created_at,
        }
    )
    return ImportedMessage(
        source_message_id=source_message_id,
        ordinal=ordinal,
        role=role,
        content=content,
        created_at=created_at,
        metadata=metadata,
        raw=raw,
        content_hash=content_hash,
    )


def _extract_content(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content.strip()
    if not isinstance(content, dict):
        return safe_text(content)

    parts = content.get("parts")
    if isinstance(parts, list):
        extracted = [_part_to_text(part) for part in parts]
        return "\n\n".join(part for part in extracted if part).strip()

    text = content.get("text")
    if text:
        return safe_text(text)

    result = content.get("result")
    if result:
        return safe_text(result)

    return ""


def _part_to_text(part: Any) -> str:
    if isinstance(part, str):
        return part.strip()
    if isinstance(part, dict):
        if isinstance(part.get("text"), str):
            return part["text"].strip()
        if part.get("content_type"):
            return json.dumps(part, ensure_ascii=False)
    return safe_text(part)


def _title_from_messages(messages: list[ImportedMessage]) -> str | None:
    for message in messages:
        if message.role == "user":
            title = " ".join(message.content.split())
            return title[:80]
    return None

