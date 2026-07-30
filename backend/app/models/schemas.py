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


class AutoRescanSource(BaseModel):
    kind: str
    root: str
    exists: bool
    status: str = "pending"
    changed: bool = False
    checked_at: str | None = None
    task_id: int | None = None
    imported_items: int = 0
    skipped_items: int = 0
    error: str | None = None


class AutoRescanStatus(BaseModel):
    enabled: bool
    running: bool
    interval_seconds: int
    last_run_at: str | None = None
    sources: list[AutoRescanSource] = Field(default_factory=list)


class DownloadWatchItem(BaseModel):
    path: str
    file_name: str
    detected_kind: str
    status: str
    task_id: int | None = None
    updated_at: str | None = None


class DownloadWatchStatus(BaseModel):
    enabled: bool
    running: bool
    directory: str
    interval_seconds: int
    last_checked_at: str | None = None
    recent: list[DownloadWatchItem] = Field(default_factory=list)


class ExtensionSyncRequestItem(BaseModel):
    id: int
    platform: str
    status: str
    cursor_before: str | None = None
    cursor_after: str | None = None
    imported_items: int = 0
    skipped_items: int = 0
    error_message: str | None = None
    requested_at: str | None = None
    updated_at: str | None = None


class ExtensionStatus(BaseModel):
    paired: bool
    token: str | None = None
    online: bool = False
    last_seen_at: str | None = None
    extension_version: str | None = None
    cursors: dict[str, str] = Field(default_factory=dict)
    requests: list[ExtensionSyncRequestItem] = Field(default_factory=list)


class ExtensionHeartbeatRequest(BaseModel):
    version: str = ""


class ExtensionTokenResponse(BaseModel):
    token: str


class ExtensionSyncCreateRequest(BaseModel):
    platform: str


class ExtensionTaskResponse(BaseModel):
    task: ExtensionSyncRequestItem | None = None
    cursor: str | None = None


class ExtensionIngestRequest(BaseModel):
    task_id: int
    platform: str
    conversations: list[dict] = Field(default_factory=list)
    cursor: str | None = None


class ExtensionIngestResponse(BaseModel):
    imported: int
    skipped: int
    errors: list[str] = Field(default_factory=list)


class ExtensionFinishRequest(BaseModel):
    status: str
    error_message: str | None = None


class ConversationListItem(BaseModel):
    id: int
    source_kind: str
    platform: str
    source_type: str
    title: str
    original_title: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    imported_at: str | None = None
    message_count: int
    user_message_count: int = 0
    assistant_message_count: int = 0
    tags: list[str] = Field(default_factory=list)
    project: str = ""
    workspace_path: str = ""
    summary: str = ""
    analysis_status: str = "pending"
    analysis_error: str | None = None
    import_status: str = "normalized"
    import_error: str | None = None
    starred: bool = False


class ConversationProjectGroup(BaseModel):
    project: str = ""
    workspace_path: str = ""
    conversation_count: int
    last_updated_at: str | None = None


class ConversationPage(BaseModel):
    items: list[ConversationListItem] = Field(default_factory=list)
    project_groups: list[ConversationProjectGroup] = Field(default_factory=list)
    total: int
    limit: int
    offset: int
    has_more: bool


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
    platform: str
    source_type: str
    source_conversation_id: str | None = None
    title: str
    original_title: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    imported_at: str | None = None
    message_count: int
    user_message_count: int = 0
    assistant_message_count: int = 0
    raw_content: str = ""
    clean_content: str = ""
    tags: list[str] = Field(default_factory=list)
    project: str = ""
    summary: str = ""
    analysis_status: str = "pending"
    analysis_error: str | None = None
    import_status: str = "normalized"
    import_error: str | None = None
    metadata: dict = Field(default_factory=dict)
    starred: bool = False
    messages: list[MessageItem]
    analysis: "ConversationAnalysis | None" = None


class SearchResult(BaseModel):
    conversation_id: int
    message_id: int
    title: str
    source_kind: str
    role: str
    snippet: str


class EnhancedSearchResult(BaseModel):
    conversation_id: int
    message_id: int | None = None
    title: str
    platform: str
    project: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    match_type: str
    snippet: str
    score: int = 0
    tags: list[str] = Field(default_factory=list)
    analysis_status: str = "pending"


class SemanticSearchResult(BaseModel):
    conversation_id: int
    title: str
    platform: str
    project: str = ""
    created_at: str | None = None
    updated_at: str | None = None
    score: float
    snippet: str
    tags: list[str] = Field(default_factory=list)
    analysis_status: str = "pending"


class EmbeddingIndexStatus(BaseModel):
    model_name: str = "local-hashing-v1"
    provider: str = "local_hashing"
    total_conversations: int
    indexed_conversations: int
    pending_conversations: int
    latest_indexed_at: str | None = None
    indexed_now: int = 0
    skipped_items: int = 0


class DebugLogEntry(BaseModel):
    category: str
    status: str
    message: str
    created_at: str | None = None
    updated_at: str | None = None


class DebugSnapshot(BaseModel):
    generated_at: str
    database_path: str
    import_tasks: list[DebugLogEntry] = Field(default_factory=list)
    analysis_jobs: list[DebugLogEntry] = Field(default_factory=list)
    llm_calls: list[DebugLogEntry] = Field(default_factory=list)
    errors: list[DebugLogEntry] = Field(default_factory=list)
    embedding_index: EmbeddingIndexStatus


class DeleteConversationsRequest(BaseModel):
    conversation_ids: list[int] = Field(default_factory=list)


class DeleteConversationsResponse(BaseModel):
    deleted_conversations: int
    deleted_messages: int


class PlatformStat(BaseModel):
    platform: str
    conversation_count: int
    message_count: int
    user_message_count: int
    assistant_message_count: int
    last_used_at: str | None = None


class SourceSyncStatus(BaseModel):
    kind: str
    last_sync_at: str | None = None
    last_sync_status: str | None = None
    last_imported_items: int = 0
    last_skipped_items: int = 0
    conversation_count: int = 0
    last_imported_at: str | None = None
    days_since_sync: int | None = None


class TimeTrendPoint(BaseModel):
    period: str
    conversation_count: int
    user_message_count: int
    assistant_message_count: int


class DashboardResponse(BaseModel):
    total_conversations: int
    total_messages: int
    user_messages: int
    assistant_messages: int
    platform_count: int
    earliest_conversation_at: str | None = None
    latest_conversation_at: str | None = None
    latest_imported_at: str | None = None
    conversations_this_week: int
    conversations_this_month: int
    platforms: list[PlatformStat] = Field(default_factory=list)
    trend_7d: list[TimeTrendPoint] = Field(default_factory=list)
    trend_30d: list[TimeTrendPoint] = Field(default_factory=list)
    trend_12m: list[TimeTrendPoint] = Field(default_factory=list)


class TagStat(BaseModel):
    tag: str
    conversation_count: int
    last_seen_at: str | None = None
    monthly_counts: dict[str, int] = Field(default_factory=dict)


class ProjectCreateRequest(BaseModel):
    name: str
    summary: str = ""
    status: str = "active"


class ProjectAssignRequest(BaseModel):
    project: str


class ConversationUpdateRequest(BaseModel):
    title: str | None = None
    summary: str | None = None
    tags: list[str] | None = None
    project: str | None = None
    starred: bool | None = None


class ProjectSummary(BaseModel):
    name: str
    summary: str = ""
    status: str = "active"
    conversation_count: int
    platforms: list[str] = Field(default_factory=list)
    started_at: str | None = None
    last_updated_at: str | None = None
    top_tags: list[str] = Field(default_factory=list)


class ProjectDetail(ProjectSummary):
    conversations: list[ConversationListItem] = Field(default_factory=list)
    analyses: list[dict] = Field(default_factory=list)


class AnalysisEnqueueRequest(BaseModel):
    conversation_ids: list[int] = Field(default_factory=list)
    all_pending: bool = False
    model_name: str = ""
    prompt_version: str = "conversation_analysis_v1"


class AnalysisEnqueueResponse(BaseModel):
    created_jobs: int
    skipped_items: int


class AnalysisJobItem(BaseModel):
    id: int
    conversation_id: int
    status: str
    model_name: str = ""
    prompt_version: str
    error_message: str | None = None
    token_usage: dict = Field(default_factory=dict)
    title: str
    platform: str
    created_at: str
    updated_at: str


class AnalysisQueueSummary(BaseModel):
    pending: int = 0
    analyzing: int = 0
    completed: int = 0
    failed: int = 0
    skipped: int = 0
    paused: int = 0
    total: int = 0


class AnalysisBatchRunRequest(BaseModel):
    limit: int = 5


class AnalysisBatchRunResponse(BaseModel):
    attempted_jobs: int
    completed_jobs: int
    failed_jobs: int
    skipped_jobs: int
    queue: AnalysisQueueSummary
    results: list[AnalysisJobItem] = Field(default_factory=list)


class AnalysisQueueControlRequest(BaseModel):
    action: str


class AnalysisQueueControlResponse(BaseModel):
    action: str
    changed_jobs: int
    queue: AnalysisQueueSummary


class AnalysisWorkerStartRequest(BaseModel):
    batch_size: int | None = None
    interval_seconds: float = 2.0


class AnalysisWorkerStatus(BaseModel):
    running: bool = False
    batch_size: int = 1
    interval_seconds: float = 2.0
    started_at: str | None = None
    stopped_at: str | None = None
    last_run_at: str | None = None
    processed_jobs: int = 0
    failed_jobs: int = 0
    last_error: str = ""
    queue: AnalysisQueueSummary



class ConversationAnalysis(BaseModel):
    conversation_id: int
    generated_title: str = ""
    summary: str = ""
    topics: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    project_suggestion: str = ""
    intent: str = ""
    key_points: list[str] = Field(default_factory=list)
    decisions: list[str] = Field(default_factory=list)
    todo_items: list[str] = Field(default_factory=list)
    reusable_knowledge: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    model_name: str = ""
    prompt_version: str = ""
    token_usage: dict = Field(default_factory=dict)
    created_at: str | None = None
    updated_at: str | None = None


class ConversationAnalysisUpdateRequest(BaseModel):
    summary: str | None = None
    tags: list[str] | None = None
    project_suggestion: str | None = None
    key_points: list[str] | None = None
    decisions: list[str] | None = None
    todo_items: list[str] | None = None
    reusable_knowledge: list[str] | None = None
    risk_notes: list[str] | None = None


class AnalysisRunResponse(BaseModel):
    job: AnalysisJobItem
    analysis: ConversationAnalysis


class TodoItem(BaseModel):
    id: str
    content: str
    status: str = "open"
    conversation_id: int
    conversation_title: str
    platform: str
    project: str = ""
    created_at: str | None = None
    analysis_updated_at: str | None = None
    tags: list[str] = Field(default_factory=list)


class TodoUpdateRequest(BaseModel):
    content: str | None = None
    status: str | None = None


class KnowledgeItem(BaseModel):
    id: str
    content: str
    conversation_id: int
    conversation_title: str
    platform: str
    project: str = ""
    created_at: str | None = None
    analysis_updated_at: str | None = None
    tags: list[str] = Field(default_factory=list)


class TimelineConversation(BaseModel):
    id: int
    title: str
    platform: str
    project: str = ""
    summary: str = ""
    tags: list[str] = Field(default_factory=list)
    analysis_status: str = "pending"
    created_at: str | None = None
    updated_at: str | None = None


class TimelineItem(BaseModel):
    period: str
    conversation_count: int
    platforms: list[str] = Field(default_factory=list)
    projects: list[str] = Field(default_factory=list)
    top_tags: list[str] = Field(default_factory=list)
    todo_count: int = 0
    knowledge_count: int = 0
    decision_count: int = 0
    conversations: list[TimelineConversation] = Field(default_factory=list)


class ReviewReportGenerateRequest(BaseModel):
    report_type: str = "daily"
    period_start: str | None = None
    period_end: str | None = None


class ReviewReportItem(BaseModel):
    id: int
    report_type: str
    period_start: str
    period_end: str
    title: str
    markdown: str
    source_conversation_ids: list[int] = Field(default_factory=list)
    stats: dict = Field(default_factory=dict)
    created_at: str
    updated_at: str


class PromptVersionItem(BaseModel):
    name: str
    prompt_text: str
    prompt_schema: dict = Field(default_factory=dict)
    created_at: str
    updated_at: str


class LLMSettings(BaseModel):
    provider: str = "openai_compatible"
    base_url: str = ""
    model: str = ""
    temperature: float = 0.2
    max_output_tokens: int = 1200
    timeout_seconds: int = 60
    api_key: str | None = None
    api_key_configured: bool = False
    # PUT 专用:api_key 传空串表示"保持现有 key",所以清除要走显式标志。
    clear_api_key: bool = False


class EmbeddingSettings(BaseModel):
    provider: str = "local_hashing"
    base_url: str = ""
    model: str = "local-hashing-v1"
    timeout_seconds: int = 60
    dimensions: int = 0
    api_key: str | None = None
    api_key_configured: bool = False
    clear_api_key: bool = False


class AppSettings(BaseModel):
    database_path: str
    cors_origins: list[str] = Field(default_factory=list)
    cors_origin_regex: str | None = None
    llm: LLMSettings
    embedding: EmbeddingSettings
    backup_supported: bool = True
    embedding_provider: str = "local_hashing"
    embedding_model: str = "local-hashing-v1"
    analysis_concurrency: int = Field(default=1, ge=1, le=10)
    backup_reminder_enabled: bool = True
    auto_weekly_report: bool = False
    auto_backup_enabled: bool = False
    backup_dir: str = ""


class AppPreferences(BaseModel):
    analysis_concurrency: int = Field(default=1, ge=1, le=10)
    backup_reminder_enabled: bool = True
    auto_weekly_report: bool = False
    auto_backup_enabled: bool = False
    backup_dir: str = ""


class ConfigValidationResponse(BaseModel):
    ok: bool
    provider: str
    model: str = ""
    message: str


class BackupInfo(BaseModel):
    database_path: str
    database_exists: bool
    database_size_bytes: int = 0
    latest_backup_at: str | None = None


class DataQualitySample(BaseModel):
    conversation_id: int
    field: str
    before: str
    after: str


class DataQualityReport(BaseModel):
    scanned_conversations: int
    affected_conversations: int
    affected_fields: int
    samples: list[DataQualitySample] = Field(default_factory=list)


class DataQualityRepairRequest(BaseModel):
    limit: int = Field(default=500, ge=1, le=5000)
    dry_run: bool = True


class DataQualityRepairResponse(BaseModel):
    dry_run: bool
    changed_conversations: int
    changed_fields: int
    report: DataQualityReport


class TagRuleItem(BaseModel):
    tag: str
    keywords: list[str] = Field(default_factory=list)


class ProjectRuleItem(BaseModel):
    project: str
    keywords: list[str] = Field(default_factory=list)


class RuleApplyRequest(BaseModel):
    limit: int = Field(default=5000, ge=1, le=50000)
    overwrite_tags: bool = False
    overwrite_project: bool = False


class RuleApplyResponse(BaseModel):
    scanned_conversations: int
    updated_conversations: int
    updated_tags: int
    updated_projects: int


