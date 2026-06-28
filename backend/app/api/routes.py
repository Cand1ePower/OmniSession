from __future__ import annotations

import json
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile

from fastapi import APIRouter, File, HTTPException, Query, UploadFile

from app.config import settings
from app.db.connection import get_connection, transaction
from app.db.repository import (
    create_import_task,
    create_or_get_source,
    delete_conversations,
    finish_import_task,
    get_conversation,
    get_import_task,
    insert_conversation,
    list_conversations,
    list_messages,
    search_messages,
)
from app.importers.agent_logs import AgentLogImportError, parse_agent_logs
from app.importers.chatgpt import ChatGPTImportError, parse_chatgpt_export
from app.importers.vendor_files import VendorImportError, parse_vendor_export
from app.models.schemas import (
    ConversationDetail,
    ConversationListItem,
    DeleteConversationsRequest,
    DeleteConversationsResponse,
    HealthResponse,
    ImportTaskResponse,
    MessageItem,
    SearchResult,
)

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", database=str(settings.database_path))


@router.post("/imports/chatgpt", response_model=ImportTaskResponse)
async def import_chatgpt(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="chatgpt")


@router.post("/imports/gemini", response_model=ImportTaskResponse)
async def import_gemini(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="gemini")


@router.post("/imports/deepseek", response_model=ImportTaskResponse)
async def import_deepseek(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="deepseek")


@router.post("/imports/codex/scan", response_model=ImportTaskResponse)
def scan_codex(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else Path.home() / ".codex" / "sessions"
    return _scan_agent_logs(kind="codex", path=scan_path)


@router.post("/imports/claude-code/scan", response_model=ImportTaskResponse)
def scan_claude_code(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else Path.home() / ".claude" / "projects"
    return _scan_agent_logs(kind="claude_code", path=scan_path)


async def _import_uploaded_file(file: UploadFile, *, kind: str) -> ImportTaskResponse:
    suffix = Path(file.filename or f"{kind}-export.zip").suffix or ".zip"
    with NamedTemporaryFile(delete=False, suffix=suffix) as tmp:
        shutil.copyfileobj(file.file, tmp)
        tmp_path = Path(tmp.name)

    with transaction() as connection:
        task_id = create_import_task(connection, kind)

    try:
        parse_result = parse_chatgpt_export(tmp_path) if kind == "chatgpt" else parse_vendor_export(tmp_path, source_kind=kind)
        row = _persist_parse_result(
            task_id=task_id,
            kind=kind,
            name=file.filename or tmp_path.name,
            original_path=file.filename or str(tmp_path),
            parse_result=parse_result,
        )
    except (ChatGPTImportError, VendorImportError) as exc:
        with transaction() as connection:
            finish_import_task(
                connection,
                task_id,
                status="failed",
                total_items=0,
                processed_items=0,
                imported_items=0,
                skipped_items=0,
                error_message=str(exc),
            )
            row = get_import_task(connection, task_id)
    finally:
        tmp_path.unlink(missing_ok=True)

    if row is None:
        raise HTTPException(status_code=500, detail="Import task disappeared")
    return _task_response(row)


def _scan_agent_logs(*, kind: str, path: Path) -> ImportTaskResponse:
    with transaction() as connection:
        task_id = create_import_task(connection, kind)
    try:
        parse_result = parse_agent_logs(path, source_kind=kind)
        row = _persist_parse_result(
            task_id=task_id,
            kind=kind,
            name=f"{kind}: {path}",
            original_path=str(path),
            parse_result=parse_result,
        )
    except AgentLogImportError as exc:
        with transaction() as connection:
            finish_import_task(
                connection,
                task_id,
                status="failed",
                total_items=0,
                processed_items=0,
                imported_items=0,
                skipped_items=0,
                error_message=str(exc),
            )
            row = get_import_task(connection, task_id)
    if row is None:
        raise HTTPException(status_code=500, detail="Import task disappeared")
    return _task_response(row)


def _persist_parse_result(
    *,
    task_id: int,
    kind: str,
    name: str,
    original_path: str,
    parse_result,
):
    with transaction() as connection:
        source_id = create_or_get_source(
            connection,
            kind=kind,
            name=name,
            original_path=original_path,
            file_hash=parse_result.file_hash,
            metadata=parse_result.source_metadata,
        )
        imported = 0
        skipped = 0
        for conversation in parse_result.conversations:
            if insert_conversation(connection, source_id=source_id, conversation=conversation):
                imported += 1
            else:
                skipped += 1
        finish_import_task(
            connection,
            task_id,
            status="success",
            total_items=len(parse_result.conversations) + len(parse_result.errors),
            processed_items=len(parse_result.conversations) + len(parse_result.errors),
            imported_items=imported,
            skipped_items=skipped,
            error_message="\n".join(parse_result.errors) if parse_result.errors else None,
            source_id=source_id,
        )
        return get_import_task(connection, task_id)


@router.get("/imports/{task_id}", response_model=ImportTaskResponse)
def get_task(task_id: int) -> ImportTaskResponse:
    with get_connection() as connection:
        row = get_import_task(connection, task_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Import task not found")
    return _task_response(row)


@router.get("/conversations", response_model=list[ConversationListItem])
def conversations(
    source: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationListItem]:
    with get_connection() as connection:
        rows = list_conversations(connection, source_kind=source, limit=limit, offset=offset)
    return [ConversationListItem(**dict(row)) for row in rows]


@router.post("/conversations/delete", response_model=DeleteConversationsResponse)
def delete_conversation_selection(payload: DeleteConversationsRequest) -> DeleteConversationsResponse:
    conversation_ids = sorted(set(payload.conversation_ids))
    if not conversation_ids:
        raise HTTPException(status_code=400, detail="No conversations selected")
    with transaction() as connection:
        deleted_conversations, deleted_messages = delete_conversations(connection, conversation_ids=conversation_ids)
    return DeleteConversationsResponse(deleted_conversations=deleted_conversations, deleted_messages=deleted_messages)


@router.get("/conversations/{conversation_id}", response_model=ConversationDetail)
def conversation_detail(conversation_id: int) -> ConversationDetail:
    with get_connection() as connection:
        row = get_conversation(connection, conversation_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        message_rows = list_messages(connection, conversation_id)

    return ConversationDetail(
        id=row["id"],
        source_kind=row["source_kind"],
        source_conversation_id=row["source_conversation_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        message_count=row["message_count"],
        metadata=json.loads(row["metadata_json"] or "{}"),
        messages=[
            MessageItem(
                id=message["id"],
                ordinal=message["ordinal"],
                role=message["role"],
                content=message["content"],
                created_at=message["created_at"],
                metadata=json.loads(message["metadata_json"] or "{}"),
            )
            for message in message_rows
        ],
    )


@router.delete("/conversations/{conversation_id}", response_model=DeleteConversationsResponse)
def delete_conversation(conversation_id: int) -> DeleteConversationsResponse:
    with transaction() as connection:
        deleted_conversations, deleted_messages = delete_conversations(connection, conversation_ids=[conversation_id])
    if deleted_conversations == 0:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return DeleteConversationsResponse(deleted_conversations=deleted_conversations, deleted_messages=deleted_messages)


@router.delete("/conversations", response_model=DeleteConversationsResponse)
def delete_conversation_batch(source: str = Query(min_length=1)) -> DeleteConversationsResponse:
    with transaction() as connection:
        deleted_conversations, deleted_messages = delete_conversations(connection, source_kind=source)
    return DeleteConversationsResponse(deleted_conversations=deleted_conversations, deleted_messages=deleted_messages)


@router.get("/search", response_model=list[SearchResult])
def search(
    q: str = Query(min_length=1),
    limit: int = Query(default=50, ge=1, le=100),
) -> list[SearchResult]:
    with get_connection() as connection:
        rows = search_messages(connection, query=q, limit=limit)
    return [SearchResult(**dict(row)) for row in rows]


def _task_response(row) -> ImportTaskResponse:
    return ImportTaskResponse(
        id=row["id"],
        kind=row["kind"],
        status=row["status"],
        total_items=row["total_items"],
        processed_items=row["processed_items"],
        imported_items=row["imported_items"],
        skipped_items=row["skipped_items"],
        error_message=row["error_message"],
    )
