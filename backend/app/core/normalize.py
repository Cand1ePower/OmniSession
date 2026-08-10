from __future__ import annotations

import json
import re
from dataclasses import replace
from typing import Any

from app.core.rules import apply_tag_rules
from app.db.repository import ImportedConversation, ImportedMessage
from app.importers.common import hash_json, safe_text, title_from_messages

PLATFORM_NAMES = {
    "chatgpt": "ChatGPT",
    "gemini": "Gemini",
    "deepseek": "DeepSeek",
    "codex": "Codex",
    "claude_code": "Claude Code",
    "antigravity": "Antigravity",
    "grok": "Grok CLI",
}

SOURCE_TYPES = {
    "chatgpt": "web_export",
    "gemini": "web_export",
    "deepseek": "web_export",
    "codex": "local_file",
    "claude_code": "local_file",
    "antigravity": "local_file",
    "grok": "local_file",
}

USER_ROLES = {"user", "human"}
ASSISTANT_ROLES = {"assistant", "ai", "bot", "model", "gemini", "deepseek"}


def project_from_cwd(cwd: str) -> str:
    """cwd 末级目录名作为项目;盘符根、用户主目录、超长名等无信息量的情况返回空。"""
    cwd = (cwd or "").strip()
    if not cwd:
        return ""
    parts = [part for part in re.split(r"[\\/]+", cwd) if part]
    if not parts:
        return ""
    leaf = parts[-1]
    if leaf in (".", "..") or len(leaf) > 60:
        return ""
    if re.fullmatch(r"[A-Za-z]:", leaf):  # 盘符根,如 C:
        return ""
    parent = parts[-2].lower() if len(parts) >= 2 else ""
    if parent in ("users", "home"):  # C:\Users\<用户名> / /home/<用户名>:主目录不是项目
        return ""
    return leaf


def normalize_conversation(
    conversation: ImportedConversation,
    *,
    tag_rules: list[dict[str, Any]] | None = None,
    project_rules: list[dict[str, Any]] | None = None,
) -> ImportedConversation:
    messages = _normalize_messages(conversation.messages)
    title = _clean_title(conversation.title) or title_from_messages(messages)
    original_title = conversation.original_title or conversation.title or title
    clean_content = _clean_content(messages)
    raw_content = _raw_content(conversation, fallback=clean_content)
    rule_text = " ".join([title, clean_content, conversation.summary or "", conversation.project or ""])
    tags = apply_tag_rules(rule_text, tag_rules)
    project = conversation.project
    if conversation.source_kind in ("codex", "claude_code", "antigravity", "grok"):
        # 本机 agent 会话的工作目录就是天然的项目归属,比任何关键词规则都准。
        project = project_from_cwd(safe_text((conversation.metadata or {}).get("cwd")))
    user_count = sum(1 for message in messages if message.role == "user")
    assistant_count = sum(1 for message in messages if message.role == "assistant")
    metadata = {
        **(conversation.metadata or {}),
        "normalized": True,
        "platform": PLATFORM_NAMES.get(conversation.source_kind, conversation.source_kind),
        "source_type": SOURCE_TYPES.get(conversation.source_kind, conversation.source_type or "manual_import"),
    }
    content_hash = hash_json(
        {
            "platform": PLATFORM_NAMES.get(conversation.source_kind, conversation.source_kind),
            "source_id": conversation.source_conversation_id,
            "title": title,
            "created_at": conversation.created_at,
            "messages": [(message.role, message.content, message.created_at) for message in messages],
        }
    )
    return replace(
        conversation,
        platform=PLATFORM_NAMES.get(conversation.source_kind, conversation.source_kind),
        source_type=SOURCE_TYPES.get(conversation.source_kind, conversation.source_type or "manual_import"),
        title=title,
        original_title=original_title,
        messages=messages,
        raw_content=raw_content,
        clean_content=clean_content,
        user_message_count=user_count,
        assistant_message_count=assistant_count,
        tags=sorted(set([*(conversation.tags or []), *tags])),
        project=project,
        summary=conversation.summary or "",
        analysis_status=conversation.analysis_status or "pending",
        analysis_error=conversation.analysis_error,
        import_status="normalized",
        import_error=None,
        metadata=metadata,
        content_hash=content_hash,
    )


def _normalize_messages(messages: list[ImportedMessage]) -> list[ImportedMessage]:
    normalized = []
    for index, message in enumerate(messages):
        content = _normalize_whitespace(message.content)
        if not content:
            continue
        role = _normalize_role(message.role)
        content_hash = hash_json(
            {
                "source_message_id": message.source_message_id,
                "role": role,
                "content": content,
                "created_at": message.created_at,
            }
        )
        normalized.append(
            replace(
                message,
                ordinal=len(normalized),
                role=role,
                content=content,
                content_hash=content_hash,
            )
        )
    return normalized


def _normalize_role(role: str) -> str:
    lowered = safe_text(role).lower()
    if lowered in USER_ROLES:
        return "user"
    if lowered in ASSISTANT_ROLES:
        return "assistant"
    if lowered in {"system", "tool", "tool_result", "reasoning", "document"}:
        return lowered
    if lowered.startswith("event:"):
        return lowered
    return lowered or "unknown"


def _clean_title(title: str) -> str:
    cleaned = _normalize_whitespace(re.sub(r"(?s)<[^>]+>", " ", title or ""))
    return cleaned[:120]


def _normalize_whitespace(value: str) -> str:
    return re.sub(r"[ \t\r\f\v]+", " ", safe_text(value)).strip()


def _clean_content(messages: list[ImportedMessage]) -> str:
    parts = []
    for message in messages:
        label = {
            "user": "User",
            "assistant": "Assistant",
            "system": "System",
            "tool": "Tool",
            "tool_result": "Tool Result",
            "reasoning": "Reasoning",
            "document": "Document",
        }.get(message.role, message.role)
        parts.append(f"{label}: {message.content}")
    return "\n\n".join(parts)


def _raw_content(conversation: ImportedConversation, *, fallback: str) -> str:
    if conversation.raw_content:
        return conversation.raw_content
    if conversation.raw is None:
        return fallback
    try:
        return json.dumps(conversation.raw, ensure_ascii=False, sort_keys=True)
    except TypeError:
        return safe_text(conversation.raw) or fallback
