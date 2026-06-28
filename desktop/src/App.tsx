import { useEffect, useMemo, useState } from 'react'
import './App.css'

const queryApiBase = new URLSearchParams(window.location.search).get('apiBase')
const API_BASE = queryApiBase ?? import.meta.env.VITE_API_BASE ?? 'http://127.0.0.1:8000/api'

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
  title: string
  created_at?: string | null
  updated_at?: string | null
  message_count: number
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
  metadata: Record<string, unknown>
  messages: MessageItem[]
}

type SearchResult = {
  conversation_id: number
  message_id: number
  title: string
  source_kind: string
  role: string
  snippet: string
}

type DeleteConversationsResponse = {
  deleted_conversations: number
  deleted_messages: number
  detail?: string
}

type Provider = {
  kind: ProviderKind
  sourceKind: string
  name: string
  tag: string
  description: string
  steps: string[]
  exportUrl?: string
  secondaryUrl?: string
  secondaryLabel?: string
  endpoint?: string
  scanEndpoint?: string
  accept?: string
  actionLabel: string
  fileHint?: string
}

const providers: Provider[] = [
  {
    kind: 'chatgpt',
    sourceKind: 'chatgpt',
    name: 'ChatGPT',
    tag: '邮件导出',
    description: '打开 OpenAI 隐私门户，在系统浏览器里登录后提交数据下载请求。OpenAI 通常会把下载链接发送到邮箱。',
    steps: ['打开隐私门户 privacy.openai.com/policies', '点击“提交隐私请求”', '选择“下载我的数据”', '完成登录和请求后等待邮件，把下载到的 ZIP 拖进这里'],
    exportUrl: 'https://privacy.openai.com/policies',
    endpoint: '/imports/chatgpt',
    accept: '.zip,.json,application/zip,application/json',
    actionLabel: '打开 ChatGPT 导出入口',
    fileHint: '支持官方 ZIP 或 conversations.json',
  },
  {
    kind: 'gemini',
    sourceKind: 'gemini',
    name: 'Gemini',
    tag: 'Google Takeout',
    description: '打开 Google Takeout，在系统浏览器里只选择 Gemini Apps 活动记录，然后继续到下一步创建导出。',
    steps: ['打开 takeout.google.com', '先点击“取消全选”', '找到“我的活动记录”，打开“已选择所有活动数据”', '取消全选后只勾选“Gemini Apps”并确认', '滚动到最下面，点击“下一步”，之后按 Google 提示创建导出'],
    exportUrl: 'https://takeout.google.com/',
    endpoint: '/imports/gemini',
    accept: '.zip,.json,.html,.htm,.txt,.md,application/zip,application/json,text/html,text/plain',
    actionLabel: '打开 Gemini Takeout',
    fileHint: '支持 Takeout ZIP、JSON、HTML、TXT、Markdown',
  },
  {
    kind: 'deepseek',
    sourceKind: 'deepseek',
    name: 'DeepSeek',
    tag: '浏览器引导',
    description: '打开 DeepSeek 网页版，在系统浏览器中沿设置路径下载历史对话。应用只引导到导出位置，不接管账号或保存登录状态。',
    steps: ['打开 chat.deepseek.com 并登录', '点击左下角个人区域旁的“...”', '进入“系统设置”', '切换到“数据管理”', '点击“导出所有历史对话”旁的“下载”，下载后把文件拖进这里'],
    exportUrl: 'https://chat.deepseek.com/',
    endpoint: '/imports/deepseek',
    accept: '.zip,.json,.html,.htm,.txt,.md,application/zip,application/json,text/html,text/plain',
    actionLabel: '打开 DeepSeek 并按步骤导出',
    fileHint: '支持 ZIP、JSON、HTML、TXT、Markdown',
  },
  {
    kind: 'codex',
    sourceKind: 'codex',
    name: 'Codex',
    tag: '本地扫描',
    description: '扫描本机 Codex 会话目录，导入用户输入、助手回复、工具事件和命令记录。',
    steps: ['默认扫描 %USERPROFILE%\\.codex\\sessions', '只读取本地 JSONL 文件，不访问云端账号'],
    scanEndpoint: '/imports/codex/scan',
    actionLabel: '扫描默认 Codex 目录',
  },
  {
    kind: 'claude-code',
    sourceKind: 'claude_code',
    name: 'Claude Code',
    tag: '本地扫描',
    description: '扫描本机 Claude Code 项目会话目录，导入 JSONL 会话和工具事件。',
    steps: ['默认扫描 %USERPROFILE%\\.claude\\projects', '只读取本地 JSONL 文件，不访问 Claude 账号'],
    scanEndpoint: '/imports/claude-code/scan',
    actionLabel: '扫描默认 Claude Code 目录',
  },
]

function App() {
  const [health, setHealth] = useState<'checking' | 'ok' | 'offline'>('checking')
  const [conversations, setConversations] = useState<ConversationListItem[]>([])
  const [searchResults, setSearchResults] = useState<SearchResult[]>([])
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [detail, setDetail] = useState<ConversationDetail | null>(null)
  const [loadingList, setLoadingList] = useState(false)
  const [loadingDetail, setLoadingDetail] = useState(false)
  const [loadingSearch, setLoadingSearch] = useState(false)
  const [deletingConversations, setDeletingConversations] = useState(false)
  const [importingKind, setImportingKind] = useState<ProviderKind | null>(null)
  const [task, setTask] = useState<ImportTask | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [query, setQuery] = useState('')
  const [activeProvider, setActiveProvider] = useState<ProviderKind>('chatgpt')
  const [draggingProvider, setDraggingProvider] = useState<ProviderKind | null>(null)
  const [expandedMessages, setExpandedMessages] = useState<Set<number>>(new Set())
  const [showEvents, setShowEvents] = useState(false)
  const [detailOpen, setDetailOpen] = useState(false)
  const [batchMode, setBatchMode] = useState(false)
  const [selectedConversationIds, setSelectedConversationIds] = useState<Set<number>>(new Set())
  const [pendingDeleteId, setPendingDeleteId] = useState<number | null>(null)

  const provider = providers.find((item) => item.kind === activeProvider) ?? providers[0]
  const isSearching = query.trim().length > 0

  const filteredConversations = useMemo(
    () => conversations.filter((conversation) => conversation.source_kind === provider.sourceKind),
    [conversations, provider.sourceKind],
  )

  const filteredSearchResults = useMemo(
    () => searchResults.filter((result) => result.source_kind === provider.sourceKind),
    [searchResults, provider.sourceKind],
  )

  const visibleMessages = useMemo(
    () => detail?.messages.filter((message) => showEvents || !isEventRole(message.role)) ?? [],
    [detail, showEvents],
  )

  async function loadConversations() {
    setLoadingList(true)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/conversations?limit=500`)
      if (!response.ok) throw new Error(`列表请求失败：${response.status}`)
      const data = (await response.json()) as ConversationListItem[]
      setConversations(data)
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '无法加载对话列表')
    } finally {
      setLoadingList(false)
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

  useEffect(() => {
    void checkHealth()
    void loadConversations()
  }, [])

  useEffect(() => {
    const needle = query.trim()
    if (!needle) {
      setSearchResults([])
      setLoadingSearch(false)
      return
    }

    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      setLoadingSearch(true)
      fetch(`${API_BASE}/search?q=${encodeURIComponent(needle)}`, { signal: controller.signal })
        .then((response) => {
          if (!response.ok) throw new Error(`搜索请求失败：${response.status}`)
          return response.json() as Promise<SearchResult[]>
        })
        .then((data) => {
          setSearchResults(data)
          setError(null)
        })
        .catch((cause) => {
          if (!controller.signal.aborted) {
            setError(cause instanceof Error ? cause.message : '无法搜索对话')
            setSearchResults([])
          }
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoadingSearch(false)
        })
    }, 220)

    return () => {
      window.clearTimeout(timer)
      controller.abort()
    }
  }, [query])

  useEffect(() => {
    if (!selectedId) {
      setDetail(null)
      return
    }
    let cancelled = false
    async function loadDetail() {
      setLoadingDetail(true)
      setError(null)
      try {
        const response = await fetch(`${API_BASE}/conversations/${selectedId}`)
        if (!response.ok) throw new Error(`详情请求失败：${response.status}`)
        const data = (await response.json()) as ConversationDetail
        if (!cancelled) {
          setDetail(data)
          setExpandedMessages(new Set())
          setShowEvents(false)
        }
      } catch (cause) {
        if (!cancelled) setError(cause instanceof Error ? cause.message : '无法加载对话详情')
      } finally {
        if (!cancelled) setLoadingDetail(false)
      }
    }
    void loadDetail()
    return () => {
      cancelled = true
    }
  }, [selectedId])

  useEffect(() => {
    const selected = conversations.find((conversation) => conversation.id === selectedId)
    if (selected && selected.source_kind === provider.sourceKind) return
    setSelectedId(null)
    setDetail(null)
    setDetailOpen(false)
  }, [activeProvider, conversations, provider.sourceKind, selectedId])

  useEffect(() => {
    setBatchMode(false)
    setSelectedConversationIds(new Set())
    setPendingDeleteId(null)
  }, [activeProvider, query])

  useEffect(() => {
    if (!pendingDeleteId) return
    const timer = window.setTimeout(() => setPendingDeleteId(null), 3000)
    return () => window.clearTimeout(timer)
  }, [pendingDeleteId])

  async function uploadExport(file: File, uploadProvider: Provider) {
    if (!uploadProvider.endpoint) return
    setImportingKind(uploadProvider.kind)
    setError(null)
    setTask(null)
    try {
      const form = new FormData()
      form.append('file', file)
      const response = await fetch(`${API_BASE}${uploadProvider.endpoint}`, {
        method: 'POST',
        body: form,
      })
      const data = (await response.json()) as ImportTask
      if (!response.ok) throw new Error(data.error_message ?? `导入失败：${response.status}`)
      setTask(data)
      await loadConversations()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '导入失败')
    } finally {
      setImportingKind(null)
      setDraggingProvider(null)
    }
  }

  async function scanLocalLogs(scanProvider: Provider) {
    if (!scanProvider.scanEndpoint) return
    setImportingKind(scanProvider.kind)
    setError(null)
    setTask(null)
    try {
      const response = await fetch(`${API_BASE}${scanProvider.scanEndpoint}`, { method: 'POST' })
      const data = (await response.json()) as ImportTask
      if (!response.ok) throw new Error(data.error_message ?? `扫描失败：${response.status}`)
      setTask(data)
      await loadConversations()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '扫描失败')
    } finally {
      setImportingKind(null)
    }
  }

  async function deleteConversationsByIds(ids: number[]) {
    const uniqueIds = Array.from(new Set(ids))
    if (uniqueIds.length === 0) return
    setDeletingConversations(true)
    setError(null)
    try {
      const response = await fetch(`${API_BASE}/conversations/delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ conversation_ids: uniqueIds }),
      })
      let data = (await response.json()) as DeleteConversationsResponse
      if (!response.ok && response.status === 405) {
        data = await deleteConversationsWithLegacyEndpoint(uniqueIds)
      } else if (!response.ok) {
        throw new Error(data.detail ?? `删除失败：${response.status}`)
      }
      setTask({
        id: Date.now(),
        kind: provider.sourceKind,
        status: 'deleted',
        total_items: data.deleted_conversations,
        processed_items: data.deleted_conversations,
        imported_items: data.deleted_conversations,
        skipped_items: data.deleted_messages,
      })
      if (selectedId && uniqueIds.includes(selectedId)) {
        setSelectedId(null)
        setDetail(null)
        setDetailOpen(false)
      }
      setPendingDeleteId(null)
      setBatchMode(false)
      setSelectedConversationIds(new Set())
      setSearchResults([])
      await loadConversations()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : '删除失败')
    } finally {
      setDeletingConversations(false)
    }
  }

  async function deleteConversationsWithLegacyEndpoint(ids: number[]) {
    const total: DeleteConversationsResponse = {
      deleted_conversations: 0,
      deleted_messages: 0,
    }
    for (const id of ids) {
      const response = await fetch(`${API_BASE}/conversations/${id}`, { method: 'DELETE' })
      const data = (await response.json()) as DeleteConversationsResponse
      if (!response.ok) throw new Error(data.detail ?? `删除失败：${response.status}`)
      total.deleted_conversations += data.deleted_conversations
      total.deleted_messages += data.deleted_messages
    }
    return total
  }

  function selectConversation(conversationId: number) {
    if (batchMode) {
      toggleBatchSelection(conversationId)
      return
    }
    setPendingDeleteId(null)
    setSelectedId(conversationId)
    setDetailOpen(true)
  }

  function toggleBatchSelection(conversationId: number) {
    setPendingDeleteId(null)
    setSelectedConversationIds((current) => {
      const next = new Set(current)
      if (next.has(conversationId)) {
        next.delete(conversationId)
      } else {
        next.add(conversationId)
      }
      return next
    })
  }

  function cancelBatchMode() {
    setBatchMode(false)
    setSelectedConversationIds(new Set())
  }

  function armOrDeleteConversation(conversationId: number) {
    if (batchMode) return
    if (pendingDeleteId !== conversationId) {
      setPendingDeleteId(conversationId)
      return
    }
    void deleteConversationsByIds([conversationId])
  }

  function deleteBatchSelection() {
    const ids = Array.from(selectedConversationIds)
    if (ids.length === 0) return
    const confirmed = window.confirm(
      `确定删除选中的 ${ids.length} 场对话吗？\n\n这会同时清理消息和搜索索引，但不会删除你本地下载的导出文件。`,
    )
    if (confirmed) void deleteConversationsByIds(ids)
  }

  function expandAllVisibleMessages() {
    setExpandedMessages(new Set(visibleMessages.map((message) => message.id)))
  }

  function collapseAllMessages() {
    setExpandedMessages(new Set())
  }

  return (
    <main className="workspace" onClick={() => pendingDeleteId && setPendingDeleteId(null)}>
      <aside className="sidebar">
        <div>
          <p className="kicker">本地优先</p>
          <h1>AI 对话记忆</h1>
        </div>

        <div className={`status status-${health}`}>
          <span className="status-dot" aria-hidden="true" />
          {health === 'checking' ? '正在检查后端' : health === 'ok' ? '后端已连接' : '后端离线'}
        </div>

        <section className="provider-panel">
          <div className="provider-tabs" aria-label="选择导入来源">
            {providers.map((item) => (
              <button
                key={item.kind}
                className={`provider-tab ${item.kind === activeProvider ? 'active' : ''}`}
                type="button"
                onClick={() => setActiveProvider(item.kind)}
              >
                <span>{item.name}</span>
                <small>{item.tag}</small>
              </button>
            ))}
          </div>

          <div className="provider-card">
            <div>
              <p className="section-label">{provider.tag}</p>
              <h2>{provider.name}</h2>
              <p>{provider.description}</p>
              <ol className="provider-steps">
                {provider.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </div>

            {provider.exportUrl && (
              <div className="link-stack">
                <a className="primary-link" href={provider.exportUrl} target="_blank" rel="noreferrer">
                  {provider.actionLabel}
                </a>
                {provider.secondaryUrl && (
                  <a className="secondary-link" href={provider.secondaryUrl} target="_blank" rel="noreferrer">
                    {provider.secondaryLabel}
                  </a>
                )}
              </div>
            )}

            {provider.endpoint && (
              <label
                className={`upload-zone ${draggingProvider === provider.kind ? 'dragging' : ''}`}
                onDragEnter={(event) => {
                  event.preventDefault()
                  setDraggingProvider(provider.kind)
                }}
                onDragOver={(event) => event.preventDefault()}
                onDragLeave={() => setDraggingProvider(null)}
                onDrop={(event) => {
                  event.preventDefault()
                  const file = event.dataTransfer.files[0]
                  if (file) void uploadExport(file, provider)
                }}
              >
                <input
                  type="file"
                  accept={provider.accept}
                  disabled={Boolean(importingKind) || health !== 'ok'}
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    if (file) void uploadExport(file, provider)
                    event.currentTarget.value = ''
                  }}
                />
                <span>{importingKind === provider.kind ? '正在导入...' : '选择或拖入导出文件'}</span>
                <small>{provider.fileHint}</small>
              </label>
            )}

            {provider.scanEndpoint && (
              <button
                className="primary-button"
                type="button"
                disabled={Boolean(importingKind) || health !== 'ok'}
                onClick={() => void scanLocalLogs(provider)}
              >
                {importingKind === provider.kind ? '正在扫描...' : provider.actionLabel}
              </button>
            )}
          </div>
        </section>

        {task && (
          <section className="task-panel">
            <strong>
              {sourceName(task.kind)} {task.status === 'deleted' ? '删除完成' : `导入${task.status === 'success' ? '完成' : task.status}`}
            </strong>
            <dl>
              <div>
                <dt>{task.status === 'deleted' ? '删除对话' : '新增'}</dt>
                <dd>{task.imported_items}</dd>
              </div>
              <div>
                <dt>{task.status === 'deleted' ? '删除消息' : '跳过'}</dt>
                <dd>{task.skipped_items}</dd>
              </div>
            </dl>
            {task.error_message && <p>{task.error_message}</p>}
          </section>
        )}

        {error && <p className="error">{error}</p>}

        <button className="secondary-button" type="button" onClick={() => void loadConversations()}>
          刷新列表
        </button>
      </aside>

      <section className="conversation-list" aria-label="对话列表">
        <div className="list-header">
          <div>
            <p className="section-label">当前视图</p>
            <h2>
              {provider.name} 对话 <span>{filteredConversations.length}</span>
            </h2>
          </div>
          <div className="list-tools">
            <input
              className="search-input"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder={`搜索 ${provider.name} 消息内容`}
              aria-label={`搜索 ${provider.name} 消息内容`}
            />
            {batchMode ? (
              <div className="batch-actions">
                <button
                  className="danger-button"
                  type="button"
                  disabled={deletingConversations || selectedConversationIds.size === 0 || health !== 'ok'}
                  onClick={deleteBatchSelection}
                  title="删除选中的对话"
                >
                  <span aria-hidden="true">🗑</span>
                  {deletingConversations ? '正在删除' : `删除 ${selectedConversationIds.size}`}
                </button>
                <button className="secondary-button compact" type="button" onClick={cancelBatchMode}>
                  取消
                </button>
              </div>
            ) : (
              <button
                className="danger-button"
                type="button"
                disabled={loadingList || filteredConversations.length === 0 || health !== 'ok'}
                onClick={() => {
                  setPendingDeleteId(null)
                  setBatchMode(true)
                }}
              >
                <span aria-hidden="true">🗑</span>
                批量处理
              </button>
            )}
          </div>
        </div>

        <div className="list-scroll">
          {isSearching && loadingSearch ? (
            <SkeletonList />
          ) : isSearching ? (
            filteredSearchResults.length === 0 ? (
              <EmptySearch providerName={provider.name} />
            ) : (
              filteredSearchResults.map((result) => (
                <ConversationRow
                  key={`${result.conversation_id}-${result.message_id}`}
                  conversationId={result.conversation_id}
                  title={displayTitle(result.title)}
                  meta={`${sourceName(result.source_kind)} / ${roleName(result.role)}`}
                  snippet={stripSnippetMarkup(result.snippet)}
                  selected={result.conversation_id === selectedId}
                  batchMode={batchMode}
                  batchSelected={selectedConversationIds.has(result.conversation_id)}
                  pendingDelete={pendingDeleteId === result.conversation_id}
                  deleting={deletingConversations}
                  onOpen={() => selectConversation(result.conversation_id)}
                  onTrash={() => armOrDeleteConversation(result.conversation_id)}
                  onClearPending={() => setPendingDeleteId(null)}
                />
              ))
            )
          ) : loadingList ? (
            <SkeletonList />
          ) : filteredConversations.length === 0 ? (
            <EmptyList providerName={provider.name} />
          ) : (
            filteredConversations.map((conversation) => (
              <ConversationRow
                key={conversation.id}
                conversationId={conversation.id}
                title={displayTitle(conversation.title)}
                meta={`${conversation.message_count} 条消息 / ${formatDate(conversation.updated_at ?? conversation.created_at)}`}
                selected={conversation.id === selectedId}
                batchMode={batchMode}
                batchSelected={selectedConversationIds.has(conversation.id)}
                pendingDelete={pendingDeleteId === conversation.id}
                deleting={deletingConversations}
                onOpen={() => selectConversation(conversation.id)}
                onTrash={() => armOrDeleteConversation(conversation.id)}
                onClearPending={() => setPendingDeleteId(null)}
              />
            ))
          )}
        </div>
      </section>

      <div className={`drawer-backdrop ${detailOpen ? 'visible' : ''}`} onClick={() => setDetailOpen(false)} />
      <section className={`detail-pane ${detailOpen ? 'open' : ''}`} aria-label="对话详情" aria-hidden={!detailOpen}>
        {loadingDetail ? (
          <DetailSkeleton />
        ) : detail ? (
          <>
            <header className="detail-header">
              <div className="detail-title-row">
                <div>
                  <p className="section-label">{sourceName(detail.source_kind)}</p>
                  <h2>{displayTitle(detail.title)}</h2>
                  <p>
                    {formatDate(detail.updated_at ?? detail.created_at)} / {detail.message_count} 条消息
                  </p>
                </div>
                <button className="icon-button" type="button" onClick={() => setDetailOpen(false)} aria-label="关闭详情">
                  ×
                </button>
              </div>
              <div className="detail-actions">
                <button className="chip-button" type="button" onClick={expandAllVisibleMessages}>
                  全部展开
                </button>
                <button className="chip-button" type="button" onClick={collapseAllMessages}>
                  全部折叠
                </button>
                {detail.messages.some((message) => isEventRole(message.role)) && (
                  <label className="event-toggle">
                    <input
                      type="checkbox"
                      checked={showEvents}
                      onChange={(event) => setShowEvents(event.target.checked)}
                    />
                    显示工具与事件记录
                  </label>
                )}
              </div>
            </header>
            <div className="message-stack">
              {visibleMessages.map((message) => (
                <MessageCard
                  key={message.id}
                  message={message}
                  expanded={expandedMessages.has(message.id)}
                  onToggle={() => {
                    setExpandedMessages((current) => {
                      const next = new Set(current)
                      if (next.has(message.id)) {
                        next.delete(message.id)
                      } else {
                        next.add(message.id)
                      }
                      return next
                    })
                  }}
                />
              ))}
            </div>
          </>
        ) : (
          <div className="empty-detail">
            <h2>选择一条对话查看详情</h2>
            <p>详情会从右侧滑出，列表仍保留在当前供应商视图里。</p>
          </div>
        )}
      </section>
    </main>
  )
}

function ConversationRow({
  conversationId,
  title,
  meta,
  snippet,
  selected,
  batchMode,
  batchSelected,
  pendingDelete,
  deleting,
  onOpen,
  onTrash,
  onClearPending,
}: {
  conversationId: number
  title: string
  meta: string
  snippet?: string
  selected: boolean
  batchMode: boolean
  batchSelected: boolean
  pendingDelete: boolean
  deleting: boolean
  onOpen: () => void
  onTrash: () => void
  onClearPending: () => void
}) {
  return (
    <article
      className={[
        'conversation-row',
        snippet ? 'search-row' : '',
        selected ? 'selected' : '',
        batchMode ? 'batch-mode' : '',
        batchSelected ? 'batch-selected' : '',
        pendingDelete ? 'pending-delete' : '',
      ]
        .filter(Boolean)
        .join(' ')}
      onClick={(event) => {
        event.stopPropagation()
        if (!pendingDelete) onClearPending()
      }}
    >
      <button
        className="conversation-open"
        type="button"
        onClick={() => {
          onOpen()
        }}
        aria-pressed={batchMode ? batchSelected : selected}
      >
        {batchMode && (
          <span className="select-check" aria-hidden="true">
            {batchSelected ? '✓' : ''}
          </span>
        )}
        <span className="row-title">{title}</span>
        <span className="row-meta">{meta}</span>
        {snippet && <span className="row-snippet">{snippet}</span>}
      </button>
      {!batchMode && (
        <button
          className={`row-trash-button ${pendingDelete ? 'armed' : ''}`}
          type="button"
          disabled={deleting}
          onClick={(event) => {
            event.stopPropagation()
            onTrash()
          }}
          aria-label={pendingDelete ? `确认删除对话 ${conversationId}` : `选择删除对话 ${conversationId}`}
          title={pendingDelete ? '再次点击删除' : '删除'}
        >
          🗑
        </button>
      )}
    </article>
  )
}

function MessageCard({
  message,
  expanded,
  onToggle,
}: {
  message: MessageItem
  expanded: boolean
  onToggle: () => void
}) {
  const cleanedContent = cleanAgentContent(message.content, { preserveLines: true })
  const summary = summarizeMessage(cleanedContent)
  const canExpand = summary.truncated
  const isExpanded = expanded || !canExpand
  const visibleContent = isExpanded ? cleanedContent : summary.text

  return (
    <article className={`message message-${normalizeRole(message.role)} ${isExpanded ? 'expanded' : 'collapsed'}`}>
      {canExpand ? (
        <button className="message-head" type="button" onClick={onToggle} aria-expanded={expanded}>
          <span>
            <strong>{roleName(message.role)}</strong>
            <small>{formatDate(message.created_at)}</small>
          </span>
          <span className="collapse-indicator">{expanded ? '收起' : '展开'}</span>
        </button>
      ) : (
        <div className="message-head static">
          <span>
            <strong>{roleName(message.role)}</strong>
            <small>{formatDate(message.created_at)}</small>
          </span>
        </div>
      )}
      <p>{visibleContent}</p>
      {canExpand && !expanded && (
        <button className="inline-expand" type="button" onClick={onToggle}>
          展开全文
        </button>
      )}
    </article>
  )
}

function SkeletonList() {
  return (
    <div className="skeleton-list" aria-label="正在加载对话">
      {Array.from({ length: 10 }, (_, index) => (
        <div className="skeleton-row" key={index} />
      ))}
    </div>
  )
}

function DetailSkeleton() {
  return (
    <div className="detail-skeleton" aria-label="正在加载对话详情">
      <div />
      <div />
      <div />
    </div>
  )
}

function EmptyList({ providerName }: { providerName: string }) {
  return (
    <div className="empty-list">
      <h2>还没有 {providerName} 对话</h2>
      <p>按左侧引导打开导出入口，下载后把文件拖进来；本地来源可以直接扫描。</p>
    </div>
  )
}

function EmptySearch({ providerName }: { providerName: string }) {
  return (
    <div className="empty-list">
      <h2>没有匹配结果</h2>
      <p>当前只搜索 {providerName} 视图。可以换一个关键词，或先导入更多历史对话。</p>
    </div>
  )
}

function formatDate(value?: string | null) {
  if (!value) return '无日期'
  const date = new Date(value)
  if (Number.isNaN(date.valueOf())) return value
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).format(date)
}

function stripSnippetMarkup(value: string) {
  return value.replaceAll('[', '').replaceAll(']', '')
}

function normalizeRole(role: string) {
  return role.toLowerCase().replace(/[^a-z0-9_-]/g, '')
}

function summarizeMessage(content: string) {
  const lines = content
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean)
  const firstLines = lines.slice(0, 3).join('\n')
  const summary = firstLines || content
  if (lines.length > 3) return { text: summary, truncated: true }
  if (summary.length > 320) return { text: `${summary.slice(0, 320)}...`, truncated: true }
  return { text: summary, truncated: false }
}

function displayTitle(title: string) {
  const commandTitle = extractCommandTitle(title)
  if (commandTitle) return commandTitle
  const cleaned = cleanAgentContent(title)
  if (looksLikeInternalTitle(cleaned)) return '未命名本地会话'
  return cleaned.length > 120 ? `${cleaned.slice(0, 120)}...` : cleaned
}

function cleanAgentContent(value: string, options?: { preserveLines?: boolean }) {
  const cleaned = value.replace(/^input_text:\s*/i, '').replace(/^output_text:\s*/i, '').trim()
  if (options?.preserveLines) return cleaned
  return cleaned.replace(/\s+/g, ' ')
}

function looksLikeInternalTitle(value: string) {
  const lowered = value.toLowerCase()
  return (
    lowered.startsWith('<environment_context') ||
    lowered.startsWith('<permissions instructions') ||
    lowered.startsWith('<app-context') ||
    lowered.startsWith('<codex_internal_context') ||
    lowered.startsWith('<local-command-caveat') ||
    lowered.startsWith('<command-message') ||
    lowered.startsWith('<command-name')
  )
}

function extractCommandTitle(value: string) {
  const command = value.match(/<command-message>(.*?)<\/command-message>/i)?.[1]
  if (command?.trim()) return command.trim()
  const commandName = value.match(/<command-name>\/?(.*?)<\/command-name>/i)?.[1]
  if (commandName?.trim()) return commandName.trim()
  return ''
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

function roleName(role: string) {
  const names: Record<string, string> = {
    user: '用户',
    human: '用户',
    assistant: '助手',
    system: '系统',
    tool: '工具调用',
    tool_result: '工具结果',
    document: '文档',
  }
  if (role.startsWith('event:')) return `事件：${role.slice(6)}`
  return names[role] ?? role
}

function isEventRole(role: string) {
  return (
    role.startsWith('event:') ||
    role === 'tool' ||
    role === 'tool_result' ||
    role === 'function_call' ||
    role === 'custom_tool_call' ||
    role === 'custom_tool_call_output' ||
    role === 'reasoning' ||
    role === 'developer'
  )
}

export default App
