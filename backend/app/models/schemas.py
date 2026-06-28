from __future__ import annotations

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    status: str
    database: str


class ImportTaskResponse(BaseModel):
    id: int
    kind: str
    status: str
    total_items: int
    processed_items: int
    imported_items: int
    skipped_items: int
    error_message: str | None = None


class ConversationListItem(BaseModel):
    id: int
    source_kind: str
    title: str
    created_at: str | None = None
    updated_at: str | None = None
    message_count: int


class MessageItem(BaseModel):
    id: int
    ordinal: int
    role: str
    content: str
    created_at: str | None = None
    metadata: dict = Field(default_factory=dict)


class ConversationDetail(BaseModel):
    id: int
    source_kind: str
    source_conversation_id: str | None = None
    title: str
    created_at: str | None = None
    updated_at: str | None = None
    message_count: int
    metadata: dict = Field(default_factory=dict)
    messages: list[MessageItem]


class SearchResult(BaseModel):
    conversation_id: int
    message_id: int
    title: str
    source_kind: str
    role: str
    snippet: str


class DeleteConversationsRequest(BaseModel):
    conversation_ids: list[int] = Field(default_factory=list)


class DeleteConversationsResponse(BaseModel):
    deleted_conversations: int
    deleted_messages: int
