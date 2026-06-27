from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.db.repository import ImportedMessage


@dataclass
class ImportParseResult:
    conversations: list
    errors: list[str] = field(default_factory=list)
    file_hash: str = ""
    source_metadata: dict[str, Any] = field(default_factory=dict)


def safe_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def timestamp_to_iso(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, int | float):
        try:
            return datetime.fromtimestamp(float(value), tz=UTC).isoformat()
        except (OSError, ValueError):
            return None
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return None
        try:
            return datetime.fromtimestamp(float(stripped), tz=UTC).isoformat()
        except ValueError:
            return stripped
    return None


def hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def hash_text(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def hash_json(value: Any) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def make_message(
    *,
    source_message_id: str | None,
    ordinal: int,
    role: str,
    content: str,
    created_at: str | None = None,
    metadata: dict | None = None,
    raw: dict | None = None,
) -> ImportedMessage | None:
    cleaned = content.strip()
    if not cleaned:
        return None
    message_hash = hash_json(
        {
            "source_message_id": source_message_id,
            "role": role,
            "content": cleaned,
            "created_at": created_at,
        }
    )
    return ImportedMessage(
        source_message_id=source_message_id,
        ordinal=ordinal,
        role=role or "unknown",
        content=cleaned,
        created_at=created_at,
        metadata=metadata or {},
        raw=raw,
        content_hash=message_hash,
    )


def title_from_messages(messages: list[ImportedMessage], fallback: str = "Untitled conversation") -> str:
    for message in messages:
        if message.role in {"user", "human"}:
            title = " ".join(message.content.split())
            if title:
                return title[:80]
    for message in messages:
        title = " ".join(message.content.split())
        if title:
            return title[:80]
    return fallback
