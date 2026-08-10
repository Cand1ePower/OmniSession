from __future__ import annotations

import json
import io
import shutil
import sqlite3
import threading
import zipfile
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.parse import quote

from fastapi import APIRouter, File, Header, HTTPException, Query, Response, UploadFile

from app.config import settings
from app.db.connection import get_connection, transaction
from app.db.schema import init_db
from app.db.repository import (
    assign_conversation_project,
    analysis_queue_summary,
    apply_conversation_rules,
    bulk_update_analysis_job_status,
    create_extension_sync_request,
    create_import_task,
    create_or_get_source,
    create_project,
    expire_stale_extension_requests,
    get_extension_cursors,
    get_extension_runtime,
    get_extension_sync_request,
    get_extension_token,
    record_extension_heartbeat,
    list_extension_sync_requests,
    next_pending_extension_request,
    set_extension_cursor,
    set_extension_token,
    touch_extension_last_seen,
    update_extension_sync_request,
    conversation_project_groups,
    count_conversations,
    dashboard_summary,
    debug_snapshot,
    delete_conversations,
    enqueue_analysis_jobs,
    enhanced_search,
    embedding_index_status,
    get_analysis_for_conversation,
    get_app_preferences,
    get_analysis_job,
    finish_import_task,
    get_conversation,
    get_embedding_settings,
    get_embedding_settings_private,
    get_import_task,
    get_llm_settings,
    get_llm_settings_private,
    get_project_rules,
    get_project_detail,
    get_review_report,
    get_tag_rules,
    generate_review_report,
    knowledge_markdown,
    insert_conversation,
    list_analysis_jobs,
    list_conversations,
    list_next_analysis_jobs,
    list_knowledge_items,
    list_messages,
    list_project_summaries,
    list_prompt_versions,
    list_review_reports,
    list_todo_items,
    get_prompt_version,
    platform_statistics,
    preview_mojibake_repair,
    project_markdown,
    repair_mojibake_metadata,
    save_conversation_analysis,
    save_app_preferences,
    save_embedding_settings,
    save_llm_settings,
    save_project_rules,
    save_tag_rules,
    search_messages,
    semantic_search,
    source_sync_status,
    similar_conversations,
    rebuild_embedding_index,
    tag_statistics,
    timeline_items,
    todo_markdown,
    conversation_markdown,
    time_trend_statistics,
    update_analysis_job_status,
    update_conversation_analysis_fields,
    update_conversation_fields,
    update_todo_item,
)
from app.core import auto_backup, auto_rescan, download_watch
from app.core.llm_provider import LLMProviderError, build_llm_provider
from app.core.embedding_provider import EmbeddingProviderError, build_embedding_provider
from app.core.normalize import normalize_conversation
from app.importers.agent_logs import AgentLogImportError, parse_agent_logs
from app.importers.antigravity import AntigravityImportError, default_workspace_storage, parse_antigravity_sessions
from app.importers.chatgpt import ChatGPTImportError, parse_chatgpt_export, parse_conversation_payload
from app.importers.grok import GrokImportError, default_grok_sessions, parse_grok_sessions
from app.importers.vendor_files import VendorImportError, parse_vendor_export
from app.models.schemas import (
    AutoRescanStatus,
    ConversationDetail,
    DownloadWatchStatus,
    ConversationAnalysis,
    ConversationAnalysisUpdateRequest,
    ConversationListItem,
    ConversationPage,
    ConversationProjectGroup,
    ConversationUpdateRequest,
    DashboardResponse,
    DeleteConversationsRequest,
    DeleteConversationsResponse,
    DebugSnapshot,
    DataQualityRepairRequest,
    DataQualityRepairResponse,
    DataQualityReport,
    EnhancedSearchResult,
    EmbeddingIndexStatus,
    EmbeddingSettings,
    HealthResponse,
    LLMSettings,
    AppSettings,
    AppPreferences,
    ConfigValidationResponse,
    BackupInfo,
    AnalysisEnqueueRequest,
    AnalysisEnqueueResponse,
    AnalysisBatchRunRequest,
    AnalysisBatchRunResponse,
    AnalysisJobItem,
    AnalysisQueueControlRequest,
    AnalysisQueueControlResponse,
    AnalysisQueueSummary,
    AnalysisRunResponse,
    AnalysisWorkerStartRequest,
    AnalysisWorkerStatus,
    ExtensionFinishRequest,
    ExtensionHeartbeatRequest,
    ExtensionIngestRequest,
    ExtensionIngestResponse,
    ExtensionStatus,
    ExtensionSyncCreateRequest,
    ExtensionSyncRequestItem,
    ExtensionTaskResponse,
    ExtensionTokenResponse,
    ImportTaskResponse,
    KnowledgeItem,
    MessageItem,
    PlatformStat,
    ProjectAssignRequest,
    ProjectCreateRequest,
    ProjectDetail,
    ProjectSummary,
    PromptVersionItem,
    ReviewReportGenerateRequest,
    ReviewReportItem,
    ProjectRuleItem,
    RuleApplyRequest,
    RuleApplyResponse,
    SearchResult,
    SemanticSearchResult,
    SourceSyncStatus,
    TagStat,
    TagRuleItem,
    TimelineItem,
    TimeTrendPoint,
    TodoItem,
    TodoUpdateRequest,
)

router = APIRouter()
advanced_router = APIRouter()

_worker_lock = threading.Lock()
_DATABASE_WRITE_LOCK = threading.Lock()
_worker_stop_event = threading.Event()
_worker_thread: threading.Thread | None = None
_worker_state = {
    "batch_size": 1,
    "interval_seconds": 2.0,
    "started_at": None,
    "stopped_at": None,
    "last_run_at": None,
    "processed_jobs": 0,
    "failed_jobs": 0,
    "last_error": "",
}


def _serialize_database_write(func):
    @wraps(func)
    def wrapped(*args, **kwargs):
        with _DATABASE_WRITE_LOCK:
            return func(*args, **kwargs)

    return wrapped


@router.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(status="ok", database=str(settings.database_path))


@router.get("/debug/logs", response_model=DebugSnapshot)
def debug_logs(limit: int = Query(default=30, ge=1, le=200)) -> DebugSnapshot:
    with get_connection() as connection:
        snapshot = debug_snapshot(connection, limit=limit)
    return DebugSnapshot(database_path=str(settings.database_path), **snapshot)


@router.post("/imports/chatgpt", response_model=ImportTaskResponse)
async def import_chatgpt(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="chatgpt")


@router.post("/imports/gemini", response_model=ImportTaskResponse)
async def import_gemini(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="gemini")


@router.post("/imports/deepseek", response_model=ImportTaskResponse)
async def import_deepseek(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="deepseek")


@router.post("/imports/claude", response_model=ImportTaskResponse)
async def import_claude(file: UploadFile = File(...)) -> ImportTaskResponse:
    return await _import_uploaded_file(file, kind="claude")


@router.post("/imports/codex/scan", response_model=ImportTaskResponse)
def scan_codex(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else Path.home() / ".codex" / "sessions"
    return _scan_agent_logs(kind="codex", path=scan_path)


@router.post("/imports/claude-code/scan", response_model=ImportTaskResponse)
def scan_claude_code(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else Path.home() / ".claude" / "projects"
    return _scan_agent_logs(kind="claude_code", path=scan_path)


@router.post("/imports/antigravity/scan", response_model=ImportTaskResponse)
def scan_antigravity(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else default_workspace_storage()
    return _scan_antigravity(path=scan_path)


@router.post("/imports/grok/scan", response_model=ImportTaskResponse)
def scan_grok(path: str | None = Query(default=None)) -> ImportTaskResponse:
    scan_path = Path(path).expanduser() if path else default_grok_sessions()
    return _scan_grok(path=scan_path)


@router.get("/imports/auto-rescan/status", response_model=AutoRescanStatus)
def auto_rescan_status() -> AutoRescanStatus:
    return AutoRescanStatus(**auto_rescan.get_status())


@router.get("/downloads/watch/status", response_model=DownloadWatchStatus)
def download_watch_status() -> DownloadWatchStatus:
    return DownloadWatchStatus(**download_watch.get_status())


# --- 浏览器扩展(Phase 4):按需拉取。应用侧登记任务,扩展侧领取/回传,token 配对鉴权。 ---

_EXTENSION_PLATFORMS = {"chatgpt", "deepseek", "gemini", "claude"}


def _extension_request_item(row) -> ExtensionSyncRequestItem:
    return ExtensionSyncRequestItem(
        id=row["id"],
        platform=row["platform"],
        status=row["status"],
        cursor_before=row["cursor_before"],
        cursor_after=row["cursor_after"],
        imported_items=row["imported_items"],
        skipped_items=row["skipped_items"],
        error_message=row["error_message"],
        requested_at=row["requested_at"],
        updated_at=row["updated_at"],
    )


def _require_extension_token(header_token: str | None) -> None:
    with get_connection() as connection:
        token = get_extension_token(connection)
    if not token:
        raise HTTPException(status_code=401, detail="扩展尚未配对：先在应用里生成配对码")
    if not header_token or header_token != token:
        raise HTTPException(status_code=401, detail="配对码不正确")


@advanced_router.post("/extension/token", response_model=ExtensionTokenResponse)
def create_extension_token() -> ExtensionTokenResponse:
    import secrets

    token = secrets.token_urlsafe(32)
    with transaction() as connection:
        set_extension_token(connection, token)
    return ExtensionTokenResponse(token=token)


_EXTENSION_ONLINE_WINDOW_SECONDS = 6 * 60  # 心跳周期 5 分钟,超过 6 分钟视为离线/未安装


@router.get("/extension/status", response_model=ExtensionStatus)
def extension_status() -> ExtensionStatus:
    with get_connection() as connection:
        token = get_extension_token(connection)
        cursors = get_extension_cursors(connection)
        requests = list_extension_sync_requests(connection, limit=10)
        runtime = get_extension_runtime(connection)
    last_seen_at = runtime.get("last_seen_at")
    online = False
    if last_seen_at:
        try:
            seen = datetime.fromisoformat(str(last_seen_at))
            online = (datetime.now(UTC) - seen).total_seconds() < _EXTENSION_ONLINE_WINDOW_SECONDS
        except ValueError:
            online = False
    return ExtensionStatus(
        paired=bool(token),
        token=token,
        online=online,
        last_seen_at=last_seen_at,
        extension_version=runtime.get("version"),
        cursors=cursors,
        requests=[_extension_request_item(row) for row in requests],
    )


@router.post("/extension/heartbeat")
@_serialize_database_write
def extension_heartbeat(payload: ExtensionHeartbeatRequest) -> dict:
    """扩展存活心跳(免 token:只记录"装了",不暴露任何数据;后端仅监听本机)。"""
    with transaction() as connection:
        record_extension_heartbeat(connection, version=payload.version[:40])
        paired = bool(get_extension_token(connection))
    return {"ok": True, "paired": paired}


@router.get("/extension/install-guide")
def extension_install_guide() -> Response:
    """本地安装引导页:应用发现扩展未安装时自动在浏览器打开这一页。新模型免配对。"""
    extension_dir = Path(__file__).resolve().parents[3] / "extension"
    dir_display = str(extension_dir) if extension_dir.exists() else "(仓库 extension/ 目录)"
    html = f"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<title>安装 OmniSession Sync 扩展</title>
<style>
body{{max-width:640px;margin:40px auto;padding:0 20px;font-family:"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;color:#1a1a1a;line-height:1.7}}
h1{{font-size:20px}} .step{{margin:18px 0;padding:14px 16px;border:1px solid #ddd;border-radius:10px}}
code{{display:inline-block;padding:4px 10px;margin-top:6px;background:#f4f4f4;border:1px solid #ddd;border-radius:6px;cursor:pointer;word-break:break-all;font-size:13px}}
code:hover{{background:#eaeaea}} .hint{{color:#777;font-size:13px}} .copied{{background:#dcefe2 !important}}
</style></head><body>
<h1>安装浏览器扩展(约 1 分钟,无需配对)</h1>
<p class="hint">装好后:在应用里点「导出 ChatGPT / DeepSeek」,扩展会在平台页面自动完成导出点击;
下载的导出包落地后应用自动导入。扩展会自动找到本应用,不需要填任何地址。</p>
<div class="step"><b>1. 打开扩展管理页</b><p>在浏览器地址栏输入(点击可复制):</p><code onclick="copyText(this)">chrome://extensions</code><p class="hint">Edge 用 edge://extensions</p></div>
<div class="step"><b>2. 打开右上角「开发者模式」开关</b></div>
<div class="step"><b>3. 点「加载已解压的扩展程序」,选择这个目录(点击可复制):</b><br><code onclick="copyText(this)">{dir_display}</code></div>
<div class="step"><b>完成!</b><p>回到应用,面板显示「已连接」后点「导出 ChatGPT」试试。
ChatGPT 的导出会发确认邮件,点邮件里的下载链接即可(下载后自动入库);DeepSeek 直接下载、全自动。</p></div>
<script>
function copyText(el) {{
  navigator.clipboard.writeText(el.textContent).then(() => {{
    el.classList.add('copied');
    setTimeout(() => el.classList.remove('copied'), 800);
  }});
}}
</script></body></html>"""
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.post("/extension/sync-requests", response_model=ExtensionSyncRequestItem)
def create_sync_request(payload: ExtensionSyncCreateRequest) -> ExtensionSyncRequestItem:
    platform = payload.platform.strip().lower()
    if platform not in _EXTENSION_PLATFORMS:
        raise HTTPException(status_code=400, detail=f"platform 必须是 {sorted(_EXTENSION_PLATFORMS)} 之一")
    with transaction() as connection:
        row = create_extension_sync_request(connection, platform=platform)
    return _extension_request_item(row)


# 导出自动化模型(当前方向):扩展在平台页面上自动完成"打开导出入口 → 点击导出"。
# 免 token:这些接口只暴露"用户想导出哪个平台"这一事实,后端仅监听本机。
# ZIP 落地后由下载目录监听自动入库,形成闭环。

@router.get("/extension/export-tasks", response_model=ExtensionTaskResponse)
@_serialize_database_write
def extension_export_tasks(platform: str = Query(min_length=1)) -> ExtensionTaskResponse:
    normalized = platform.strip().lower()
    with transaction() as connection:
        touch_extension_last_seen(connection)  # 轮询即在线:平台页开着时状态不再依赖定时心跳
        expire_stale_extension_requests(connection)
        row = next_pending_extension_request(connection, platform=normalized)
    return ExtensionTaskResponse(task=_extension_request_item(row) if row else None, cursor=None)


@router.post("/extension/export-tasks/{request_id}/status", response_model=ExtensionSyncRequestItem)
def set_export_task_status(request_id: int, payload: ExtensionFinishRequest) -> ExtensionSyncRequestItem:
    if payload.status not in {"running", "done", "failed"}:
        raise HTTPException(status_code=400, detail="status 必须是 running、done 或 failed")
    with transaction() as connection:
        row = get_extension_sync_request(connection, request_id)
        if row is None:
            raise HTTPException(status_code=404, detail="导出任务不存在")
        update_extension_sync_request(connection, request_id, status=payload.status, error_message=payload.error_message)
        row = get_extension_sync_request(connection, request_id)
    return _extension_request_item(row)


@advanced_router.get("/extension/tasks", response_model=ExtensionTaskResponse)
def extension_tasks(
    platform: str = Query(min_length=1),
    x_aimem_token: str | None = Header(default=None),
) -> ExtensionTaskResponse:
    _require_extension_token(x_aimem_token)
    normalized = platform.strip().lower()
    with get_connection() as connection:
        row = next_pending_extension_request(connection, platform=normalized)
        cursor = get_extension_cursors(connection).get(normalized)
    return ExtensionTaskResponse(task=_extension_request_item(row) if row else None, cursor=cursor)


@advanced_router.post("/extension/tasks/{request_id}/claim", response_model=ExtensionSyncRequestItem)
def claim_extension_task(request_id: int, x_aimem_token: str | None = Header(default=None)) -> ExtensionSyncRequestItem:
    _require_extension_token(x_aimem_token)
    with transaction() as connection:
        row = get_extension_sync_request(connection, request_id)
        if row is None:
            raise HTTPException(status_code=404, detail="同步任务不存在")
        update_extension_sync_request(connection, request_id, status="running")
        row = get_extension_sync_request(connection, request_id)
    return _extension_request_item(row)


@advanced_router.post("/extension/ingest", response_model=ExtensionIngestResponse)
def extension_ingest(payload: ExtensionIngestRequest, x_aimem_token: str | None = Header(default=None)) -> ExtensionIngestResponse:
    _require_extension_token(x_aimem_token)
    platform = payload.platform.strip().lower()
    if platform != "chatgpt":
        raise HTTPException(status_code=400, detail="v1 只支持 chatgpt 平台的扩展拉取")
    if not payload.conversations:
        raise HTTPException(status_code=400, detail="conversations 不能为空")

    imported = 0
    skipped = 0
    errors: list[str] = []
    with transaction() as connection:
        request = get_extension_sync_request(connection, payload.task_id)
        if request is None:
            raise HTTPException(status_code=404, detail="同步任务不存在")
        task_id = create_import_task(connection, platform)
        source_id = create_or_get_source(
            connection,
            kind=platform,
            name=f"extension: {platform}",
            original_path=f"extension://{platform}",
            file_hash=f"extension:{platform}",
            metadata={"format": "extension_pull", "platform": platform},
        )
        tag_rules = get_tag_rules(connection)
        project_rules = get_project_rules(connection)
        for index, raw in enumerate(payload.conversations):
            try:
                conversation = parse_conversation_payload(raw)
                normalized = normalize_conversation(conversation, tag_rules=tag_rules, project_rules=project_rules)
            except Exception as exc:  # noqa: BLE001 - 单条坏数据不中断整批
                errors.append(f"conversation[{index}]: {exc}")
                continue
            if not normalized.messages:
                skipped += 1
                continue
            if insert_conversation(connection, source_id=source_id, conversation=normalized):
                imported += 1
            else:
                skipped += 1
        finish_import_task(
            connection,
            task_id,
            status="success" if not errors else "partial",
            total_items=len(payload.conversations),
            processed_items=len(payload.conversations),
            imported_items=imported,
            skipped_items=skipped,
            error_message="\n".join(errors) if errors else None,
            source_id=source_id,
        )
        update_extension_sync_request(
            connection,
            payload.task_id,
            add_imported=imported,
            add_skipped=skipped,
        )
        if payload.cursor:
            current = get_extension_cursors(connection).get(platform) or ""
            if payload.cursor > current:
                set_extension_cursor(connection, platform=platform, cursor=payload.cursor)
            update_extension_sync_request(connection, payload.task_id, cursor_after=payload.cursor)
    return ExtensionIngestResponse(imported=imported, skipped=skipped, errors=errors)


@advanced_router.post("/extension/tasks/{request_id}/finish", response_model=ExtensionSyncRequestItem)
def finish_extension_task(
    request_id: int,
    payload: ExtensionFinishRequest,
    x_aimem_token: str | None = Header(default=None),
) -> ExtensionSyncRequestItem:
    _require_extension_token(x_aimem_token)
    if payload.status not in {"done", "failed"}:
        raise HTTPException(status_code=400, detail="status 必须是 done 或 failed")
    with transaction() as connection:
        row = get_extension_sync_request(connection, request_id)
        if row is None:
            raise HTTPException(status_code=404, detail="同步任务不存在")
        update_extension_sync_request(connection, request_id, status=payload.status, error_message=payload.error_message)
        row = get_extension_sync_request(connection, request_id)
    return _extension_request_item(row)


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


@_serialize_database_write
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


@_serialize_database_write
def _scan_antigravity(*, path: Path) -> ImportTaskResponse:
    with transaction() as connection:
        task_id = create_import_task(connection, "antigravity")
    try:
        parse_result = parse_antigravity_sessions(path)
        row = _persist_parse_result(
            task_id=task_id,
            kind="antigravity",
            name=f"antigravity: {path}",
            original_path=str(path),
            parse_result=parse_result,
        )
    except AntigravityImportError as exc:
        with transaction() as connection:
            finish_import_task(connection, task_id, status="failed", total_items=0, processed_items=0, imported_items=0, skipped_items=0, error_message=str(exc))
            row = get_import_task(connection, task_id)
    if row is None:
        raise HTTPException(status_code=500, detail="Import task disappeared")
    return _task_response(row)


@_serialize_database_write
def _scan_grok(*, path: Path) -> ImportTaskResponse:
    with transaction() as connection:
        task_id = create_import_task(connection, "grok")
    try:
        parse_result = parse_grok_sessions(path)
        row = _persist_parse_result(
            task_id=task_id,
            kind="grok",
            name=f"grok: {path}",
            original_path=str(path),
            parse_result=parse_result,
        )
    except GrokImportError as exc:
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
        errors = list(parse_result.errors)
        tag_rules = get_tag_rules(connection)
        project_rules = get_project_rules(connection)
        for conversation in parse_result.conversations:
            try:
                normalized = normalize_conversation(conversation, tag_rules=tag_rules, project_rules=project_rules)
            except Exception as exc:  # noqa: BLE001 - one malformed conversation should not kill the import
                errors.append(f"{conversation.source_conversation_id or conversation.title}: normalize failed: {exc}")
                continue
            if insert_conversation(connection, source_id=source_id, conversation=normalized):
                imported += 1
            else:
                skipped += 1
        finish_import_task(
            connection,
            task_id,
            status="success" if not errors else "partial",
            total_items=len(parse_result.conversations) + len(errors),
            processed_items=len(parse_result.conversations) + len(errors),
            imported_items=imported,
            skipped_items=skipped,
            error_message="\n".join(errors) if errors else None,
            source_id=source_id,
        )
        return get_import_task(connection, task_id)


@router.get("/sources/status", response_model=list[SourceSyncStatus])
def sources_status() -> list[SourceSyncStatus]:
    with get_connection() as connection:
        rows = source_sync_status(connection)
    return [SourceSyncStatus(**row) for row in rows]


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
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    project: str | None = Query(default=None),
    analysis_status: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    q: str | None = Query(default=None),
    sort: str = Query(default="activity_desc"),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
) -> list[ConversationListItem]:
    with get_connection() as connection:
        rows = list_conversations(
            connection,
            source_kind=source,
            platform=platform,
            tag=tag,
            project=project,
            analysis_status=analysis_status,
            start_date=start_date,
            end_date=end_date,
            query=q,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    return [_conversation_list_item(row) for row in rows]


@router.get("/conversations/page", response_model=ConversationPage)
def conversations_page(
    source: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    project: str | None = Query(default=None),
    unassigned_project: bool = Query(default=False),
    workspace_path: str | None = Query(default=None),
    analysis_status: str | None = Query(default=None),
    start_date: str | None = Query(default=None),
    end_date: str | None = Query(default=None),
    q: str | None = Query(default=None),
    starred: bool = Query(default=False),
    sort: str = Query(default="activity_desc"),
    limit: int = Query(default=80, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> ConversationPage:
    with get_connection() as connection:
        total = count_conversations(
            connection,
            source_kind=source,
            platform=platform,
            tag=tag,
            project=project,
            project_missing=unassigned_project,
            workspace_path=workspace_path,
            analysis_status=analysis_status,
            start_date=start_date,
            end_date=end_date,
            query=q,
            starred=starred or None,
        )
        project_groups = conversation_project_groups(
            connection,
            source_kind=source,
            platform=platform,
            tag=tag,
            project=project,
            project_missing=unassigned_project,
            workspace_path=workspace_path,
            analysis_status=analysis_status,
            start_date=start_date,
            end_date=end_date,
            query=q,
            starred=starred or None,
        )
        rows = list_conversations(
            connection,
            source_kind=source,
            platform=platform,
            tag=tag,
            project=project,
            project_missing=unassigned_project,
            workspace_path=workspace_path,
            analysis_status=analysis_status,
            start_date=start_date,
            end_date=end_date,
            query=q,
            starred=starred or None,
            sort=sort,
            limit=limit,
            offset=offset,
        )
    items = [_conversation_list_item(row) for row in rows]
    return ConversationPage(
        items=items,
        project_groups=[ConversationProjectGroup(**row) for row in project_groups],
        total=total,
        limit=limit,
        offset=offset,
        has_more=offset + len(items) < total,
    )


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(platform: str | None = Query(default=None)) -> DashboardResponse:
    selected_platform = platform.strip() if platform and platform.strip() else None
    with get_connection() as connection:
        summary = dashboard_summary(connection, selected_platform)
        platforms = platform_statistics(connection, selected_platform)
        trend_7d = time_trend_statistics(connection, bucket="7d", platform=selected_platform)
        trend_30d = time_trend_statistics(connection, bucket="30d", platform=selected_platform)
        trend_12m = time_trend_statistics(connection, bucket="12m", platform=selected_platform)
    return DashboardResponse(
        total_conversations=summary["total_conversations"],
        total_messages=summary["total_messages"],
        user_messages=summary["user_messages"],
        assistant_messages=summary["assistant_messages"],
        platform_count=summary["platform_count"],
        earliest_conversation_at=summary["earliest_conversation_at"],
        latest_conversation_at=summary["latest_conversation_at"],
        latest_imported_at=summary["latest_imported_at"],
        conversations_this_week=summary["conversations_this_week"] or 0,
        conversations_this_month=summary["conversations_this_month"] or 0,
        platforms=[PlatformStat(**dict(row)) for row in platforms],
        trend_7d=[TimeTrendPoint(**dict(row)) for row in trend_7d],
        trend_30d=[TimeTrendPoint(**dict(row)) for row in trend_30d],
        trend_12m=[TimeTrendPoint(**dict(row)) for row in trend_12m],
    )


@advanced_router.get("/tags", response_model=list[TagStat])
def tags() -> list[TagStat]:
    with get_connection() as connection:
        stats = tag_statistics(connection)
    return [TagStat(**item) for item in stats]


@router.get("/projects", response_model=list[ProjectSummary])
def projects() -> list[ProjectSummary]:
    with get_connection() as connection:
        rows = list_project_summaries(connection)
    return [ProjectSummary(**row) for row in rows]


@router.post("/projects", response_model=ProjectSummary)
def create_project_endpoint(payload: ProjectCreateRequest) -> ProjectSummary:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Project name is required")
    with transaction() as connection:
        create_project(connection, name=name, summary=payload.summary, status=payload.status)
        rows = list_project_summaries(connection)
    project = next((row for row in rows if row["name"] == name), None)
    if project is None:
        raise HTTPException(status_code=500, detail="Project was not created")
    return ProjectSummary(**project)


@router.get("/projects/{project_name}", response_model=ProjectDetail)
def project_detail(project_name: str) -> ProjectDetail:
    with get_connection() as connection:
        detail = get_project_detail(connection, name=project_name)
    if detail is None:
        raise HTTPException(status_code=404, detail="Project not found")
    conversations = [_conversation_list_item(row) for row in detail.pop("conversations")]
    analyses = [_analysis_row_to_dict(row) for row in detail.pop("analyses")]
    return ProjectDetail(**detail, conversations=conversations, analyses=analyses)


@router.patch("/conversations/{conversation_id}/project", response_model=ConversationDetail)
def assign_project(conversation_id: int, payload: ProjectAssignRequest) -> ConversationDetail:
    with transaction() as connection:
        changed = assign_conversation_project(connection, conversation_id=conversation_id, project=payload.project.strip())
    if not changed:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation_detail(conversation_id)


@router.patch("/conversations/{conversation_id}", response_model=ConversationDetail)
def update_conversation(conversation_id: int, payload: ConversationUpdateRequest) -> ConversationDetail:
    with transaction() as connection:
        changed = update_conversation_fields(
            connection,
            conversation_id=conversation_id,
            title=payload.title,
            summary=payload.summary,
            tags=payload.tags,
            project=payload.project,
            starred=payload.starred,
        )
    if not changed:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return conversation_detail(conversation_id)


@advanced_router.post("/analysis/enqueue", response_model=AnalysisEnqueueResponse)
def enqueue_analysis(payload: AnalysisEnqueueRequest) -> AnalysisEnqueueResponse:
    with transaction() as connection:
        conversation_ids = payload.conversation_ids
        if payload.all_pending:
            rows = list_conversations(connection, analysis_status="pending", limit=500)
            conversation_ids = [int(row["id"]) for row in rows]
        created, skipped = enqueue_analysis_jobs(
            connection,
            conversation_ids=conversation_ids,
            model_name=payload.model_name,
            prompt_version=payload.prompt_version,
        )
    return AnalysisEnqueueResponse(created_jobs=created, skipped_items=skipped)


@advanced_router.get("/analysis/jobs", response_model=list[AnalysisJobItem])
def analysis_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[AnalysisJobItem]:
    with get_connection() as connection:
        rows = list_analysis_jobs(connection, status=status, limit=limit)
    return [_analysis_job_item(row) for row in rows]


@advanced_router.get("/analysis-queue", response_model=AnalysisQueueSummary)
def analysis_queue() -> AnalysisQueueSummary:
    with get_connection() as connection:
        summary = analysis_queue_summary(connection)
    return AnalysisQueueSummary(**summary)


@advanced_router.post("/analysis/jobs/{job_id}/status", response_model=AnalysisJobItem)
def set_analysis_job_status(
    job_id: int,
    status: str = Query(pattern="^(pending|analyzing|completed|failed|skipped|paused)$"),
    error_message: str | None = Query(default=None),
) -> AnalysisJobItem:
    with transaction() as connection:
        changed = update_analysis_job_status(connection, job_id=job_id, status=status, error_message=error_message)
        row = next((item for item in list_analysis_jobs(connection, limit=500) if int(item["id"]) == job_id), None)
    if not changed or row is None:
        raise HTTPException(status_code=404, detail="Analysis job not found")
    return _analysis_job_item(row)


@advanced_router.post("/analysis/jobs/{job_id}/run", response_model=AnalysisRunResponse)
def run_analysis_job(job_id: int) -> AnalysisRunResponse:
    return _run_analysis_job(job_id)


@advanced_router.post("/analysis-queue/run", response_model=AnalysisBatchRunResponse)
def run_analysis_batch(payload: AnalysisBatchRunRequest) -> AnalysisBatchRunResponse:
    limit = max(1, min(payload.limit, 50))
    with get_connection() as connection:
        pending_jobs = list_next_analysis_jobs(connection, status="pending", limit=limit)

    results: list[AnalysisJobItem] = []
    completed = 0
    failed = 0
    skipped = 0
    for row in pending_jobs:
        job_id = int(row["id"])
        try:
            result = _run_analysis_job(job_id)
            results.append(result.job)
            completed += 1
        except HTTPException:
            failed += 1
            with get_connection() as connection:
                refreshed = get_analysis_job(connection, job_id=job_id)
            if refreshed is not None:
                results.append(_analysis_job_item(refreshed))
        except Exception as exc:  # noqa: BLE001 - keep batch moving and record the failed job
            failed += 1
            with transaction() as connection:
                update_analysis_job_status(connection, job_id=job_id, status="failed", error_message=str(exc))
                refreshed = get_analysis_job(connection, job_id=job_id)
            if refreshed is not None:
                results.append(_analysis_job_item(refreshed))

    skipped = max(0, limit - len(pending_jobs))
    with get_connection() as connection:
        summary = analysis_queue_summary(connection)
    return AnalysisBatchRunResponse(
        attempted_jobs=len(pending_jobs),
        completed_jobs=completed,
        failed_jobs=failed,
        skipped_jobs=skipped,
        queue=AnalysisQueueSummary(**summary),
        results=results,
    )


@advanced_router.post("/analysis-queue/control", response_model=AnalysisQueueControlResponse)
def control_analysis_queue(payload: AnalysisQueueControlRequest) -> AnalysisQueueControlResponse:
    action = payload.action
    with transaction() as connection:
        if action == "pause_pending":
            changed = bulk_update_analysis_job_status(
                connection,
                from_status="pending",
                to_status="paused",
                error_message="Paused by user",
            )
        elif action == "resume_paused":
            changed = bulk_update_analysis_job_status(connection, from_status="paused", to_status="pending")
        elif action == "retry_failed":
            changed = bulk_update_analysis_job_status(connection, from_status="failed", to_status="pending")
        elif action == "skip_pending":
            changed = bulk_update_analysis_job_status(
                connection,
                from_status="pending",
                to_status="skipped",
                error_message="Skipped by user",
            )
        else:
            raise HTTPException(status_code=400, detail="Unsupported queue action")
        summary = analysis_queue_summary(connection)
    return AnalysisQueueControlResponse(action=action, changed_jobs=changed, queue=AnalysisQueueSummary(**summary))


@advanced_router.get("/analysis-queue/worker", response_model=AnalysisWorkerStatus)
def analysis_worker_status() -> AnalysisWorkerStatus:
    return _analysis_worker_status()


@advanced_router.post("/analysis-queue/worker/start", response_model=AnalysisWorkerStatus)
def start_analysis_worker(payload: AnalysisWorkerStartRequest) -> AnalysisWorkerStatus:
    global _worker_thread
    if payload.batch_size is None:
        with get_connection() as connection:
            configured_batch_size = int(get_app_preferences(connection)["analysis_concurrency"])
    else:
        configured_batch_size = payload.batch_size
    batch_size = max(1, min(configured_batch_size, 10))
    interval_seconds = max(0.5, min(payload.interval_seconds, 30.0))
    with _worker_lock:
        if _worker_thread is not None and _worker_thread.is_alive():
            _worker_state["batch_size"] = batch_size
            _worker_state["interval_seconds"] = interval_seconds
            return _analysis_worker_status_locked()
        _worker_stop_event.clear()
        _worker_state.update(
            {
                "batch_size": batch_size,
                "interval_seconds": interval_seconds,
                "started_at": datetime.now(UTC).isoformat(),
                "stopped_at": None,
                "last_error": "",
            }
        )
        _worker_thread = threading.Thread(target=_analysis_worker_loop, daemon=True, name="analysis-worker")
        _worker_thread.start()
        return _analysis_worker_status_locked()


@advanced_router.post("/analysis-queue/worker/stop", response_model=AnalysisWorkerStatus)
def stop_analysis_worker() -> AnalysisWorkerStatus:
    global _worker_thread
    with _worker_lock:
        thread = _worker_thread
        _worker_stop_event.set()
    if thread is not None and thread.is_alive():
        thread.join(timeout=3)
    with _worker_lock:
        if _worker_thread is thread:
            _worker_thread = None
        _worker_state["stopped_at"] = datetime.now(UTC).isoformat()
        return _analysis_worker_status_locked()


def _run_analysis_job(job_id: int) -> AnalysisRunResponse:
    with transaction() as connection:
        job = get_analysis_job(connection, job_id=job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Analysis job not found")
        if job["status"] == "paused":
            raise HTTPException(status_code=409, detail="Analysis job is paused")
        conversation = get_conversation(connection, int(job["conversation_id"]))
        if conversation is None:
            update_analysis_job_status(connection, job_id=job_id, status="failed", error_message="Conversation not found")
            raise HTTPException(status_code=404, detail="Conversation not found")
        prompt = get_prompt_version(connection, name=job["prompt_version"])
        if prompt is None:
            update_analysis_job_status(connection, job_id=job_id, status="failed", error_message="Prompt version not found")
            raise HTTPException(status_code=404, detail="Prompt version not found")
        messages = list_messages(connection, int(job["conversation_id"]))
        llm_value = get_llm_settings_private(connection)
        if job["model_name"]:
            llm_value["model"] = job["model_name"]
        update_analysis_job_status(connection, job_id=job_id, status="analyzing")

    prompt_schema = _json_object(prompt["schema_json"] or "{}")
    provider = build_llm_provider(llm_value)
    try:
        result = provider.generate_json(
            _conversation_analysis_prompt(prompt["prompt_text"], conversation, messages),
            prompt_schema,
        )
    except LLMProviderError as exc:
        with transaction() as connection:
            update_analysis_job_status(connection, job_id=job_id, status="failed", error_message=str(exc))
        raise HTTPException(status_code=502, detail=str(exc)) from exc

    with transaction() as connection:
        analysis = save_conversation_analysis(
            connection,
            conversation_id=int(job["conversation_id"]),
            analysis=result.output,
            model_name=result.model_name,
            prompt_version=job["prompt_version"],
            token_usage=result.token_usage,
        )
        update_analysis_job_status(connection, job_id=job_id, status="completed", token_usage=result.token_usage)
        updated_job = get_analysis_job(connection, job_id=job_id)
        if updated_job is None:
            raise HTTPException(status_code=404, detail="Analysis job not found")
    return AnalysisRunResponse(job=_analysis_job_item(updated_job), analysis=_analysis_response(analysis))


def _analysis_worker_loop() -> None:
    while not _worker_stop_event.is_set():
        with _worker_lock:
            batch_size = int(_worker_state["batch_size"])
            interval_seconds = float(_worker_state["interval_seconds"])
        try:
            with get_connection() as connection:
                pending_jobs = list_next_analysis_jobs(connection, status="pending", limit=batch_size)
            if not pending_jobs:
                _worker_stop_event.wait(interval_seconds)
                continue
            for row in pending_jobs:
                if _worker_stop_event.is_set():
                    break
                try:
                    _run_analysis_job(int(row["id"]))
                    with _worker_lock:
                        _worker_state["processed_jobs"] = int(_worker_state["processed_jobs"]) + 1
                        _worker_state["last_run_at"] = datetime.now(UTC).isoformat()
                        _worker_state["last_error"] = ""
                except Exception as exc:  # noqa: BLE001 - background loop must keep consuming later jobs
                    with _worker_lock:
                        _worker_state["failed_jobs"] = int(_worker_state["failed_jobs"]) + 1
                        _worker_state["last_run_at"] = datetime.now(UTC).isoformat()
                        _worker_state["last_error"] = str(exc)
        except Exception as exc:  # noqa: BLE001 - preserve worker health in status
            with _worker_lock:
                _worker_state["failed_jobs"] = int(_worker_state["failed_jobs"]) + 1
                _worker_state["last_error"] = str(exc)
            _worker_stop_event.wait(interval_seconds)

    with _worker_lock:
        _worker_state["stopped_at"] = datetime.now(UTC).isoformat()


def _analysis_worker_status() -> AnalysisWorkerStatus:
    with _worker_lock:
        return _analysis_worker_status_locked()


def _analysis_worker_status_locked() -> AnalysisWorkerStatus:
    running = _worker_thread is not None and _worker_thread.is_alive()
    with get_connection() as connection:
        summary = analysis_queue_summary(connection)
    return AnalysisWorkerStatus(
        running=running,
        batch_size=int(_worker_state["batch_size"]),
        interval_seconds=float(_worker_state["interval_seconds"]),
        started_at=_worker_state["started_at"],
        stopped_at=_worker_state["stopped_at"],
        last_run_at=_worker_state["last_run_at"],
        processed_jobs=int(_worker_state["processed_jobs"]),
        failed_jobs=int(_worker_state["failed_jobs"]),
        last_error=str(_worker_state["last_error"] or ""),
        queue=AnalysisQueueSummary(**summary),
    )


@advanced_router.get("/analysis/{conversation_id}", response_model=ConversationAnalysis | None)
def conversation_analysis(conversation_id: int) -> ConversationAnalysis | None:
    with get_connection() as connection:
        row = get_analysis_for_conversation(connection, conversation_id=conversation_id)
    return _analysis_response(row) if row is not None else None


@advanced_router.patch("/analysis/{conversation_id}", response_model=ConversationAnalysis)
def update_analysis(conversation_id: int, payload: ConversationAnalysisUpdateRequest) -> ConversationAnalysis:
    with transaction() as connection:
        row = update_conversation_analysis_fields(
            connection,
            conversation_id=conversation_id,
            summary=payload.summary,
            tags=payload.tags,
            project_suggestion=payload.project_suggestion,
            key_points=payload.key_points,
            decisions=payload.decisions,
            todo_items=payload.todo_items,
            reusable_knowledge=payload.reusable_knowledge,
            risk_notes=payload.risk_notes,
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Conversation analysis not found")
    return _analysis_response(row)


@advanced_router.get("/todos", response_model=list[TodoItem])
def todos(
    project: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[TodoItem]:
    with get_connection() as connection:
        items = list_todo_items(connection, project=project, platform=platform, status=status, query=q, limit=limit)
    return [TodoItem(**item) for item in items]


@advanced_router.patch("/todos/{todo_id:path}", response_model=TodoItem)
def update_todo(todo_id: str, payload: TodoUpdateRequest) -> TodoItem:
    with transaction() as connection:
        item = update_todo_item(connection, todo_id=todo_id, content=payload.content, status=payload.status)
    if item is None:
        raise HTTPException(status_code=404, detail="Todo item not found")
    return TodoItem(**item)


@advanced_router.get("/knowledge", response_model=list[KnowledgeItem])
def knowledge(
    project: str | None = Query(default=None),
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
) -> list[KnowledgeItem]:
    with get_connection() as connection:
        items = list_knowledge_items(connection, project=project, platform=platform, tag=tag, query=q, limit=limit)
    return [KnowledgeItem(**item) for item in items]


@router.get("/timeline", response_model=list[TimelineItem])
def timeline(
    grain: str = Query(default="day", pattern="^(day|week|month)$"),
    limit: int = Query(default=90, ge=1, le=365),
) -> list[TimelineItem]:
    with get_connection() as connection:
        items = timeline_items(connection, grain=grain, limit=limit)
    return [TimelineItem(**item) for item in items]


@router.get("/reports", response_model=list[ReviewReportItem])
def reports(
    report_type: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[ReviewReportItem]:
    with get_connection() as connection:
        rows = list_review_reports(connection, report_type=report_type, limit=limit)
    return [_review_report_item(row) for row in rows]


@router.post("/reports/generate", response_model=ReviewReportItem)
def generate_report(payload: ReviewReportGenerateRequest) -> ReviewReportItem:
    if payload.report_type not in {"daily", "weekly", "monthly"}:
        raise HTTPException(status_code=400, detail="report_type must be daily, weekly, or monthly")
    with transaction() as connection:
        row = generate_review_report(
            connection,
            report_type=payload.report_type,
            period_start=payload.period_start,
            period_end=payload.period_end,
        )
    row = _maybe_append_llm_narrative(row)
    return _review_report_item(row)


def _maybe_append_llm_narrative(row):
    """报告主体是纯 SQL 统计;只有用户配置了 LLM api_key 时才追加叙事段落,失败静默跳过。"""
    marker = "## AI 叙事总结"
    markdown = str(row["markdown"] or "")
    if marker in markdown:
        return row
    with get_connection() as connection:
        llm_value = get_llm_settings_private(connection)
    if not (llm_value.get("api_key") and llm_value.get("base_url") and llm_value.get("model")):
        return row
    try:
        provider = build_llm_provider(llm_value)
        prompt = (
            "以下是一份由本地统计生成的 AI 对话复盘报告。请用中文写一段 150-300 字的叙事总结,"
            "概括这段时间的使用重心、值得注意的变化和一条建议。不要复述数字列表。\n\n"
            + markdown[:6000]
        )
        result = provider.generate_json(prompt, {"narrative": "string"})
        narrative = str(result.output.get("narrative") or "").strip()
        if not narrative:
            return row
        updated = markdown.rstrip() + f"\n\n{marker}(可选增强,由 {result.model_name} 生成)\n\n{narrative}\n"
        with transaction() as connection:
            connection.execute("UPDATE review_reports SET markdown = ?, updated_at = CURRENT_TIMESTAMP WHERE id = ?", (updated, row["id"]))
            refreshed = connection.execute("SELECT * FROM review_reports WHERE id = ?", (row["id"],)).fetchone()
        return refreshed if refreshed is not None else row
    except Exception:  # noqa: BLE001 - 叙事是增强项,任何失败(含 LLMProviderError)都不能影响统计报告
        return row


@router.get("/reports/{report_id}/markdown")
def report_markdown(report_id: int) -> Response:
    with get_connection() as connection:
        row = get_review_report(connection, report_id=report_id)
    if row is None:
        raise HTTPException(status_code=404, detail="Report not found")
    filename = f"{row['report_type']}-{row['period_start']}-{row['period_end']}.md"
    return Response(
        content=row["markdown"],
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@advanced_router.get("/prompts", response_model=list[PromptVersionItem])
def prompts() -> list[PromptVersionItem]:
    with get_connection() as connection:
        rows = list_prompt_versions(connection)
    return [
        PromptVersionItem(
            name=row["name"],
            prompt_text=row["prompt_text"],
            prompt_schema=json.loads(row["schema_json"] or "{}"),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        for row in rows
    ]


@router.get("/data-quality/mojibake", response_model=DataQualityReport)
def mojibake_preview(limit: int = Query(default=50, ge=1, le=200)) -> DataQualityReport:
    with get_connection() as connection:
        report = preview_mojibake_repair(connection, sample_limit=limit)
    return DataQualityReport(**report)


@router.post("/data-quality/mojibake/repair", response_model=DataQualityRepairResponse)
def mojibake_repair(payload: DataQualityRepairRequest) -> DataQualityRepairResponse:
    with transaction() as connection:
        result = repair_mojibake_metadata(connection, limit=payload.limit, dry_run=payload.dry_run)
    return DataQualityRepairResponse(**result)


@router.get("/settings/llm", response_model=LLMSettings)
def read_llm_settings() -> LLMSettings:
    with get_connection() as connection:
        value = get_llm_settings(connection)
    return LLMSettings(**value)


@router.put("/settings/llm", response_model=LLMSettings)
def write_llm_settings(payload: LLMSettings) -> LLMSettings:
    data = payload.model_dump(exclude_none=True)
    clear_api_key = bool(data.pop("clear_api_key", False))
    with transaction() as connection:
        value = save_llm_settings(connection, value=data, clear_api_key=clear_api_key)
    return LLMSettings(**value)


@router.post("/settings/llm/validate", response_model=ConfigValidationResponse)
def validate_llm_settings(live: bool = Query(default=False)) -> ConfigValidationResponse:
    """live=false 只查字段完整;live=true 真发一次最小请求验证 base_url/key/model 可用。"""
    with get_connection() as connection:
        value = get_llm_settings_private(connection)
    try:
        provider = build_llm_provider(value)
        provider.validate_config()
    except LLMProviderError as exc:
        return ConfigValidationResponse(ok=False, provider=str(value.get("provider") or ""), model=str(value.get("model") or ""), message=str(exc))
    if live:
        try:
            result = provider.generate_json('这是连接测试。只返回 JSON:{"ok": true}')
            if not isinstance(result.output, dict):
                raise LLMProviderError("响应不是 JSON 对象")
        except LLMProviderError as exc:
            return ConfigValidationResponse(ok=False, provider=provider.name, model=provider.model, message=f"连接测试失败:{exc}")
        return ConfigValidationResponse(ok=True, provider=provider.name, model=provider.model, message="连接测试成功,模型可用")
    return ConfigValidationResponse(ok=True, provider=provider.name, model=provider.model, message="LLM config is complete")


@router.get("/settings/embedding", response_model=EmbeddingSettings)
def read_embedding_settings() -> EmbeddingSettings:
    with get_connection() as connection:
        value = get_embedding_settings(connection)
    return EmbeddingSettings(**value)


@router.put("/settings/embedding", response_model=EmbeddingSettings)
def write_embedding_settings(payload: EmbeddingSettings) -> EmbeddingSettings:
    data = payload.model_dump(exclude_none=True)
    clear_api_key = bool(data.pop("clear_api_key", False))
    with transaction() as connection:
        value = save_embedding_settings(connection, value=data, clear_api_key=clear_api_key)
    return EmbeddingSettings(**value)


@router.post("/settings/embedding/validate", response_model=ConfigValidationResponse)
def validate_embedding_settings(live: bool = Query(default=False)) -> ConfigValidationResponse:
    with get_connection() as connection:
        value = get_embedding_settings_private(connection)
    try:
        provider = build_embedding_provider(value)
        provider.validate_config()
    except EmbeddingProviderError as exc:
        return ConfigValidationResponse(ok=False, provider=str(value.get("provider") or ""), model=str(value.get("model") or ""), message=str(exc))
    if live and value.get("provider") != "local_hashing":
        try:
            vector = provider.embed("连接测试 ping")
            if not vector:
                raise EmbeddingProviderError("返回了空向量")
        except EmbeddingProviderError as exc:
            return ConfigValidationResponse(ok=False, provider=provider.name, model=provider.model, message=f"连接测试失败:{exc}")
        return ConfigValidationResponse(ok=True, provider=provider.name, model=provider.model, message="连接测试成功,向量维度 " + str(len(vector)))
    return ConfigValidationResponse(ok=True, provider=provider.name, model=provider.model, message="Embedding config is complete")


@advanced_router.get("/settings/tag-rules", response_model=list[TagRuleItem])
def read_tag_rules() -> list[TagRuleItem]:
    with get_connection() as connection:
        rules = get_tag_rules(connection)
    return [TagRuleItem(**rule) for rule in rules]


@advanced_router.put("/settings/tag-rules", response_model=list[TagRuleItem])
def write_tag_rules(payload: list[TagRuleItem]) -> list[TagRuleItem]:
    with transaction() as connection:
        rules = save_tag_rules(connection, rules=[item.model_dump() for item in payload])
    return [TagRuleItem(**rule) for rule in rules]


@router.get("/settings/project-rules", response_model=list[ProjectRuleItem])
def read_project_rules() -> list[ProjectRuleItem]:
    with get_connection() as connection:
        rules = get_project_rules(connection)
    return [ProjectRuleItem(**rule) for rule in rules]


@router.put("/settings/project-rules", response_model=list[ProjectRuleItem])
def write_project_rules(payload: list[ProjectRuleItem]) -> list[ProjectRuleItem]:
    with transaction() as connection:
        rules = save_project_rules(connection, rules=[item.model_dump() for item in payload])
    return [ProjectRuleItem(**rule) for rule in rules]


@router.post("/settings/rules/apply", response_model=RuleApplyResponse)
def apply_saved_rules(payload: RuleApplyRequest) -> RuleApplyResponse:
    with transaction() as connection:
        result = apply_conversation_rules(
            connection,
            limit=payload.limit,
            overwrite_tags=payload.overwrite_tags,
            overwrite_project=payload.overwrite_project,
        )
    return RuleApplyResponse(**result)


@router.get("/settings/app", response_model=AppSettings)
def read_app_settings() -> AppSettings:
    with get_connection() as connection:
        llm = LLMSettings(**get_llm_settings(connection))
        embedding = EmbeddingSettings(**get_embedding_settings(connection))
        preferences = AppPreferences(**get_app_preferences(connection))
    return AppSettings(
        database_path=str(settings.database_path),
        cors_origins=settings.cors_origins,
        cors_origin_regex=settings.cors_origin_regex,
        llm=llm,
        embedding=embedding,
        embedding_provider=embedding.provider,
        embedding_model=embedding.model,
        analysis_concurrency=preferences.analysis_concurrency,
        backup_reminder_enabled=preferences.backup_reminder_enabled,
        auto_weekly_report=preferences.auto_weekly_report,
        auto_backup_enabled=preferences.auto_backup_enabled,
        backup_dir=preferences.backup_dir,
    )


@router.get("/settings/app/preferences", response_model=AppPreferences)
def read_app_preferences() -> AppPreferences:
    with get_connection() as connection:
        value = get_app_preferences(connection)
    return AppPreferences(**value)


@router.put("/settings/app/preferences", response_model=AppPreferences)
def write_app_preferences(payload: AppPreferences) -> AppPreferences:
    with transaction() as connection:
        value = save_app_preferences(connection, value=payload.model_dump())
    return AppPreferences(**value)


@router.get("/backup/info", response_model=BackupInfo)
def backup_info() -> BackupInfo:
    path = settings.database_path
    latest_backup_at = None
    if path.exists():
        with get_connection() as connection:
            prefs_row = connection.execute("SELECT updated_at FROM app_settings WHERE key = 'latest_backup'").fetchone()
        if prefs_row is not None:
            latest_backup_at = prefs_row["updated_at"]
    return BackupInfo(
        database_path=str(path),
        database_exists=path.exists(),
        database_size_bytes=path.stat().st_size if path.exists() else 0,
        latest_backup_at=latest_backup_at,
    )


@router.get("/backup/export")
def export_backup() -> Response:
    database_path = settings.database_path
    if not database_path.exists():
        raise HTTPException(status_code=404, detail="Database file not found")
    content = auto_backup.build_backup_bytes()
    auto_backup.mark_backup_done(auto=False)
    filename = "omnisession-backup.zip"
    return Response(
        content=content,
        media_type="application/zip",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/backup/restore", response_model=BackupInfo)
async def restore_backup(file: UploadFile = File(...)) -> BackupInfo:
    content = await file.read()
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            if "conversations.sqlite3" not in archive.namelist():
                raise HTTPException(status_code=400, detail="Backup missing conversations.sqlite3")
            database_bytes = archive.read("conversations.sqlite3")
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Invalid backup zip") from exc
    target = settings.database_path
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(delete=False, suffix=".sqlite3", dir=target.parent) as tmp:
        tmp.write(database_bytes)
        tmp_path = Path(tmp.name)
    source = sqlite3.connect(tmp_path)
    destination = sqlite3.connect(target)
    try:
        source.backup(destination)
        destination.commit()
        destination.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    finally:
        source.close()
        destination.close()
    tmp_path.unlink(missing_ok=True)
    for suffix in ("-wal", "-shm"):
        try:
            target.with_name(f"{target.name}{suffix}").unlink(missing_ok=True)
        except PermissionError:
            pass
    # 恢复的可能是旧版本库(比如没有 starred 列):立刻跑一遍幂等迁移,否则接口会 500 到下次重启。
    with get_connection() as connection:
        init_db(connection)
        connection.commit()
    return backup_info()


@router.get("/exports/conversations/{conversation_id}/markdown")
def export_conversation_markdown(conversation_id: int) -> Response:
    with get_connection() as connection:
        markdown = conversation_markdown(connection, conversation_id=conversation_id)
    if markdown is None:
        raise HTTPException(status_code=404, detail="Conversation not found")
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="conversation-{conversation_id}.md"'},
    )


@advanced_router.get("/exports/todos/markdown")
def export_todos_markdown() -> Response:
    with get_connection() as connection:
        markdown = todo_markdown(connection)
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="todos.md"'},
    )


@advanced_router.get("/exports/knowledge/markdown")
def export_knowledge_markdown() -> Response:
    with get_connection() as connection:
        markdown = knowledge_markdown(connection)
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="knowledge.md"'},
    )


@router.get("/exports/projects/{project_name:path}/markdown")
def export_project_markdown(project_name: str) -> Response:
    with get_connection() as connection:
        markdown = project_markdown(connection, name=project_name)
    if markdown is None:
        raise HTTPException(status_code=404, detail="Project not found")
    filename = project_name.replace("/", "_").replace("\\", "_").strip() or "project"
    encoded_filename = quote(f"project-{filename}.md")
    return Response(
        content=markdown,
        media_type="text/markdown; charset=utf-8",
        headers={"Content-Disposition": f"attachment; filename=\"project.md\"; filename*=UTF-8''{encoded_filename}"},
    )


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
        analysis_row = get_analysis_for_conversation(connection, conversation_id=conversation_id)

    return ConversationDetail(
        id=row["id"],
        source_kind=row["source_kind"],
        source_conversation_id=row["source_conversation_id"],
        title=row["title"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        message_count=row["message_count"],
        platform=row["platform"],
        source_type=row["source_type"],
        original_title=row["original_title"],
        imported_at=row["imported_at"],
        user_message_count=row["user_message_count"],
        assistant_message_count=row["assistant_message_count"],
        # 详情页从不渲染这两个聚合文本,却会把超长会话的响应体翻倍(几十 MB):不再下发。
        raw_content="",
        clean_content="",
        tags=json.loads(row["tags_json"] or "[]"),
        project=row["project"],
        summary=row["summary"],
        analysis_status=row["analysis_status"],
        analysis_error=row["analysis_error"],
        import_status=row["import_status"],
        import_error=row["import_error"],
        starred=bool(row["starred"]),
        metadata=json.loads(row["metadata_json"] or "{}"),
        analysis=_analysis_response(analysis_row) if analysis_row is not None else None,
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


@router.get("/search/enhanced", response_model=list[EnhancedSearchResult])
def search_enhanced(
    q: str = Query(min_length=1),
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    project: str | None = Query(default=None),
    days: int | None = Query(default=None, ge=1, le=3650),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[EnhancedSearchResult]:
    with get_connection() as connection:
        rows = enhanced_search(connection, query=q, platform=platform, tag=tag, project=project, days=days, limit=limit)
    return [EnhancedSearchResult(**row) for row in rows]


@advanced_router.get("/semantic/index", response_model=EmbeddingIndexStatus)
def semantic_index_status() -> EmbeddingIndexStatus:
    with get_connection() as connection:
        status = embedding_index_status(connection)
    return EmbeddingIndexStatus(**status)


@advanced_router.post("/semantic/index/rebuild", response_model=EmbeddingIndexStatus)
def semantic_index_rebuild(
    limit: int = Query(default=1000, ge=1, le=20000),
    force: bool = Query(default=False),
) -> EmbeddingIndexStatus:
    try:
        with transaction() as connection:
            status = rebuild_embedding_index(connection, limit=limit, force=force)
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return EmbeddingIndexStatus(**status)


@advanced_router.get("/semantic/search", response_model=list[SemanticSearchResult])
def semantic_search_endpoint(
    q: str = Query(min_length=1),
    platform: str | None = Query(default=None),
    tag: str | None = Query(default=None),
    project: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[SemanticSearchResult]:
    try:
        with get_connection() as connection:
            rows = semantic_search(connection, query=q, platform=platform, tag=tag, project=project, limit=limit)
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [SemanticSearchResult(**row) for row in rows]


@advanced_router.get("/semantic/similar/{conversation_id}", response_model=list[SemanticSearchResult])
def semantic_similar(conversation_id: int, limit: int = Query(default=8, ge=1, le=50)) -> list[SemanticSearchResult]:
    try:
        with get_connection() as connection:
            rows = similar_conversations(connection, conversation_id=conversation_id, limit=limit)
    except EmbeddingProviderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return [SemanticSearchResult(**row) for row in rows]


def _conversation_analysis_prompt(prompt_text: str, conversation, messages) -> str:
    metadata = {
        "conversation_id": conversation["id"],
        "platform": conversation["platform"],
        "source_type": conversation["source_type"],
        "title": conversation["title"],
        "original_title": conversation["original_title"],
        "created_at": conversation["created_at"],
        "updated_at": conversation["updated_at"],
        "message_count": conversation["message_count"],
        "tags": _json_object(conversation["tags_json"] or "[]"),
        "project": conversation["project"],
        "current_summary": conversation["summary"],
    }
    transcript_parts = []
    for message in messages:
        content = str(message["content"] or "")
        if len(content) > 4000:
            content = f"{content[:4000]}\n[truncated]"
        transcript_parts.append(f"[{message['ordinal']}] {message['role']}: {content}")
    transcript = "\n\n".join(transcript_parts)
    if len(transcript) > 60000:
        transcript = f"{transcript[:60000]}\n[conversation truncated]"
    return (
        f"{prompt_text}\n\n"
        "Conversation metadata JSON:\n"
        f"{json.dumps(metadata, ensure_ascii=False)}\n\n"
        "Original conversation transcript:\n"
        f"{transcript}\n\n"
        "Return one JSON object with keys: generated_title, summary, topics, tags, "
        "project_suggestion, intent, key_points, decisions, todo_items, reusable_knowledge, risk_notes."
    )


def _json_object(value: str):
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return {}
    return parsed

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


def _conversation_list_item(row) -> ConversationListItem:
    data = dict(row)
    data["tags"] = json.loads(data.pop("tags_json") or "[]")
    metadata = json.loads(data.pop("metadata_json", "{}") or "{}")
    data["workspace_path"] = str(metadata.get("cwd") or "").strip().rstrip("\\/")
    return ConversationListItem(**data)


def _analysis_job_item(row) -> AnalysisJobItem:
    data = dict(row)
    data["token_usage"] = json.loads(data.pop("token_usage_json") or "{}")
    return AnalysisJobItem(**data)


def _analysis_row_to_dict(row) -> dict:
    data = dict(row)
    for source_key, target_key in (
        ("topics_json", "topics"),
        ("tags_json", "tags"),
        ("key_points_json", "key_points"),
        ("decisions_json", "decisions"),
        ("todo_items_json", "todo_items"),
        ("reusable_knowledge_json", "reusable_knowledge"),
        ("risk_notes_json", "risk_notes"),
    ):
        items = json.loads(data.pop(source_key) or "[]")
        if source_key == "todo_items_json":
            items = [_text_item(item) for item in items]
        data[target_key] = items
    data["token_usage"] = json.loads(data.pop("token_usage_json") or "{}")
    data.pop("output_json", None)
    data.pop("id", None)
    return data


def _review_report_item(row) -> ReviewReportItem:
    return ReviewReportItem(
        id=row["id"],
        report_type=row["report_type"],
        period_start=row["period_start"],
        period_end=row["period_end"],
        title=row["title"],
        markdown=row["markdown"],
        source_conversation_ids=json.loads(row["source_conversation_ids_json"] or "[]"),
        stats=json.loads(row["stats_json"] or "{}"),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _analysis_response(row) -> ConversationAnalysis:
    return ConversationAnalysis(**_analysis_row_to_dict(row))


def _text_item(value) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ("content", "text", "title", "description"):
            if value.get(key):
                return str(value[key])
    return ""


