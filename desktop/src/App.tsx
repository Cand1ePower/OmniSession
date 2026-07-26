import { useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import './App.css'

const queryApiBase = new URLSearchParams(window.location.search).get('apiBase')
const API_BASE = queryApiBase ?? import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000/api'

type ViewMode =
  | 'dashboard'
  | 'conversations'
  | 'tags'
  | 'projects'
  | 'analysis'
  | 'todos'
  | 'knowledge'
  | 'timeline'
  | 'reports'
  | 'search'
  | 'settings'
  | 'import'
type ProviderKind = 'chatgpt' | 'gemini' | 'deepseek' | 'codex' | 'claude-code'

type ImportTask = {
  id: number
  kind: string
  status: string
  total_items: number
  processed_items: number
  imported_items: number
  skipped_items: number
  error_message?: string | null
}

type ConversationListItem = {
  id: number
  source_kind: string
  platform: string
  source_type: string
  title: string
  original_title: string
  created_at?: string | null
  updated_at?: string | null
  imported_at?: string | null
  message_count: number
  user_message_count: number
  assistant_message_count: number
  tags: string[]
  project: string
  summary: string
  analysis_status: string
  analysis_error?: string | null
  import_status: string
  import_error?: string | null
}

type ConversationPage = {
  items: ConversationListItem[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}

type MessageItem = {
  id: number
  ordinal: number
  role: string
  content: string
  created_at?: string | null
}

type ConversationDetail = ConversationListItem & {
  source_conversation_id?: string | null
  raw_content: string
  clean_content: string
  metadata: Record<string, unknown>
  analysis?: ConversationAnalysis | null
  messages: MessageItem[]
}

type PlatformStat = {
  platform: string
  conversation_count: number
  message_count: number
  user_message_count: number
  assistant_message_count: number
  last_used_at?: string | null
}

type TimeTrendPoint = {
  period: string
  conversation_count: number
}

type DashboardResponse = {
  total_conversations: number
  total_messages: number
  user_messages: number
  assistant_messages: number
  platform_count: number
  earliest_conversation_at?: string | null
  latest_conversation_at?: string | null
  latest_imported_at?: string | null
  conversations_this_week: number
  conversations_this_month: number
  platforms: PlatformStat[]
  trend_7d: TimeTrendPoint[]
  trend_30d: TimeTrendPoint[]
  trend_12m: TimeTrendPoint[]
}

type TagStat = {
  tag: string
  conversation_count: number
  last_seen_at?: string | null
  monthly_counts: Record<string, number>
}

type ProjectSummary = {
  name: string
  summary: string
  status: string
  conversation_count: number
  platforms: string[]
  started_at?: string | null
  last_updated_at?: string | null
  top_tags: string[]
}

type AnalysisJob = {
  id: number
  conversation_id: number
  status: string
  model_name: string
  prompt_version: string
  error_message?: string | null
  token_usage: Record<string, unknown>
  title: string
  platform: string
  created_at: string
  updated_at: string
}

type AnalysisQueueSummary = {
  pending: number
  analyzing: number
  completed: number
  failed: number
  skipped: number
  paused: number
  total: number
}

type AnalysisWorkerStatus = {
  running: boolean
  batch_size: number
  interval_seconds: number
  started_at?: string | null
  stopped_at?: string | null
  last_run_at?: string | null
  processed_jobs: number
  failed_jobs: number
  last_error: string
  queue: AnalysisQueueSummary
}

type ConversationAnalysis = {
  conversation_id: number
  generated_title: string
  summary: string
  topics: string[]
  tags: string[]
  project_suggestion: string
  intent: string
  key_points: string[]
  decisions: string[]
  todo_items: string[]
  reusable_knowledge: string[]
  risk_notes: string[]
  model_name: string
  prompt_version: string
  token_usage: Record<string, unknown>
  created_at?: string | null
  updated_at?: string | null
}

type TodoItem = {
  id: string
  content: string
  status: string
  conversation_id: number
  conversation_title: string
  platform: string
  project: string
  created_at?: string | null
  analysis_updated_at?: string | null
  tags: string[]
}

type KnowledgeItem = {
  id: string
  content: string
  conversation_id: number
  conversation_title: string
  platform: string
  project: string
  created_at?: string | null
  analysis_updated_at?: string | null
  tags: string[]
}

type TimelineConversation = {
  id: number
  title: string
  platform: string
  project: string
  summary: string
  tags: string[]
  analysis_status: string
  created_at?: string | null
  updated_at?: string | null
}

type TimelineItem = {
  period: string
  conversation_count: number
  platforms: string[]
  projects: string[]
  top_tags: string[]
  todo_count: number
  knowledge_count: number
  decision_count: number
  conversations: TimelineConversation[]
}

type ReviewReport = {
  id: number
  report_type: 'daily' | 'weekly' | 'monthly'
  period_start: string
  period_end: string
  title: string
  markdown: string
  source_conversation_ids: number[]
  stats: Record<string, unknown>
  created_at: string
  updated_at: string
}

type EnhancedSearchResult = {
  conversation_id: number
  title: string
  platform: string
  project: string
  created_at?: string | null
  updated_at?: string | null
  match_type: string
  snippet: string
  score: number
  tags: string[]
  analysis_status: string
}

type SemanticSearchResult = {
  conversation_id: number
  title: string
  platform: string
  project: string
  created_at?: string | null
  updated_at?: string | null
  score: number
  snippet: string
  tags: string[]
  analysis_status: string
}

type EmbeddingIndexStatus = {
  model_name: string
  provider: string
  total_conversations: number
  indexed_conversations: number
  pending_conversations: number
  latest_indexed_at?: string | null
  indexed_now: number
  skipped_items: number
}

type DebugLogEntry = {
  category: string
  status: string
  message: string
  created_at?: string | null
  updated_at?: string | null
}

type DebugSnapshot = {
  generated_at: string
  database_path: string
  import_tasks: DebugLogEntry[]
  analysis_jobs: DebugLogEntry[]
  llm_calls: DebugLogEntry[]
  errors: DebugLogEntry[]
  embedding_index: EmbeddingIndexStatus
}

type PromptVersion = {
  name: string
  prompt_text: string
  prompt_schema: Record<string, unknown>
  created_at: string
  updated_at: string
}

type LLMSettings = {
  provider: string
  base_url: string
  model: string
  temperature: number
  max_output_tokens: number
  timeout_seconds: number
  api_key?: string | null
  api_key_configured: boolean
}

type EmbeddingSettings = {
  provider: string
  base_url: string
  model: string
  timeout_seconds: number
  dimensions: number
  api_key?: string | null
  api_key_configured: boolean
}

type AppSettings = {
  database_path: string
  cors_origins: string[]
  cors_origin_regex?: string | null
  llm: LLMSettings
  embedding: EmbeddingSettings
  backup_supported: boolean
  embedding_provider: string
  embedding_model: string
  analysis_concurrency: number
  privacy_local_first: boolean
  backup_reminder_enabled: boolean
}

type AppPreferences = {
  analysis_concurrency: number
  privacy_local_first: boolean
  backup_reminder_enabled: boolean
}

type BackupInfo = {
  database_path: string
  database_exists: boolean
  database_size_bytes: number
  latest_backup_at?: string | null
}

type DataQualitySample = {
  conversation_id: number
  field: string
  before: string
  after: string
}

type DataQualityReport = {
  scanned_conversations: number
  affected_conversations: number
  affected_fields: number
  samples: DataQualitySample[]
}

type DataQualityRepairResponse = {
  dry_run: boolean
  changed_conversations: number
  changed_fields: number
  report: DataQualityReport
}

type TagRule = {
  tag: string
  keywords: string[]
}

type ProjectRule = {
  project: string
  keywords: string[]
}

type RuleApplyResponse = {
  scanned_conversations: number
  updated_conversations: number
  updated_tags: number
  updated_projects: number
}

type ConfigValidationResponse = {
  ok: boolean
  provider: string
  model: string
  message: string
}

type Provider = {
  kind: ProviderKind
  sourceKind: string
  name: string
  description: string
  endpoint?: string
  scanEndpoint?: string
  accept?: string
  actionLabel: string
  exportUrl?: string
  fileHint?: string
}

const providers: Provider[] = [
  {
    kind: 'chatgpt',
    sourceKind: 'chatgpt',
    name: 'ChatGPT',
    description: '导入 OpenAI 官方 ZIP、嵌套 conversations ZIP 或 JSON 分片。',
    endpoint: '/imports/chatgpt',
    accept: '.zip,.json,application/zip,application/json',
    actionLabel: '打开导出入口',
    exportUrl: 'https://privacy.openai.com/policies',
    fileHint: '支持完整 OpenAI export ZIP 和 conversations.json',
  },
  {
    kind: 'gemini',
    sourceKind: 'gemini',
    name: 'Gemini',
    description: '导入 Google Takeout 或手动保存的 Gemini 对话文件。',
    endpoint: '/imports/gemini',
    accept: '.zip,.json,.html,.htm,.txt,.md,application/zip,application/json,text/html,text/plain',
    actionLabel: '打开 Takeout',
    exportUrl: 'https://takeout.google.com/',
    fileHint: '支持 ZIP、JSON、HTML、TXT、Markdown',
  },
  {
    kind: 'deepseek',
    sourceKind: 'deepseek',
    name: 'DeepSeek',
    description: '导入 DeepSeek 网页端手动导出的历史对话文件。',
    endpoint: '/imports/deepseek',
    accept: '.zip,.json,.html,.htm,.txt,.md,application/zip,application/json,text/html,text/plain',
    actionLabel: '打开 DeepSeek',
    exportUrl: 'https://chat.deepseek.com/',
    fileHint: '支持 ZIP、JSON、HTML、TXT、Markdown',
  },
  {
    kind: 'codex',
    sourceKind: 'codex',
    name: 'Codex',
    description: '扫描本机 Codex JSONL 会话目录。',
    scanEndpoint: '/imports/codex/scan',
    actionLabel: '扫描默认目录',
  },
  {
    kind: 'claude-code',
    sourceKind: 'claude_code',
    name: 'Claude Code',
    description: '扫描本机 Claude Code 项目会话目录。',
    scanEndpoint: '/imports/claude-code/scan',
    actionLabel: '扫描默认目录',
  },
]

const conversationPageSize = 80

function App() {
  const [view, setView] = useState<ViewMode>('dashboard')
  const [health, setHealth] = useState<'checking' | 'ok' | 'offline'>('checking')
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null)
  const [conversations, setConversations] = useState<ConversationListItem[]>([])
  const [conversationTotal, setConversationTotal] = useState(0)
  const [conversationHasMore, setConversationHasMore] = useState(false)
  const [tags, setTags] = useState<TagStat[]>([])
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [jobs, setJobs] = useState<AnalysisJob[]>([])
  const [analysisQueue, setAnalysisQueue] = useState<AnalysisQueueSummary | null>(null)
  const [analysisWorker, setAnalysisWorker] = useState<AnalysisWorkerStatus | null>(null)
  const [todos, setTodos] = useState<TodoItem[]>([])
  const [knowledge, setKnowledge] = useState<KnowledgeItem[]>([])
  const [timeline, setTimeline] = useState<TimelineItem[]>([])
  const [reports, setReports] = useState<ReviewReport[]>([])
  const [searchResults, setSearchResults] = useState<EnhancedSearchResult[]>([])
  const [semanticResults, setSemanticResults] = useState<SemanticSearchResult[]>([])
  const [embeddingStatus, setEmbeddingStatus] = useState<EmbeddingIndexStatus | null>(null)
  const [debugSnapshot, setDebugSnapshot] = useState<DebugSnapshot | null>(null)
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null)
  const [backupInfo, setBackupInfo] = useState<BackupInfo | null>(null)
  const [dataQuality, setDataQuality] = useState<DataQualityReport | null>(null)
  const [tagRules, setTagRules] = useState<TagRule[]>([])
  const [projectRules, setProjectRules] = useState<ProjectRule[]>([])
  const [ruleApplyResult, setRuleApplyResult] = useState<RuleApplyResponse | null>(null)
  const [prompts, setPrompts] = useState<PromptVersion[]>([])
  const [llm, setLlm] = useState<LLMSettings | null>(null)
  const [embedding, setEmbedding] = useState<EmbeddingSettings | null>(null)
  const [detail, setDetail] = useState<ConversationDetail | null>(null)
  const [similarConversations, setSimilarConversations] = useState<SemanticSearchResult[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [platformFilter, setPlatformFilter] = useState('')
  const [tagFilter, setTagFilter] = useState('')
  const [projectFilter, setProjectFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [query, setQuery] = useState('')
  const [enhancedQuery, setEnhancedQuery] = useState('')
  const [semanticQuery, setSemanticQuery] = useState('')
  const [assetQuery, setAssetQuery] = useState('')
  const [sort, setSort] = useState('activity_desc')
  const [trendMode, setTrendMode] = useState<'7d' | '30d' | '12m'>('7d')
  const [timelineGrain, setTimelineGrain] = useState<'day' | 'week' | 'month'>('day')
  const [activeProvider, setActiveProvider] = useState<ProviderKind>('chatgpt')
  const [task, setTask] = useState<ImportTask | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [importingKind, setImportingKind] = useState<ProviderKind | null>(null)
  const [runningJobId, setRunningJobId] = useState<number | null>(null)
  const [runningBatch, setRunningBatch] = useState(false)
  const [queueAction, setQueueAction] = useState<string | null>(null)
  const [workerAction, setWorkerAction] = useState<'start' | 'stop' | null>(null)
  const [generatingReport, setGeneratingReport] = useState<'daily' | 'weekly' | 'monthly' | null>(null)
  const [restoringBackup, setRestoringBackup] = useState(false)
  const [repairingDataQuality, setRepairingDataQuality] = useState<'preview' | 'apply' | null>(null)
  const [savingRules, setSavingRules] = useState(false)
  const [applyingRules, setApplyingRules] = useState(false)
  const [savingPreferences, setSavingPreferences] = useState(false)
  const [exportingBackup, setExportingBackup] = useState(false)
  const [validatingConfig, setValidatingConfig] = useState<'llm' | 'embedding' | null>(null)
  const [rebuildingIndex, setRebuildingIndex] = useState(false)
  const [loadingMoreConversations, setLoadingMoreConversations] = useState(false)
  const [newProjectName, setNewProjectName] = useState('')
  const [newProjectSummary, setNewProjectSummary] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)

  const platformNames = useMemo(
    () => sortedUnique([...(dashboard?.platforms.map((item) => item.platform) ?? []), ...conversations.map((item) => item.platform)]),
    [dashboard, conversations],
  )
  const trend = dashboard ? dashboard[`trend_${trendMode}`] : []
  const trendMax = Math.max(1, ...trend.map((item) => item.conversation_count))

  function showNotice(message: string) {
    setNotice(message)
  }

  async function refreshAll() {
    setLoading(true)
    setError(null)
    try {
      await Promise.all([
        loadDashboard(),
        loadConversations(),
        loadTags(),
        loadProjects(),
        loadJobs(),
        loadAnalysisQueue(),
        loadAnalysisWorker(),
        loadTodos(),
        loadKnowledge(),
        loadTimeline(),
        loadReports(),
        loadEmbeddingStatus(),
        loadDebugSnapshot(),
        loadAppSettings(),
        loadBackupInfo(),
        loadDataQuality(),
        loadRules(),
        loadPrompts(),
        loadLLMSettings(),
        loadEmbeddingSettings(),
      ])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '刷新失败')
    } finally {
      setLoading(false)
    }
  }

  async function checkHealth() {
    try {
      const response = await fetch(`${API_BASE}/health`)
      setHealth(response.ok ? 'ok' : 'offline')
    } catch {
      setHealth('offline')
    }
  }

  async function loadDashboard() {
    const response = await fetch(`${API_BASE}/dashboard`)
    if (!response.ok) throw new Error(`Dashboard 请求失败：${response.status}`)
    setDashboard((await response.json()) as DashboardResponse)
  }

  async function loadConversations(options: { append?: boolean } = {}) {
    const offset = options.append ? conversations.length : 0
    const params = new URLSearchParams({ limit: String(conversationPageSize), offset: String(offset), sort })
    if (platformFilter) params.set('platform', platformFilter)
    if (tagFilter) params.set('tag', tagFilter)
    if (projectFilter) params.set('project', projectFilter)
    if (statusFilter) params.set('analysis_status', statusFilter)
    if (query.trim()) params.set('q', query.trim())
    const response = await fetch(`${API_BASE}/conversations/page?${params}`)
    if (!response.ok) throw new Error(`对话列表请求失败：${response.status}`)
    const page = (await response.json()) as ConversationPage
    setConversations((current) => (options.append ? [...current, ...page.items] : page.items))
    setConversationTotal(page.total)
    setConversationHasMore(page.has_more)
  }

  async function loadMoreConversations() {
    if (loadingMoreConversations || !conversationHasMore) return
    setLoadingMoreConversations(true)
    setError(null)
    try {
      await loadConversations({ append: true })
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '加载更多对话失败')
    } finally {
      setLoadingMoreConversations(false)
    }
  }

  async function loadTags() {
    const response = await fetch(`${API_BASE}/tags`)
    if (!response.ok) throw new Error(`标签请求失败：${response.status}`)
    setTags((await response.json()) as TagStat[])
  }

  async function loadProjects() {
    const response = await fetch(`${API_BASE}/projects`)
    if (!response.ok) throw new Error(`项目请求失败：${response.status}`)
    setProjects((await response.json()) as ProjectSummary[])
  }

  async function loadJobs() {
    const response = await fetch(`${API_BASE}/analysis/jobs?limit=200`)
    if (!response.ok) throw new Error(`分析队列请求失败：${response.status}`)
    setJobs((await response.json()) as AnalysisJob[])
  }

  async function loadAnalysisQueue() {
    const response = await fetch(`${API_BASE}/analysis-queue`)
    if (!response.ok) throw new Error(`分析队列摘要请求失败：${response.status}`)
    setAnalysisQueue((await response.json()) as AnalysisQueueSummary)
  }

  async function loadAnalysisWorker() {
    const response = await fetch(`${API_BASE}/analysis-queue/worker`)
    if (!response.ok) throw new Error(`分析后台状态请求失败：${response.status}`)
    setAnalysisWorker((await response.json()) as AnalysisWorkerStatus)
  }

  async function loadTodos() {
    const params = new URLSearchParams({ limit: '500' })
    if (projectFilter) params.set('project', projectFilter)
    if (platformFilter) params.set('platform', platformFilter)
    if (assetQuery.trim()) params.set('q', assetQuery.trim())
    const response = await fetch(`${API_BASE}/todos?${params}`)
    if (!response.ok) throw new Error(`待办请求失败：${response.status}`)
    setTodos((await response.json()) as TodoItem[])
  }

  async function loadKnowledge() {
    const params = new URLSearchParams({ limit: '500' })
    if (projectFilter) params.set('project', projectFilter)
    if (platformFilter) params.set('platform', platformFilter)
    if (tagFilter) params.set('tag', tagFilter)
    if (assetQuery.trim()) params.set('q', assetQuery.trim())
    const response = await fetch(`${API_BASE}/knowledge?${params}`)
    if (!response.ok) throw new Error(`知识沉淀请求失败：${response.status}`)
    setKnowledge((await response.json()) as KnowledgeItem[])
  }

  async function loadTimeline(nextGrain = timelineGrain) {
    const response = await fetch(`${API_BASE}/timeline?${new URLSearchParams({ grain: nextGrain, limit: '120' })}`)
    if (!response.ok) throw new Error(`时间线请求失败：${response.status}`)
    setTimeline((await response.json()) as TimelineItem[])
  }

  async function loadReports() {
    const response = await fetch(`${API_BASE}/reports?limit=30`)
    if (!response.ok) throw new Error(`复盘报告请求失败：${response.status}`)
    setReports((await response.json()) as ReviewReport[])
  }

  async function loadAppSettings() {
    const response = await fetch(`${API_BASE}/settings/app`)
    if (!response.ok) throw new Error(`应用设置请求失败：${response.status}`)
    setAppSettings((await response.json()) as AppSettings)
  }

  async function loadBackupInfo() {
    const response = await fetch(`${API_BASE}/backup/info`)
    if (!response.ok) throw new Error(`备份信息请求失败：${response.status}`)
    setBackupInfo((await response.json()) as BackupInfo)
  }

  async function loadDataQuality() {
    const response = await fetch(`${API_BASE}/data-quality/mojibake?limit=20`)
    if (!response.ok) throw new Error(`数据质量扫描失败：${response.status}`)
    setDataQuality((await response.json()) as DataQualityReport)
  }

  async function loadRules() {
    const [tagResponse, projectResponse] = await Promise.all([
      fetch(`${API_BASE}/settings/tag-rules`),
      fetch(`${API_BASE}/settings/project-rules`),
    ])
    if (!tagResponse.ok) throw new Error(`标签规则请求失败：${tagResponse.status}`)
    if (!projectResponse.ok) throw new Error(`项目规则请求失败：${projectResponse.status}`)
    setTagRules((await tagResponse.json()) as TagRule[])
    setProjectRules((await projectResponse.json()) as ProjectRule[])
  }

  async function saveRules(nextTagRules: TagRule[], nextProjectRules: ProjectRule[]) {
    setSavingRules(true)
    setError(null)
    setNotice(null)
    try {
      const [tagResponse, projectResponse] = await Promise.all([
        fetch(`${API_BASE}/settings/tag-rules`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(nextTagRules),
        }),
        fetch(`${API_BASE}/settings/project-rules`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(nextProjectRules),
        }),
      ])
      if (!tagResponse.ok) throw new Error(`标签规则保存失败：${tagResponse.status}`)
      if (!projectResponse.ok) throw new Error(`项目规则保存失败：${projectResponse.status}`)
      setTagRules((await tagResponse.json()) as TagRule[])
      setProjectRules((await projectResponse.json()) as ProjectRule[])
      showNotice('规则已保存，后续导入会使用新的标签和项目规则。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '规则保存失败')
    } finally {
      setSavingRules(false)
    }
  }

  async function saveAppPreferences(value: AppPreferences) {
    setSavingPreferences(true)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/settings/app/preferences`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(value),
      })
      const data = (await response.json().catch(() => null)) as AppPreferences | { detail?: string } | null
      if (!response.ok) throw new Error(data && 'detail' in data ? data.detail : `应用偏好保存失败：${response.status}`)
      await Promise.all([loadAppSettings(), loadBackupInfo()])
      showNotice('应用偏好已保存，新的后台分析任务会使用当前并发设置。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '应用偏好保存失败')
    } finally {
      setSavingPreferences(false)
    }
  }

  async function applyRules(overwriteTags: boolean, overwriteProject: boolean) {
    setApplyingRules(true)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/settings/rules/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit: 5000, overwrite_tags: overwriteTags, overwrite_project: overwriteProject }),
      })
      const data = (await response.json().catch(() => null)) as RuleApplyResponse | { detail?: string } | null
      if (!response.ok) throw new Error(data && 'detail' in data ? data.detail : `规则应用失败：${response.status}`)
      setRuleApplyResult(data as RuleApplyResponse)
      await Promise.all([loadConversations(), loadTags(), loadProjects(), loadDashboard()])
      if (selectedId) {
        const detailResponse = await fetch(`${API_BASE}/conversations/${selectedId}`)
        if (detailResponse.ok) setDetail((await detailResponse.json()) as ConversationDetail)
      }
      showNotice('规则已应用到已有对话。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '规则应用失败')
    } finally {
      setApplyingRules(false)
    }
  }

  async function repairMojibake(dryRun: boolean) {
    setRepairingDataQuality(dryRun ? 'preview' : 'apply')
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/data-quality/mojibake/repair`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit: 500, dry_run: dryRun }),
      })
      const data = (await response.json().catch(() => null)) as DataQualityRepairResponse | { detail?: string } | null
      if (!response.ok) throw new Error(data && 'detail' in data ? data.detail : `数据质量修复失败：${response.status}`)
      const result = data as DataQualityRepairResponse
      setDataQuality(result.report)
      if (!dryRun) {
        await Promise.all([loadConversations(), loadTags(), loadDebugSnapshot()])
        if (selectedId) {
          const detailResponse = await fetch(`${API_BASE}/conversations/${selectedId}`)
          if (detailResponse.ok) setDetail((await detailResponse.json()) as ConversationDetail)
        }
        showNotice('数据质量修复已应用。')
      } else {
        showNotice('数据质量修复预览已生成，数据库未修改。')
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '数据质量修复失败')
    } finally {
      setRepairingDataQuality(null)
    }
  }

  async function runEnhancedSearch() {
    const needle = enhancedQuery.trim()
    if (!needle) {
      setSearchResults([])
      return
    }
    const params = new URLSearchParams({ q: needle, limit: '200' })
    if (platformFilter) params.set('platform', platformFilter)
    if (tagFilter) params.set('tag', tagFilter)
    if (projectFilter) params.set('project', projectFilter)
    const response = await fetch(`${API_BASE}/search/enhanced?${params}`)
    if (!response.ok) {
      setError(`增强搜索失败：${response.status}`)
      return
    }
    setSearchResults((await response.json()) as EnhancedSearchResult[])
  }

  async function loadEmbeddingStatus() {
    const response = await fetch(`${API_BASE}/semantic/index`)
    if (!response.ok) throw new Error(`语义索引状态请求失败：${response.status}`)
    setEmbeddingStatus((await response.json()) as EmbeddingIndexStatus)
  }

  async function loadDebugSnapshot() {
    const response = await fetch(`${API_BASE}/debug/logs?limit=30`)
    if (!response.ok) throw new Error(`调试信息请求失败：${response.status}`)
    setDebugSnapshot((await response.json()) as DebugSnapshot)
  }

  async function rebuildSemanticIndex(force = false) {
    setRebuildingIndex(true)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/semantic/index/rebuild?${new URLSearchParams({ force: String(force), limit: '5000' })}`, {
        method: 'POST',
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `语义索引重建失败：${response.status}`)
      setEmbeddingStatus(data as EmbeddingIndexStatus)
      await loadDebugSnapshot()
      if (semanticQuery.trim()) await runSemanticSearch()
      if (selectedId) await loadSimilarConversations(selectedId)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '语义索引重建失败')
    } finally {
      setRebuildingIndex(false)
    }
  }

  async function runSemanticSearch() {
    const needle = semanticQuery.trim()
    if (!needle) {
      setSemanticResults([])
      return
    }
    const params = new URLSearchParams({ q: needle, limit: '100' })
    if (platformFilter) params.set('platform', platformFilter)
    if (tagFilter) params.set('tag', tagFilter)
    if (projectFilter) params.set('project', projectFilter)
    const response = await fetch(`${API_BASE}/semantic/search?${params}`)
    if (!response.ok) {
      setError(`语义搜索失败：${response.status}`)
      return
    }
    setSemanticResults((await response.json()) as SemanticSearchResult[])
  }

  async function loadSimilarConversations(conversationId: number) {
    const response = await fetch(`${API_BASE}/semantic/similar/${conversationId}?limit=8`)
    if (!response.ok) {
      setSimilarConversations([])
      return
    }
    setSimilarConversations((await response.json()) as SemanticSearchResult[])
  }

  async function loadPrompts() {
    const response = await fetch(`${API_BASE}/prompts`)
    if (!response.ok) throw new Error(`Prompt 请求失败：${response.status}`)
    setPrompts((await response.json()) as PromptVersion[])
  }

  async function loadLLMSettings() {
    const response = await fetch(`${API_BASE}/settings/llm`)
    if (!response.ok) throw new Error(`LLM 设置请求失败：${response.status}`)
    setLlm((await response.json()) as LLMSettings)
  }

  async function loadEmbeddingSettings() {
    const response = await fetch(`${API_BASE}/settings/embedding`)
    if (!response.ok) throw new Error(`Embedding 设置请求失败：${response.status}`)
    setEmbedding((await response.json()) as EmbeddingSettings)
  }

  useEffect(() => {
    void checkHealth()
    void refreshAll()
  }, [])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void loadConversations().catch((cause) => setError(cause instanceof Error ? cause.message : '对话列表请求失败'))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [platformFilter, tagFilter, projectFilter, statusFilter, query, sort])

  useEffect(() => {
    const timer = window.setTimeout(() => {
      void Promise.all([loadTodos(), loadKnowledge()]).catch((cause) =>
        setError(cause instanceof Error ? cause.message : '资产列表请求失败'),
      )
    }, 180)
    return () => window.clearTimeout(timer)
  }, [platformFilter, tagFilter, projectFilter, assetQuery])

  useEffect(() => {
    void loadTimeline(timelineGrain).catch((cause) => setError(cause instanceof Error ? cause.message : '时间线请求失败'))
  }, [timelineGrain])

  useEffect(() => {
    if (!enhancedQuery.trim() && !semanticQuery.trim()) return
    const timer = window.setTimeout(() => {
      void Promise.all([
        enhancedQuery.trim() ? runEnhancedSearch() : Promise.resolve(),
        semanticQuery.trim() ? runSemanticSearch() : Promise.resolve(),
      ]).catch((cause) => setError(cause instanceof Error ? cause.message : '搜索失败'))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [platformFilter, tagFilter, projectFilter])

  useEffect(() => {
    if (!analysisWorker?.running) return
    const timer = window.setInterval(() => {
      void Promise.all([loadAnalysisWorker(), loadAnalysisQueue(), loadJobs()]).catch((cause) =>
        setError(cause instanceof Error ? cause.message : '分析后台状态刷新失败'),
      )
    }, 3000)
    return () => window.clearInterval(timer)
  }, [analysisWorker?.running])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
      setSimilarConversations([])
      return
    }
    const conversationId = selectedId
    let cancelled = false
    async function loadDetail() {
      setLoadingDetail(true)
      try {
        const response = await fetch(`${API_BASE}/conversations/${conversationId}`)
        if (!response.ok) throw new Error(`详情请求失败：${response.status}`)
        const data = (await response.json()) as ConversationDetail
        if (!cancelled) {
          setDetail(data)
          void loadSimilarConversations(conversationId)
        }
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : '详情请求失败')
      } finally {
        if (!cancelled) setLoadingDetail(false)
      }
    }
    void loadDetail()
    return () => {
      cancelled = true
    }
  }, [selectedId])

  async function uploadExport(file: File, uploadProvider: Provider) {
    if (!uploadProvider.endpoint) return
    setImportingKind(uploadProvider.kind)
    setError(null)
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${API_BASE}${uploadProvider.endpoint}`, { method: 'POST', body: form })
      const data = (await response.json()) as ImportTask
      if (!response.ok) throw new Error(data.error_message ?? `导入失败：${response.status}`)
      setTask(data)
      await refreshAll()
      setView('dashboard')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '导入失败')
    } finally {
      setImportingKind(null)
    }
  }

  async function scanLocalLogs(scanProvider: Provider) {
    if (!scanProvider.scanEndpoint) return
    setImportingKind(scanProvider.kind)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}${scanProvider.scanEndpoint}`, { method: 'POST' })
      const data = (await response.json()) as ImportTask
      if (!response.ok) throw new Error(data.error_message ?? `扫描失败：${response.status}`)
      setTask(data)
      await refreshAll()
      setView('dashboard')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '扫描失败')
    } finally {
      setImportingKind(null)
    }
  }

  async function createProject() {
    const name = newProjectName.trim()
    if (!name) return
    const response = await fetch(`${API_BASE}/projects`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, summary: newProjectSummary }),
    })
    if (!response.ok) {
      setError(`项目创建失败：${response.status}`)
      return
    }
    setNewProjectName('')
    setNewProjectSummary('')
    await loadProjects()
  }

  async function assignProject(conversationId: number, project: string) {
    const response = await fetch(`${API_BASE}/conversations/${conversationId}/project`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ project }),
    })
    if (!response.ok) {
      setError(`项目归属保存失败：${response.status}`)
      return
    }
    setDetail((await response.json()) as ConversationDetail)
    await Promise.all([loadConversations(), loadProjects()])
  }

  async function saveConversationEdits(
    conversationId: number,
    payload: { title: string; summary: string; tags: string[]; project: string },
  ) {
    const response = await fetch(`${API_BASE}/conversations/${conversationId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      setError(`对话修正保存失败：${response.status}`)
      return
    }
    setDetail((await response.json()) as ConversationDetail)
    await Promise.all([loadConversations(), loadTags(), loadProjects()])
  }

  async function saveAnalysisEdits(conversationId: number, payload: { summary: string; todo_items: string[] }) {
    const response = await fetch(`${API_BASE}/analysis/${conversationId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      setError(`分析修正保存失败：${response.status}`)
      return
    }
    const analysis = (await response.json()) as ConversationAnalysis
    setDetail((current) => (current && current.id === conversationId ? { ...current, analysis, summary: analysis.summary || current.summary } : current))
    await Promise.all([loadConversations(), loadTodos(), loadKnowledge(), loadTimeline(timelineGrain)])
  }

  async function updateTodoItem(todoId: string, payload: { content?: string; status?: string }) {
    const response = await fetch(`${API_BASE}/todos/${encodeURIComponent(todoId)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    if (!response.ok) {
      setError(`待办更新失败：${response.status}`)
      return
    }
    await Promise.all([loadTodos(), loadTimeline(timelineGrain)])
  }

  async function enqueueVisible() {
    const ids = conversations.map((item) => item.id)
    if (!ids.length) return
    const response = await fetch(`${API_BASE}/analysis/enqueue`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ conversation_ids: ids }),
    })
    if (!response.ok) {
      setError(`加入分析队列失败：${response.status}`)
      return
    }
    await Promise.all([loadConversations(), loadJobs(), loadAnalysisQueue()])
    setView('analysis')
  }

  async function runAnalysisJob(jobId: number) {
    setRunningJobId(jobId)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/analysis/jobs/${jobId}/run`, { method: 'POST' })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `分析执行失败：${response.status}`)
      await Promise.all([
        loadJobs(),
        loadAnalysisQueue(),
        loadConversations(),
        loadTags(),
        loadProjects(),
        loadDashboard(),
        loadTodos(),
        loadKnowledge(),
        loadTimeline(),
        loadDebugSnapshot(),
      ])
      if (selectedId) {
        const detailResponse = await fetch(`${API_BASE}/conversations/${selectedId}`)
        if (detailResponse.ok) setDetail((await detailResponse.json()) as ConversationDetail)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '分析执行失败')
      await Promise.all([loadJobs(), loadAnalysisQueue(), loadDebugSnapshot()]).catch(() => undefined)
    } finally {
      setRunningJobId(null)
    }
  }

  async function runAnalysisBatch(limit: number) {
    setRunningBatch(true)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/analysis-queue/run`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ limit }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `批量分析失败：${response.status}`)
      await Promise.all([
        loadJobs(),
        loadAnalysisQueue(),
        loadConversations(),
        loadTags(),
        loadProjects(),
        loadDashboard(),
        loadTodos(),
        loadKnowledge(),
        loadTimeline(),
        loadDebugSnapshot(),
      ])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '批量分析失败')
      await Promise.all([loadJobs(), loadAnalysisQueue(), loadDebugSnapshot()]).catch(() => undefined)
    } finally {
      setRunningBatch(false)
    }
  }

  async function controlAnalysisQueue(action: string) {
    setQueueAction(action)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/analysis-queue/control`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ action }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `队列操作失败：${response.status}`)
      setAnalysisQueue(data.queue as AnalysisQueueSummary)
      await Promise.all([loadJobs(), loadConversations(), loadDebugSnapshot()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '队列操作失败')
    } finally {
      setQueueAction(null)
    }
  }

  async function controlAnalysisWorker(action: 'start' | 'stop', payload: { batch_size?: number; interval_seconds?: number } = {}) {
    setWorkerAction(action)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/analysis-queue/worker/${action}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: action === 'start' ? JSON.stringify(payload) : undefined,
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `后台分析${action === 'start' ? '启动' : '停止'}失败：${response.status}`)
      setAnalysisWorker(data as AnalysisWorkerStatus)
      setAnalysisQueue((data as AnalysisWorkerStatus).queue)
      await Promise.all([loadJobs(), loadDebugSnapshot()])
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '后台分析控制失败')
    } finally {
      setWorkerAction(null)
    }
  }

  async function saveLLMSettings(value: Partial<LLMSettings>) {
    setError(null)
    setNotice(null)
    const response = await fetch(`${API_BASE}/settings/llm`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(value),
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      setError(data?.detail ?? `LLM 设置保存失败：${response.status}`)
      return
    }
    setLlm(data as LLMSettings)
    showNotice('LLM 设置已保存。')
  }

  async function saveEmbeddingSettings(value: Partial<EmbeddingSettings>) {
    setError(null)
    setNotice(null)
    const response = await fetch(`${API_BASE}/settings/embedding`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(value),
    })
    const data = await response.json().catch(() => null)
    if (!response.ok) {
      setError(data?.detail ?? `Embedding 设置保存失败：${response.status}`)
      return
    }
    setEmbedding(data as EmbeddingSettings)
    await Promise.all([loadEmbeddingStatus(), loadAppSettings()])
    showNotice('Embedding 设置已保存。')
  }

  async function validateConfig(kind: 'llm' | 'embedding') {
    setValidatingConfig(kind)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/settings/${kind}/validate`, { method: 'POST' })
      const data = (await response.json().catch(() => null)) as ConfigValidationResponse | { detail?: string } | null
      if (!response.ok) throw new Error(data && 'detail' in data ? data.detail : `配置校验失败：${response.status}`)
      const result = data as ConfigValidationResponse
      if (!result.ok) {
        setError(result.message)
        return
      }
      showNotice(`${kind === 'llm' ? 'LLM' : 'Embedding'} 配置完整：${result.provider}${result.model ? ` / ${result.model}` : ''}`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '配置校验失败')
    } finally {
      setValidatingConfig(null)
    }
  }

  async function generateReport(reportType: 'daily' | 'weekly' | 'monthly') {
    setGeneratingReport(reportType)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/reports/generate`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ report_type: reportType }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `复盘报告生成失败：${response.status}`)
      await loadReports()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '复盘报告生成失败')
    } finally {
      setGeneratingReport(null)
    }
  }

  async function restoreBackup(file: File) {
    setRestoringBackup(true)
    setError(null)
    setNotice(null)
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${API_BASE}/backup/restore`, { method: 'POST', body: form })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `备份恢复失败：${response.status}`)
      setBackupInfo(data as BackupInfo)
      await refreshAll()
      showNotice('备份已恢复，当前页面数据已刷新。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '备份恢复失败')
    } finally {
      setRestoringBackup(false)
    }
  }

  async function exportBackup() {
    setExportingBackup(true)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/backup/export`)
      if (!response.ok) {
        const data = await response.json().catch(() => null)
        throw new Error(data?.detail ?? `备份导出失败：${response.status}`)
      }
      const blob = await response.blob()
      downloadBlob(blob, 'ai-memory-backup.zip')
      await loadBackupInfo()
      showNotice('备份已导出，最近备份时间已刷新。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '备份导出失败')
    } finally {
      setExportingBackup(false)
    }
  }

  async function exportProjectMarkdown(project: string) {
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/exports/projects/${encodeURIComponent(project)}/markdown`)
      if (!response.ok) {
        const data = await response.json().catch(() => null)
        throw new Error(data?.detail ?? `项目复盘导出失败：${response.status}`)
      }
      const blob = await response.blob()
      downloadBlob(blob, `project-${safeFilename(project)}.md`)
      showNotice(`已导出「${project}」项目复盘。`)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '项目复盘导出失败')
    }
  }

  function openPlatform(platform: string) {
    setPlatformFilter(platform)
    setView('conversations')
  }

  function openTag(tag: string) {
    setTagFilter(tag)
    setView('conversations')
  }

  function openProject(project: string) {
    setProjectFilter(project)
    setView('conversations')
  }

  const navGroups: { label: string; items: { key: ViewMode; label: string; icon: ReactNode }[] }[] = [
    {
      label: '概览',
      items: [{ key: 'dashboard', label: '数据看板', icon: <IconChart /> }],
    },
    {
      label: '资产',
      items: [
        { key: 'conversations', label: '对话管理', icon: <IconChat /> },
        { key: 'tags', label: '标签视角', icon: <IconTag /> },
        { key: 'projects', label: '项目管理', icon: <IconFolder /> },
        { key: 'todos', label: '待办事项', icon: <IconCheck /> },
        { key: 'knowledge', label: '知识沉淀', icon: <IconBook /> },
      ],
    },
    {
      label: '洞察',
      items: [
        { key: 'analysis', label: '分析队列', icon: <IconSpark /> },
        { key: 'timeline', label: '时间线', icon: <IconClock /> },
        { key: 'reports', label: '复盘报告', icon: <IconDoc /> },
        { key: 'search', label: '增强搜索', icon: <IconSearch /> },
      ],
    },
    {
      label: '系统',
      items: [
        { key: 'import', label: '导入数据', icon: <IconImport /> },
        { key: 'settings', label: '设置备份', icon: <IconSettings /> },
      ],
    },
  ]

  return (
    <main className="shell">
      <aside className="nav">
        <div className="nav-brand">
          <div className="brand-mark" aria-hidden>
            <IconBrand />
          </div>
          <div className="brand-copy">
            <p className="eyebrow">Local Memory</p>
            <h1>AI 对话复盘</h1>
          </div>
        </div>
        <div className={`health health-${health}`}>
          <span />
          {health === 'checking' ? '检查后端' : health === 'ok' ? '后端已连接' : '后端离线'}
        </div>
        <div className="nav-scroll">
          {navGroups.map((group) => (
            <div className="nav-group" key={group.label}>
              <div className="nav-group-label">{group.label}</div>
              <nav className="nav-tabs">
                {group.items.map((item) => (
                  <button
                    className={view === item.key ? 'active' : ''}
                    key={item.key}
                    type="button"
                    onClick={() => setView(item.key)}
                  >
                    {item.icon}
                    <span>{item.label}</span>
                  </button>
                ))}
              </nav>
            </div>
          ))}
        </div>
        <div className="nav-footer">
          <button className="secondary" type="button" disabled={loading} onClick={() => void refreshAll()}>
            {loading ? '刷新中…' : '刷新数据'}
          </button>
          {task && (
            <section className="notice">
              <strong>{sourceName(task.kind)} 导入结果</strong>
              <span>
                新增 {task.imported_items}，跳过 {task.skipped_items}，状态 {task.status}
              </span>
              {task.error_message && <small>{task.error_message}</small>}
            </section>
          )}
          {notice && (
            <section className="notice">
              <strong>操作完成</strong>
              <span>{notice}</span>
            </section>
          )}
          {error && <section className="error">{error}</section>}
        </div>
      </aside>

      <section className="content">
        {view === 'dashboard' && dashboard && (
          <DashboardView
            dashboard={dashboard}
            trend={dashboard[`trend_${trendMode}`]}
            trendMax={trendMax}
            trendMode={trendMode}
            onTrendMode={setTrendMode}
            onPlatform={openPlatform}
            tags={tags.slice(0, 10)}
            onTag={openTag}
            projects={projects.slice(0, 6)}
            onProject={openProject}
          />
        )}

        {view === 'conversations' && (
          <ConversationWorkspace
            conversations={conversations}
            total={conversationTotal}
            hasMore={conversationHasMore}
            loadingMore={loadingMoreConversations}
            platformNames={platformNames}
            tags={tags}
            projects={projects}
            query={query}
            platformFilter={platformFilter}
            tagFilter={tagFilter}
            projectFilter={projectFilter}
            statusFilter={statusFilter}
            sort={sort}
            selectedId={selectedId}
            onQuery={setQuery}
            onPlatform={setPlatformFilter}
            onTag={setTagFilter}
            onProject={setProjectFilter}
            onStatus={setStatusFilter}
            onSort={setSort}
            onSelect={setSelectedId}
            onTagOpen={openTag}
            onQueue={() => void enqueueVisible()}
            onLoadMore={() => void loadMoreConversations()}
          />
        )}

        {view === 'tags' && <TagsView tags={tags} onTag={openTag} />}

        {view === 'projects' && (
          <ProjectsView
            projects={projects}
            newProjectName={newProjectName}
            newProjectSummary={newProjectSummary}
            onName={setNewProjectName}
            onSummary={setNewProjectSummary}
            onCreate={() => void createProject()}
            onProject={openProject}
            onExportProject={(project) => void exportProjectMarkdown(project)}
          />
        )}

        {view === 'analysis' && (
          <AnalysisView
            jobs={jobs}
            queue={analysisQueue}
            worker={analysisWorker}
            prompts={prompts}
            llm={llm}
            visibleCount={conversations.length}
            runningJobId={runningJobId}
            runningBatch={runningBatch}
            queueAction={queueAction}
            workerAction={workerAction}
            onQueue={() => void enqueueVisible()}
            onRun={(jobId) => void runAnalysisJob(jobId)}
            onRunBatch={(limit) => void runAnalysisBatch(limit)}
            onQueueAction={(action) => void controlAnalysisQueue(action)}
            onWorkerAction={(action, payload) => void controlAnalysisWorker(action, payload)}
            onSaveLLM={(value) => void saveLLMSettings(value)}
          />
        )}

        {view === 'todos' && (
          <TodosView
            todos={todos}
            platformNames={platformNames}
            projects={projects}
            assetQuery={assetQuery}
            platformFilter={platformFilter}
            projectFilter={projectFilter}
            onQuery={setAssetQuery}
            onPlatform={setPlatformFilter}
            onProject={setProjectFilter}
            onSelect={setSelectedId}
            onUpdateTodo={(todoId, payload) => void updateTodoItem(todoId, payload)}
          />
        )}

        {view === 'knowledge' && (
          <KnowledgeView
            knowledge={knowledge}
            tags={tags}
            projects={projects}
            assetQuery={assetQuery}
            tagFilter={tagFilter}
            projectFilter={projectFilter}
            onQuery={setAssetQuery}
            onTag={setTagFilter}
            onProject={setProjectFilter}
            onSelect={setSelectedId}
          />
        )}

        {view === 'timeline' && (
          <TimelineView
            timeline={timeline}
            grain={timelineGrain}
            onGrain={setTimelineGrain}
            onSelect={setSelectedId}
            onProject={openProject}
            onTag={openTag}
          />
        )}

        {view === 'reports' && (
          <ReportsView
            reports={reports}
            generatingReport={generatingReport}
            onGenerate={(reportType) => void generateReport(reportType)}
            onSelectConversation={setSelectedId}
          />
        )}

        {view === 'search' && (
          <EnhancedSearchView
            results={searchResults}
            semanticResults={semanticResults}
            embeddingStatus={embeddingStatus}
            enhancedQuery={enhancedQuery}
            semanticQuery={semanticQuery}
            rebuildingIndex={rebuildingIndex}
            platformNames={platformNames}
            tags={tags}
            projects={projects}
            platformFilter={platformFilter}
            tagFilter={tagFilter}
            projectFilter={projectFilter}
            onQuery={setEnhancedQuery}
            onSemanticQuery={setSemanticQuery}
            onPlatform={setPlatformFilter}
            onTag={setTagFilter}
            onProject={setProjectFilter}
            onSearch={() => void runEnhancedSearch()}
            onSemanticSearch={() => void runSemanticSearch()}
            onRebuildIndex={(force) => void rebuildSemanticIndex(force)}
            onSelect={setSelectedId}
          />
        )}

        {view === 'settings' && (
          <SettingsView
            appSettings={appSettings}
            backupInfo={backupInfo}
            dataQuality={dataQuality}
            tagRules={tagRules}
            projectRules={projectRules}
            ruleApplyResult={ruleApplyResult}
            debugSnapshot={debugSnapshot}
            llm={llm}
            embedding={embedding}
            restoringBackup={restoringBackup}
            repairingDataQuality={repairingDataQuality}
            savingRules={savingRules}
            applyingRules={applyingRules}
            savingPreferences={savingPreferences}
            exportingBackup={exportingBackup}
            validatingConfig={validatingConfig}
            onRefreshDebug={() => void loadDebugSnapshot()}
            onRefreshDataQuality={() => void loadDataQuality()}
            onRepairMojibake={(dryRun) => void repairMojibake(dryRun)}
            onSaveRules={(nextTagRules, nextProjectRules) => void saveRules(nextTagRules, nextProjectRules)}
            onApplyRules={(overwriteTags, overwriteProject) => void applyRules(overwriteTags, overwriteProject)}
            onSavePreferences={(value) => void saveAppPreferences(value)}
            onExportBackup={() => void exportBackup()}
            onValidateConfig={(kind) => void validateConfig(kind)}
            onSaveLLM={(value) => void saveLLMSettings(value)}
            onSaveEmbedding={(value) => void saveEmbeddingSettings(value)}
            onRestore={(file) => void restoreBackup(file)}
          />
        )}

        {view === 'import' && (
          <ImportView
            activeProvider={activeProvider}
            importingKind={importingKind}
            health={health}
            onActive={setActiveProvider}
            onUpload={uploadExport}
            onScan={scanLocalLogs}
          />
        )}
      </section>

      <div
        className={`detail-backdrop ${selectedId ? 'open' : ''}`}
        onClick={() => setSelectedId(null)}
        aria-hidden={!selectedId}
      />
      <aside className={`detail ${selectedId ? 'open' : ''}`} aria-hidden={!selectedId}>
        <DetailView
          detail={detail}
          loading={loadingDetail}
          query={query}
          projects={projects}
          similarConversations={similarConversations}
          onClose={() => setSelectedId(null)}
          onAssignProject={(conversationId, project) => void assignProject(conversationId, project)}
          onSaveConversation={(conversationId, payload) => void saveConversationEdits(conversationId, payload)}
          onSaveAnalysis={(conversationId, payload) => void saveAnalysisEdits(conversationId, payload)}
          onSelectSimilar={setSelectedId}
        />
      </aside>
    </main>
  )
}

function DashboardView({
  dashboard,
  trend,
  trendMax,
  trendMode,
  onTrendMode,
  onPlatform,
  tags,
  onTag,
  projects,
  onProject,
}: {
  dashboard: DashboardResponse
  trend: TimeTrendPoint[]
  trendMax: number
  trendMode: '7d' | '30d' | '12m'
  onTrendMode: (mode: '7d' | '30d' | '12m') => void
  onPlatform: (platform: string) => void
  tags: TagStat[]
  onTag: (tag: string) => void
  projects: ProjectSummary[]
  onProject: (project: string) => void
}) {
  const cards = [
    ['总对话', dashboard.total_conversations],
    ['总消息', dashboard.total_messages],
    ['用户提问', dashboard.user_messages],
    ['AI 回复', dashboard.assistant_messages],
    ['平台数', dashboard.platform_count],
    ['本周新增', dashboard.conversations_this_week],
    ['本月新增', dashboard.conversations_this_month],
  ]
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">数据看板</p>
          <h2>AI 使用情况总览</h2>
        </div>
        <div className="date-summary">
          <span>最早 {formatDate(dashboard.earliest_conversation_at)}</span>
          <span>最近 {formatDate(dashboard.latest_conversation_at)}</span>
          <span>导入 {formatDate(dashboard.latest_imported_at)}</span>
        </div>
      </header>

      {dashboard.total_conversations === 0 ? (
        <EmptyState title="还没有导入数据" body="先进入导入数据页，导入 ChatGPT、Gemini、DeepSeek、Codex 或 Claude Code 对话。" />
      ) : (
        <>
          <div className="stats-grid">
            {cards.map(([label, value]) => (
              <button className="stat-card" type="button" key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </button>
            ))}
          </div>

          <div className="three-column">
            <Panel title="平台">
              {dashboard.platforms.length ? (
                <div className="platform-list">
                  {dashboard.platforms.map((item) => (
                    <button type="button" className="platform-row" key={item.platform} onClick={() => onPlatform(item.platform)}>
                      <span>{item.platform}</span>
                      <strong>{item.conversation_count}</strong>
                      <small>{item.message_count} 条消息，最近 {formatDate(item.last_used_at)}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="muted">导入对话后会显示各平台使用量。</p>
              )}
            </Panel>
            <Panel title="高频标签">
              {tags.length ? (
                <div className="tag-cloud">
                  {tags.map((item) => (
                    <button type="button" key={item.tag} onClick={() => onTag(item.tag)}>
                      {item.tag}
                      <span>{item.conversation_count}</span>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="muted">标签规则命中后会显示高频主题。</p>
              )}
            </Panel>
            <Panel title="项目">
              <div className="compact-list">
                {projects.length ? (
                  projects.map((item) => (
                    <button type="button" key={item.name} onClick={() => onProject(item.name)}>
                      <strong>{item.name}</strong>
                      <span>{item.conversation_count} 场，{item.platforms.join(' / ') || '未归档'}</span>
                    </button>
                  ))
                ) : (
                  <p className="muted">给对话分配项目后，这里会显示项目推进情况。</p>
                )}
              </div>
            </Panel>
          </div>

          <Panel
            title="时间趋势"
            action={
              <div className="segmented">
                {(['7d', '30d', '12m'] as const).map((mode) => (
                  <button className={trendMode === mode ? 'active' : ''} type="button" key={mode} onClick={() => onTrendMode(mode)}>
                    {mode === '7d' ? '7 天' : mode === '30d' ? '30 天' : '12 月'}
                  </button>
                ))}
              </div>
            }
          >
            <div className="trend">
              {trend.map((point) => (
                <div className="trend-row" key={point.period}>
                  <span>{point.period}</span>
                  <div>
                    <i style={{ inlineSize: `${Math.max(5, (point.conversation_count / trendMax) * 100)}%` }} />
                  </div>
                  <strong>{point.conversation_count}</strong>
                </div>
              ))}
            </div>
          </Panel>
        </>
      )}
    </section>
  )
}

function ConversationWorkspace({
  conversations,
  total,
  hasMore,
  loadingMore,
  platformNames,
  tags,
  projects,
  query,
  platformFilter,
  tagFilter,
  projectFilter,
  statusFilter,
  sort,
  selectedId,
  onQuery,
  onPlatform,
  onTag,
  onProject,
  onStatus,
  onSort,
  onSelect,
  onTagOpen,
  onQueue,
  onLoadMore,
}: {
  conversations: ConversationListItem[]
  total: number
  hasMore: boolean
  loadingMore: boolean
  platformNames: string[]
  tags: TagStat[]
  projects: ProjectSummary[]
  query: string
  platformFilter: string
  tagFilter: string
  projectFilter: string
  statusFilter: string
  sort: string
  selectedId: number | null
  onQuery: (value: string) => void
  onPlatform: (value: string) => void
  onTag: (value: string) => void
  onProject: (value: string) => void
  onStatus: (value: string) => void
  onSort: (value: string) => void
  onSelect: (id: number) => void
  onTagOpen: (tag: string) => void
  onQueue: () => void
  onLoadMore: () => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">统一对话模型</p>
          <h2>对话列表</h2>
        </div>
        <button className="primary" type="button" disabled={!conversations.length} onClick={onQueue}>
          将已加载项加入队列
        </button>
      </header>
      <div className="filters">
        <input value={query} onChange={(event) => onQuery(event.target.value)} placeholder="搜索标题、内容、标签、项目、摘要" />
        <select value={platformFilter} onChange={(event) => onPlatform(event.target.value)}>
          <option value="">全部平台</option>
          {platformNames.map((platform) => (
            <option key={platform} value={platform}>
              {platform}
            </option>
          ))}
        </select>
        <select value={tagFilter} onChange={(event) => onTag(event.target.value)}>
          <option value="">全部标签</option>
          {tags.map((tag) => (
            <option key={tag.tag} value={tag.tag}>
              {tag.tag}
            </option>
          ))}
        </select>
        <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
          <option value="">全部项目</option>
          {projects.map((project) => (
            <option key={project.name} value={project.name}>
              {project.name}
            </option>
          ))}
        </select>
        <select value={statusFilter} onChange={(event) => onStatus(event.target.value)}>
          <option value="">全部分析状态</option>
          <option value="pending">pending</option>
          <option value="analyzing">analyzing</option>
          <option value="completed">completed</option>
          <option value="failed">failed</option>
        </select>
        <select value={sort} onChange={(event) => onSort(event.target.value)}>
          <option value="activity_desc">最近活动</option>
          <option value="created_desc">创建时间</option>
          <option value="imported_desc">导入时间</option>
          <option value="message_desc">消息数多到少</option>
          <option value="message_asc">消息数少到多</option>
        </select>
      </div>
      <ConversationList
        conversations={conversations}
        total={total}
        hasMore={hasMore}
        loadingMore={loadingMore}
        query={query}
        selectedId={selectedId}
        onSelect={onSelect}
        onTag={onTagOpen}
        onLoadMore={onLoadMore}
      />
    </section>
  )
}

function ConversationList({
  conversations,
  total,
  hasMore,
  loadingMore,
  query,
  selectedId,
  onSelect,
  onTag,
  onLoadMore,
}: {
  conversations: ConversationListItem[]
  total: number
  hasMore: boolean
  loadingMore: boolean
  query: string
  selectedId: number | null
  onSelect: (id: number) => void
  onTag: (tag: string) => void
  onLoadMore: () => void
}) {
  if (!conversations.length) return <EmptyState title="没有匹配对话" body="换一个关键词，或者清空平台、标签、项目和分析状态筛选。" />
  return (
    <>
      <div className="list-toolbar">
        <span>已加载 {conversations.length} / {total} 场；每次从数据库读取 {conversationPageSize} 场。</span>
        {hasMore && (
          <button className="secondary compact-button" type="button" disabled={loadingMore} onClick={onLoadMore}>
            {loadingMore ? '加载中' : '继续加载'}
          </button>
        )}
      </div>
      <div className="conversation-grid">
        {conversations.map((item) => (
          <article className={`conversation-card ${item.id === selectedId ? 'selected' : ''}`} key={item.id}>
            <button type="button" className="card-main" onClick={() => onSelect(item.id)}>
              <span className={`status-pill status-${item.analysis_status}`}>{item.analysis_status}</span>
              <h3>{highlight(item.title, query)}</h3>
              <p>{highlight(item.summary || item.original_title || '暂无摘要，打开详情查看完整原始消息。', query)}</p>
            </button>
            <div className="card-meta">
              <span>{item.platform}</span>
              <span>{item.message_count} 条</span>
              <span>{item.project || '未归档'}</span>
              <span>{formatDate(item.updated_at ?? item.created_at ?? item.imported_at)}</span>
            </div>
            <div className="tags">
              {item.tags.slice(0, 5).map((tag) => (
                <button type="button" key={tag} onClick={() => onTag(tag)}>
                  {tag}
                </button>
              ))}
            </div>
          </article>
        ))}
      </div>
    </>
  )
}

function TagsView({ tags, onTag }: { tags: TagStat[]; onTag: (tag: string) => void }) {
  const max = Math.max(1, ...tags.map((tag) => tag.conversation_count))
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">标签统计</p>
          <h2>最近主要关注什么</h2>
        </div>
      </header>
      {tags.length ? (
        <div className="tag-table">
          {tags.map((tag) => (
            <button type="button" key={tag.tag} onClick={() => onTag(tag.tag)}>
              <strong>{tag.tag}</strong>
              <div>
                <i style={{ inlineSize: `${Math.max(4, (tag.conversation_count / max) * 100)}%` }} />
              </div>
              <span>{tag.conversation_count} 场</span>
              <small>最近 {formatDate(tag.last_seen_at)}</small>
            </button>
          ))}
        </div>
      ) : (
        <EmptyState title="还没有标签统计" body="导入对话后会先按本地规则生成标签；也可以在设置页调整标签规则。" />
      )}
    </section>
  )
}

function ProjectsView({
  projects,
  newProjectName,
  newProjectSummary,
  onName,
  onSummary,
  onCreate,
  onProject,
  onExportProject,
}: {
  projects: ProjectSummary[]
  newProjectName: string
  newProjectSummary: string
  onName: (value: string) => void
  onSummary: (value: string) => void
  onCreate: () => void
  onProject: (project: string) => void
  onExportProject: (project: string) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">项目归属</p>
          <h2>项目管理</h2>
        </div>
      </header>
      <div className="project-create">
        <input value={newProjectName} onChange={(event) => onName(event.target.value)} placeholder="项目名称" />
        <input value={newProjectSummary} onChange={(event) => onSummary(event.target.value)} placeholder="项目摘要，可留空" />
        <button className="primary" type="button" onClick={onCreate}>
          创建或更新
        </button>
      </div>
      {projects.length ? (
        <div className="project-grid">
          {projects.map((project) => (
            <article className="project-card" key={project.name}>
              <button type="button" className="card-main" onClick={() => onProject(project.name)}>
                <span className="status-pill">{project.status}</span>
                <h3>{project.name}</h3>
                <p>{project.summary || '暂无项目摘要。后续 AI 分析会补充项目关键摘要、待办和决策。'}</p>
              </button>
              <div className="card-meta">
                <span>{project.conversation_count} 场对话</span>
                <span>{project.platforms.join(' / ') || '无平台'}</span>
                <span>最近 {formatDate(project.last_updated_at)}</span>
              </div>
              <div className="tags">
                {project.top_tags.map((tag) => (
                  <span key={tag}>{tag}</span>
                ))}
              </div>
              <div className="card-actions">
                <button type="button" className="secondary compact-button" onClick={() => onExportProject(project.name)}>
                  导出复盘
                </button>
              </div>
            </article>
          ))}
        </div>
      ) : (
        <EmptyState title="还没有项目" body="先创建项目，或在对话详情里把对话归属到一个项目。" />
      )}
    </section>
  )
}

function TodosView({
  todos,
  platformNames,
  projects,
  assetQuery,
  platformFilter,
  projectFilter,
  onQuery,
  onPlatform,
  onProject,
  onSelect,
  onUpdateTodo,
}: {
  todos: TodoItem[]
  platformNames: string[]
  projects: ProjectSummary[]
  assetQuery: string
  platformFilter: string
  projectFilter: string
  onQuery: (value: string) => void
  onPlatform: (value: string) => void
  onProject: (value: string) => void
  onSelect: (id: number) => void
  onUpdateTodo: (todoId: string, payload: { status?: string; content?: string }) => void
}) {
  const counts = countBy(todos.map((item) => item.status))
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">行动项</p>
          <h2>待办事项</h2>
        </div>
        <div className="date-summary">
          <span>open {counts.open ?? 0}</span>
          <span>doing {counts.doing ?? 0}</span>
          <span>done {counts.done ?? 0}</span>
        </div>
      </header>
      <div className="filters">
        <input value={assetQuery} onChange={(event) => onQuery(event.target.value)} placeholder="搜索待办或来源对话" />
        <select value={platformFilter} onChange={(event) => onPlatform(event.target.value)}>
          <option value="">全部平台</option>
          {platformNames.map((platform) => (
            <option key={platform} value={platform}>
              {platform}
            </option>
          ))}
        </select>
        <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
          <option value="">全部项目</option>
          {projects.map((project) => (
            <option key={project.name} value={project.name}>
              {project.name}
            </option>
          ))}
        </select>
      </div>
      {todos.length ? (
        <div className="asset-list">
          {todos.map((item) => (
            <article className="asset-row" key={item.id}>
              <button type="button" className="asset-main" onClick={() => onSelect(item.conversation_id)}>
                <span className={`status-pill status-${item.status}`}>{item.status}</span>
                <strong>{highlight(item.content, assetQuery)}</strong>
                <small>{item.platform} / {item.project || '未归档'} / {formatDate(item.created_at)}</small>
              </button>
              <button type="button" className="source-link" onClick={() => onSelect(item.conversation_id)}>
                {item.conversation_title}
              </button>
              <select className="todo-status-select" value={item.status} onChange={(event) => onUpdateTodo(item.id, { status: event.target.value })}>
                <option value="open">open</option>
                <option value="doing">doing</option>
                <option value="done">done</option>
                <option value="ignored">ignored</option>
              </select>
              <div className="tags">
                {item.tags.slice(0, 5).map((tag) => (
                  <span key={tag}>{tag}</span>
                ))}
              </div>
            </article>
          ))}
        </div>
      ) : (
        <EmptyState title="还没有待办" body="先在分析队列里完成一批对话分析，todo_items 会汇总到这里。" />
      )}
    </section>
  )
}

function KnowledgeView({
  knowledge,
  tags,
  projects,
  assetQuery,
  tagFilter,
  projectFilter,
  onQuery,
  onTag,
  onProject,
  onSelect,
}: {
  knowledge: KnowledgeItem[]
  tags: TagStat[]
  projects: ProjectSummary[]
  assetQuery: string
  tagFilter: string
  projectFilter: string
  onQuery: (value: string) => void
  onTag: (value: string) => void
  onProject: (value: string) => void
  onSelect: (id: number) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">复用资产</p>
          <h2>知识沉淀</h2>
        </div>
        <div className="date-summary">
          <span>{knowledge.length} 条知识</span>
        </div>
      </header>
      <div className="filters">
        <input value={assetQuery} onChange={(event) => onQuery(event.target.value)} placeholder="搜索知识或来源对话" />
        <select value={tagFilter} onChange={(event) => onTag(event.target.value)}>
          <option value="">全部标签</option>
          {tags.map((tag) => (
            <option key={tag.tag} value={tag.tag}>
              {tag.tag}
            </option>
          ))}
        </select>
        <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
          <option value="">全部项目</option>
          {projects.map((project) => (
            <option key={project.name} value={project.name}>
              {project.name}
            </option>
          ))}
        </select>
      </div>
      {knowledge.length ? (
        <div className="knowledge-grid">
          {knowledge.map((item) => (
            <article className="knowledge-card" key={item.id}>
              <button type="button" className="card-main" onClick={() => onSelect(item.conversation_id)}>
                <p>{highlight(item.content, assetQuery)}</p>
              </button>
              <div className="card-meta">
                <span>{item.platform}</span>
                <span>{item.project || '未归档'}</span>
                <span>{formatDate(item.created_at)}</span>
              </div>
              <button type="button" className="source-link" onClick={() => onSelect(item.conversation_id)}>
                {item.conversation_title}
              </button>
              <div className="tags">
                {item.tags.slice(0, 5).map((tag) => (
                  <span key={tag}>{tag}</span>
                ))}
              </div>
            </article>
          ))}
        </div>
      ) : (
        <EmptyState title="还没有知识沉淀" body="完成对话分析后，reusable_knowledge 会在这里形成可搜索资产。" />
      )}
    </section>
  )
}

function TimelineView({
  timeline,
  grain,
  onGrain,
  onSelect,
  onProject,
  onTag,
}: {
  timeline: TimelineItem[]
  grain: 'day' | 'week' | 'month'
  onGrain: (value: 'day' | 'week' | 'month') => void
  onSelect: (id: number) => void
  onProject: (project: string) => void
  onTag: (tag: string) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">时间回溯</p>
          <h2>全局时间线</h2>
        </div>
        <div className="segmented">
          {(['day', 'week', 'month'] as const).map((mode) => (
            <button className={grain === mode ? 'active' : ''} type="button" key={mode} onClick={() => onGrain(mode)}>
              {mode === 'day' ? '按天' : mode === 'week' ? '按周' : '按月'}
            </button>
          ))}
        </div>
      </header>
      {timeline.length ? (
        <div className="timeline-list">
          {timeline.map((item) => (
            <section className="timeline-item" key={item.period}>
              <header>
                <div>
                  <strong>{item.period}</strong>
                  <small>{item.conversation_count} 场对话 / {item.todo_count} 个待办 / {item.knowledge_count} 条知识 / {item.decision_count} 个决策</small>
                </div>
                <div className="mini-tags">
                  {item.platforms.map((platform) => (
                    <span key={platform}>{platform}</span>
                  ))}
                </div>
              </header>
              <div className="timeline-meta">
                {item.projects.map((project) => (
                  <button type="button" key={project} onClick={() => onProject(project)}>
                    {project}
                  </button>
                ))}
                {item.top_tags.map((tag) => (
                  <button type="button" key={tag} onClick={() => onTag(tag)}>
                    {tag}
                  </button>
                ))}
              </div>
              <div className="timeline-conversations">
                {item.conversations.map((conversation) => (
                  <button type="button" key={conversation.id} onClick={() => onSelect(conversation.id)}>
                    <span>{conversation.platform}</span>
                    <strong>{conversation.title}</strong>
                    <small>{conversation.summary || conversation.project || conversation.analysis_status}</small>
                  </button>
                ))}
              </div>
            </section>
          ))}
        </div>
      ) : (
        <EmptyState title="还没有时间线" body="导入对话后会按时间聚合；完成分析后会显示待办、知识和决策数量。" />
      )}
    </section>
  )
}

function EnhancedSearchView({
  results,
  semanticResults,
  embeddingStatus,
  enhancedQuery,
  semanticQuery,
  rebuildingIndex,
  platformNames,
  tags,
  projects,
  platformFilter,
  tagFilter,
  projectFilter,
  onQuery,
  onSemanticQuery,
  onPlatform,
  onTag,
  onProject,
  onSearch,
  onSemanticSearch,
  onRebuildIndex,
  onSelect,
}: {
  results: EnhancedSearchResult[]
  semanticResults: SemanticSearchResult[]
  embeddingStatus: EmbeddingIndexStatus | null
  enhancedQuery: string
  semanticQuery: string
  rebuildingIndex: boolean
  platformNames: string[]
  tags: TagStat[]
  projects: ProjectSummary[]
  platformFilter: string
  tagFilter: string
  projectFilter: string
  onQuery: (value: string) => void
  onSemanticQuery: (value: string) => void
  onPlatform: (value: string) => void
  onTag: (value: string) => void
  onProject: (value: string) => void
  onSearch: () => void
  onSemanticSearch: () => void
  onRebuildIndex: (force: boolean) => void
  onSelect: (id: number) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">全文搜索增强</p>
          <h2>增强搜索</h2>
        </div>
        <button className="primary" type="button" disabled={!enhancedQuery.trim()} onClick={onSearch}>
          搜索
        </button>
      </header>
      <div className="semantic-status">
        <div>
          <strong>{embeddingStatus?.indexed_conversations ?? 0} / {embeddingStatus?.total_conversations ?? 0}</strong>
          <span>语义索引</span>
        </div>
        <div>
          <strong>{embeddingStatus?.provider ?? 'local_hashing'}</strong>
          <span>Provider</span>
        </div>
        <div>
          <strong>{embeddingStatus?.pending_conversations ?? 0}</strong>
          <span>待索引</span>
        </div>
        <div>
          <strong>{embeddingStatus?.model_name ?? 'local-hashing-v1'}</strong>
          <span>模型</span>
        </div>
        <div>
          <strong>{formatDate(embeddingStatus?.latest_indexed_at)}</strong>
          <span>最近索引</span>
        </div>
        <button className="secondary" type="button" disabled={rebuildingIndex} onClick={() => onRebuildIndex(false)}>
          {rebuildingIndex ? '重建中' : '重建索引'}
        </button>
      </div>
      <div className="filters">
        <input value={enhancedQuery} onChange={(event) => onQuery(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && onSearch()} placeholder="搜索标题、原文、摘要、标签、项目、待办、知识" />
        <select value={platformFilter} onChange={(event) => onPlatform(event.target.value)}>
          <option value="">全部平台</option>
          {platformNames.map((platform) => (
            <option key={platform} value={platform}>
              {platform}
            </option>
          ))}
        </select>
        <select value={tagFilter} onChange={(event) => onTag(event.target.value)}>
          <option value="">全部标签</option>
          {tags.map((tag) => (
            <option key={tag.tag} value={tag.tag}>
              {tag.tag}
            </option>
          ))}
        </select>
        <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
          <option value="">全部项目</option>
          {projects.map((project) => (
            <option key={project.name} value={project.name}>
              {project.name}
            </option>
          ))}
        </select>
      </div>
      <div className="filters semantic-query">
        <input value={semanticQuery} onChange={(event) => onSemanticQuery(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && onSemanticSearch()} placeholder="语义搜索：例如“之前哪里讨论过可追踪分析结果？”" />
        <button className="primary" type="button" disabled={!semanticQuery.trim()} onClick={onSemanticSearch}>
          语义搜索
        </button>
      </div>
      <div className="two-column">
        <Panel title="关键词增强结果">
          {results.length ? (
            <SearchResultList results={results} query={enhancedQuery} onSelect={onSelect} />
          ) : enhancedQuery.trim() ? (
            <EmptyState title="没有关键词结果" body="换一个关键词，或清空平台、标签和项目筛选后再搜索。" />
          ) : (
            <EmptyState title="输入关键词开始搜索" body="会检索标题、原始对话、清洗文本、AI 摘要、标签、项目、待办和知识沉淀。" />
          )}
        </Panel>
        <Panel title="语义搜索结果">
          {semanticResults.length ? (
            <SemanticResultList results={semanticResults} query={semanticQuery} onSelect={onSelect} />
          ) : semanticQuery.trim() ? (
            <EmptyState title="没有语义结果" body="先确认索引已重建，或换一个更接近原对话内容的自然语言问题。" />
          ) : (
            <EmptyState title="输入问题开始语义搜索" body="先重建本地索引，再输入自然语言问题；结果会按本地向量相似度排序。" />
          )}
        </Panel>
      </div>
    </section>
  )
}

function SearchResultList({ results, query, onSelect }: { results: EnhancedSearchResult[]; query: string; onSelect: (id: number) => void }) {
  return (
    <div className="search-results">
      {results.map((item) => (
        <article className="search-row" key={`${item.conversation_id}-${item.match_type}`}>
          <button type="button" className="asset-main" onClick={() => onSelect(item.conversation_id)}>
            <div className="job-main">
              <span className="status-pill">{searchMatchName(item.match_type)}</span>
              <small>score {item.score}</small>
            </div>
            <strong>{highlight(item.title, query)}</strong>
            <p>{highlight(item.snippet, query)}</p>
            <small>{item.platform} / {item.project || '未归档'} / {formatDate(item.updated_at ?? item.created_at)}</small>
          </button>
          <div className="tags">
            {item.tags.slice(0, 5).map((tag) => (
              <span key={tag}>{tag}</span>
            ))}
          </div>
        </article>
      ))}
    </div>
  )
}

function SemanticResultList({ results, query, onSelect }: { results: SemanticSearchResult[]; query: string; onSelect: (id: number) => void }) {
  return (
    <div className="search-results">
      {results.map((item) => (
        <article className="search-row" key={`${item.conversation_id}-${item.score}`}>
          <button type="button" className="asset-main" onClick={() => onSelect(item.conversation_id)}>
            <div className="job-main">
              <span className="status-pill">语义 {Math.round(item.score * 100)}%</span>
              <small>{item.analysis_status}</small>
            </div>
            <strong>{item.title}</strong>
            <p>{highlight(item.snippet, query)}</p>
            <small>{item.platform} / {item.project || '未归档'} / {formatDate(item.updated_at ?? item.created_at)}</small>
          </button>
          <div className="tags">
            {item.tags.slice(0, 5).map((tag) => (
              <span key={tag}>{tag}</span>
            ))}
          </div>
        </article>
      ))}
    </div>
  )
}

function SettingsView({
  appSettings,
  backupInfo,
  dataQuality,
  tagRules,
  projectRules,
  ruleApplyResult,
  debugSnapshot,
  llm,
  embedding,
  restoringBackup,
  repairingDataQuality,
  savingRules,
  applyingRules,
  savingPreferences,
  exportingBackup,
  validatingConfig,
  onRefreshDebug,
  onRefreshDataQuality,
  onRepairMojibake,
  onSaveRules,
  onApplyRules,
  onSavePreferences,
  onExportBackup,
  onValidateConfig,
  onSaveLLM,
  onSaveEmbedding,
  onRestore,
}: {
  appSettings: AppSettings | null
  backupInfo: BackupInfo | null
  dataQuality: DataQualityReport | null
  tagRules: TagRule[]
  projectRules: ProjectRule[]
  ruleApplyResult: RuleApplyResponse | null
  debugSnapshot: DebugSnapshot | null
  llm: LLMSettings | null
  embedding: EmbeddingSettings | null
  restoringBackup: boolean
  repairingDataQuality: 'preview' | 'apply' | null
  savingRules: boolean
  applyingRules: boolean
  savingPreferences: boolean
  exportingBackup: boolean
  validatingConfig: 'llm' | 'embedding' | null
  onRefreshDebug: () => void
  onRefreshDataQuality: () => void
  onRepairMojibake: (dryRun: boolean) => void
  onSaveRules: (tagRules: TagRule[], projectRules: ProjectRule[]) => void
  onApplyRules: (overwriteTags: boolean, overwriteProject: boolean) => void
  onSavePreferences: (value: AppPreferences) => void
  onExportBackup: () => void
  onValidateConfig: (kind: 'llm' | 'embedding') => void
  onSaveLLM: (value: Partial<LLMSettings>) => void
  onSaveEmbedding: (value: Partial<EmbeddingSettings>) => void
  onRestore: (file: File) => void
}) {
  const [provider, setProvider] = useState('openai_compatible')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [temperature, setTemperature] = useState(0.2)
  const [maxOutputTokens, setMaxOutputTokens] = useState(1200)
  const [timeoutSeconds, setTimeoutSeconds] = useState(60)
  const [embeddingProvider, setEmbeddingProvider] = useState('local_hashing')
  const [embeddingBaseUrl, setEmbeddingBaseUrl] = useState('')
  const [embeddingModel, setEmbeddingModel] = useState('local-hashing-v1')
  const [embeddingApiKey, setEmbeddingApiKey] = useState('')
  const [embeddingTimeoutSeconds, setEmbeddingTimeoutSeconds] = useState(60)
  const [embeddingDimensions, setEmbeddingDimensions] = useState(0)
  const [tagRuleDrafts, setTagRuleDrafts] = useState<TagRule[]>([])
  const [projectRuleDrafts, setProjectRuleDrafts] = useState<ProjectRule[]>([])
  const [overwriteTags, setOverwriteTags] = useState(false)
  const [overwriteProject, setOverwriteProject] = useState(false)
  const [analysisConcurrency, setAnalysisConcurrency] = useState(1)
  const [privacyLocalFirst, setPrivacyLocalFirst] = useState(true)
  const [backupReminderEnabled, setBackupReminderEnabled] = useState(true)

  useEffect(() => {
    if (!llm) return
    setProvider(llm.provider || 'openai_compatible')
    setBaseUrl(llm.base_url || '')
    setModel(llm.model || '')
    setTemperature(llm.temperature ?? 0.2)
    setMaxOutputTokens(llm.max_output_tokens ?? 1200)
    setTimeoutSeconds(llm.timeout_seconds ?? 60)
  }, [llm])

  useEffect(() => {
    if (!embedding) return
    setEmbeddingProvider(embedding.provider || 'local_hashing')
    setEmbeddingBaseUrl(embedding.base_url || '')
    setEmbeddingModel(embedding.model || 'local-hashing-v1')
    setEmbeddingTimeoutSeconds(embedding.timeout_seconds ?? 60)
    setEmbeddingDimensions(embedding.dimensions ?? 0)
  }, [embedding])

  useEffect(() => {
    setTagRuleDrafts(tagRules)
  }, [tagRules])

  useEffect(() => {
    setProjectRuleDrafts(projectRules)
  }, [projectRules])

  useEffect(() => {
    if (!appSettings) return
    setAnalysisConcurrency(appSettings.analysis_concurrency ?? 1)
    setPrivacyLocalFirst(appSettings.privacy_local_first ?? true)
    setBackupReminderEnabled(appSettings.backup_reminder_enabled ?? true)
  }, [appSettings])

  function save() {
    onSaveLLM({
      provider,
      base_url: baseUrl.trim(),
      model: model.trim(),
      api_key: apiKey.trim() || undefined,
      temperature,
      max_output_tokens: maxOutputTokens,
      timeout_seconds: timeoutSeconds,
    })
    setApiKey('')
  }

  function saveEmbedding() {
    onSaveEmbedding({
      provider: embeddingProvider,
      base_url: embeddingBaseUrl.trim(),
      model: embeddingProvider === 'local_hashing' ? 'local-hashing-v1' : embeddingModel.trim(),
      api_key: embeddingApiKey.trim() || undefined,
      timeout_seconds: embeddingTimeoutSeconds,
      dimensions: embeddingDimensions,
    })
    setEmbeddingApiKey('')
  }

  function saveRuleDrafts() {
    const nextTagRules = tagRuleDrafts
      .map((rule) => ({ tag: rule.tag.trim(), keywords: cleanKeywordList(rule.keywords) }))
      .filter((rule) => rule.tag)
    const nextProjectRules = projectRuleDrafts
      .map((rule) => ({ project: rule.project.trim(), keywords: cleanKeywordList(rule.keywords) }))
      .filter((rule) => rule.project)
    onSaveRules(nextTagRules, nextProjectRules)
  }

  function savePreferences() {
    onSavePreferences({
      analysis_concurrency: Math.max(1, Math.min(Number(analysisConcurrency) || 1, 10)),
      privacy_local_first: privacyLocalFirst,
      backup_reminder_enabled: backupReminderEnabled,
    })
  }

  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">本地配置</p>
          <h2>设置与备份</h2>
        </div>
        <button className="primary" type="button" disabled={exportingBackup} onClick={onExportBackup}>
          {exportingBackup ? '导出中...' : '导出备份'}
        </button>
      </header>
      <div className="two-column">
        <Panel title="数据与备份">
          <div className="settings-readout">
            <span>数据库：{appSettings?.database_path ?? backupInfo?.database_path ?? '未知'}</span>
            <span>状态：{backupInfo?.database_exists ? '已创建' : '未创建'}</span>
            <span>大小：{formatBytes(backupInfo?.database_size_bytes ?? 0)}</span>
            <span>最近备份：{backupInfo?.latest_backup_at ? formatDate(backupInfo.latest_backup_at) : '暂无记录'}</span>
            <span>隐私：{appSettings?.privacy_local_first ? '本地优先' : '未配置'}</span>
          </div>
          <label className="upload">
            <input
              type="file"
              accept=".zip,application/zip"
              disabled={restoringBackup}
              onChange={(event) => {
                const file = event.target.files?.[0]
                if (file) onRestore(file)
                event.currentTarget.value = ''
              }}
            />
            <span>{restoringBackup ? '恢复中...' : '选择备份 ZIP 恢复'}</span>
            <small>恢复会用备份里的 conversations.sqlite3 覆盖当前本地数据库。</small>
          </label>
          <div className="export-links">
            <a className="secondary" href={`${API_BASE}/exports/todos/markdown`} target="_blank" rel="noreferrer">
              导出待办 Markdown
            </a>
            <a className="secondary" href={`${API_BASE}/exports/knowledge/markdown`} target="_blank" rel="noreferrer">
              导出知识 Markdown
            </a>
          </div>
        </Panel>
        <Panel
          title="应用偏好"
          action={
            <button className="primary compact-button" type="button" disabled={savingPreferences} onClick={savePreferences}>
              {savingPreferences ? '保存中...' : '保存偏好'}
            </button>
          }
        >
          <div className="settings-form">
            <label>
              <span>分析并发数量</span>
              <input
                value={analysisConcurrency}
                min="1"
                max="10"
                step="1"
                type="number"
                onChange={(event) => setAnalysisConcurrency(Number(event.target.value))}
              />
            </label>
            <div className="toggle-list">
              <label>
                <input type="checkbox" checked={privacyLocalFirst} onChange={(event) => setPrivacyLocalFirst(event.target.checked)} />
                <span>隐私本地优先</span>
              </label>
              <label>
                <input type="checkbox" checked={backupReminderEnabled} onChange={(event) => setBackupReminderEnabled(event.target.checked)} />
                <span>显示备份提醒</span>
              </label>
            </div>
            <div className="settings-readout">
              <span>后台分析默认批量：{analysisConcurrency}</span>
              <span>远程 API：{privacyLocalFirst ? '仅在手动配置模型后使用' : '允许按配置调用'}</span>
              <span>备份提示：{backupReminderEnabled ? '开启' : '关闭'}</span>
            </div>
          </div>
        </Panel>
        <Panel
          title="数据质量"
          action={
            <div className="panel-actions">
              <button className="secondary compact-button" type="button" onClick={onRefreshDataQuality}>
                扫描
              </button>
              <button
                className="secondary compact-button"
                type="button"
                disabled={repairingDataQuality !== null}
                onClick={() => onRepairMojibake(true)}
              >
                {repairingDataQuality === 'preview' ? '预览中...' : '预览修复'}
              </button>
              <button
                className="primary compact-button"
                type="button"
                disabled={repairingDataQuality !== null || !dataQuality?.affected_conversations}
                onClick={() => onRepairMojibake(false)}
              >
                {repairingDataQuality === 'apply' ? '应用中...' : '应用修复'}
              </button>
            </div>
          }
        >
          {dataQuality ? (
            <>
              <div className="settings-readout">
                <span>已扫描：{dataQuality.scanned_conversations}</span>
                <span>受影响会话：{dataQuality.affected_conversations}</span>
                <span>候选字段：{dataQuality.affected_fields}</span>
              </div>
              {dataQuality.samples.length ? (
                <div className="quality-samples">
                  {dataQuality.samples.slice(0, 6).map((sample) => (
                    <article key={`${sample.conversation_id}-${sample.field}-${sample.before}`}>
                      <header>
                        <span>#{sample.conversation_id}</span>
                        <strong>{sample.field}</strong>
                      </header>
                      <p>{sample.before}</p>
                      <p>{sample.after}</p>
                    </article>
                  ))}
                </div>
              ) : (
                <p className="muted">标题、摘要和标签没有发现可自动修复的旧乱码。</p>
              )}
            </>
          ) : (
            <EmptyState title="还没有扫描结果" body="点击扫描会检查标题、摘要和标签中的旧编码乱码。" />
          )}
        </Panel>
        <Panel
          title="规则管理"
          action={
            <div className="panel-actions">
              <button className="secondary compact-button" type="button" onClick={() => onApplyRules(overwriteTags, overwriteProject)} disabled={applyingRules}>
                {applyingRules ? '应用中...' : '应用到已有对话'}
              </button>
              <button className="primary compact-button" type="button" onClick={saveRuleDrafts} disabled={savingRules}>
                {savingRules ? '保存中...' : '保存规则'}
              </button>
            </div>
          }
        >
          <div className="rule-toolbar">
            <label>
              <input type="checkbox" checked={overwriteTags} onChange={(event) => setOverwriteTags(event.target.checked)} />
              <span>覆盖已有标签</span>
            </label>
            <label>
              <input type="checkbox" checked={overwriteProject} onChange={(event) => setOverwriteProject(event.target.checked)} />
              <span>覆盖已有项目</span>
            </label>
          </div>
          {ruleApplyResult ? (
            <div className="settings-readout">
              <span>扫描：{ruleApplyResult.scanned_conversations}</span>
              <span>更新会话：{ruleApplyResult.updated_conversations}</span>
              <span>标签更新：{ruleApplyResult.updated_tags}</span>
              <span>项目更新：{ruleApplyResult.updated_projects}</span>
            </div>
          ) : null}
          <div className="rules-grid">
            <section className="rule-editor">
              <header>
                <strong>标签规则</strong>
                <button
                  className="secondary compact-button"
                  type="button"
                  onClick={() => setTagRuleDrafts((current) => [...current, { tag: '', keywords: [] }])}
                >
                  新增
                </button>
              </header>
              {tagRuleDrafts.map((rule, index) => (
                <article key={`tag-rule-${index}`}>
                  <input
                    value={rule.tag}
                    onChange={(event) =>
                      setTagRuleDrafts((current) => current.map((item, itemIndex) => (itemIndex === index ? { ...item, tag: event.target.value } : item)))
                    }
                    placeholder="标签名"
                  />
                  <textarea
                    value={keywordsToText(rule.keywords)}
                    onChange={(event) =>
                      setTagRuleDrafts((current) =>
                        current.map((item, itemIndex) => (itemIndex === index ? { ...item, keywords: textToKeywords(event.target.value) } : item)),
                      )
                    }
                    placeholder="关键词，用逗号或换行分隔"
                  />
                  <button className="secondary compact-button" type="button" onClick={() => setTagRuleDrafts((current) => current.filter((_item, itemIndex) => itemIndex !== index))}>
                    删除
                  </button>
                </article>
              ))}
            </section>
            <section className="rule-editor">
              <header>
                <strong>项目规则</strong>
                <button
                  className="secondary compact-button"
                  type="button"
                  onClick={() => setProjectRuleDrafts((current) => [...current, { project: '', keywords: [] }])}
                >
                  新增
                </button>
              </header>
              {projectRuleDrafts.length ? (
                projectRuleDrafts.map((rule, index) => (
                  <article key={`project-rule-${index}`}>
                    <input
                      value={rule.project}
                      onChange={(event) =>
                        setProjectRuleDrafts((current) =>
                          current.map((item, itemIndex) => (itemIndex === index ? { ...item, project: event.target.value } : item)),
                        )
                      }
                      placeholder="项目名"
                    />
                    <textarea
                      value={keywordsToText(rule.keywords)}
                      onChange={(event) =>
                        setProjectRuleDrafts((current) =>
                          current.map((item, itemIndex) => (itemIndex === index ? { ...item, keywords: textToKeywords(event.target.value) } : item)),
                        )
                      }
                      placeholder="关键词，用逗号或换行分隔"
                    />
                    <button
                      className="secondary compact-button"
                      type="button"
                      onClick={() => setProjectRuleDrafts((current) => current.filter((_item, itemIndex) => itemIndex !== index))}
                    >
                      删除
                    </button>
                  </article>
                ))
              ) : (
                <p className="muted">还没有项目规则。新增后，新导入和批量应用都会按关键词归档项目。</p>
              )}
            </section>
          </div>
        </Panel>
        <Panel title="LLM Provider">
          <form
            className="settings-form"
            onSubmit={(event) => {
              event.preventDefault()
              save()
            }}
          >
            <label>
              <span>Provider</span>
              <select value={provider} onChange={(event) => setProvider(event.target.value)}>
                <option value="openai_compatible">OpenAI Compatible</option>
              </select>
            </label>
            <label>
              <span>Base URL</span>
              <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" />
            </label>
            <label>
              <span>Model</span>
              <input value={model} onChange={(event) => setModel(event.target.value)} placeholder="gpt-4.1-mini / deepseek-chat" />
            </label>
            <label>
              <span>API Key</span>
              <input value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder={llm?.api_key_configured ? '已保存，留空保留' : '未配置'} type="password" />
            </label>
            <div className="settings-row">
              <label>
                <span>温度</span>
                <input value={temperature} min="0" max="2" step="0.1" type="number" onChange={(event) => setTemperature(Number(event.target.value))} />
              </label>
              <label>
                <span>输出上限</span>
                <input value={maxOutputTokens} min="256" step="128" type="number" onChange={(event) => setMaxOutputTokens(Number(event.target.value))} />
              </label>
              <label>
                <span>超时秒数</span>
                <input value={timeoutSeconds} min="5" step="5" type="number" onChange={(event) => setTimeoutSeconds(Number(event.target.value))} />
              </label>
            </div>
            <div className="settings-actions">
              <button className="secondary" type="button" disabled={validatingConfig === 'llm'} onClick={() => onValidateConfig('llm')}>
                {validatingConfig === 'llm' ? '校验中...' : '校验配置'}
              </button>
              <button className="primary" type="submit">
                保存设置
              </button>
            </div>
          </form>
        </Panel>
        <Panel title="Embedding Provider">
          <form
            className="settings-form"
            onSubmit={(event) => {
              event.preventDefault()
              saveEmbedding()
            }}
          >
            <label>
              <span>Provider</span>
              <select value={embeddingProvider} onChange={(event) => setEmbeddingProvider(event.target.value)}>
                <option value="local_hashing">Local Hashing</option>
                <option value="openai_compatible">OpenAI Compatible</option>
              </select>
            </label>
            <label>
              <span>Base URL</span>
              <input
                value={embeddingBaseUrl}
                disabled={embeddingProvider === 'local_hashing'}
                onChange={(event) => setEmbeddingBaseUrl(event.target.value)}
                placeholder="https://api.example.com/v1"
              />
            </label>
            <label>
              <span>Model</span>
              <input
                value={embeddingModel}
                disabled={embeddingProvider === 'local_hashing'}
                onChange={(event) => setEmbeddingModel(event.target.value)}
                placeholder="text-embedding-3-small / bge-m3"
              />
            </label>
            <label>
              <span>API Key</span>
              <input
                value={embeddingApiKey}
                disabled={embeddingProvider === 'local_hashing'}
                onChange={(event) => setEmbeddingApiKey(event.target.value)}
                placeholder={embedding?.api_key_configured ? '已保存，留空保留' : '未配置'}
                type="password"
              />
            </label>
            <div className="settings-row">
              <label>
                <span>维度</span>
                <input
                  value={embeddingDimensions}
                  disabled={embeddingProvider === 'local_hashing'}
                  min="0"
                  step="1"
                  type="number"
                  onChange={(event) => setEmbeddingDimensions(Number(event.target.value))}
                />
              </label>
              <label>
                <span>超时秒数</span>
                <input
                  value={embeddingTimeoutSeconds}
                  disabled={embeddingProvider === 'local_hashing'}
                  min="5"
                  step="5"
                  type="number"
                  onChange={(event) => setEmbeddingTimeoutSeconds(Number(event.target.value))}
                />
              </label>
            </div>
            <div className="settings-readout">
              <span>当前：{embedding?.provider ?? appSettings?.embedding_provider ?? 'local_hashing'}</span>
              <span>模型：{embedding?.model ?? appSettings?.embedding_model ?? 'local-hashing-v1'}</span>
              <span>密钥：{embedding?.api_key_configured ? '已保存' : embeddingProvider === 'local_hashing' ? '本地无需密钥' : '未配置'}</span>
            </div>
            <div className="settings-actions">
              <button className="secondary" type="button" disabled={validatingConfig === 'embedding'} onClick={() => onValidateConfig('embedding')}>
                {validatingConfig === 'embedding' ? '校验中...' : '校验配置'}
              </button>
              <button className="primary" type="submit">
                保存 Embedding 设置
              </button>
            </div>
          </form>
        </Panel>
      </div>
      <Panel
        title="调试信息"
        action={
          <div className="panel-actions">
            <button className="secondary compact-button" type="button" onClick={onRefreshDebug}>
              刷新
            </button>
            <button className="secondary compact-button" type="button" onClick={() => copyDebugSnapshot(debugSnapshot)}>
              复制
            </button>
          </div>
        }
      >
        {debugSnapshot ? (
          <>
            <div className="settings-readout">
              <span>生成时间：{formatDate(debugSnapshot.generated_at)}</span>
              <span>数据库：{debugSnapshot.database_path}</span>
              <span>
                语义索引：{debugSnapshot.embedding_index.indexed_conversations} / {debugSnapshot.embedding_index.total_conversations}
              </span>
              <span>最近错误：{debugSnapshot.errors.length}</span>
            </div>
            {debugSnapshot.errors.length ? (
              <DebugLogList title="最近错误" entries={debugSnapshot.errors} />
            ) : (
              <p className="muted">最近没有导入或分析失败记录。</p>
            )}
            <div className="three-column debug-columns">
              <DebugLogList title="导入日志" entries={debugSnapshot.import_tasks} />
              <DebugLogList title="分析日志" entries={debugSnapshot.analysis_jobs} />
              <DebugLogList title="LLM 调用" entries={debugSnapshot.llm_calls} />
            </div>
          </>
        ) : (
          <EmptyState title="调试信息未加载" body="点击刷新后会读取最近导入、分析、LLM 调用、错误和语义索引状态。" />
        )}
      </Panel>
    </section>
  )
}

function DebugLogList({ title, entries }: { title: string; entries: DebugLogEntry[] }) {
  return (
    <section className="debug-log">
      <header>
        <strong>{title}</strong>
        <span>{entries.length}</span>
      </header>
      {entries.length ? (
        entries.slice(0, 8).map((entry, index) => (
          <article key={`${entry.category}-${entry.updated_at}-${index}`}>
            <span className={`status-pill status-${entry.status}`}>{entry.status}</span>
            <p>{entry.message}</p>
            <small>{formatDate(entry.updated_at ?? entry.created_at)}</small>
          </article>
        ))
      ) : (
        <p className="muted">暂无记录</p>
      )}
    </section>
  )
}

function ReportsView({
  reports,
  generatingReport,
  onGenerate,
  onSelectConversation,
}: {
  reports: ReviewReport[]
  generatingReport: 'daily' | 'weekly' | 'monthly' | null
  onGenerate: (reportType: 'daily' | 'weekly' | 'monthly') => void
  onSelectConversation: (id: number) => void
}) {
  const latest = reports[0]
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">周期复盘</p>
          <h2>复盘报告</h2>
        </div>
        <div className="report-actions">
          {(['daily', 'weekly', 'monthly'] as const).map((type) => (
            <button className="primary" type="button" key={type} disabled={generatingReport !== null} onClick={() => onGenerate(type)}>
              {generatingReport === type ? '生成中' : reportTypeName(type)}
            </button>
          ))}
        </div>
      </header>
      {reports.length ? (
        <div className="reports-layout">
          <div className="report-list">
            {reports.map((report) => (
              <article className="report-row" key={report.id}>
                <header>
                  <div>
                    <span className="status-pill">{reportTypeName(report.report_type)}</span>
                    <strong>{report.title}</strong>
                  </div>
                  <a className="secondary compact-button" href={`${API_BASE}/reports/${report.id}/markdown`} target="_blank" rel="noreferrer">
                    Markdown
                  </a>
                </header>
                <small>{report.period_start} 至 {report.period_end} / 来源 {report.source_conversation_ids.length} 场 / 更新 {formatDate(report.updated_at)}</small>
                <div className="mini-tags">
                  {report.source_conversation_ids.slice(0, 8).map((id) => (
                    <button type="button" key={id} onClick={() => onSelectConversation(id)}>
                      #{id}
                    </button>
                  ))}
                </div>
              </article>
            ))}
          </div>
          <article className="report-preview">
            <header>
              <strong>{latest.title}</strong>
              <a className="secondary compact-button" href={`${API_BASE}/reports/${latest.id}/markdown`} target="_blank" rel="noreferrer">
                导出
              </a>
            </header>
            <pre>{latest.markdown}</pre>
          </article>
        </div>
      ) : (
        <EmptyState title="还没有复盘报告" body="点击今日、本周或月度生成按钮，系统会基于已导入和已分析对话生成 Markdown 报告。" />
      )}
    </section>
  )
}

function AnalysisView({
  jobs,
  queue,
  worker,
  prompts,
  llm,
  visibleCount,
  runningJobId,
  runningBatch,
  queueAction,
  workerAction,
  onQueue,
  onRun,
  onRunBatch,
  onQueueAction,
  onWorkerAction,
  onSaveLLM,
}: {
  jobs: AnalysisJob[]
  queue: AnalysisQueueSummary | null
  worker: AnalysisWorkerStatus | null
  prompts: PromptVersion[]
  llm: LLMSettings | null
  visibleCount: number
  runningJobId: number | null
  runningBatch: boolean
  queueAction: string | null
  workerAction: 'start' | 'stop' | null
  onQueue: () => void
  onRun: (jobId: number) => void
  onRunBatch: (limit: number) => void
  onQueueAction: (action: string) => void
  onWorkerAction: (action: 'start' | 'stop', payload?: { batch_size?: number; interval_seconds?: number }) => void
  onSaveLLM: (value: Partial<LLMSettings>) => void
}) {
  const counts = countBy(jobs.map((job) => job.status))
  const queueCounts = queue ?? {
    pending: counts.pending ?? 0,
    analyzing: counts.analyzing ?? 0,
    completed: counts.completed ?? 0,
    failed: counts.failed ?? 0,
    skipped: counts.skipped ?? 0,
    paused: counts.paused ?? 0,
    total: jobs.length,
  }
  const [batchLimit, setBatchLimit] = useState(5)
  const [workerBatchSize, setWorkerBatchSize] = useState(worker?.batch_size ?? 1)
  const [workerInterval, setWorkerInterval] = useState(worker?.interval_seconds ?? 2)
  const [provider, setProvider] = useState('openai_compatible')
  const [baseUrl, setBaseUrl] = useState('')
  const [model, setModel] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [temperature, setTemperature] = useState(0.2)
  const [maxOutputTokens, setMaxOutputTokens] = useState(1200)
  const [timeoutSeconds, setTimeoutSeconds] = useState(60)

  useEffect(() => {
    if (!llm) return
    setProvider(llm.provider || 'openai_compatible')
    setBaseUrl(llm.base_url || '')
    setModel(llm.model || '')
    setTemperature(llm.temperature ?? 0.2)
    setMaxOutputTokens(llm.max_output_tokens ?? 1200)
    setTimeoutSeconds(llm.timeout_seconds ?? 60)
  }, [llm])

  useEffect(() => {
    if (!worker) return
    setWorkerBatchSize(worker.batch_size || 1)
    setWorkerInterval(worker.interval_seconds || 2)
  }, [worker?.batch_size, worker?.interval_seconds])

  function submitSettings() {
    onSaveLLM({
      provider,
      base_url: baseUrl.trim(),
      model: model.trim(),
      api_key: apiKey.trim() || undefined,
      temperature,
      max_output_tokens: maxOutputTokens,
      timeout_seconds: timeoutSeconds,
    })
    setApiKey('')
  }

  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">大模型分析</p>
          <h2>分析队列</h2>
        </div>
        <button className="primary" type="button" disabled={!visibleCount} onClick={onQueue}>
          将已加载对话加入队列
        </button>
      </header>
      <div className="stats-grid compact">
        {(['pending', 'analyzing', 'completed', 'failed', 'paused', 'skipped'] as const).map((status) => (
          <div className="stat-card" key={status}>
            <span>{status}</span>
            <strong>{queueCounts[status] ?? 0}</strong>
          </div>
        ))}
      </div>
      <div className="two-column">
        <Panel
          title="队列"
          action={
            <div className="panel-actions queue-actions">
              <input
                className="compact-number"
                type="number"
                min="1"
                max="50"
                value={batchLimit}
                onChange={(event) => setBatchLimit(Number(event.target.value))}
              />
              <button className="secondary compact-button" type="button" disabled={runningBatch || !queueCounts.pending} onClick={() => onRunBatch(batchLimit)}>
                {runningBatch ? '批量执行中' : '批量执行'}
              </button>
              <button className="secondary compact-button" type="button" disabled={queueAction !== null || !queueCounts.pending} onClick={() => onQueueAction('pause_pending')}>
                {queueAction === 'pause_pending' ? '暂停中' : '暂停待处理'}
              </button>
              <button className="secondary compact-button" type="button" disabled={queueAction !== null || !queueCounts.paused} onClick={() => onQueueAction('resume_paused')}>
                {queueAction === 'resume_paused' ? '恢复中' : '恢复暂停'}
              </button>
              <button className="secondary compact-button" type="button" disabled={queueAction !== null || !queueCounts.failed} onClick={() => onQueueAction('retry_failed')}>
                {queueAction === 'retry_failed' ? '重试中' : '重试失败'}
              </button>
            </div>
          }
        >
          <div className="queue-progress">
            <span>总任务 {queueCounts.total}</span>
            <span>待处理 {queueCounts.pending}</span>
            <span>暂停 {queueCounts.paused}</span>
            <span>失败 {queueCounts.failed}</span>
          </div>
          <div className="job-list">
            {jobs.length ? (
              jobs.map((job) => (
                <article className="job-row" key={job.id}>
                  <div className="job-main">
                    <span className={`status-pill status-${job.status}`}>{job.status}</span>
                    <button className="secondary compact-button" type="button" disabled={runningJobId !== null || runningBatch || job.status === 'paused'} onClick={() => onRun(job.id)}>
                      {runningJobId === job.id ? '执行中' : job.status === 'failed' ? '重试' : job.status === 'completed' ? '重新分析' : '执行'}
                    </button>
                  </div>
                  <strong>{job.title}</strong>
                  <small>{job.platform} / {job.prompt_version} / {job.model_name || model || '未配置模型'} / {formatDate(job.updated_at)}</small>
                  {job.error_message && <p>{job.error_message}</p>}
                </article>
              ))
            ) : (
              <p className="muted">还没有分析任务。先在对话列表中筛选并加载一批对话，再加入队列。</p>
            )}
          </div>
        </Panel>
        <Panel title="后台分析">
          <div className="worker-grid">
            <div className="settings-readout">
              <span>状态：{worker?.running ? '运行中' : '已停止'}</span>
              <span>已处理：{worker?.processed_jobs ?? 0}</span>
              <span>失败：{worker?.failed_jobs ?? 0}</span>
              <span>最近运行：{formatDate(worker?.last_run_at)}</span>
            </div>
            {worker?.last_error && <p className="muted">{worker.last_error}</p>}
            <div className="settings-row">
              <label>
                <span>批大小</span>
                <input type="number" min="1" max="10" value={workerBatchSize} onChange={(event) => setWorkerBatchSize(Number(event.target.value))} />
              </label>
              <label>
                <span>间隔秒</span>
                <input type="number" min="0.5" max="30" step="0.5" value={workerInterval} onChange={(event) => setWorkerInterval(Number(event.target.value))} />
              </label>
            </div>
            <div className="panel-actions">
              <button
                className="primary compact-button"
                type="button"
                disabled={workerAction !== null || worker?.running}
                onClick={() => onWorkerAction('start', { batch_size: workerBatchSize, interval_seconds: workerInterval })}
              >
                {workerAction === 'start' ? '启动中' : '启动后台'}
              </button>
              <button
                className="secondary compact-button"
                type="button"
                disabled={workerAction !== null || !worker?.running}
                onClick={() => onWorkerAction('stop')}
              >
                {workerAction === 'stop' ? '停止中' : '停止后台'}
              </button>
            </div>
          </div>
        </Panel>
        <Panel title="Provider 与 Prompt">
          <div className="settings-form">
            <label>
              <span>Provider</span>
              <select value={provider} onChange={(event) => setProvider(event.target.value)}>
                <option value="openai_compatible">OpenAI Compatible</option>
              </select>
            </label>
            <label>
              <span>Base URL</span>
              <input value={baseUrl} onChange={(event) => setBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" />
            </label>
            <label>
              <span>Model</span>
              <input value={model} onChange={(event) => setModel(event.target.value)} placeholder="gpt-4.1-mini / deepseek-chat" />
            </label>
            <label>
              <span>API Key</span>
              <input value={apiKey} onChange={(event) => setApiKey(event.target.value)} placeholder={llm?.api_key_configured ? '已保存，留空保留' : '未配置'} type="password" />
            </label>
            <div className="settings-row">
              <label>
                <span>温度</span>
                <input value={temperature} min="0" max="2" step="0.1" type="number" onChange={(event) => setTemperature(Number(event.target.value))} />
              </label>
              <label>
                <span>输出上限</span>
                <input value={maxOutputTokens} min="256" step="128" type="number" onChange={(event) => setMaxOutputTokens(Number(event.target.value))} />
              </label>
              <label>
                <span>超时秒数</span>
                <input value={timeoutSeconds} min="5" step="5" type="number" onChange={(event) => setTimeoutSeconds(Number(event.target.value))} />
              </label>
            </div>
            <button className="primary" type="button" onClick={submitSettings}>
              保存 Provider
            </button>
          </div>
          <div className="settings-readout">
            <span>API Key：{llm?.api_key_configured ? '已配置' : '未配置'}</span>
          </div>
          <div className="prompt-list">
            {prompts.map((prompt) => (
              <details key={prompt.name}>
                <summary>{prompt.name}</summary>
                <p>{prompt.prompt_text}</p>
              </details>
            ))}
          </div>
        </Panel>
      </div>
    </section>
  )
}

function ImportView({
  activeProvider,
  importingKind,
  health,
  onActive,
  onUpload,
  onScan,
}: {
  activeProvider: ProviderKind
  importingKind: ProviderKind | null
  health: 'checking' | 'ok' | 'offline'
  onActive: (kind: ProviderKind) => void
  onUpload: (file: File, provider: Provider) => void
  onScan: (provider: Provider) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header">
        <div>
          <p className="eyebrow">导入入口</p>
          <h2>把散落的 AI 对话放进统一模型</h2>
        </div>
      </header>
      <div className="import-grid">
        {providers.map((item) => (
          <article className={`import-card ${item.kind === activeProvider ? 'active' : ''}`} key={item.kind}>
            <header>
              <span className="status-pill">{item.scanEndpoint ? '本机扫描' : '文件导入'}</span>
              <h3>{item.name}</h3>
              <p>{item.description}</p>
            </header>
            {item.exportUrl && (
              <a className="secondary" href={item.exportUrl} target="_blank" rel="noreferrer">
                {item.actionLabel}
              </a>
            )}
            {item.endpoint && (
              <label className="upload">
                <input
                  type="file"
                  accept={item.accept}
                  disabled={health !== 'ok' || Boolean(importingKind)}
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    if (file) onUpload(file, item)
                    event.currentTarget.value = ''
                  }}
                  onClick={() => onActive(item.kind)}
                />
                <span>{importingKind === item.kind ? '导入中...' : '选择或拖入文件'}</span>
                <small>{item.fileHint}</small>
              </label>
            )}
            {item.scanEndpoint && (
              <button
                className="primary"
                type="button"
                disabled={health !== 'ok' || Boolean(importingKind)}
                onClick={() => {
                  onActive(item.kind)
                  onScan(item)
                }}
              >
                {importingKind === item.kind ? '扫描中...' : item.actionLabel}
              </button>
            )}
          </article>
        ))}
      </div>
    </section>
  )
}

function DetailView({
  detail,
  loading,
  query,
  projects,
  similarConversations,
  onClose,
  onAssignProject,
  onSaveConversation,
  onSaveAnalysis,
  onSelectSimilar,
}: {
  detail: ConversationDetail | null
  loading: boolean
  query: string
  projects: ProjectSummary[]
  similarConversations: SemanticSearchResult[]
  onClose: () => void
  onAssignProject: (conversationId: number, project: string) => void
  onSaveConversation: (conversationId: number, payload: { title: string; summary: string; tags: string[]; project: string }) => void
  onSaveAnalysis: (conversationId: number, payload: { summary: string; todo_items: string[] }) => void
  onSelectSimilar: (conversationId: number) => void
}) {
  const [titleInput, setTitleInput] = useState('')
  const [summaryInput, setSummaryInput] = useState('')
  const [tagsInput, setTagsInput] = useState('')
  const [projectInput, setProjectInput] = useState('')
  const [analysisSummaryInput, setAnalysisSummaryInput] = useState('')
  const [todoInput, setTodoInput] = useState('')

  useEffect(() => {
    setTitleInput(detail?.title ?? '')
    setSummaryInput(detail?.summary ?? '')
    setTagsInput((detail?.tags ?? []).join('，'))
    setProjectInput(detail?.project ?? '')
    setAnalysisSummaryInput(detail?.analysis?.summary ?? '')
    setTodoInput((detail?.analysis?.todo_items ?? []).join('\n'))
  }, [detail?.id, detail?.title, detail?.summary, detail?.project, detail?.tags, detail?.analysis])

  if (!detail && !loading) {
    return (
      <div className="detail-empty">
        <h3>选择一场对话</h3>
        <p>右侧会显示原始消息、清洗文本、标签、项目归属和分析状态。</p>
      </div>
    )
  }
  if (loading || !detail) {
    return (
      <div className="detail-empty">
        <h3>加载中</h3>
      </div>
    )
  }
  return (
    <>
      <header className="detail-header">
        <button type="button" className="close" onClick={onClose}>
          关闭
        </button>
        <a className="secondary compact-button detail-export" href={`${API_BASE}/exports/conversations/${detail.id}/markdown`} target="_blank" rel="noreferrer">
          导出 Markdown
        </a>
        <p className="eyebrow">{detail.platform}</p>
        <h2>{detail.title}</h2>
        <div className="detail-meta">
          <span>{detail.source_type}</span>
          <span>{detail.message_count} 条消息</span>
          <span>用户 {detail.user_message_count}</span>
          <span>AI {detail.assistant_message_count}</span>
          <span>{detail.analysis_status}</span>
        </div>
        <div className="project-assign">
          <input list="project-names" value={projectInput} onChange={(event) => setProjectInput(event.target.value)} placeholder="所属项目" />
          <datalist id="project-names">
            {projects.map((project) => (
              <option key={project.name} value={project.name} />
            ))}
          </datalist>
          <button className="secondary" type="button" onClick={() => onAssignProject(detail.id, projectInput.trim())}>
            保存项目
          </button>
        </div>
        <div className="tags">
          {detail.tags.map((tag) => (
            <span key={tag}>{tag}</span>
          ))}
        </div>
      </header>
      <section className="analysis-detail detail-edit">
        <header>
          <div>
            <p className="eyebrow">手动修正</p>
            <h3>对话资产字段</h3>
          </div>
          <button
            className="secondary"
            type="button"
            onClick={() =>
              onSaveConversation(detail.id, {
                title: titleInput,
                summary: summaryInput,
                tags: splitMultivalue(tagsInput),
                project: projectInput.trim(),
              })
            }
          >
            保存修正
          </button>
        </header>
        <div className="edit-grid">
          <label>
            标题
            <input value={titleInput} onChange={(event) => setTitleInput(event.target.value)} />
          </label>
          <label>
            标签
            <input value={tagsInput} onChange={(event) => setTagsInput(event.target.value)} placeholder="用逗号或换行分隔" />
          </label>
          <label className="wide">
            摘要
            <textarea value={summaryInput} onChange={(event) => setSummaryInput(event.target.value)} rows={3} />
          </label>
        </div>
      </section>
      {detail.analysis ? (
        <section className="analysis-detail">
          <header>
            <div>
              <p className="eyebrow">AI 分析</p>
              <h3>{detail.analysis.generated_title || detail.title}</h3>
            </div>
            <span className="status-pill status-completed">{detail.analysis.model_name || detail.analysis.prompt_version}</span>
          </header>
          <p>{detail.analysis.summary || detail.summary || '暂无分析摘要。'}</p>
          <div className="analysis-grid">
            <AnalysisList title="主题" items={detail.analysis.topics} />
            <AnalysisList title="关键点" items={detail.analysis.key_points} />
            <AnalysisList title="决策" items={detail.analysis.decisions} />
            <AnalysisList title="待办" items={detail.analysis.todo_items} />
            <AnalysisList title="可复用知识" items={detail.analysis.reusable_knowledge} />
            <AnalysisList title="风险提示" items={detail.analysis.risk_notes} />
          </div>
          <div className="detail-meta">
            <span>意图：{detail.analysis.intent || '未识别'}</span>
            <span>项目建议：{detail.analysis.project_suggestion || '无'}</span>
            <span>Prompt：{detail.analysis.prompt_version || '无'}</span>
            <span>{formatDate(detail.analysis.updated_at)}</span>
          </div>
          <div className="edit-grid">
            <label className="wide">
              分析摘要
              <textarea value={analysisSummaryInput} onChange={(event) => setAnalysisSummaryInput(event.target.value)} rows={3} />
            </label>
            <label className="wide">
              待办事项
              <textarea value={todoInput} onChange={(event) => setTodoInput(event.target.value)} rows={5} />
            </label>
            <button
              className="secondary wide"
              type="button"
              onClick={() => onSaveAnalysis(detail.id, { summary: analysisSummaryInput, todo_items: splitLines(todoInput) })}
            >
              保存分析修正
            </button>
          </div>
        </section>
      ) : (
        <section className="analysis-detail empty-analysis">
          <header>
            <div>
              <p className="eyebrow">AI 分析</p>
              <h3>尚未完成分析</h3>
            </div>
          </header>
          <p>把这场对话加入分析队列并执行后，这里会显示摘要、关键点、决策、待办、知识和风险提示。</p>
        </section>
      )}
      <section className="analysis-detail similar-detail">
        <header>
          <div>
            <p className="eyebrow">相似对话</p>
            <h3>历史相关讨论</h3>
          </div>
        </header>
        {similarConversations.length ? (
          <div className="similar-list">
            {similarConversations.map((item) => (
              <button type="button" key={item.conversation_id} onClick={() => onSelectSimilar(item.conversation_id)}>
                <span className="status-pill">相似 {Math.round(item.score * 100)}%</span>
                <strong>{item.title}</strong>
                <small>{item.snippet}</small>
              </button>
            ))}
          </div>
        ) : (
          <p className="muted">重建语义索引后，这里会显示相似问题、相似项目和历史相关讨论。</p>
        )}
      </section>
      <div className="messages">
        {detail.summary && (
          <article className="message summary">
            <header>
              <strong>摘要</strong>
            </header>
            <p>{detail.summary}</p>
          </article>
        )}
        {detail.messages.map((message) => (
          <article className={`message ${message.role}`} key={message.id}>
            <header>
              <strong>{roleName(message.role)}</strong>
              <span>{formatDate(message.created_at)}</span>
            </header>
            <p>{highlight(message.content, query)}</p>
          </article>
        ))}
      </div>
    </>
  )
}

function AnalysisList({ title, items }: { title: string; items: string[] }) {
  return (
    <section>
      <strong>{title}</strong>
      {items.length ? (
        <ul>
          {items.map((item, index) => (
            <li key={`${title}-${index}`}>{item}</li>
          ))}
        </ul>
      ) : (
        <p className="muted">无</p>
      )}
    </section>
  )
}

function Panel({ title, action, children }: { title: string; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="panel">
      <header className="panel-header">
        <h3>{title}</h3>
        {action}
      </header>
      {children}
    </section>
  )
}

function EmptyState({ title, body }: { title: string; body: string }) {
  return (
    <section className="empty">
      <div className="empty-icon" aria-hidden>
        <IconInbox />
      </div>
      <h3>{title}</h3>
      <p>{body}</p>
    </section>
  )
}

function iconProps(size = 16) {
  return {
    width: size,
    height: size,
    viewBox: '0 0 24 24',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.8,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
    'aria-hidden': true as const,
  }
}

function IconBrand() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden>
      <path
        d="M7 8.5C7 6.015 9.239 4 12 4s5 2.015 5 4.5S14.761 13 12 13"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
      <path
        d="M17 15.5c0 2.485-2.239 4.5-5 4.5s-5-2.015-5-4.5S9.239 11 12 11"
        stroke="currentColor"
        strokeWidth="2"
        strokeLinecap="round"
      />
    </svg>
  )
}

function IconChart() {
  return (
    <svg {...iconProps()}>
      <path d="M4 19V5" />
      <path d="M4 19h16" />
      <path d="M8 15v-4" />
      <path d="M12 15V8" />
      <path d="M16 15v-6" />
    </svg>
  )
}

function IconChat() {
  return (
    <svg {...iconProps()}>
      <path d="M7 18.5 4 21V7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v8.5a3 3 0 0 1-3 3H7Z" />
      <path d="M8.5 9.5h7" />
      <path d="M8.5 13h4.5" />
    </svg>
  )
}

function IconTag() {
  return (
    <svg {...iconProps()}>
      <path d="M3.5 12.5 12 4h6.5V10.5L10.5 18.5a2 2 0 0 1-2.8 0L3.5 14.3a2 2 0 0 1 0-2.8Z" />
      <circle cx="15.5" cy="8.5" r="1.2" fill="currentColor" stroke="none" />
    </svg>
  )
}

function IconFolder() {
  return (
    <svg {...iconProps()}>
      <path d="M3.5 8.5A2.5 2.5 0 0 1 6 6h3.2l1.6 2H18a2.5 2.5 0 0 1 2.5 2.5v7A2.5 2.5 0 0 1 18 20H6a2.5 2.5 0 0 1-2.5-2.5v-9Z" />
    </svg>
  )
}

function IconCheck() {
  return (
    <svg {...iconProps()}>
      <path d="M8.5 4.5h7A3 3 0 0 1 18.5 7.5v9A3 3 0 0 1 15.5 19.5h-7A3 3 0 0 1 5.5 16.5v-9A3 3 0 0 1 8.5 4.5Z" />
      <path d="m9 12 2 2 4-4" />
    </svg>
  )
}

function IconBook() {
  return (
    <svg {...iconProps()}>
      <path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H19v15.5H7.5A2.5 2.5 0 0 0 5 21" />
      <path d="M5 5.5v15.5" />
      <path d="M9 7.5h6" />
    </svg>
  )
}

function IconSpark() {
  return (
    <svg {...iconProps()}>
      <path d="m12 3 1.4 4.6L18 9l-4.6 1.4L12 15l-1.4-4.6L6 9l4.6-1.4L12 3Z" />
      <path d="m18.5 14 .8 2.7 2.7.8-2.7.8-.8 2.7-.8-2.7-2.7-.8 2.7-.8.8-2.7Z" />
    </svg>
  )
}

function IconClock() {
  return (
    <svg {...iconProps()}>
      <circle cx="12" cy="12" r="8" />
      <path d="M12 8v4.5l3 2" />
    </svg>
  )
}

function IconDoc() {
  return (
    <svg {...iconProps()}>
      <path d="M7.5 3.5h6l4 4V19a1.5 1.5 0 0 1-1.5 1.5h-8.5A1.5 1.5 0 0 1 6 19V5A1.5 1.5 0 0 1 7.5 3.5Z" />
      <path d="M13.5 3.5V8H18" />
      <path d="M9 12h6" />
      <path d="M9 15.5h4" />
    </svg>
  )
}

function IconSearch() {
  return (
    <svg {...iconProps()}>
      <circle cx="11" cy="11" r="6.5" />
      <path d="m16 16 4 4" />
    </svg>
  )
}

function IconImport() {
  return (
    <svg {...iconProps()}>
      <path d="M12 4v10" />
      <path d="m8.5 10.5 3.5 3.5 3.5-3.5" />
      <path d="M5 17.5v1A1.5 1.5 0 0 0 6.5 20h11a1.5 1.5 0 0 0 1.5-1.5v-1" />
    </svg>
  )
}

function IconSettings() {
  return (
    <svg {...iconProps()}>
      <circle cx="12" cy="12" r="3" />
      <path d="M12 3.5v2.2M12 18.3v2.2M4.9 7.1l1.6 1.5M17.5 15.4l1.6 1.5M3.5 12h2.2M18.3 12h2.2M4.9 16.9l1.6-1.5M17.5 8.6l1.6-1.5" />
    </svg>
  )
}

function IconInbox() {
  return (
    <svg {...iconProps(22)}>
      <path d="M4.5 13.5 6.2 5.8A2 2 0 0 1 8.15 4.5h7.7a2 2 0 0 1 1.95 1.3l1.7 7.7" />
      <path d="M4.5 13.5H9l1.2 2h3.6l1.2-2h4.5v4A2 2 0 0 1 17.5 19.5h-11A2 2 0 0 1 4.5 17.5v-4Z" />
    </svg>
  )
}

function copyDebugSnapshot(snapshot: DebugSnapshot | null) {
  if (!snapshot || !navigator.clipboard) return
  void navigator.clipboard.writeText(JSON.stringify(snapshot, null, 2))
}

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.append(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

function safeFilename(value: string) {
  return value.trim().replace(/[\\/:*?"<>|]+/g, '_') || 'project'
}

function highlight(text: string, query: string) {
  const needle = query.trim()
  if (!needle || !text) return text
  const lower = text.toLowerCase()
  const target = needle.toLowerCase()
  const pieces: ReactNode[] = []
  let cursor = 0
  let index = lower.indexOf(target)
  while (index >= 0) {
    if (index > cursor) pieces.push(text.slice(cursor, index))
    pieces.push(<mark key={`${index}-${target}`}>{text.slice(index, index + needle.length)}</mark>)
    cursor = index + needle.length
    index = lower.indexOf(target, cursor)
  }
  if (cursor < text.length) pieces.push(text.slice(cursor))
  return pieces
}

function sortedUnique(values: string[]) {
  return Array.from(new Set(values.filter(Boolean))).sort((a, b) => a.localeCompare(b))
}

function countBy(values: string[]) {
  return values.reduce<Record<string, number>>((acc, value) => {
    acc[value] = (acc[value] ?? 0) + 1
    return acc
  }, {})
}

function splitMultivalue(value: string) {
  return value
    .split(/[\n,，、;；]/)
    .map((item) => item.trim())
    .filter(Boolean)
}

function cleanKeywordList(values: string[]) {
  return sortedUnique(values.map((item) => item.trim()).filter(Boolean))
}

function textToKeywords(value: string) {
  return cleanKeywordList(splitMultivalue(value))
}

function keywordsToText(values: string[]) {
  return values.join('，')
}

function splitLines(value: string) {
  return value
    .split('\n')
    .map((item) => item.trim())
    .filter(Boolean)
}

function sourceName(kind: string) {
  const names: Record<string, string> = {
    chatgpt: 'ChatGPT',
    gemini: 'Gemini',
    deepseek: 'DeepSeek',
    codex: 'Codex',
    claude_code: 'Claude Code',
  }
  return names[kind] ?? kind
}

function reportTypeName(kind: 'daily' | 'weekly' | 'monthly') {
  const names: Record<'daily' | 'weekly' | 'monthly', string> = {
    daily: '今日复盘',
    weekly: '本周复盘',
    monthly: '月度复盘',
  }
  return names[kind]
}

function searchMatchName(kind: string) {
  const names: Record<string, string> = {
    title: '标题',
    generated_title: 'AI 标题',
    summary: '摘要',
    project: '项目',
    tags: '标签',
    clean_content: '清洗文本',
    raw_content: '原始内容',
    topics: '主题',
    key_points: '关键点',
    decisions: '决策',
    todo_items: '待办',
    reusable_knowledge: '知识',
    risk_notes: '风险',
  }
  return names[kind] ?? kind
}

function formatBytes(value: number) {
  if (!Number.isFinite(value) || value <= 0) return '0 B'
  const units = ['B', 'KB', 'MB', 'GB']
  let size = value
  let unit = 0
  while (size >= 1024 && unit < units.length - 1) {
    size /= 1024
    unit += 1
  }
  return `${size.toFixed(unit === 0 ? 0 : 1)} ${units[unit]}`
}

function roleName(role: string) {
  const names: Record<string, string> = {
    user: '用户',
    assistant: 'AI',
    system: '系统',
    tool: '工具',
    tool_result: '工具结果',
    reasoning: '推理',
    document: '文档',
  }
  return names[role] ?? role
}

function formatDate(value?: string | null) {
  if (!value) return '无'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(date)
}

export default App




