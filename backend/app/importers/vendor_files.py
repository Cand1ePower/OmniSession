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
    suffix = path.suffix.lower()
    if suffix == ".json":
        raw = json.loads(path.read_text(encoding="utf-8"))
        parsed = _parse_json_value(raw, source_kind=source_kind, file_path=path)
        if parsed:
            return parsed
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
        candidates = _find_conversation_lists(raw)
        if candidates:
            conversations: list[ImportedConversation] = []
            for candidate in candidates:
                conversations.extend(_parse_json_value(candidate, source_kind=source_kind, file_path=file_path))
            return conversations
        one = _conversation_from_object(raw, source_kind=source_kind, file_path=file_path)
        return [one] if one else []
    if isinstance(raw, list):
        conversations = []
        for index, item in enumerate(raw):
            one = _conversation_from_object(item, source_kind=source_kind, file_path=file_path, index=index)
            if one:
                conversations.append(one)
        return conversations
    return []


def _find_conversation_lists(raw: dict[str, Any]) -> list[list[Any]]:
    lists = []
    for key in ("conversations", "chats", "items", "history", "messages"):
        value = raw.get(key)
        if isinstance(value, list) and value and any(isinstance(item, dict) for item in value):
            if key == "messages" and _looks_like_message_list(value):
                continue
            lists.append(value)
    return lists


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
    for ordinal, message_raw in enumerate(message_values):
        message = _message_from_object(message_raw, ordinal)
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
    source_id = safe_text(raw.get("id") or raw.get("conversation_id") or raw.get("chat_id")) or f"{file_path}:{index}"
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
    for key in ("messages", "turns", "entries", "mapping"):
        value = raw.get(key)
        if isinstance(value, list):
            return value
        if isinstance(value, dict):
            return list(value.values())
    return []


def _looks_like_message_list(value: list[Any]) -> bool:
    return any(isinstance(item, dict) and ("role" in item or "author" in item or "content" in item) for item in value)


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
