import { Fragment, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import './App.css'

const queryApiBase = new URLSearchParams(window.location.search).get('apiBase')
// Web mode must use the same origin: a remote browser cannot reach this PC's 127.0.0.1.
const API_BASE = queryApiBase ?? (window.location.protocol.startsWith('http') ? `${window.location.origin}/api` : import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000/api')

type ViewMode = 'search' | 'conversations' | 'review' | 'import' | 'settings'
type ReviewTab = 'overview' | 'timeline' | 'reports'
type ProviderKind = 'chatgpt' | 'gemini' | 'deepseek' | 'claude' | 'codex' | 'claude-code' | 'antigravity' | 'grok'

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
  workspace_path?: string
  summary: string
  analysis_status: string
  analysis_error?: string | null
  import_status: string
  import_error?: string | null
  starred: boolean
}

type ConversationPage = {
  items: ConversationListItem[]
  project_groups?: ConversationProjectGroup[]
  total: number
  limit: number
  offset: number
  has_more: boolean
}

type ConversationProjectGroup = {
  project: string
  workspace_path?: string
  conversation_count: number
  last_updated_at?: string | null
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
  user_message_count: number
  assistant_message_count: number
}

type SourceSyncStatus = {
  kind: string
  last_sync_at?: string | null
  last_sync_status?: string | null
  last_imported_items: number
  last_skipped_items: number
  conversation_count: number
  last_imported_at?: string | null
  days_since_sync?: number | null
}

type ExtensionSyncRequest = {
  id: number
  platform: string
  status: string
  cursor_before?: string | null
  cursor_after?: string | null
  imported_items: number
  skipped_items: number
  error_message?: string | null
  requested_at?: string | null
  updated_at?: string | null
}

type ExtensionStatus = {
  paired: boolean
  token?: string | null
  online: boolean
  last_seen_at?: string | null
  extension_version?: string | null
  cursors: Record<string, string>
  requests: ExtensionSyncRequest[]
}

type DownloadWatchItem = {
  path: string
  file_name: string
  detected_kind: string
  status: string
  task_id?: number | null
  updated_at?: string | null
}

type DownloadWatchStatus = {
  enabled: boolean
  running: boolean
  directory: string
  interval_seconds: number
  last_checked_at?: string | null
  recent: DownloadWatchItem[]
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
  message_id?: number | null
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

type LLMSettings = {
  provider: string
  base_url: string
  model: string
  temperature: number
  max_output_tokens: number
  timeout_seconds: number
  api_key?: string | null
  api_key_configured: boolean
  clear_api_key?: boolean
}

type EmbeddingSettings = {
  provider: string
  base_url: string
  model: string
  timeout_seconds: number
  dimensions: number
  api_key?: string | null
  api_key_configured: boolean
  clear_api_key?: boolean
}

type ConfigValidation = {
  ok: boolean
  provider: string
  model: string
  message: string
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
  backup_reminder_enabled: boolean
  auto_weekly_report: boolean
  auto_backup_enabled: boolean
  backup_dir: string
}

type AppPreferences = {
  analysis_concurrency: number
  backup_reminder_enabled: boolean
  auto_weekly_report: boolean
  auto_backup_enabled: boolean
  backup_dir: string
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
    kind: 'claude',
    sourceKind: 'claude',
    name: 'Claude',
    description: '导入 Claude 官方导出 ZIP（含 conversations.json）或单独的 JSON 文件。',
    endpoint: '/imports/claude',
    accept: '.zip,.json,application/zip,application/json',
    actionLabel: '打开导出入口',
    exportUrl: 'https://claude.ai/settings/data-privacy-controls',
    fileHint: '支持 Claude 数据导出 ZIP 和 conversations.json',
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
  {
    kind: 'antigravity',
    sourceKind: 'antigravity',
    name: 'Antigravity',
    description: '扫描 Antigravity 本机工作区中的 Agent 对话。',
    scanEndpoint: '/imports/antigravity/scan',
    actionLabel: '扫描默认目录',
  },
  {
    kind: 'grok',
    sourceKind: 'grok',
    name: 'Grok CLI',
    description: '扫描本机 Grok CLI 的 sessions 会话目录。',
    scanEndpoint: '/imports/grok/scan',
    actionLabel: '扫描默认目录',
  },
]

const conversationPageSize = 80
const messagePageSize = 50
const localAgentPlatforms = ['Codex', 'Claude Code', 'Antigravity', 'Grok CLI'] as const
const projectGroupingStorageKey = 'omnisession.conversation.project-grouping'

function isLocalAgentPlatform(platform: string) {
  return localAgentPlatforms.includes(platform as (typeof localAgentPlatforms)[number])
}

function App() {
  const [view, setView] = useState<ViewMode>('search')
  const [reviewTab, setReviewTab] = useState<ReviewTab>('overview')
  const [health, setHealth] = useState<'checking' | 'ok' | 'offline'>('checking')
  const [dashboard, setDashboard] = useState<DashboardResponse | null>(null)
  const [conversations, setConversations] = useState<ConversationListItem[]>([])
  const [conversationProjectGroups, setConversationProjectGroups] = useState<ConversationProjectGroup[]>([])
  const [conversationTotal, setConversationTotal] = useState(0)
  const [conversationHasMore, setConversationHasMore] = useState(false)
  const [projects, setProjects] = useState<ProjectSummary[]>([])
  const [sourceStatus, setSourceStatus] = useState<SourceSyncStatus[]>([])
  const [downloadWatch, setDownloadWatch] = useState<DownloadWatchStatus | null>(null)
  const [extensionStatus, setExtensionStatus] = useState<ExtensionStatus | null>(null)
  const [requestingSync, setRequestingSync] = useState<string | null>(null)
  const extensionRequestStatusRef = useRef<Map<number, string> | null>(null)
  const detailPanelRef = useRef<HTMLElement | null>(null)
  const targetMessageRef = useRef<number | null>(null)
  const detailQueryRef = useRef('')
  const [timeline, setTimeline] = useState<TimelineItem[]>([])
  const [reports, setReports] = useState<ReviewReport[]>([])
  const [searchResults, setSearchResults] = useState<EnhancedSearchResult[]>([])
  const [debugSnapshot, setDebugSnapshot] = useState<DebugSnapshot | null>(null)
  const [appSettings, setAppSettings] = useState<AppSettings | null>(null)
  const [backupInfo, setBackupInfo] = useState<BackupInfo | null>(null)
  const [dataQuality, setDataQuality] = useState<DataQualityReport | null>(null)
  const [detail, setDetail] = useState<ConversationDetail | null>(null)
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [platformFilter, setPlatformFilter] = useState('')
  const [reviewPlatformFilter, setReviewPlatformFilter] = useState('')
  const [projectFilter, setProjectFilter] = useState('')
  const [projectGroupingByPlatform, setProjectGroupingByPlatform] = useState<Record<string, boolean>>(() => {
    try {
      const stored = window.localStorage.getItem(projectGroupingStorageKey)
      if (!stored) return {}
      const parsed = JSON.parse(stored) as unknown
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) return {}
      return Object.fromEntries(
        Object.entries(parsed).filter(
          ([platform, value]) => isLocalAgentPlatform(platform) && typeof value === 'boolean',
        ),
      )
    } catch {
      return {}
    }
  })
  const [query, setQuery] = useState('')
  const [starredOnly, setStarredOnly] = useState(false)
  const [enhancedQuery, setEnhancedQuery] = useState('')
  const [searchDays, setSearchDays] = useState('')
  const [sort, setSort] = useState('activity_desc')
  const [trendMode, setTrendMode] = useState<'7d' | '30d' | '12m'>('7d')
  const [timelineGrain, setTimelineGrain] = useState<'day' | 'week' | 'month'>('day')
  const [task, setTask] = useState<ImportTask | null>(null)
  const [loading, setLoading] = useState(false)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [importingKind, setImportingKind] = useState<ProviderKind | null>(null)
  const [generatingReport, setGeneratingReport] = useState<'daily' | 'weekly' | 'monthly' | null>(null)
  const [restoringBackup, setRestoringBackup] = useState(false)
  const [repairingDataQuality, setRepairingDataQuality] = useState<'preview' | 'apply' | null>(null)
  const [savingPreferences, setSavingPreferences] = useState(false)
  const [savingAI, setSavingAI] = useState<'llm' | 'embedding' | null>(null)
  const [testingAI, setTestingAI] = useState<'llm' | 'embedding' | null>(null)
  const [exportingBackup, setExportingBackup] = useState(false)
  const [loadingMoreConversations, setLoadingMoreConversations] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [knownPlatformNames, setKnownPlatformNames] = useState<string[]>([])

  const platformNames = useMemo(
    () => sortedUnique([
      ...knownPlatformNames,
      ...(dashboard?.platforms.map((item) => item.platform) ?? []),
      ...conversations.map((item) => item.platform),
    ]),
    [dashboard, conversations, knownPlatformNames],
  )
  const trend = dashboard ? dashboard[`trend_${trendMode}`] : []
  const groupByProject = isLocalAgentPlatform(platformFilter)
    ? projectGroupingByPlatform[platformFilter] ?? true
    : false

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
        loadProjects(),
        loadSourceStatus(),
        loadDownloadWatch(),
        loadExtensionStatus(),
        loadTimeline(),
        loadReports(),
        loadAppSettings(),
        loadBackupInfo(),
        loadDataQuality(),
        loadDebugSnapshot(),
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

  async function loadDashboard(platform = reviewPlatformFilter) {
    const params = platform ? `?platform=${encodeURIComponent(platform)}` : ''
    const response = await fetch(`${API_BASE}/dashboard${params}`)
    if (!response.ok) throw new Error(`Dashboard 请求失败：${response.status}`)
    const data = (await response.json()) as DashboardResponse
    setKnownPlatformNames((current) => sortedUnique([...current, ...data.platforms.map((item) => item.platform)]))
    setDashboard(data)
  }

  async function loadConversations(options: { append?: boolean } = {}) {
    const offset = options.append ? conversations.length : 0
    const params = new URLSearchParams({
      limit: String(conversationPageSize),
      offset: String(offset),
      sort,
    })
    if (platformFilter) params.set('platform', platformFilter)
    if (projectFilter) params.set('project', projectFilter)
    if (starredOnly) params.set('starred', 'true')
    if (query.trim()) params.set('q', query.trim())
    const response = await fetch(`${API_BASE}/conversations/page?${params}`)
    if (!response.ok) throw new Error(`对话列表请求失败：${response.status}`)
    const page = (await response.json()) as ConversationPage
    setConversations((current) => (options.append ? [...current, ...page.items] : page.items))
    if (!options.append) {
      setConversationProjectGroups(
        page.project_groups?.length ? page.project_groups : workspaceGroupsFromItems(page.items),
      )
    }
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

  async function loadProjects() {
    const response = await fetch(`${API_BASE}/projects`)
    if (!response.ok) throw new Error(`项目请求失败：${response.status}`)
    setProjects((await response.json()) as ProjectSummary[])
  }

  async function loadSourceStatus() {
    const response = await fetch(`${API_BASE}/sources/status`)
    if (!response.ok) throw new Error(`来源同步状态请求失败：${response.status}`)
    setSourceStatus((await response.json()) as SourceSyncStatus[])
  }

  async function loadDownloadWatch() {
    const response = await fetch(`${API_BASE}/downloads/watch/status`)
    if (!response.ok) throw new Error(`下载监听状态请求失败：${response.status}`)
    setDownloadWatch((await response.json()) as DownloadWatchStatus)
  }

  async function loadExtensionStatus() {
    const response = await fetch(`${API_BASE}/extension/status`)
    if (!response.ok) throw new Error(`扩展状态请求失败：${response.status}`)
    setExtensionStatus((await response.json()) as ExtensionStatus)
  }

  function openInstallGuide() {
    window.open(`${API_BASE}/extension/install-guide`, '_blank')
  }

  async function requestExtensionSync(platform: string, url: string) {
    setRequestingSync(platform)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/extension/sync-requests`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ platform }),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `同步任务登记失败：${response.status}`)
      // 自动检查:只有"从未见过扩展"才引导安装;装过但心跳暂时超时的照样打开平台页,
      // 内容脚本一加载就会领取任务(心跳只是参考信号,不该拦住导入)。
      const statusResponse = await fetch(`${API_BASE}/extension/status`)
      const status = statusResponse.ok ? ((await statusResponse.json()) as ExtensionStatus) : null
      if (status) setExtensionStatus(status)
      if (!status?.online && !status?.last_seen_at) {
        openInstallGuide()
        showNotice('导入任务已登记，但还没检测到浏览器扩展——已打开安装引导页（免配对），装好后打开平台页面任务会自动执行。')
      } else if (status?.online) {
        window.open(url, '_blank')
        showNotice('导入任务已登记，已打开平台页面，扩展会自动完成取数操作。')
      } else {
        window.open(url, '_blank')
        showNotice('导入任务已登记，已打开平台页面。扩展最近没有心跳，页面加载后仍会自动领取任务；如 1 分钟内没反应，请到浏览器扩展管理页确认扩展已启用。')
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '同步任务登记失败')
    } finally {
      setRequestingSync(null)
    }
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

  async function saveAISettings(kind: 'llm' | 'embedding', value: Partial<LLMSettings> | Partial<EmbeddingSettings>) {
    setSavingAI(kind)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/settings/${kind}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(value),
      })
      const data = await response.json().catch(() => null)
      if (!response.ok) throw new Error(data?.detail ?? `AI 服务设置保存失败：${response.status}`)
      await loadAppSettings()
      showNotice(kind === 'llm' ? 'LLM API 设置已保存。可点「测试连接」确认可用。' : 'Embedding 设置已保存。')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'AI 服务设置保存失败')
    } finally {
      setSavingAI(null)
    }
  }

  async function testAIConnection(kind: 'llm' | 'embedding') {
    setTestingAI(kind)
    setError(null)
    setNotice(null)
    try {
      const response = await fetch(`${API_BASE}/settings/${kind}/validate?live=true`, { method: 'POST' })
      const data = (await response.json().catch(() => null)) as ConfigValidation | null
      if (!response.ok || !data) throw new Error(`连接测试请求失败：${response.status}`)
      if (data.ok) {
        showNotice(`✓ ${data.message}（${data.provider} / ${data.model}）`)
      } else {
        setError(`连接测试未通过：${data.message}`)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '连接测试失败')
    } finally {
      setTestingAI(null)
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
        await Promise.all([loadConversations(), loadDebugSnapshot()])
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
    if (projectFilter) params.set('project', projectFilter)
    if (searchDays) params.set('days', searchDays)
    const response = await fetch(`${API_BASE}/search/enhanced?${params}`)
    if (!response.ok) {
      setError(`增强搜索失败：${response.status}`)
      return
    }
    setSearchResults((await response.json()) as EnhancedSearchResult[])
  }

  async function loadDebugSnapshot() {
    const response = await fetch(`${API_BASE}/debug/logs?limit=30`)
    if (!response.ok) throw new Error(`调试信息请求失败：${response.status}`)
    setDebugSnapshot((await response.json()) as DebugSnapshot)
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
  }, [platformFilter, projectFilter, starredOnly, query, sort])

  useEffect(() => {
    void loadTimeline(timelineGrain).catch((cause) => setError(cause instanceof Error ? cause.message : '时间线请求失败'))
  }, [timelineGrain])

  useEffect(() => {
    if (!enhancedQuery.trim()) return
    const timer = window.setTimeout(() => {
      void runEnhancedSearch().catch((cause) => setError(cause instanceof Error ? cause.message : '搜索失败'))
    }, 180)
    return () => window.clearTimeout(timer)
  }, [platformFilter, projectFilter, searchDays])

  // 扩展导入任务进行中时轮询状态;任务完成/失败时弹出对应提示(如"留意邮箱")。
  useEffect(() => {
    const active = extensionStatus?.requests.some((item) => item.status === 'pending' || item.status === 'running')
    if (!active) return
    const timer = window.setInterval(() => {
      void loadExtensionStatus().catch(() => undefined)
    }, 8000)
    return () => window.clearInterval(timer)
  }, [extensionStatus])

  // 停在导入页时定期刷新扩展状态:刚装好/刚启用的扩展不用手动点刷新就能变成"已连接"。
  useEffect(() => {
    if (view !== 'import') return
    void loadExtensionStatus().catch(() => undefined)
    const timer = window.setInterval(() => {
      void loadExtensionStatus().catch(() => undefined)
    }, 30000)
    return () => window.clearInterval(timer)
  }, [view])

  useEffect(() => {
    if (!extensionStatus) return
    const seen = extensionRequestStatusRef.current
    if (seen === null) {
      // 首次加载:只记录历史状态,不为旧任务弹提示。
      extensionRequestStatusRef.current = new Map(extensionStatus.requests.map((item) => [item.id, item.status]))
      return
    }
    for (const request of extensionStatus.requests) {
      const previous = seen.get(request.id)
      if (previous === request.status) continue
      seen.set(request.id, request.status)
      if (request.status === 'done') {
        if (request.platform === 'chatgpt') {
          showNotice('ChatGPT 导入已启动 📧 请留意邮箱：收到 OpenAI 邮件后点击其中的下载链接，下载完成即自动入库。')
        } else if (request.platform === 'deepseek') {
          showNotice('DeepSeek 导入已启动，文件下载完成后自动入库，无需其他操作。')
        } else if (request.platform === 'claude') {
          showNotice('Claude 导入已启动 📧 请留意邮箱：收到 Claude 邮件后点击其中的下载链接，下载完成即自动入库。')
        } else if (request.platform === 'gemini') {
          showNotice('Takeout 已自动选中 我的活动 → 仅 Gemini Apps，请回到 Takeout 页面点「下一步」完成创建；打包完成后从邮件下载即自动导入。')
        }
      } else if (request.status === 'failed' && previous !== undefined) {
        setError(`扩展导出任务 #${request.id}（${sourceName(request.platform)}）失败：${request.error_message ?? '未知原因'}`)
      }
    }
  }, [extensionStatus])

  // 切换对话时边栏滚回顶部,避免继承上一场对话的滚动位置。
  // 非搜索入口打开时,命中导航使用对话库的筛选词(而不是残留的搜索页关键词)。
  useEffect(() => {
    detailPanelRef.current?.scrollTo({ top: 0 })
    if (targetMessageRef.current === null) detailQueryRef.current = query.trim()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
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
        if (!cancelled) setDetail(data)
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
      setView('conversations')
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
      setView('conversations')
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '扫描失败')
    } finally {
      setImportingKind(null)
    }
  }

  async function toggleStar(conversationId: number, next: boolean) {
    try {
      const response = await fetch(`${API_BASE}/conversations/${conversationId}`, {
        method: 'PATCH',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ starred: next }),
      })
      if (!response.ok) {
        setError(`收藏操作失败：${response.status}`)
        return
      }
      // 只更新 starred 字段,不整体替换 detail:避免打断正在进行的编辑/展开状态。
      setDetail((current) => (current && current.id === conversationId ? { ...current, starred: next } : current))
      setConversations((current) => current.map((item) => (item.id === conversationId ? { ...item, starred: next } : item)))
      if (starredOnly && !next) void loadConversations()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '收藏操作失败')
    }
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
    payload: { title: string; summary: string; project: string },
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
    await Promise.all([loadConversations(), loadProjects()])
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

  function openSearchHit(conversationId: number, messageId: number | null) {
    targetMessageRef.current = messageId
    detailQueryRef.current = enhancedQuery.trim()
    setSelectedId(conversationId)
  }

  function openPlatform(platform: string) {
    setPlatformFilter(platform)
    setView('conversations')
  }

  function selectReviewPlatform(platform: string) {
    setReviewPlatformFilter(platform)
    void loadDashboard(platform).catch((cause) => setError(cause instanceof Error ? cause.message : '回顾概览请求失败'))
  }

  function openProject(project: string) {
    setProjectFilter(project)
    setView('conversations')
  }

  function setGroupByProject(next: boolean) {
    if (!isLocalAgentPlatform(platformFilter)) return
    setProjectGroupingByPlatform((current) => ({ ...current, [platformFilter]: next }))
    try {
      const stored = window.localStorage.getItem(projectGroupingStorageKey)
      const parsed = stored ? JSON.parse(stored) : {}
      const preferences = parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {}
      window.localStorage.setItem(projectGroupingStorageKey, JSON.stringify({ ...preferences, [platformFilter]: next }))
    } catch {
      // localStorage is optional. The current view still updates in memory.
    }
  }

  const navItems: { key: ViewMode; label: string; icon: ReactNode }[] = [
    { key: 'search', label: '搜索', icon: <IconSearch /> },
    { key: 'conversations', label: '对话库', icon: <IconChat /> },
    { key: 'review', label: '回顾', icon: <IconChart /> },
    { key: 'import', label: '导入与备份', icon: <IconImport /> },
    { key: 'settings', label: '设置', icon: <IconSettings /> },
  ]

  return (
    <main className="shell">
      <aside className="nav">
        <div className="nav-brand">
          <div className="brand-copy">
            <h1>
              OmniSession
              <span
                className={`health-dot health-${health}`}
                title={health === 'checking' ? '正在检查后端…' : health === 'ok' ? '后端已连接' : '后端离线'}
              />
            </h1>
          </div>
        </div>
        <div className="nav-scroll">
          <nav className="nav-tabs">
            {navItems.map((item) => (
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
        <div className="nav-footer">
          <button className="secondary" type="button" disabled={loading} onClick={() => void refreshAll()}>
            {loading ? '刷新中…' : '刷新数据'}
          </button>
          {task && (
            <button
              className="notice clickable"
              type="button"
              title="点击查看最近导入的对话"
              onClick={() => {
                setPlatformFilter('')
                setProjectFilter('')
                setQuery('')
                setStarredOnly(false)
                setSort('imported_desc')
                setView('conversations')
              }}
            >
              <strong>{sourceName(task.kind)} 导入结果</strong>
              <span>
                新增 {task.imported_items}，跳过 {task.skipped_items}，状态 {task.status}
              </span>
              {task.error_message && <small className="notice-error">{task.error_message.slice(0, 120)}</small>}
              <small>点击查看最近导入的对话 →</small>
            </button>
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

      <section className="content" key={view}>
        {view === 'review' && (
          <ReviewView
            tab={reviewTab}
            onTab={setReviewTab}
            dashboard={dashboard}
            trend={trend}
            trendMode={trendMode}
            onTrendMode={setTrendMode}
            platformNames={platformNames}
            platformFilter={reviewPlatformFilter}
            onPlatformFilter={selectReviewPlatform}
            onPlatform={openPlatform}
            projects={projects}
            onProject={openProject}
            timeline={timeline}
            timelineGrain={timelineGrain}
            onTimelineGrain={setTimelineGrain}
            reports={reports}
            generatingReport={generatingReport}
            onGenerate={(reportType) => void generateReport(reportType)}
            onSelect={setSelectedId}
          />
        )}

        {view === 'conversations' && (
          <ConversationWorkspace
            conversations={conversations}
            projectGroups={conversationProjectGroups}
            total={conversationTotal}
            hasMore={conversationHasMore}
            loadingMore={loadingMoreConversations}
            platformNames={platformNames}
            projects={projects}
            query={query}
            platformFilter={platformFilter}
            projectFilter={projectFilter}
            starredOnly={starredOnly}
            groupByProject={groupByProject}
            sort={sort}
            selectedId={selectedId}
            onQuery={setQuery}
            onPlatform={setPlatformFilter}
            onProject={setProjectFilter}
            onStarredOnly={setStarredOnly}
            onGroupByProject={setGroupByProject}
            onSort={setSort}
            onSelect={setSelectedId}
            onToggleStar={(id, next) => void toggleStar(id, next)}
            onLoadMore={() => void loadMoreConversations()}
          />
        )}

        {view === 'search' && (
          <EnhancedSearchView
            results={searchResults}
            enhancedQuery={enhancedQuery}
            platformNames={platformNames}
            projects={projects}
            platformFilter={platformFilter}
            projectFilter={projectFilter}
            timeRange={searchDays}
            onQuery={setEnhancedQuery}
            onPlatform={setPlatformFilter}
            onProject={setProjectFilter}
            onTimeRange={setSearchDays}
            onSearch={() => void runEnhancedSearch()}
            onSelect={(id, messageId) => openSearchHit(id, messageId ?? null)}
          />
        )}

        {view === 'settings' && (
          <SettingsView
            appSettings={appSettings}
            dataQuality={dataQuality}
            debugSnapshot={debugSnapshot}
            repairingDataQuality={repairingDataQuality}
            savingPreferences={savingPreferences}
            savingAI={savingAI}
            testingAI={testingAI}
            onRefreshDebug={() => void loadDebugSnapshot()}
            onRefreshDataQuality={() => void loadDataQuality()}
            onRepairMojibake={(dryRun) => void repairMojibake(dryRun)}
            onSavePreferences={(value) => void saveAppPreferences(value)}
            onSaveAI={(kind, value) => void saveAISettings(kind, value)}
            onTestAI={(kind) => void testAIConnection(kind)}
          />
        )}

        {view === 'import' && (
          <ImportView
            importingKind={importingKind}
            health={health}
            syncStatus={sourceStatus}
            downloadWatch={downloadWatch}
            extensionStatus={extensionStatus}
            requestingSync={requestingSync}
            onRequestSync={(platform, url) => void requestExtensionSync(platform, url)}
            onOpenInstallGuide={openInstallGuide}
            backupInfo={backupInfo}
            restoringBackup={restoringBackup}
            exportingBackup={exportingBackup}
            onUpload={uploadExport}
            onScan={scanLocalLogs}
            onExportBackup={() => void exportBackup()}
            onRestore={(file) => void restoreBackup(file)}
          />
        )}
      </section>

      <div
        className={`detail-backdrop ${selectedId ? 'open' : ''}`}
        onClick={() => setSelectedId(null)}
        aria-hidden={!selectedId}
      />
      <aside className={`detail ${selectedId ? 'open' : ''}`} aria-hidden={!selectedId} ref={detailPanelRef}>
        <DetailView
          detail={detail}
          loading={loadingDetail}
          query={detailQueryRef.current}
          projects={projects}
          targetMessageId={targetMessageRef.current}
          onTargetConsumed={() => {
            targetMessageRef.current = null
          }}
          onToggleStar={(id, next) => void toggleStar(id, next)}
          onClose={() => setSelectedId(null)}
          onAssignProject={(conversationId, project) => void assignProject(conversationId, project)}
          onSaveConversation={(conversationId, payload) => void saveConversationEdits(conversationId, payload)}
        />
      </aside>
    </main>
  )
}

// 回顾：概览 / 时间线 / 报告三个子页签，复用原有的 Dashboard / Timeline / Reports 组件。
function ReviewView({
  tab,
  onTab,
  dashboard,
  trend,
  trendMode,
  onTrendMode,
  platformNames,
  platformFilter,
  onPlatformFilter,
  onPlatform,
  projects,
  onProject,
  timeline,
  timelineGrain,
  onTimelineGrain,
  reports,
  generatingReport,
  onGenerate,
  onSelect,
}: {
  tab: ReviewTab
  onTab: (tab: ReviewTab) => void
  dashboard: DashboardResponse | null
  trend: TimeTrendPoint[]
  trendMode: '7d' | '30d' | '12m'
  onTrendMode: (mode: '7d' | '30d' | '12m') => void
  platformNames: string[]
  platformFilter: string
  onPlatformFilter: (platform: string) => void
  onPlatform: (platform: string) => void
  projects: ProjectSummary[]
  onProject: (project: string) => void
  timeline: TimelineItem[]
  timelineGrain: 'day' | 'week' | 'month'
  onTimelineGrain: (value: 'day' | 'week' | 'month') => void
  reports: ReviewReport[]
  generatingReport: 'daily' | 'weekly' | 'monthly' | null
  onGenerate: (reportType: 'daily' | 'weekly' | 'monthly') => void
  onSelect: (id: number) => void
}) {
  const tabs: { key: ReviewTab; label: string }[] = [
    { key: 'overview', label: '概览' },
    { key: 'timeline', label: '时间线' },
    { key: 'reports', label: '报告' },
  ]
  return (
    <section className="review-view">
      <div className="segmented review-tabs">
        {tabs.map((item) => (
          <button className={tab === item.key ? 'active' : ''} key={item.key} type="button" onClick={() => onTab(item.key)}>
            {item.label}
          </button>
        ))}
      </div>
      {tab === 'overview' &&
        (dashboard ? (
          <DashboardView
            dashboard={dashboard}
            trend={trend}
            trendMode={trendMode}
            onTrendMode={onTrendMode}
            platformNames={platformNames}
            platformFilter={platformFilter}
            onPlatformFilter={onPlatformFilter}
            onPlatform={onPlatform}
            projects={projects.slice(0, 6)}
            onProject={onProject}
          />
        ) : (
          <EmptyState title="还没有统计数据" body="先在「导入与备份」里导入一次对话，这里会显示平台分布和活跃趋势。" />
        ))}
      {tab === 'timeline' && (
        <TimelineView
          timeline={timeline}
          grain={timelineGrain}
          onGrain={onTimelineGrain}
          onSelect={onSelect}
          onProject={onProject}
        />
      )}
      {tab === 'reports' && (
        <ReportsView reports={reports} generatingReport={generatingReport} onGenerate={onGenerate} onSelectConversation={onSelect} />
      )}
    </section>
  )
}

function DashboardView({
  dashboard,
  trend,
  trendMode,
  onTrendMode,
  platformNames,
  platformFilter,
  onPlatformFilter,
  onPlatform,
  projects,
  onProject,
}: {
  dashboard: DashboardResponse
  trend: TimeTrendPoint[]
  trendMode: '7d' | '30d' | '12m'
  onTrendMode: (mode: '7d' | '30d' | '12m') => void
  platformNames: string[]
  platformFilter: string
  onPlatformFilter: (platform: string) => void
  onPlatform: (platform: string) => void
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
        <div className="dashboard-header-actions">
          <PlatformSelect
            className="dashboard-platform-select"
            value={platformFilter}
            options={platformNames}
            onChange={onPlatformFilter}
          />
          <div className="date-summary">
            <span>最早 {formatDate(dashboard.earliest_conversation_at)}</span>
            <span>最近 {formatDate(dashboard.latest_conversation_at)}</span>
            <span>导入 {formatDate(dashboard.latest_imported_at)}</span>
          </div>
        </div>
      </header>

      {dashboard.total_conversations === 0 ? (
        <EmptyState title="还没有导入数据" body="先进入导入数据页，导入 ChatGPT、Gemini、DeepSeek、Codex、Claude Code、Antigravity 或 Grok CLI 对话。" />
      ) : (
        <>
          <div className="stats-grid dashboard-stats">
            {cards.map(([label, value]) => (
              <button className="stat-card" type="button" key={label}>
                <span>{label}</span>
                <strong>{value}</strong>
              </button>
            ))}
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
            <TrendChart trend={trend} mode={trendMode} />
          </Panel>

          <div className="overview-columns">
            <Panel title="平台">
              {dashboard.platforms.length ? (
                <div className="platform-list">
                  {dashboard.platforms.map((item) => (
                    <button type="button" className="platform-row" key={item.platform} onClick={() => onPlatform(item.platform)}>
                      <span className="platform-row-name"><PlatformIcon platform={item.platform} />{item.platform}</span>
                      <strong>{item.conversation_count}</strong>
                      <small>{item.message_count} 条消息，最近 {formatDate(item.last_used_at)}</small>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="muted">导入对话后会显示各平台使用量。</p>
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
        </>
      )}
    </section>
  )
}

function TrendChart({ trend, mode }: { trend: TimeTrendPoint[]; mode: '7d' | '30d' | '12m' }) {
  const [hoveredIndex, setHoveredIndex] = useState<number | null>(null)
  const metrics = [
    { key: 'conversations', label: '对话数', value: (point: TimeTrendPoint) => Number(point.conversation_count) || 0 },
    { key: 'users', label: '用户消息数', value: (point: TimeTrendPoint) => Number(point.user_message_count) || 0 },
    { key: 'assistants', label: 'AI 消息数', value: (point: TimeTrendPoint) => Number(point.assistant_message_count) || 0 },
  ] as const
  const width = 1000
  const height = 280
  const left = 20
  const right = 20
  const top = 18
  const bottom = 42
  const plotHeight = height - top - bottom
  const maximums = Object.fromEntries(metrics.map((metric) => [metric.key, Math.max(1, ...trend.map(metric.value))])) as Record<(typeof metrics)[number]['key'], number>
  const xAt = (index: number) => left + ((width - left - right) * index) / Math.max(1, trend.length - 1)
  const yAt = (point: TimeTrendPoint, metric: (typeof metrics)[number]) => top + plotHeight - (metric.value(point) / maximums[metric.key]) * plotHeight
  const linePath = (metric: (typeof metrics)[number]) => trend.reduce((path, point, index) => {
    const x = xAt(index)
    const y = yAt(point, metric)
    if (index === 0) return `M ${x} ${y}`
    const previous = trend[index - 1]
    return `${path} Q ${(xAt(index - 1) + x) / 2} ${yAt(previous, metric)} ${x} ${y}`
  }, '')
  const areaPath = (metric: (typeof metrics)[number]) => {
    if (!trend.length) return ''
    return `${linePath(metric)} L ${xAt(trend.length - 1)} ${top + plotHeight} L ${xAt(0)} ${top + plotHeight} Z`
  }
  const hoveredPoint = hoveredIndex === null ? null : trend[hoveredIndex]
  const hoverX = hoveredIndex === null ? 0 : xAt(hoveredIndex)
  const hoverY = hoveredPoint ? Math.min(...metrics.map((metric) => yAt(hoveredPoint, metric))) : 0
  const tooltipTop = Math.max(12, Math.min(height - 112, hoverY < 88 ? hoverY + 14 : hoverY - 106))
  const setHoverFromPointer = (event: React.MouseEvent<HTMLDivElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect()
    const ratio = Math.max(0, Math.min(1, (event.clientX - bounds.left) / bounds.width))
    setHoveredIndex(Math.round(ratio * Math.max(0, trend.length - 1)))
  }

  return (
    <div className="trend-chart" onMouseMove={setHoverFromPointer} onMouseLeave={() => setHoveredIndex(null)}>
      <div className="trend-plot" role="img" aria-label="按日期展示对话数、用户消息数与 AI 消息数的趋势图">
        <svg className="trend-svg" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            {metrics.map((metric) => <linearGradient id={`trend-${metric.key}`} key={metric.key} x1="0" x2="0" y1="0" y2="1"><stop offset="0" stopColor="currentColor" stopOpacity=".25" /><stop offset="1" stopColor="currentColor" stopOpacity="0" /></linearGradient>)}
          </defs>
          {[0.25, 0.5, 0.75, 1].map((ratio) => <line className="trend-grid-line" key={ratio} x1={left} x2={width - right} y1={top + plotHeight * ratio} y2={top + plotHeight * ratio} />)}
          {metrics.map((metric) => <path className={`trend-area ${metric.key}`} key={`area-${metric.key}`} d={areaPath(metric)} />)}
          {metrics.map((metric) => <path className={`trend-line ${metric.key}`} key={metric.key} d={linePath(metric)} />)}
          {hoveredPoint && <line className="trend-cursor" x1={hoverX} x2={hoverX} y1={top} y2={top + plotHeight} />}
          {hoveredPoint && metrics.map((metric) => <circle className={`trend-point ${metric.key}`} key={metric.key} cx={hoverX} cy={yAt(hoveredPoint, metric)} r="4.5" />)}
        </svg>
        {hoveredPoint && (
          <output className="trend-tooltip-float" aria-live="polite" style={{ left: `${(hoverX / width) * 100}%`, top: `${(tooltipTop / height) * 100}%` }}>
            <strong>{hoveredPoint.period}</strong>
            {metrics.map((metric) => <span key={metric.key}><i className={`trend-swatch ${metric.key}`} />{metric.label}：{metric.value(hoveredPoint)}</span>)}
          </output>
        )}
        <div className="trend-axis" style={{ '--trend-count': trend.length } as React.CSSProperties} aria-hidden="true">
          {trend.map((point, index) => <span key={point.period}>{trendAxisLabel(point.period, index, trend.length, mode)}</span>)}
        </div>
      </div>
      <div className="trend-legend trend-legend-bottom" aria-label="趋势图图例">
        {metrics.map((metric) => <span key={metric.key}><i className={`trend-swatch ${metric.key}`} />{metric.label}</span>)}
      </div>
    </div>
  )
}

function trendAxisLabel(period: string, index: number, total: number, mode: '7d' | '30d' | '12m') {
  if (mode === '12m') return period.replace('-', '/')
  if (mode === '30d' && index % 5 !== 0 && index !== total - 1) return ''
  return period.slice(5).replace('-', '/')
}

function PlatformIcon({ platform }: { platform: string }) {
  const key = platformIconKey(platform)
  const marks: Record<string, string> = {
    all: '◎',
    chatgpt: '✳',
    claude: '✦',
    'claude-code': '✦',
    gemini: '✧',
    deepseek: 'DS',
    codex: '</>',
    antigravity: 'A',
    'grok-cli': 'G',
  }
  return <span className={`platform-icon platform-icon-${key}`}>{marks[key] ?? platform.slice(0, 1).toUpperCase()}</span>
}

function PlatformSelect({
  value,
  options,
  onChange,
  allLabel = '全部平台',
  className = '',
}: {
  value: string
  options: string[]
  onChange: (value: string) => void
  allLabel?: string
  className?: string
}) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement | null>(null)
  const selectedLabel = value || allLabel

  useEffect(() => {
    if (!open) return
    function closeOnOutside(event: PointerEvent) {
      if (rootRef.current && !rootRef.current.contains(event.target as Node)) setOpen(false)
    }
    function closeOnEscape(event: KeyboardEvent) {
      if (event.key === 'Escape') setOpen(false)
    }
    document.addEventListener('pointerdown', closeOnOutside)
    document.addEventListener('keydown', closeOnEscape)
    return () => {
      document.removeEventListener('pointerdown', closeOnOutside)
      document.removeEventListener('keydown', closeOnEscape)
    }
  }, [open])

  function choose(nextValue: string) {
    onChange(nextValue)
    setOpen(false)
  }

  return (
    <div className={`platform-select ${className}`.trim()} ref={rootRef}>
      <button
        className="platform-select-trigger"
        type="button"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => setOpen((current) => !current)}
      >
        <span className="platform-select-value"><PlatformIcon platform={value} /><span>{selectedLabel}</span></span>
        <span className="platform-select-chevron" aria-hidden="true">⌄</span>
      </button>
      {open && (
        <div className="platform-select-menu" role="listbox" aria-label={allLabel}>
          <button
            className={`platform-select-option ${!value ? 'selected' : ''}`}
            type="button"
            role="option"
            aria-selected={!value}
            onClick={() => choose('')}
          >
            <PlatformIcon platform="" />
            <span>{allLabel}</span>
          </button>
          {options.map((platform) => (
            <button
              className={`platform-select-option ${value === platform ? 'selected' : ''}`}
              type="button"
              role="option"
              aria-selected={value === platform}
              key={platform}
              onClick={() => choose(platform)}
            >
              <PlatformIcon platform={platform} />
              <span>{platform}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function platformIconKey(platform: string) {
  return platform.toLocaleLowerCase().replace(/[^a-z0-9]+/g, '-') || 'all'
}

function ConversationWorkspace({
  conversations,
  projectGroups,
  total,
  hasMore,
  loadingMore,
  platformNames,
  projects,
  query,
  platformFilter,
  projectFilter,
  starredOnly,
  groupByProject,
  sort,
  selectedId,
  onQuery,
  onPlatform,
  onProject,
  onStarredOnly,
  onGroupByProject,
  onSort,
  onSelect,
  onToggleStar,
  onLoadMore,
}: {
  conversations: ConversationListItem[]
  projectGroups: ConversationProjectGroup[]
  total: number
  hasMore: boolean
  loadingMore: boolean
  platformNames: string[]
  projects: ProjectSummary[]
  query: string
  platformFilter: string
  projectFilter: string
  starredOnly: boolean
  groupByProject: boolean
  sort: string
  selectedId: number | null
  onQuery: (value: string) => void
  onPlatform: (value: string) => void
  onProject: (value: string) => void
  onStarredOnly: (value: boolean) => void
  onGroupByProject: (value: boolean) => void
  onSort: (value: string) => void
  onSelect: (id: number) => void
  onToggleStar: (id: number, next: boolean) => void
  onLoadMore: () => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header"><h2>对话库</h2></header>
      <div className={`filters ${isLocalAgentPlatform(platformFilter) ? 'local-agent-filters' : ''}`}>
        <input value={query} onChange={(event) => onQuery(event.target.value)} placeholder="搜索标题、内容、标签、项目、摘要" />
        <PlatformSelect
          value={platformFilter}
          options={platformNames}
          onChange={(nextPlatform) => {
            onPlatform(nextPlatform)
            if (isLocalAgentPlatform(nextPlatform)) onProject('')
          }}
        />
        {!isLocalAgentPlatform(platformFilter) && (
          <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
            <option value="">全部项目</option>
            {projects.map((project) => (
              <option key={project.name} value={project.name}>
                {project.name}
              </option>
            ))}
          </select>
        )}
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
        projectGroups={projectGroups}
        total={total}
        hasMore={hasMore}
        loadingMore={loadingMore}
        query={query}
        platformFilter={platformFilter}
        groupByProject={groupByProject}
        starredOnly={starredOnly}
        onStarredOnly={onStarredOnly}
        sort={sort}
        selectedId={selectedId}
        onSelect={onSelect}
        onToggleStar={onToggleStar}
        onGroupByProject={onGroupByProject}
        onLoadMore={onLoadMore}
      />
    </section>
  )
}

function ConversationList({
  conversations,
  projectGroups,
  total,
  hasMore,
  loadingMore,
  query,
  platformFilter,
  groupByProject,
  starredOnly,
  onStarredOnly,
  sort,
  selectedId,
  onSelect,
  onToggleStar,
  onGroupByProject,
  onLoadMore,
}: {
  conversations: ConversationListItem[]
  projectGroups: ConversationProjectGroup[]
  total: number
  hasMore: boolean
  loadingMore: boolean
  query: string
  platformFilter: string
  groupByProject: boolean
  starredOnly: boolean
  onStarredOnly: (value: boolean) => void
  sort: string
  selectedId: number | null
  onSelect: (id: number) => void
  onToggleStar: (id: number, next: boolean) => void
  onGroupByProject: (value: boolean) => void
  onLoadMore: () => void
}) {
  const listSentinelRef = useRef<HTMLDivElement | null>(null)
  const groupLocalAgentSessions = isLocalAgentPlatform(platformFilter)

  // 触底自动翻页：哨兵进入视口就取下一页。
  useEffect(() => {
    const el = listSentinelRef.current
    if (!el || !hasMore || loadingMore) return
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) onLoadMore()
      },
      { rootMargin: '300px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [hasMore, loadingMore, conversations.length, onLoadMore])

  if (!conversations.length) return <EmptyState title="没有匹配对话" body="换一个关键词，或者清空平台、标签和项目筛选。" />
  if (groupLocalAgentSessions && groupByProject) {
    const groupKey = [
      platformFilter,
      starredOnly ? 'starred' : 'all',
      sort,
      query,
      projectGroups.map((item) => `${item.workspace_path ?? item.project}:${item.conversation_count}`).join('|'),
    ].join('::')
    return (
      <AgentProjectCollections
        key={groupKey}
        groups={projectGroups}
        loadedCount={conversations.length}
        total={total}
        hasMore={hasMore}
        loadingMore={loadingMore}
        query={query}
        platformFilter={platformFilter}
        starredOnly={starredOnly}
        sort={sort}
        selectedId={selectedId}
        onSelect={onSelect}
        onToggleStar={onToggleStar}
        onStarredOnly={onStarredOnly}
        groupByProject={groupByProject}
        onGroupByProject={onGroupByProject}
        loadMoreRef={listSentinelRef}
      />
    )
  }
  return (
    <>
      <div className="list-toolbar">
        <span className="list-toolbar-spacer" aria-hidden="true" />
        <div className="list-toolbar-actions">
          <span className="conversation-count">{conversations.length}/{total}</span>
          {groupLocalAgentSessions && <ProjectViewToggle enabled={groupByProject} onChange={onGroupByProject} />}
          <StarFilterIcon starredOnly={starredOnly} onChange={onStarredOnly} />
        </div>
      </div>
      <div className="conversation-grid">
        {conversations.map((item) => (
          <ConversationCard
            item={item}
            query={query}
            selectedId={selectedId}
            onSelect={onSelect}
            onToggleStar={onToggleStar}
            key={item.id}
          />
        ))}
      </div>
      {hasMore && (
        <div className="load-more-sentinel" ref={listSentinelRef}>
          <span>{loadingMore ? '正在加载下一页…' : ''}</span>
        </div>
      )}
    </>
  )
}

function StarFilterIcon({ starredOnly, onChange }: { starredOnly: boolean; onChange: (value: boolean) => void }) {
  return (
    <button
      className={`star-filter star-filter-icon ${starredOnly ? 'on' : ''}`}
      type="button"
      aria-label="仅显示收藏的对话"
      aria-pressed={starredOnly}
      title="仅显示收藏"
      onClick={() => onChange(!starredOnly)}
    >
      {starredOnly ? '★' : '☆'}
    </button>
  )
}

function ProjectViewToggle({ enabled, onChange }: { enabled: boolean; onChange: (next: boolean) => void }) {
  return (
    <button
      className={`project-view-toggle ${enabled ? 'on' : ''}`}
      type="button"
      role="switch"
      aria-checked={enabled}
      title={enabled ? '关闭按项目归类，直接查看对话' : '开启按项目归类'}
      onClick={() => onChange(!enabled)}
    >
      按项目
    </button>
  )
}

type AgentProjectPageState = {
  items: ConversationListItem[]
  hasMore: boolean
  loading: boolean
  error: string | null
}

function AgentProjectCollections({
  groups,
  loadedCount,
  total,
  hasMore,
  loadingMore,
  query,
  platformFilter,
  starredOnly,
  sort,
  selectedId,
  onSelect,
  onToggleStar,
  onStarredOnly,
  groupByProject,
  onGroupByProject,
  loadMoreRef,
}: {
  groups: ConversationProjectGroup[]
  loadedCount: number
  total: number
  hasMore: boolean
  loadingMore: boolean
  query: string
  platformFilter: string
  starredOnly: boolean
  sort: string
  selectedId: number | null
  onSelect: (id: number) => void
  onToggleStar: (id: number, next: boolean) => void
  onStarredOnly: (value: boolean) => void
  groupByProject: boolean
  onGroupByProject: (value: boolean) => void
  loadMoreRef: React.RefObject<HTMLDivElement | null>
}) {
  const [expandedProjects, setExpandedProjects] = useState<Set<string>>(new Set())
  const [projectPages, setProjectPages] = useState<Record<string, AgentProjectPageState>>({})
  const projectLoadMoreRefs = useRef<Record<string, HTMLDivElement | null>>({})
  const loadProjectRef = useRef<((group: ConversationProjectGroup, append?: boolean) => Promise<void>) | null>(null)

  useEffect(() => {
    const observers: IntersectionObserver[] = []
    groups.forEach((group) => {
      const projectKey = group.workspace_path
        ? `workspace:${group.workspace_path.toLocaleLowerCase()}`
        : `project:${group.project.toLocaleLowerCase() || '__unassigned__'}`
      const page = projectPages[projectKey]
      const el = projectLoadMoreRefs.current[projectKey]
      if (!el || !page?.hasMore || page.loading) return
      const observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting)) void loadProjectRef.current?.(group, true)
        },
        { rootMargin: '180px' },
      )
      observer.observe(el)
      observers.push(observer)
    })
    return () => observers.forEach((observer) => observer.disconnect())
  }, [groups, projectPages])

  async function loadProject(group: ConversationProjectGroup, append = false) {
    const projectKey = group.workspace_path
      ? `workspace:${group.workspace_path.toLocaleLowerCase()}`
      : `project:${group.project.toLocaleLowerCase() || '__unassigned__'}`
    const currentPage = projectPages[projectKey]
    if (currentPage?.loading) return
    setProjectPages((current) => ({
      ...current,
      [projectKey]: {
        items: current[projectKey]?.items ?? [],
        hasMore: current[projectKey]?.hasMore ?? false,
        loading: true,
        error: null,
      },
    }))
    try {
      const offset = append ? currentPage?.items.length ?? 0 : 0
      const params = new URLSearchParams({
        platform: platformFilter,
        limit: String(conversationPageSize),
        offset: String(offset),
        sort,
      })
      if (group.workspace_path) params.set('workspace_path', group.workspace_path)
      else if (group.project) params.set('project', group.project)
      else params.set('unassigned_project', 'true')
      if (starredOnly) params.set('starred', 'true')
      if (query.trim()) params.set('q', query.trim())
      const response = await fetch(`${API_BASE}/conversations/page?${params}`)
      if (!response.ok) throw new Error(`项目对话请求失败：${response.status}`)
      const page = (await response.json()) as ConversationPage
      setProjectPages((current) => ({
        ...current,
        [projectKey]: {
          items: append ? [...(current[projectKey]?.items ?? []), ...page.items] : page.items,
          hasMore: page.has_more,
          loading: false,
          error: null,
        },
      }))
    } catch (cause) {
      setProjectPages((current) => ({
        ...current,
        [projectKey]: {
          items: current[projectKey]?.items ?? [],
          hasMore: current[projectKey]?.hasMore ?? false,
          loading: false,
          error: cause instanceof Error ? cause.message : '项目对话加载失败',
        },
      }))
    }
  }

  loadProjectRef.current = loadProject

  function toggleProject(group: ConversationProjectGroup) {
    const projectKey = group.workspace_path
      ? `workspace:${group.workspace_path.toLocaleLowerCase()}`
      : `project:${group.project.toLocaleLowerCase() || '__unassigned__'}`
    const opening = !expandedProjects.has(projectKey)
    setExpandedProjects((current) => {
      const next = new Set(current)
      if (opening) next.add(projectKey)
      else next.delete(projectKey)
      return next
    })
    if (opening && !projectPages[projectKey]) void loadProject(group)
  }

  function toggleProjectStar(projectKey: string, id: number, next: boolean) {
    onToggleStar(id, next)
    setProjectPages((current) => {
      const page = current[projectKey]
      if (!page) return current
      const items = starredOnly && !next
        ? page.items.filter((item) => item.id !== id)
        : page.items.map((item) => (item.id === id ? { ...item, starred: next } : item))
      return { ...current, [projectKey]: { ...page, items } }
    })
  }

  return (
    <>
      <div className="list-toolbar">
        <span className="list-toolbar-spacer" aria-hidden="true" />
        <div className="list-toolbar-actions">
          <span className="conversation-count">{loadedCount}/{total}</span>
          <ProjectViewToggle enabled={groupByProject} onChange={onGroupByProject} />
          <StarFilterIcon starredOnly={starredOnly} onChange={onStarredOnly} />
        </div>
      </div>
      <div className="project-collections">
        {groups.map((group) => {
          const projectKey = group.workspace_path
            ? `workspace:${group.workspace_path.toLocaleLowerCase()}`
            : `project:${group.project.toLocaleLowerCase() || '__unassigned__'}`
          const expanded = expandedProjects.has(projectKey)
          const page = projectPages[projectKey]
          return (
            <section className={`project-collection ${expanded ? 'expanded' : ''}`} key={projectKey}>
              <button
                className="project-collection-toggle"
                type="button"
                aria-expanded={expanded}
                title={group.workspace_path || undefined}
                onClick={() => toggleProject(group)}
              >
                <strong>{group.project || '未归档'}</strong>
                <span className="project-count">{group.conversation_count}</span>
                <span className="project-chevron" aria-hidden>{expanded ? '⌃' : '⌄'}</span>
              </button>
              {expanded && (
                <div className="project-collection-body">
                  {page?.error ? (
                    <div className="project-load-state error-inline">
                      <span>{page.error}</span>
                      <button className="secondary compact-button" type="button" onClick={() => void loadProject(group)}>
                        重试
                      </button>
                    </div>
                  ) : page?.items.length ? (
                    <>
                      <div className="conversation-grid">
                        {page.items.map((item) => (
                          <ConversationCard
                            item={item}
                            query={query}
                            selectedId={selectedId}
                            onSelect={onSelect}
                            onToggleStar={(id, next) => toggleProjectStar(projectKey, id, next)}
                            key={item.id}
                          />
                        ))}
                      </div>
                      {page.hasMore && (
                        <div
                          className="project-load-more load-more-sentinel"
                          ref={(node) => { projectLoadMoreRefs.current[projectKey] = node }}
                        >
                          <span>{page.loading ? '正在加载下一页…' : ''}</span>
                        </div>
                      )}
                    </>
                  ) : page?.loading ? (
                    <div className="project-load-state">正在加载项目对话...</div>
                  ) : (
                    <div className="project-load-state">这个项目下没有匹配的对话。</div>
                  )}
                </div>
              )}
            </section>
          )
        })}
      </div>
      {hasMore && (
        <div className="load-more-sentinel" ref={loadMoreRef}>
          <span>{loadingMore ? '正在加载下一页…' : ''}</span>
        </div>
      )}
    </>
  )
}

function ConversationCard({
  item,
  query,
  selectedId,
  onSelect,
  onToggleStar,
}: {
  item: ConversationListItem
  query: string
  selectedId: number | null
  onSelect: (id: number) => void
  onToggleStar: (id: number, next: boolean) => void
}) {
  return (
    <article className={`conversation-card ${item.id === selectedId ? 'selected' : ''}`}>
      <button
        type="button"
        className={`star-toggle ${item.starred ? 'on' : ''}`}
        title={item.starred ? '取消收藏' : '收藏'}
        onClick={(event) => {
          event.stopPropagation()
          onToggleStar(item.id, !item.starred)
        }}
      >
        {item.starred ? '★' : '☆'}
      </button>
      <button type="button" className="card-main" onClick={() => onSelect(item.id)}>
        <h3>{highlight(item.title, query)}</h3>
        <p>{highlight(item.summary || item.original_title || '暂无摘要，打开详情查看完整原始消息。', query)}</p>
      </button>
      <div className="card-meta">
        <span>{item.platform}</span>
        <span>{item.message_count} 条</span>
        <span>{item.project || '未归档'}</span>
        <span>{formatDate(item.updated_at ?? item.created_at ?? item.imported_at)}</span>
      </div>
    </article>
  )
}

function TimelineView({
  timeline,
  grain,
  onGrain,
  onSelect,
  onProject,
}: {
  timeline: TimelineItem[]
  grain: 'day' | 'week' | 'month'
  onGrain: (value: 'day' | 'week' | 'month') => void
  onSelect: (id: number) => void
  onProject: (project: string) => void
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
  enhancedQuery,
  platformNames,
  projects,
  platformFilter,
  projectFilter,
  timeRange,
  onQuery,
  onPlatform,
  onProject,
  onTimeRange,
  onSearch,
  onSelect,
}: {
  results: EnhancedSearchResult[]
  enhancedQuery: string
  platformNames: string[]
  projects: ProjectSummary[]
  platformFilter: string
  projectFilter: string
  timeRange: string
  onQuery: (value: string) => void
  onPlatform: (value: string) => void
  onProject: (value: string) => void
  onTimeRange: (value: string) => void
  onSearch: () => void
  onSelect: (id: number, messageId?: number | null) => void
}) {
  return (
    <section className="page-grid">
      <header className="page-header"><h2>搜索</h2></header>
      <div className="filters">
        <input value={enhancedQuery} onChange={(event) => onQuery(event.target.value)} onKeyDown={(event) => event.key === 'Enter' && onSearch()} placeholder="搜索标题、原文、摘要、标签、项目、待办、知识" />
        <PlatformSelect value={platformFilter} options={platformNames} onChange={onPlatform} />
        <select value={projectFilter} onChange={(event) => onProject(event.target.value)}>
          <option value="">全部项目</option>
          {projects.map((project) => (
            <option key={project.name} value={project.name}>
              {project.name}
            </option>
          ))}
        </select>
        <select value={timeRange} onChange={(event) => onTimeRange(event.target.value)}>
          <option value="">全部时间</option>
          <option value="7">最近 7 天</option>
          <option value="30">最近 30 天</option>
          <option value="90">最近 90 天</option>
          <option value="365">最近一年</option>
        </select>
        <button className="primary compact-button" type="button" disabled={!enhancedQuery.trim()} onClick={onSearch}>搜索</button>
      </div>
      <Panel title="搜索结果">
        {results.length ? (
          <SearchResultList results={results} query={enhancedQuery} onSelect={onSelect} />
        ) : enhancedQuery.trim() ? (
          <EmptyState title="没有匹配结果" body="换一个关键词，或清空平台、标签和项目筛选后再搜索。" />
        ) : (
          <EmptyState title="输入关键词开始搜索" body="会检索标题、原始对话、清洗文本、摘要、标签和项目。" />
        )}
      </Panel>
    </section>
  )
}

function SearchResultList({ results, query, onSelect }: { results: EnhancedSearchResult[]; query: string; onSelect: (id: number, messageId?: number | null) => void }) {
  return (
    <div className="search-results">
      {results.map((item) => (
        <article className="search-row" key={`${item.conversation_id}-${item.match_type}`}>
          <button type="button" className="asset-main" onClick={() => onSelect(item.conversation_id, item.message_id)}>
            <div className="job-main">
              <span className="status-pill">{searchMatchName(item.match_type)}</span>
              <small>score {item.score}</small>
            </div>
            <strong>{highlight(item.title, query)}</strong>
            <p>{highlight(item.snippet, query)}</p>
            <small>{item.platform} / {item.project || '未归档'} / {formatDate(item.updated_at ?? item.created_at)}</small>
          </button>
        </article>
      ))}
    </div>
  )
}

function SettingsView({
  appSettings,
  dataQuality,
  debugSnapshot,
  repairingDataQuality,
  savingPreferences,
  savingAI,
  testingAI,
  onRefreshDebug,
  onRefreshDataQuality,
  onRepairMojibake,
  onSavePreferences,
  onSaveAI,
  onTestAI,
}: {
  appSettings: AppSettings | null
  dataQuality: DataQualityReport | null
  debugSnapshot: DebugSnapshot | null
  repairingDataQuality: 'preview' | 'apply' | null
  savingPreferences: boolean
  savingAI: 'llm' | 'embedding' | null
  testingAI: 'llm' | 'embedding' | null
  onRefreshDebug: () => void
  onRefreshDataQuality: () => void
  onRepairMojibake: (dryRun: boolean) => void
  onSavePreferences: (value: AppPreferences) => void
  onSaveAI: (kind: 'llm' | 'embedding', value: Partial<LLMSettings> | Partial<EmbeddingSettings>) => void
  onTestAI: (kind: 'llm' | 'embedding') => void
}) {
  const [showDebug, setShowDebug] = useState(false)
  const [backupReminderEnabled, setBackupReminderEnabled] = useState(true)
  const [autoWeeklyReport, setAutoWeeklyReport] = useState(false)
  const [autoBackupEnabled, setAutoBackupEnabled] = useState(false)
  const [backupDir, setBackupDir] = useState('')
  // AI 服务(LLM / Embedding API)草稿。api_key 留空 = 保持已存 key 不变。
  const [llmBaseUrl, setLlmBaseUrl] = useState('')
  const [llmModel, setLlmModel] = useState('')
  const [llmApiKey, setLlmApiKey] = useState('')
  const [llmTemperature, setLlmTemperature] = useState('0.2')
  const [llmMaxTokens, setLlmMaxTokens] = useState('1200')
  const [llmTimeout, setLlmTimeout] = useState('60')
  const [showEmbedding, setShowEmbedding] = useState(false)
  const [embProvider, setEmbProvider] = useState('local_hashing')
  const [embBaseUrl, setEmbBaseUrl] = useState('')
  const [embModel, setEmbModel] = useState('')
  const [embApiKey, setEmbApiKey] = useState('')
  const [embDimensions, setEmbDimensions] = useState('0')

  useEffect(() => {
    if (!appSettings) return
    setBackupReminderEnabled(appSettings.backup_reminder_enabled ?? true)
    setAutoWeeklyReport(appSettings.auto_weekly_report ?? false)
    setAutoBackupEnabled(appSettings.auto_backup_enabled ?? false)
    setBackupDir(appSettings.backup_dir ?? '')
    setLlmBaseUrl(appSettings.llm.base_url ?? '')
    setLlmModel(appSettings.llm.model ?? '')
    setLlmApiKey('')
    setLlmTemperature(String(appSettings.llm.temperature ?? 0.2))
    setLlmMaxTokens(String(appSettings.llm.max_output_tokens ?? 1200))
    setLlmTimeout(String(appSettings.llm.timeout_seconds ?? 60))
    setEmbProvider(appSettings.embedding.provider ?? 'local_hashing')
    setEmbBaseUrl(appSettings.embedding.base_url ?? '')
    setEmbModel(appSettings.embedding.provider === 'local_hashing' ? '' : appSettings.embedding.model ?? '')
    setEmbApiKey('')
    setEmbDimensions(String(appSettings.embedding.dimensions ?? 0))
  }, [appSettings])

  function buildLLMPayload(clearApiKey = false): Partial<LLMSettings> {
    return {
      provider: 'openai_compatible',
      base_url: llmBaseUrl.trim(),
      model: llmModel.trim(),
      api_key: llmApiKey.trim(),
      temperature: clampNumber(llmTemperature, 0, 2, 0.2),
      max_output_tokens: Math.round(clampNumber(llmMaxTokens, 100, 100000, 1200)),
      timeout_seconds: Math.round(clampNumber(llmTimeout, 5, 600, 60)),
      clear_api_key: clearApiKey,
    }
  }

  function buildEmbeddingPayload(): Partial<EmbeddingSettings> {
    if (embProvider === 'local_hashing') return { provider: 'local_hashing' }
    return {
      provider: 'openai_compatible',
      base_url: embBaseUrl.trim(),
      model: embModel.trim(),
      api_key: embApiKey.trim(),
      dimensions: Math.round(clampNumber(embDimensions, 0, 8192, 0)),
      timeout_seconds: 60,
    }
  }

  function savePreferences() {
    onSavePreferences({
      // 分析并发已从界面移除（属于进阶模式），但后端模型必填，这里回传当前值。
      analysis_concurrency: appSettings?.analysis_concurrency ?? 1,
      backup_reminder_enabled: backupReminderEnabled,
      auto_weekly_report: autoWeeklyReport,
      auto_backup_enabled: autoBackupEnabled,
      backup_dir: backupDir.trim(),
    })
  }

  return (
    <section className="page-grid">
      <header className="page-header"><h2>设置</h2></header>
      <div className="two-column">
        <Panel
          title="AI 服务（LLM API）"
          action={
            <div className="panel-actions">
              <button
                className="secondary compact-button"
                type="button"
                disabled={testingAI !== null || savingAI !== null}
                onClick={() => onTestAI('llm')}
              >
                {testingAI === 'llm' ? '测试中…' : '测试连接'}
              </button>
              <button
                className="primary compact-button"
                type="button"
                disabled={savingAI !== null}
                onClick={() => onSaveAI('llm', buildLLMPayload())}
              >
                {savingAI === 'llm' ? '保存中…' : '保存'}
              </button>
            </div>
          }
        >
          <div className="settings-form">
            <label>
              <span>Base URL（如 https://api.deepseek.com/v1）</span>
              <input value={llmBaseUrl} onChange={(event) => setLlmBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" />
            </label>
            <label>
              <span>模型名</span>
              <input value={llmModel} onChange={(event) => setLlmModel(event.target.value)} placeholder="例如 deepseek-chat" />
            </label>
            <label>
              <span>
                API Key
                {appSettings?.llm.api_key_configured && (
                  <button
                    className="linklike key-clear"
                    type="button"
                    onClick={() => onSaveAI('llm', buildLLMPayload(true))}
                  >
                    清除已存 Key
                  </button>
                )}
              </span>
              <input
                type="password"
                value={llmApiKey}
                onChange={(event) => setLlmApiKey(event.target.value)}
                placeholder={appSettings?.llm.api_key_configured ? '已配置 —— 留空保持不变' : '粘贴 API Key'}
              />
            </label>
            <div className="field-row">
              <label>
                <span>temperature</span>
                <input value={llmTemperature} onChange={(event) => setLlmTemperature(event.target.value)} inputMode="decimal" />
              </label>
              <label>
                <span>最大输出 tokens</span>
                <input value={llmMaxTokens} onChange={(event) => setLlmMaxTokens(event.target.value)} inputMode="numeric" />
              </label>
              <label>
                <span>超时（秒）</span>
                <input value={llmTimeout} onChange={(event) => setLlmTimeout(event.target.value)} inputMode="numeric" />
              </label>
            </div>
            <div className="subhead-line">
              <button className="linklike" type="button" onClick={() => setShowEmbedding((current) => !current)}>
                {showEmbedding ? '收起 Embedding 设置' : 'Embedding 设置（进阶语义检索用，可选）'}
              </button>
            </div>
            {showEmbedding && (
              <>
                <p className="muted">
                  语义检索接口默认不挂载（需 AIMEM_ADVANCED=1）。默认的本地哈希向量完全离线、无需配置；仅当想用远程
                  Embedding 模型时才需要填。
                </p>
                <label>
                  <span>向量方案</span>
                  <select value={embProvider} onChange={(event) => setEmbProvider(event.target.value)}>
                    <option value="local_hashing">本地哈希（离线，无需配置）</option>
                    <option value="openai_compatible">OpenAI 兼容 API</option>
                  </select>
                </label>
                {embProvider === 'openai_compatible' && (
                  <>
                    <label>
                      <span>Base URL</span>
                      <input value={embBaseUrl} onChange={(event) => setEmbBaseUrl(event.target.value)} placeholder="https://api.example.com/v1" />
                    </label>
                    <label>
                      <span>模型名</span>
                      <input value={embModel} onChange={(event) => setEmbModel(event.target.value)} placeholder="例如 text-embedding-3-small" />
                    </label>
                    <label>
                      <span>
                        API Key
                        {appSettings?.embedding.api_key_configured && (
                          <button
                            className="linklike key-clear"
                            type="button"
                            onClick={() => onSaveAI('embedding', { ...buildEmbeddingPayload(), clear_api_key: true })}
                          >
                            清除已存 Key
                          </button>
                        )}
                      </span>
                      <input
                        type="password"
                        value={embApiKey}
                        onChange={(event) => setEmbApiKey(event.target.value)}
                        placeholder={appSettings?.embedding.api_key_configured ? '已配置 —— 留空保持不变' : '粘贴 API Key'}
                      />
                    </label>
                    <label>
                      <span>向量维度（0 = 用模型默认）</span>
                      <input value={embDimensions} onChange={(event) => setEmbDimensions(event.target.value)} inputMode="numeric" />
                    </label>
                  </>
                )}
                <div className="panel-actions">
                  <button
                    className="secondary compact-button"
                    type="button"
                    disabled={testingAI !== null || savingAI !== null}
                    onClick={() => onTestAI('embedding')}
                  >
                    {testingAI === 'embedding' ? '测试中…' : '测试连接'}
                  </button>
                  <button
                    className="primary compact-button"
                    type="button"
                    disabled={savingAI !== null}
                    onClick={() => onSaveAI('embedding', buildEmbeddingPayload())}
                  >
                    {savingAI === 'embedding' ? '保存中…' : '保存 Embedding'}
                  </button>
                </div>
              </>
            )}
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
            <div className="toggle-list">
              <label>
                <input type="checkbox" checked={backupReminderEnabled} onChange={(event) => setBackupReminderEnabled(event.target.checked)} />
                <span>显示备份提醒</span>
              </label>
              <label>
                <input type="checkbox" checked={autoWeeklyReport} onChange={(event) => setAutoWeeklyReport(event.target.checked)} />
                <span>每周自动生成周报</span>
              </label>
              <label>
                <input type="checkbox" checked={autoBackupEnabled} onChange={(event) => setAutoBackupEnabled(event.target.checked)} />
                <span>每周自动备份数据库（滚动保留 5 份）</span>
              </label>
            </div>
            {autoBackupEnabled && (
              <label>
                <span>备份目录（留空 = 数据目录下的 backups；填 OneDrive / NAS 路径即自动异地）</span>
                <input value={backupDir} onChange={(event) => setBackupDir(event.target.value)} placeholder="例如 D:\OneDrive\OmniSessionBackups" />
              </label>
            )}
            <p className="muted">数据库：{appSettings?.database_path ?? '未知'}</p>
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
      </div>
      {!showDebug ? (
        <section className="debug-collapsed">
          <div>
            <strong>调试信息</strong>
            <span>
              最近导入、分析和错误日志
              {debugSnapshot && debugSnapshot.errors.length > 0 ? `，有 ${debugSnapshot.errors.length} 条最近错误` : ''}
            </span>
          </div>
          <button className="secondary compact-button" type="button" onClick={() => setShowDebug(true)}>
            展开
          </button>
        </section>
      ) : (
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
              <button className="secondary compact-button" type="button" onClick={() => setShowDebug(false)}>
                收起
              </button>
            </div>
          }
        >
          {debugSnapshot ? (
            <>
              <div className="settings-readout">
                <span>生成时间：{formatDate(debugSnapshot.generated_at)}</span>
                <span>数据库：{debugSnapshot.database_path}</span>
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
            <EmptyState title="调试信息未加载" body="点击刷新后会读取最近导入、分析和错误日志。" />
          )}
        </Panel>
      )}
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
            <ReportCharts stats={latest.stats} />
            <pre>{latest.markdown}</pre>
          </article>
        </div>
      ) : (
        <EmptyState title="还没有复盘报告" body="点击今日、本周或月度生成按钮，系统会基于已导入和已分析对话生成 Markdown 报告。" />
      )}
    </section>
  )
}

// 报告图表:stats_json 里已有每日节奏与活跃时段数据,这里画成真图表(纯 CSS,零依赖)。
const HEATMAP_SEGMENTS = ['凌晨', '上午', '下午', '晚上']
const WEEKDAY_NAMES = ['周一', '周二', '周三', '周四', '周五', '周六', '周日']

function ReportCharts({ stats }: { stats: Record<string, unknown> }) {
  const daily = (stats?.daily_counts ?? {}) as Record<string, number>
  const heatmap = (stats?.heatmap ?? {}) as Record<string, number[]>
  const dailyEntries = Object.entries(daily)
  const dailyMax = Math.max(1, ...dailyEntries.map(([, count]) => count))
  const heatMax = Math.max(1, ...WEEKDAY_NAMES.flatMap((day) => heatmap[day] ?? []))
  const hasHeatmap = WEEKDAY_NAMES.some((day) => (heatmap[day] ?? []).some((cell) => cell > 0))
  if (!dailyEntries.length && !hasHeatmap) return null
  return (
    <div className="report-charts">
      {dailyEntries.length > 0 && (
        <div className="chart-block">
          <small>每日对话数</small>
          <div className="daily-bars">
            {dailyEntries.map(([day, count]) => (
              <div className="daily-bar" key={day} title={`${day}：${count} 场`}>
                <div className="daily-bar-fill" style={{ height: `${Math.max(6, (count / dailyMax) * 100)}%` }} />
                <span>{day.slice(5)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
      {hasHeatmap && (
        <div className="chart-block">
          <small>活跃时段</small>
          <div className="heatmap-grid">
            <span />
            {HEATMAP_SEGMENTS.map((segment) => (
              <span className="heatmap-label" key={segment}>
                {segment}
              </span>
            ))}
            {WEEKDAY_NAMES.map((day) => (
              <Fragment key={day}>
                <span className="heatmap-label">{day}</span>
                {(heatmap[day] ?? [0, 0, 0, 0]).map((count, segmentIndex) => (
                  <span
                    className="heatmap-cell"
                    key={`${day}-${segmentIndex}`}
                    title={`${day} ${HEATMAP_SEGMENTS[segmentIndex]}：${count} 场`}
                    style={{ background: `rgba(212, 208, 200, ${count ? 0.12 + (count / heatMax) * 0.55 : 0.03})` }}
                  >
                    {count || ''}
                  </span>
                ))}
              </Fragment>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

function ImportView({
  importingKind,
  health,
  syncStatus,
  downloadWatch,
  extensionStatus,
  requestingSync,
  onRequestSync,
  onOpenInstallGuide,
  backupInfo,
  restoringBackup,
  exportingBackup,
  onUpload,
  onScan,
  onExportBackup,
  onRestore,
}: {
  importingKind: ProviderKind | null
  health: 'checking' | 'ok' | 'offline'
  syncStatus: SourceSyncStatus[]
  downloadWatch: DownloadWatchStatus | null
  extensionStatus: ExtensionStatus | null
  requestingSync: string | null
  onRequestSync: (platform: string, url: string) => void
  onOpenInstallGuide: () => void
  backupInfo: BackupInfo | null
  restoringBackup: boolean
  exportingBackup: boolean
  onUpload: (file: File, provider: Provider) => void
  onScan: (provider: Provider) => void
  onExportBackup: () => void
  onRestore: (file: File) => void
}) {
  const recentAutoImports = (downloadWatch?.recent ?? []).filter((item) => item.status !== 'baseline').slice(0, 3)
  return (
    <section className="page-grid">
      <header className="page-header"><h2>导入与备份</h2></header>
      <section className="panel quick-import-panel">
        <div className="quick-import-bar">
          <div className="panel-actions">
            <button className="primary compact-button" type="button" disabled={requestingSync !== null} onClick={() => onRequestSync('chatgpt', 'https://chatgpt.com/')}>
              <span className="button-with-icon"><PlatformIcon platform="ChatGPT" />{requestingSync === 'chatgpt' ? '登记中…' : '导入 ChatGPT'}</span>
            </button>
            <button className="primary compact-button" type="button" disabled={requestingSync !== null} onClick={() => onRequestSync('claude', 'https://claude.ai/settings/data-privacy-controls')}>
              <span className="button-with-icon"><PlatformIcon platform="Claude" />{requestingSync === 'claude' ? '登记中…' : '导入 Claude'}</span>
            </button>
            <button className="primary compact-button" type="button" disabled={requestingSync !== null} onClick={() => onRequestSync('deepseek', 'https://chat.deepseek.com/')}>
              <span className="button-with-icon"><PlatformIcon platform="DeepSeek" />{requestingSync === 'deepseek' ? '登记中…' : '导入 DeepSeek'}</span>
            </button>
            <button className="primary compact-button" type="button" disabled={requestingSync !== null} onClick={() => onRequestSync('gemini', 'https://takeout.google.com/settings/takeout')}>
              <span className="button-with-icon"><PlatformIcon platform="Gemini" />{requestingSync === 'gemini' ? '登记中…' : '导入 Gemini'}</span>
            </button>
          </div>
          <span
            className={`ext-badge ${extensionStatus?.online ? 'on' : 'off'}`}
            title={extensionStatus?.last_seen_at ? `最近心跳：${formatDate(extensionStatus.last_seen_at)}` : '扩展从未连接过'}
          >
            {extensionStatus?.online ? '● 浏览器扩展已连接' : '○ 浏览器扩展未连接'}
          </span>
        </div>
        {!extensionStatus?.online && (
          <p className="muted quick-import-help">
            还没装扩展？
            <button className="linklike" type="button" onClick={onOpenInstallGuide}>
              打开安装引导（约 1 分钟，免配对）
            </button>
          </p>
        )}
      </section>

      <Panel title="手动导入">
        <div className="import-grid">
          {providers.map((item) => {
            const sync = syncStatus.find((status) => status.kind === item.sourceKind)
            return (
              <article className="import-card" key={item.kind}>
                <div className="import-card-info">
                  <h3><PlatformIcon platform={item.name} /><span>{item.name}</span></h3>
                  <small className={`sync-hint ${sync?.last_sync_at ? '' : 'never'}`}>
                    {formatSyncAge(sync)}
                    {sync?.conversation_count ? `，已存 ${sync.conversation_count} 场` : ''}
                  </small>
                </div>
                {item.endpoint ? (
                  <label className="upload-button">
                    <input
                      type="file"
                      accept={item.accept}
                      disabled={health !== 'ok' || Boolean(importingKind)}
                      onChange={(event) => {
                        const file = event.target.files?.[0]
                        if (file) onUpload(file, item)
                        event.currentTarget.value = ''
                      }}
                    />
                    <span className="secondary compact-button">{importingKind === item.kind ? '导入中…' : '选择文件'}</span>
                  </label>
                ) : (
                  <button
                    className="secondary compact-button"
                    type="button"
                    disabled={health !== 'ok' || Boolean(importingKind)}
                    onClick={() => onScan(item)}
                  >
                    {importingKind === item.kind ? '扫描中…' : '扫描本机'}
                  </button>
                )}
              </article>
            )
          })}
        </div>
        <p className="muted">
          Codex、Claude Code 与 Grok CLI 每 5 分钟自动扫描本机目录；Antigravity 可按需扫描其本机工作区；网页平台的导出包只要落到下载目录（{downloadWatch?.directory ?? '~/Downloads'}）就会被自动导入。
        </p>
        {recentAutoImports.length > 0 && (
          <div className="watch-list">
            {recentAutoImports.map((item) => (
              <div className="watch-row" key={item.path}>
                <span className={`status-pill watch-${item.status}`}>{watchStatusName(item.status)}</span>
                <strong>{item.file_name}</strong>
                <small>
                  {sourceName(item.detected_kind)}
                  {item.updated_at ? ` · ${formatDate(item.updated_at)}` : ''}
                </small>
              </div>
            ))}
          </div>
        )}
      </Panel>

      <Panel
        title="备份"
        action={
          <button className="primary compact-button" type="button" disabled={exportingBackup} onClick={onExportBackup}>
            {exportingBackup ? '导出中…' : '导出备份'}
          </button>
        }
      >
        <div className="subhead-line">
          <span>最近备份：{backupInfo?.latest_backup_at ? formatDate(backupInfo.latest_backup_at) : '暂无'}</span>
          <span>数据库大小：{formatBytes(backupInfo?.database_size_bytes ?? 0)}</span>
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
          <span>{restoringBackup ? '恢复中…' : '选择备份 ZIP 恢复'}</span>
          <small>恢复会用备份覆盖当前本地数据库。</small>
        </label>
      </Panel>
    </section>
  )
}

function DetailView({
  detail,
  loading,
  query,
  projects,
  targetMessageId,
  onTargetConsumed,
  onToggleStar,
  onClose,
  onAssignProject,
  onSaveConversation,
}: {
  detail: ConversationDetail | null
  loading: boolean
  query: string
  projects: ProjectSummary[]
  targetMessageId: number | null
  onTargetConsumed: () => void
  onToggleStar: (id: number, next: boolean) => void
  onClose: () => void
  onAssignProject: (conversationId: number, project: string) => void
  onSaveConversation: (conversationId: number, payload: { title: string; summary: string; project: string }) => void
}) {
  const [titleInput, setTitleInput] = useState('')
  const [summaryInput, setSummaryInput] = useState('')
  const [projectInput, setProjectInput] = useState('')
  const [showEdit, setShowEdit] = useState(false)
  const [showProcess, setShowProcess] = useState(false)
  const [expandedGroups, setExpandedGroups] = useState<Set<number>>(new Set())
  const [hitIndex, setHitIndex] = useState(0)
  const [visibleCount, setVisibleCount] = useState(messagePageSize)
  const loadMoreRef = useRef<HTMLDivElement | null>(null)
  const queryTerms = useMemo(() => query.trim().toLowerCase().split(/\s+/).filter(Boolean), [query])
  const hitIds = useMemo(() => {
    if (!queryTerms.length || !detail) return [] as number[]
    return detail.messages
      .filter((message) => {
        const content = message.content.toLowerCase()
        return queryTerms.every((term) => content.includes(term))
      })
      .map((message) => message.id)
  }, [detail, queryTerms])

  function scrollToMessage(messageId: number) {
    const index = detail?.messages.findIndex((item) => item.id === messageId) ?? -1
    const message = index >= 0 ? detail?.messages[index] : undefined
    if (message && isProcessMessage(message)) setShowProcess(true)
    // 目标可能还没被分页渲染出来:先把可见窗口扩到覆盖目标。
    if (index >= 0) setVisibleCount((current) => (index >= current ? index + Math.ceil(messagePageSize / 2) : current))
    // 目标可能在刚展开的折叠组里,元素要等重渲染后才存在:重试等待而不是一锤子 120ms。
    let attempts = 0
    const tryScroll = () => {
      const el = document.getElementById(`msg-${messageId}`)
      if (el) {
        el.scrollIntoView({ block: 'center' })
        el.classList.add('flash')
        window.setTimeout(() => el.classList.remove('flash'), 1600)
        return
      }
      attempts += 1
      if (attempts < 15) window.setTimeout(tryScroll, 150)
    }
    window.setTimeout(tryScroll, 120)
  }

  // 分页渲染:先渲染前 50 条,触底自动续 50 条。几千条消息的会话不再一次性渲染。
  const totalMessages = detail?.messages.length ?? 0
  const visibleMessages = useMemo(() => (detail?.messages ?? []).slice(0, visibleCount), [detail?.messages, visibleCount])
  const messageSegments = useMemo(() => segmentMessages(visibleMessages), [visibleMessages])
  const processCount = useMemo(() => (detail?.messages ?? []).filter((message) => isProcessMessage(message)).length, [detail?.messages])

  useEffect(() => {
    const el = loadMoreRef.current
    if (!el || visibleCount >= totalMessages) return
    // visibleCount 变化时重建 observer:新一页渲染后哨兵若仍在视口内,重建会立刻再触发一次,直到填满视口。
    const observer = new IntersectionObserver(
      (entries) => {
        if (entries.some((entry) => entry.isIntersecting)) {
          setVisibleCount((current) => Math.min(totalMessages, current + messagePageSize))
        }
      },
      { rootMargin: '240px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [visibleCount, totalMessages, detail?.id])

  // 编辑草稿只跟随字段值变化(不含 tags:它每次响应都是新数组,会把星标操作误判成内容变化)。
  useEffect(() => {
    setTitleInput(detail?.title ?? '')
    setSummaryInput(detail?.summary ?? '')
    setProjectInput(detail?.project ?? '')
  }, [detail?.id, detail?.title, detail?.summary, detail?.project])

  // 折叠/编辑等 UI 状态只在切换对话时重置——收藏切换、保存修正都不应打断阅读。
  useEffect(() => {
    setShowEdit(false)
    setShowProcess(false)
    setExpandedGroups(new Set())
    setHitIndex(0)
    setVisibleCount(messagePageSize)
  }, [detail?.id])

  // 从搜索结果进来:直接滚动到命中的那条消息。
  // 必须声明在 UI 重置 effect 之后:同一次提交里两个 effect 都会跑,
  // 后声明者后执行,这里的 setShowProcess(true) 才不会被上面的 false 覆盖。
  useEffect(() => {
    if (!detail || !targetMessageId) return
    const index = hitIds.indexOf(targetMessageId)
    if (index >= 0) setHitIndex(index)
    scrollToMessage(targetMessageId)
    onTargetConsumed()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [detail?.id])

  if (!detail && !loading) {
    return (
      <div className="detail-empty">
        <h3>选择一场对话</h3>
        <p>右侧会显示原始消息、清洗文本、标签和项目归属。</p>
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
      {/* sticky 头部只留一行:标题 + 操作。其余信息随内容滚动,把空间还给阅读。 */}
      <header className="detail-header">
        <div className="detail-title">
          <p className="eyebrow">
            {detail.platform} · {detail.message_count} 条消息（用户 {detail.user_message_count} / AI {detail.assistant_message_count}）
          </p>
          <h2>{detail.title}</h2>
        </div>
        <div className="detail-actions">
          <button
            type="button"
            className={`star-toggle inline ${detail.starred ? 'on' : ''}`}
            title={detail.starred ? '取消收藏' : '收藏'}
            onClick={() => onToggleStar(detail.id, !detail.starred)}
          >
            {detail.starred ? '★' : '☆'}
          </button>
          <a className="secondary compact-button" href={`${API_BASE}/exports/conversations/${detail.id}/markdown`} target="_blank" rel="noreferrer">
            导出 MD
          </a>
          <button type="button" className="close" onClick={onClose}>
            关闭
          </button>
        </div>
      </header>
      {hitIds.length > 0 && (
        <div className="hit-nav">
          <span>
            “{query}” 命中 {Math.min(hitIndex + 1, hitIds.length)} / {hitIds.length} 处
          </span>
          <button
            type="button"
            onClick={() => {
              const next = (hitIndex - 1 + hitIds.length) % hitIds.length
              setHitIndex(next)
              scrollToMessage(hitIds[next])
            }}
          >
            ↑ 上一处
          </button>
          <button
            type="button"
            onClick={() => {
              const next = (hitIndex + 1) % hitIds.length
              setHitIndex(next)
              scrollToMessage(hitIds[next])
            }}
          >
            ↓ 下一处
          </button>
        </div>
      )}
      <section className="detail-subhead">
        <div className="subhead-line">
          <span>{detail.source_type}</span>
          <span>项目：{detail.project || '未归档'}</span>
          <button className="linklike" type="button" onClick={() => setShowEdit((current) => !current)}>
            {showEdit ? '收起编辑' : '编辑标题 / 摘要 / 项目'}
          </button>
        </div>
      </section>
      {showEdit && (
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
            <label className="wide">
              摘要
              <textarea value={summaryInput} onChange={(event) => setSummaryInput(event.target.value)} rows={3} />
            </label>
            <label className="wide">
              所属项目
              <span className="project-assign">
                <input list="project-names" value={projectInput} onChange={(event) => setProjectInput(event.target.value)} placeholder="所属项目" />
                <datalist id="project-names">
                  {projects.map((project) => (
                    <option key={project.name} value={project.name} />
                  ))}
                </datalist>
                <button className="secondary" type="button" onClick={() => onAssignProject(detail.id, projectInput.trim())}>
                  保存项目
                </button>
              </span>
            </label>
          </div>
        </section>
      )}
      <div className="messages">
        {detail.summary && (
          <article className="message summary">
            <header>
              <strong>摘要</strong>
            </header>
            <p>{detail.summary}</p>
          </article>
        )}
        {processCount > 0 && (
          <div className="process-toolbar">
            <span>包含 {processCount} 条过程记录（工具调用 / 系统事件），默认折叠，优先展示对话。</span>
            <button className="secondary compact-button" type="button" onClick={() => setShowProcess((current) => !current)}>
              {showProcess ? '折叠过程记录' : '展开全部过程记录'}
            </button>
          </div>
        )}
        {messageSegments.map((segment, index) =>
          segment.kind === 'dialogue' ? (
            segment.messages.map((message) => (
              <article className={`message ${message.role}`} key={message.id} id={`msg-${message.id}`}>
                <header>
                  <strong>{roleName(message.role)}</strong>
                  <span>{formatDate(message.created_at)}</span>
                </header>
                <MessageBody content={message.content} />
              </article>
            ))
          ) : showProcess || expandedGroups.has(index) ? (
            <div className="process-group open" key={`group-${index}`}>
              {!showProcess && (
                <button
                  className="process-summary"
                  type="button"
                  onClick={() => setExpandedGroups((current) => {
                    const next = new Set(current)
                    next.delete(index)
                    return next
                  })}
                >
                  ▾ 收起 {segment.messages.length} 条过程记录
                </button>
              )}
              {segment.messages.map((message) => (
                <article className={`message process ${message.role}`} key={message.id} id={`msg-${message.id}`}>
                  <header>
                    <strong>{roleName(message.role)}</strong>
                    <span>{formatDate(message.created_at)}</span>
                  </header>
                  <MessageBody content={message.content} />
                </article>
              ))}
            </div>
          ) : (
            <button
              className="process-summary collapsed"
              type="button"
              key={`group-${index}`}
              onClick={() => setExpandedGroups((current) => new Set(current).add(index))}
            >
              ▸ {segment.messages.length} 条过程记录（{segment.roles.join('、')}）— 点击展开
            </button>
          ),
        )}
        {visibleCount < totalMessages && (
          <div className="load-more-sentinel" ref={loadMoreRef}>
            <span>
              已显示 {Math.min(visibleCount, totalMessages)} / {totalMessages} 条，触底自动加载
            </span>
            <button
              className="secondary compact-button"
              type="button"
              onClick={() => setVisibleCount((current) => Math.min(totalMessages, current + messagePageSize))}
            >
              加载更多
            </button>
          </div>
        )}
      </div>
    </>
  )
}

// 对话主线角色:其余(tool/system/event:*/reasoning/sidechain 等)视为"过程记录",默认折叠。
const DIALOGUE_ROLES = new Set(['user', 'human', 'assistant', 'ai', 'model', 'bot', 'gemini', 'deepseek', 'claude', 'document', 'summary'])

// 旧数据兜底:重扫前入库的 agent 会话里,工具调用/系统注入还挂在 user/assistant 角色上,按内容前缀识别成过程记录。
const PROCESS_CONTENT_RE =
  /^(tool_use:|tool_result:|thinking:|redacted_thinking|function_call|input_text:\s*<|<environment_context|<user_instructions|<user-memories|<permissions|<system-reminder|<command-name|<command-message|<local-command-caveat|<task-notification|caveat: the messages below)/i

function isDialogueRole(role: string) {
  return DIALOGUE_ROLES.has(role.toLowerCase())
}

function isProcessMessage(message: MessageItem) {
  if (!isDialogueRole(message.role)) return true
  return PROCESS_CONTENT_RE.test(message.content.trimStart())
}

type MessageSegment = { kind: 'dialogue' | 'process'; messages: MessageItem[]; roles: string[] }

// 消息正文按 Markdown 渲染:代码块/列表/表格对技术对话至关重要。
const markdownPlugins = [remarkGfm]

// 超长消息默认只渲染前面一段,展开才渲染全文(也显著降低超长对话的渲染成本)。
const LONG_TEXT_LIMIT = 1600
const LONG_TEXT_PREVIEW = 900

function clipContent(content: string, limit: number) {
  let cut = content.slice(0, limit)
  const lastBreak = Math.max(cut.lastIndexOf('\n'), cut.lastIndexOf(' '))
  if (lastBreak > limit * 0.6) cut = cut.slice(0, lastBreak)
  // 截断点落在代码块中间时补上围栏,避免后面的正文全被当成代码渲染。
  if (((cut.match(/```/g) ?? []).length) % 2 === 1) cut += '\n```'
  return cut
}

function MessageBody({ content }: { content: string }) {
  const [expanded, setExpanded] = useState(false)
  const tooLong = content.length > LONG_TEXT_LIMIT
  const shown = tooLong && !expanded ? clipContent(content, LONG_TEXT_PREVIEW) : content
  return (
    <div className="message-body">
      <ReactMarkdown remarkPlugins={markdownPlugins}>{shown}</ReactMarkdown>
      {tooLong && (
        <button className="linklike expand-toggle" type="button" onClick={() => setExpanded((current) => !current)}>
          {expanded ? '▲ 收起长文本' : `▼ 展开全文（共 ${content.length} 字）`}
        </button>
      )}
    </div>
  )
}

function segmentMessages(messages: MessageItem[]): MessageSegment[] {
  const segments: MessageSegment[] = []
  for (const message of messages) {
    const kind = isProcessMessage(message) ? 'process' : 'dialogue'
    const last = segments[segments.length - 1]
    if (last && last.kind === kind) {
      last.messages.push(message)
      if (kind === 'process' && !last.roles.includes(roleName(message.role))) last.roles.push(roleName(message.role))
    } else {
      segments.push({ kind, messages: [message], roles: kind === 'process' ? [roleName(message.role)] : [] })
    }
  }
  return segments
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

function clampNumber(value: string, min: number, max: number, fallback: number) {
  const parsed = Number(value)
  if (!Number.isFinite(parsed)) return fallback
  return Math.min(max, Math.max(min, parsed))
}

function sortedUnique(values: string[]) {
  return Array.from(new Set(values.filter(Boolean))).sort((a, b) => a.localeCompare(b))
}

function workspaceGroupsFromItems(items: ConversationListItem[]) {
  const groups = new Map<string, ConversationProjectGroup>()
  for (const item of items) {
    const workspacePath = (item.workspace_path ?? '').trim().replace(/[\\/]+$/, '')
    const pathParts = workspacePath.split(/[\\/]+/).filter(Boolean)
    const project = workspacePath
      ? pathParts.length === 1 && /^[A-Za-z]:$/.test(pathParts[0]) ? '' : pathParts.at(-1) ?? ''
      : item.project
    const key = workspacePath
      ? `workspace:${workspacePath.toLocaleLowerCase()}`
      : `project:${project.toLocaleLowerCase() || '__unassigned__'}`
    const existing = groups.get(key)
    const activityAt = item.updated_at ?? item.created_at ?? item.imported_at ?? null
    if (existing) {
      existing.conversation_count += 1
      if (activityAt && (!existing.last_updated_at || activityAt > existing.last_updated_at)) {
        existing.last_updated_at = activityAt
      }
    } else {
      groups.set(key, {
        project,
        workspace_path: workspacePath || undefined,
        conversation_count: 1,
        last_updated_at: activityAt,
      })
    }
  }
  return [...groups.values()].sort((left, right) =>
    (right.last_updated_at ?? '').localeCompare(left.last_updated_at ?? ''),
  )
}

function formatSyncAge(sync?: SourceSyncStatus) {
  if (!sync || !sync.last_sync_at) return '从未同步'
  const days = sync.days_since_sync
  if (days === null || days === undefined) return '同步时间未知'
  if (days === 0) return '今天已同步'
  if (days === 1) return '昨天同步'
  return `上次同步 ${days} 天前`
}

function watchStatusName(status: string) {
  switch (status) {
    case 'imported':
      return '已自动导入'
    case 'baseline':
      return '启动前已存在'
    case 'failed':
      return '导入失败'
    default:
      return status
  }
}

function sourceName(kind: string) {
  const names: Record<string, string> = {
    chatgpt: 'ChatGPT',
    gemini: 'Gemini',
    deepseek: 'DeepSeek',
    claude: 'Claude',
    codex: 'Codex',
    claude_code: 'Claude Code',
    antigravity: 'Antigravity',
    grok: 'Grok CLI',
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
    sidechain: '子代理',
    developer: '开发者指令',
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
