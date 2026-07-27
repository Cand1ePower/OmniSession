// 后台 service worker:
// 1. 作为 content script 与本地后端之间的代理(content script 受页面 CORS 限制,
//    service worker 的 fetch 走 host_permissions,不受页面 CORS 约束)。
// 2. 自动发现后端端口 + 定时心跳,让应用知道扩展"已安装且活着"。
// 新模型免配对:扩展不回传任何对话数据,只读取"用户想导出哪个平台"并回报执行状态。

async function getConfig() {
  const stored = await chrome.storage.local.get(['apiBase'])
  return {
    apiBase: (stored.apiBase || 'http://127.0.0.1:8000/api').replace(/\/$/, ''),
  }
}

// 后端端口自动发现:start-ai-memory.bat / Electron 从 8077 起找空闲端口(最大到 8176),
// 逐个探测候选,找到健康的后端就记住,免得用户手填地址。
const CANDIDATE_PORTS = [8000, ...Array.from({ length: 100 }, (_, i) => 8077 + i)]

async function probeBackend(apiBase) {
  try {
    const response = await fetch(`${apiBase}/health`, { signal: AbortSignal.timeout(1500) })
    if (!response.ok) return false
    // 关键校验:同网段常有 Vite / 其他 dev server 对任意路径都回 200 的 HTML,
    // 只认返回 {"status":"ok","database":...} 的真后端,否则会把错误端口记死。
    const data = await response.json().catch(() => null)
    return Boolean(data && data.status === 'ok' && typeof data.database === 'string')
  } catch {
    return false
  }
}

async function probeAny(ports) {
  const results = await Promise.all(
    ports.map(async (port) => {
      const candidate = `http://127.0.0.1:${port}/api`
      return (await probeBackend(candidate)) ? candidate : null
    }),
  )
  return results.find(Boolean) || null
}

async function discoverBackend() {
  const config = await getConfig()
  if (await probeBackend(config.apiBase)) return config.apiBase
  // 小批并发探测:127.0.0.1 上没监听的端口会立刻拒绝,整轮扫描通常不到一秒。
  for (let i = 0; i < CANDIDATE_PORTS.length; i += 10) {
    const found = await probeAny(CANDIDATE_PORTS.slice(i, i + 10))
    if (found) {
      await chrome.storage.local.set({ apiBase: found })
      return found
    }
  }
  return null
}

async function backendFetch(path, options = {}) {
  const apiBase = (await discoverBackend()) || (await getConfig()).apiBase
  const response = await fetch(`${apiBase}${path}`, {
    method: options.method || 'GET',
    headers: { 'Content-Type': 'application/json' },
    body: options.body ? JSON.stringify(options.body) : undefined,
  })
  const text = await response.text()
  let data = null
  try {
    data = text ? JSON.parse(text) : null
  } catch {
    data = { raw: text }
  }
  return { ok: response.ok, status: response.status, data }
}

// 心跳:上报版本号,应用面板据此显示"已连接/未检测到"。
async function sendHeartbeat() {
  const apiBase = await discoverBackend()
  if (!apiBase) return false
  try {
    const response = await fetch(`${apiBase}/extension/heartbeat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: chrome.runtime.getManifest().version }),
    })
    return response.ok
  } catch {
    return false
  }
}

// 1 分钟一跳:MV3 service worker 会被休眠,alarms 负责唤醒;跳得勤应用侧状态才不闪断。
chrome.alarms.create('heartbeat', { periodInMinutes: 1 })
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'heartbeat') void sendHeartbeat()
})
chrome.runtime.onStartup?.addListener(() => void sendHeartbeat())
chrome.runtime.onInstalled?.addListener(() => void sendHeartbeat())
void sendHeartbeat() // service worker 每次被唤醒都补一次

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === 'backend') {
    backendFetch(message.path, { method: message.method, body: message.body })
      .then(sendResponse)
      .catch((error) => sendResponse({ ok: false, status: 0, data: { detail: String(error) } }))
    return true // 异步响应
  }
  if (message && message.type === 'heartbeat') {
    sendHeartbeat().then((ok) => sendResponse({ ok }))
    return true
  }
  if (message && message.type === 'get-config') {
    getConfig().then(sendResponse)
    return true
  }
  if (message && message.type === 'focus-app') {
    // 把应用标签页(本机 127.0.0.1/localhost)切到前台,用于"导出已触发,回应用看提示"。
    ;(async () => {
      try {
        const tabs = await chrome.tabs.query({ url: ['http://127.0.0.1/*', 'http://localhost/*'] })
        const tab = tabs.find((t) => /:80\d\d\//.test(t.url || '')) || tabs[0]
        if (tab && tab.id != null) {
          await chrome.tabs.update(tab.id, { active: true })
          if (tab.windowId != null) await chrome.windows.update(tab.windowId, { focused: true })
          sendResponse({ ok: true })
          return
        }
      } catch {
        // 没权限或没找到:静默降级
      }
      sendResponse({ ok: false })
    })()
    return true
  }
  return false
})
