from __future__ import annotations

import json
import re
import tempfile
import zipfile
from html import unescape
from pathlib import Path
from typing import Any

from app.db.repository import ImportedConversation
from app.importers.common import (
    ImportParseResult,
    hash_file,
    hash_json,
    hash_text,
    make_message,
    safe_text,
    timestamp_to_iso,
    title_from_messages,
)


class VendorImportError(RuntimeError):
    pass


CONVERSATION_LIST_KEYS = ("conversations", "chats", "chat_sessions", "sessions", "threads", "items", "history")
MESSAGE_LIST_KEYS = ("messages", "chat_messages", "message_list", "entries", "turns")
CONVERSATION_ID_KEYS = (
    "conversation_id",
    "chat_id",
    "chat_session_id",
    "session_id",
    "thread_id",
    "topic_id",
    "parent_conversation_id",
)
USER_TEXT_KEYS = ("prompt", "question", "query", "input", "user", "user_message", "human")
ASSISTANT_TEXT_KEYS = ("response", "answer", "output", "assistant", "assistant_message", "reply", "completion")


def parse_vendor_export(path: Path, *, source_kind: str) -> ImportParseResult:
    file_hash = hash_file(path)
    with tempfile.TemporaryDirectory(prefix=f"aimem-{source_kind}-") as tmp_dir:
        root = Path(tmp_dir)
        files: list[Path]
        if path.suffix.lower() == ".zip":
            _extract_zip(path, root)
            files = [
                item
                for item in root.rglob("*")
                if item.is_file() and item.suffix.lower() in {".json", ".html", ".htm", ".md", ".txt"}
            ]
        else:
            files = [path]

        if not files:
            raise VendorImportError("导出文件里没有可解析的 JSON、HTML、Markdown 或 TXT 文件")

        conversations: list[ImportedConversation] = []
        errors: list[str] = []
        for file_path in sorted(files, key=lambda item: (item.suffix.lower() != ".json", len(str(item)))):
            try:
                conversations.extend(_parse_file(file_path, source_kind=source_kind))
            except Exception as exc:  # noqa: BLE001 - keep one bad file from killing the import
                errors.append(f"{file_path.name} failed: {exc}")

        return ImportParseResult(
            conversations=[conversation for conversation in conversations if conversation.messages],
            errors=errors,
            file_hash=file_hash,
            source_metadata={
                "format": f"{source_kind}_export",
                "parsed_files": [str(file) for file in files],
                "parse_errors": errors,
            },
        )


def _extract_zip(path: Path, target: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            for member in archive.infolist():
                resolved = (target / member.filename).resolve()
                if not str(resolved).startswith(str(target.resolve())):
                    raise VendorImportError(f"ZIP 中存在不安全路径: {member.filename}")
            archive.extractall(target)
    except zipfile.BadZipFile as exc:
        raise VendorImportError(f"无效 ZIP 文件: {path}") from exc


def _parse_file(path: Path, *, source_kind: str) -> list[ImportedConversation]:
    if source_kind == "deepseek" and path.name.lower() == "user.json":
        return []
    if source_kind == "claude" and path.name.lower() in {"users.json", "projects.json"}:
        return []  # Claude 导出里的账号/项目元数据,不是对话
    suffix = path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        parsed = _parse_json_value(raw, source_kind=source_kind, file_path=path)
        if parsed:
            return parsed
        if raw in ([], {}):
            return []  # 空 JSON 不值得留一条"文档对话"
        return [_document_conversation(path, source_kind=source_kind, text=json.dumps(raw, ensure_ascii=False))]
    text = path.read_text(encoding="utf-8", errors="replace")
    if suffix in {".html", ".htm"}:
        text = _html_to_text(text)
    parsed_messages = _messages_from_transcript(text)
    if parsed_messages:
        return [
            _conversation_from_messages(
                source_kind=source_kind,
                source_id=str(path),
                title=path.stem,
                messages=parsed_messages,
                raw={"file": str(path)},
            )
        ]
    return [_document_conversation(path, source_kind=source_kind, text=text)]


def _parse_json_value(raw: Any, *, source_kind: str, file_path: Path) -> list[ImportedConversation]:
    if isinstance(raw, dict):
        deepseek_conversation = _conversation_from_deepseek_mapping(raw, source_kind=source_kind, file_path=file_path)
        if deepseek_conversation:
            return [deepseek_conversation]
        grouped = _conversations_from_structured_export(raw, source_kind=source_kind, file_path=file_path)
        if grouped:
            return grouped
        candidates = _find_conversation_lists(raw)
        if candidates:
            conversations: list[ImportedConversation] = []
            for candidate in candidates:
                conversations.extend(_parse_json_value(candidate, source_kind=source_kind, file_path=file_path))
            return conversations
        one = _conversation_from_object(raw, source_kind=source_kind, file_path=file_path)
        return [one] if one else []
    if isinstance(raw, list):
        deepseek_mapping_conversations = [
            conversation
            for item in raw
            if (conversation := _conversation_from_deepseek_mapping(item, source_kind=source_kind, file_path=file_path))
        ]
        if deepseek_mapping_conversations:
            return deepseek_mapping_conversations
        pair_grouped = _conversations_from_pair_list(raw, source_kind=source_kind, file_path=file_path)
        if pair_grouped:
            return pair_grouped
        if _looks_like_message_list(raw):
            grouped = _conversations_from_message_list(raw, source_kind=source_kind, file_path=file_path)
            if grouped:
                return grouped
        conversations = []
        for index, item in enumerate(raw):
            one = _conversation_from_object(item, source_kind=source_kind, file_path=file_path, index=index)
            if one:
                conversations.append(one)
        return conversations
    return []


def _conversation_from_deepseek_mapping(
    raw: Any,
    *,
    source_kind: str,
    file_path: Path,
) -> ImportedConversation | None:
    if source_kind != "deepseek" or not isinstance(raw, dict):
        return None
    mapping = raw.get("mapping")
    if not isinstance(mapping, dict) or not mapping:
        return None

    messages = []
    for node in _sort_deepseek_mapping_nodes(mapping):
        if not isinstance(node, dict):
            continue
        message = node.get("message")
        if not isinstance(message, dict):
            continue
        for fragment in message.get("fragments") or []:
            parsed = _message_from_deepseek_fragment(
                fragment,
                ordinal=len(messages),
                node=node,
                message=message,
            )
            if parsed:
                messages.append(parsed)

    if not messages:
        return None

    source_id = safe_text(raw.get("id")) or str(file_path)
    title = safe_text(raw.get("title")) or title_from_messages(messages, fallback=file_path.stem)
    created_at = timestamp_to_iso(raw.get("inserted_at") or raw.get("created_at") or raw.get("create_time"))
    updated_at = (
        timestamp_to_iso(raw.get("updated_at") or raw.get("modified_at") or raw.get("update_time"))
        or _last_message_value([message.raw or {} for message in messages], ("inserted_at", "created_at", "time"))
        or created_at
    )
    return _conversation_from_messages(
        source_kind=source_kind,
        source_id=source_id,
        title=title,
        messages=messages,
        created_at=created_at,
        updated_at=updated_at,
        raw={"file": str(file_path), "conversation": raw},
    )


def _sort_deepseek_mapping_nodes(mapping: dict[str, Any]) -> list[Any]:
    ordered = []
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visited:
            return
        node = mapping.get(node_id)
        if not isinstance(node, dict):
            return
        visited.add(node_id)
        ordered.append(node)
        children = node.get("children") if isinstance(node.get("children"), list) else []
        for child_id in children:
            visit(safe_text(child_id))

    roots = [
        node_id
        for node_id, node in mapping.items()
        if isinstance(node, dict) and (node.get("parent") is None or node_id == "root")
    ]
    for root_id in roots or list(mapping.keys()):
        visit(safe_text(root_id))
    for node_id in mapping:
        visit(safe_text(node_id))
    return ordered


def _message_from_deepseek_fragment(fragment: Any, *, ordinal: int, node: dict[str, Any], message: dict[str, Any]):
    if not isinstance(fragment, dict):
        return None
    content = _extract_text(fragment.get("content"))
    if not content:
        return None
    fragment_type = safe_text(fragment.get("type")).upper()
    role_by_type = {
        "REQUEST": "user",
        "RESPONSE": "assistant",
        "THINK": "reasoning",
        "FILE": "user",
    }
    role = role_by_type.get(fragment_type)
    if not role:
        return None
    node_id = safe_text(node.get("id"))
    return make_message(
        source_message_id=f"{node_id}:{fragment_type}:{ordinal}" if node_id else None,
        ordinal=ordinal,
        role=role,
        content=content,
        created_at=timestamp_to_iso(message.get("inserted_at") or message.get("created_at") or message.get("time")),
        metadata={
            "fragment_type": fragment_type,
            "model": safe_text(message.get("model")),
            "node_id": node_id,
            "parent": safe_text(node.get("parent")),
        },
        raw={"node": node, "message": message, "fragment": fragment},
    )


def _find_conversation_lists(raw: dict[str, Any]) -> list[list[Any]]:
    lists = []
    for key in CONVERSATION_LIST_KEYS + MESSAGE_LIST_KEYS:
        value = raw.get(key)
        if isinstance(value, list) and value and any(isinstance(item, dict) for item in value):
            if key in MESSAGE_LIST_KEYS and _looks_like_message_list(value):
                continue
            if _looks_like_pair_list(value):
                continue
            lists.append(value)
    return lists


def _conversations_from_structured_export(
    raw: dict[str, Any],
    *,
    source_kind: str,
    file_path: Path,
) -> list[ImportedConversation]:
    message_values = _first_dict_list(raw, MESSAGE_LIST_KEYS)
    if not message_values or not _looks_like_message_list(message_values):
        return []

    session_values = _first_dict_list(raw, CONVERSATION_LIST_KEYS)
    session_by_id = {}
    for session in session_values:
        session_id = _conversation_id_from_object(session)
        if session_id:
            session_by_id[session_id] = session

    grouped = _group_messages_by_conversation_id(message_values)
    if not grouped:
        return []

    conversations = []
    for index, (source_id, messages_raw) in enumerate(grouped.items()):
        session = session_by_id.get(source_id, {})
        conversation = _conversation_from_grouped_messages(
            source_kind=source_kind,
            file_path=file_path,
            source_id=source_id or f"{file_path}:{index}",
            messages_raw=messages_raw,
            session=session,
            index=index,
        )
        if conversation:
            conversations.append(conversation)
    return conversations


def _conversations_from_message_list(
    messages_raw: list[Any],
    *,
    source_kind: str,
    file_path: Path,
) -> list[ImportedConversation]:
    grouped = _group_messages_by_conversation_id(messages_raw)
    if len(grouped) <= 1:
        return []
    conversations = []
    for index, (source_id, group) in enumerate(grouped.items()):
        conversation = _conversation_from_grouped_messages(
            source_kind=source_kind,
            file_path=file_path,
            source_id=source_id or f"{file_path}:{index}",
            messages_raw=group,
            session={},
            index=index,
        )
        if conversation:
            conversations.append(conversation)
    return conversations


def _conversations_from_pair_list(
    rows: list[Any],
    *,
    source_kind: str,
    file_path: Path,
) -> list[ImportedConversation]:
    if not _looks_like_pair_list(rows):
        return []

    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        source_id = _message_conversation_id(row) or f"{file_path}:pairs"
        grouped.setdefault(source_id, []).append(row)

    conversations = []
    for index, (source_id, group) in enumerate(grouped.items()):
        messages = []
        for row in group:
            messages.extend(_messages_from_pair_object(row, len(messages)))
        if not messages:
            continue
        title = safe_text(group[0].get("title") or group[0].get("name")) or title_from_messages(
            messages,
            fallback=f"{file_path.stem} {index + 1}",
        )
        conversations.append(
            _conversation_from_messages(
                source_kind=source_kind,
                source_id=source_id,
                title=title,
                messages=messages,
                created_at=timestamp_to_iso(_first_message_value(group, ("create_time", "created_at", "timestamp", "time"))),
                updated_at=timestamp_to_iso(_last_message_value(group, ("update_time", "updated_at", "timestamp", "time"))),
                raw={"file": str(file_path), "pairs": group},
            )
        )
    return conversations


def _first_dict_list(raw: dict[str, Any], keys: tuple[str, ...]) -> list[dict[str, Any]]:
    for key in keys:
        value = raw.get(key)
        if isinstance(value, list) and value and all(isinstance(item, dict) for item in value):
            return value
    return []


def _group_messages_by_conversation_id(messages_raw: list[Any]) -> dict[str, list[Any]]:
    grouped: dict[str, list[Any]] = {}
    for message in messages_raw:
        if not isinstance(message, dict):
            continue
        source_id = _message_conversation_id(message)
        if not source_id:
            continue
        grouped.setdefault(source_id, []).append(message)
    return grouped


def _message_conversation_id(message: dict[str, Any]) -> str:
    for key in CONVERSATION_ID_KEYS:
        value = safe_text(message.get(key))
        if value:
            return value
    nested = message.get("message")
    if isinstance(nested, dict):
        for key in CONVERSATION_ID_KEYS:
            value = safe_text(nested.get(key))
            if value:
                return value
    return ""


def _conversation_id_from_object(raw: dict[str, Any]) -> str:
    for key in ("id", "conversation_id", "chat_id", "chat_session_id", "session_id", "thread_id", "uuid"):
        value = safe_text(raw.get(key))
        if value:
            return value
    return ""


def _conversation_from_grouped_messages(
    *,
    source_kind: str,
    file_path: Path,
    source_id: str,
    messages_raw: list[Any],
    session: dict[str, Any],
    index: int,
) -> ImportedConversation | None:
    messages = []
    for ordinal, message_raw in enumerate(_sort_messages(messages_raw)):
        message = _message_from_object(message_raw, ordinal)
        if message:
            messages.append(message)
    if not messages:
        return None
    title = (
        safe_text(session.get("title") or session.get("name") or session.get("summary"))
        or title_from_messages(messages, fallback=f"{file_path.stem} {index + 1}")
    )
    created_at = timestamp_to_iso(
        session.get("create_time")
        or session.get("created_at")
        or session.get("inserted_at")
        or session.get("time")
        or _first_message_value(messages_raw, ("create_time", "created_at", "timestamp", "time"))
    )
    updated_at = timestamp_to_iso(
        session.get("update_time")
        or session.get("updated_at")
        or session.get("modified_at")
        or _last_message_value(messages_raw, ("create_time", "created_at", "timestamp", "time"))
    ) or created_at
    return _conversation_from_messages(
        source_kind=source_kind,
        source_id=source_id,
        title=title,
        messages=messages,
        created_at=created_at,
        updated_at=updated_at,
        raw={"file": str(file_path), "session": session, "messages": messages_raw},
    )


def _sort_messages(messages_raw: list[Any]) -> list[Any]:
    def sort_key(item: Any) -> tuple[str, str]:
        if not isinstance(item, dict):
            return ("", "")
        time_value = safe_text(item.get("create_time") or item.get("created_at") or item.get("timestamp") or item.get("time"))
        ordinal = safe_text(item.get("index") or item.get("ordinal") or item.get("position"))
        return (time_value, ordinal)

    return sorted(messages_raw, key=sort_key)


def _first_message_value(messages_raw: list[Any], keys: tuple[str, ...]) -> Any:
    for item in messages_raw:
        if not isinstance(item, dict):
            continue
        for key in keys:
            if item.get(key) not in (None, ""):
                return item.get(key)
    return None


def _last_message_value(messages_raw: list[Any], keys: tuple[str, ...]) -> Any:
    for item in reversed(messages_raw):
        if not isinstance(item, dict):
            continue
        for key in keys:
            if item.get(key) not in (None, ""):
                return item.get(key)
    return None


def _conversation_from_object(
    raw: Any,
    *,
    source_kind: str,
    file_path: Path,
    index: int = 0,
) -> ImportedConversation | None:
    if not isinstance(raw, dict):
        return None
    message_values = _extract_message_values(raw)
    messages = []
    for message_raw in message_values:
        pair_messages = _messages_from_pair_object(message_raw, len(messages))
        if pair_messages:
            messages.extend(pair_messages)
            continue
        message = _message_from_object(message_raw, len(messages))
        if message:
            messages.append(message)
    if not messages:
        text = _extract_text(raw)
        if text:
            message = make_message(
                source_message_id=safe_text(raw.get("id")) or None,
                ordinal=0,
                role="document",
                content=text,
                created_at=timestamp_to_iso(raw.get("create_time") or raw.get("created_at") or raw.get("time")),
                metadata={"file": str(file_path)},
                raw=raw,
            )
            messages = [message] if message else []
    if not messages:
        return None
    source_id = _conversation_id_from_object(raw) or f"{file_path}:{index}"
    title = safe_text(raw.get("title") or raw.get("name")) or title_from_messages(messages, fallback=file_path.stem)
    created_at = timestamp_to_iso(raw.get("create_time") or raw.get("created_at") or raw.get("time"))
    updated_at = timestamp_to_iso(raw.get("update_time") or raw.get("updated_at") or raw.get("modified_at")) or created_at
    return _conversation_from_messages(
        source_kind=source_kind,
        source_id=source_id,
        title=title,
        messages=messages,
        created_at=created_at,
        updated_at=updated_at,
        raw=raw,
    )


def _extract_message_values(raw: dict[str, Any]) -> list[Any]:
    for key in ("messages", "chat_messages", "turns", "entries", "mapping", "history"):
        value = raw.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return list(value.values())
    return []


def _looks_like_message_list(value: list[Any]) -> bool:
    return any(
        isinstance(item, dict)
        and (
            "role" in item
            or "author" in item
            or "content" in item
            or _looks_like_pair_object(item)
            or _looks_like_wrapped_message_object(item)
        )
        for item in value
    )


def _looks_like_pair_list(value: list[Any]) -> bool:
    return any(isinstance(item, dict) and _looks_like_pair_object(item) for item in value)


def _looks_like_pair_object(raw: dict[str, Any]) -> bool:
    return bool(_first_text(raw, USER_TEXT_KEYS) and _first_text(raw, ASSISTANT_TEXT_KEYS))


def _looks_like_wrapped_message_object(raw: dict[str, Any]) -> bool:
    nested = raw.get("message")
    return isinstance(nested, dict) and (
        "role" in nested or "author" in nested or "content" in nested or _looks_like_pair_object(nested)
    )


def _messages_from_pair_object(raw: Any, ordinal: int):
    if not isinstance(raw, dict) or not _looks_like_pair_object(raw):
        return []

    user_text, user_key = _first_text_with_key(raw, USER_TEXT_KEYS)
    assistant_text, assistant_key = _first_text_with_key(raw, ASSISTANT_TEXT_KEYS)
    created_at = timestamp_to_iso(raw.get("create_time") or raw.get("created_at") or raw.get("timestamp") or raw.get("time"))
    updated_at = timestamp_to_iso(raw.get("update_time") or raw.get("updated_at") or raw.get("timestamp") or raw.get("time"))

    messages = []
    user_message = make_message(
        source_message_id=_pair_message_id(raw, user_key),
        ordinal=ordinal,
        role="user",
        content=user_text,
        created_at=created_at,
        metadata={"pair_key": user_key},
        raw=raw,
    )
    if user_message:
        messages.append(user_message)

    assistant_message = make_message(
        source_message_id=_pair_message_id(raw, assistant_key),
        ordinal=ordinal + len(messages),
        role="assistant",
        content=assistant_text,
        created_at=updated_at or created_at,
        metadata={"pair_key": assistant_key},
        raw=raw,
    )
    if assistant_message:
        messages.append(assistant_message)
    return messages


def _pair_message_id(raw: dict[str, Any], key: str) -> str | None:
    base = safe_text(raw.get("id") or raw.get("message_id") or raw.get("uuid"))
    return f"{base}:{key}" if base else None


def _message_from_object(raw: Any, ordinal: int):
    if not isinstance(raw, dict):
        if isinstance(raw, str):
            return make_message(source_message_id=None, ordinal=ordinal, role="unknown", content=raw)
        return None
    if isinstance(raw.get("message"), dict):
        raw = raw["message"]
    author = raw.get("author") if isinstance(raw.get("author"), dict) else {}
    role = safe_text(raw.get("role") or author.get("role") or raw.get("sender") or raw.get("from")) or "unknown"
    content = _extract_text(raw.get("content")) or _extract_text(raw.get("text")) or _extract_text(raw.get("parts"))
    return make_message(
        source_message_id=safe_text(raw.get("id") or raw.get("message_id")) or None,
        ordinal=ordinal,
        role=_normalize_role(role),
        content=content,
        created_at=timestamp_to_iso(raw.get("create_time") or raw.get("created_at") or raw.get("time") or raw.get("timestamp")),
        metadata=raw.get("metadata") if isinstance(raw.get("metadata"), dict) else {},
        raw=raw,
    )


def _first_text(raw: dict[str, Any], keys: tuple[str, ...]) -> str:
    text, _key = _first_text_with_key(raw, keys)
    return text


def _first_text_with_key(raw: dict[str, Any], keys: tuple[str, ...]) -> tuple[str, str]:
    for key in keys:
        text = _extract_text(raw.get(key))
        if text:
            return text, key
    return "", ""


def _extract_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    if isinstance(value, list):
        return "\n\n".join(part for part in (_extract_text(item) for item in value) if part).strip()
    if isinstance(value, dict):
        for key in ("text", "content", "result", "value"):
            text = _extract_text(value.get(key))
            if text:
                return text
        if value.get("parts"):
            return _extract_text(value["parts"])
        return json.dumps(value, ensure_ascii=False)
    return safe_text(value)


def _messages_from_transcript(text: str):
    pattern = re.compile(r"(?im)^\s*(user|human|assistant|ai|gemini|deepseek|system)\s*[:：]\s*(.*)$")
    matches = list(pattern.finditer(text))
    if not matches:
        return []
    messages = []
    for index, match in enumerate(matches):
        start = match.end()
        end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        inline = match.group(2).strip()
        body = text[start:end].strip()
        content = "\n".join(part for part in (inline, body) if part)
        message = make_message(
            source_message_id=None,
            ordinal=index,
            role=_normalize_role(match.group(1)),
            content=content,
        )
        if message:
            messages.append(message)
    return messages


def _html_to_text(text: str) -> str:
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|h[1-6])>", "\n", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    return unescape(re.sub(r"[ \t]+", " ", text)).strip()


def _document_conversation(path: Path, *, source_kind: str, text: str) -> ImportedConversation:
    message = make_message(
        source_message_id=str(path),
        ordinal=0,
        role="document",
        content=text,
        metadata={"file": str(path), "document_import": True},
    )
    return _conversation_from_messages(
        source_kind=source_kind,
        source_id=str(path),
        title=path.stem,
        messages=[message] if message else [],
        raw={"file": str(path), "document_hash": hash_text(text)},
    )


def _conversation_from_messages(
    *,
    source_kind: str,
    source_id: str,
    title: str,
    messages: list,
    raw: dict,
    created_at: str | None = None,
    updated_at: str | None = None,
) -> ImportedConversation:
    return ImportedConversation(
        source_kind=source_kind,
        source_conversation_id=source_id,
        title=title or title_from_messages(messages),
        created_at=created_at,
        updated_at=updated_at,
        metadata={},
        raw=raw,
        content_hash=hash_json(
            {
                "source_kind": source_kind,
                "source_id": source_id,
                "messages": [(message.role, message.content, message.created_at) for message in messages],
            }
        ),
        messages=messages,
    )


def _normalize_role(role: str) -> str:
    lowered = role.lower()
    if lowered in {"human"}:
        return "user"
    if lowered in {"ai", "bot", "model", "gemini", "deepseek"}:
        return "assistant"
    return lowered
