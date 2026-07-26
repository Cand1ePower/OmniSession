// 后台 service worker:作为 content script 与本地后端之间的代理。
// content script 受页面 CORS 限制不能直接访问 127.0.0.1,
// 而 service worker 的 fetch 走 host_permissions,不受页面 CORS 约束。

async function getConfig() {
  const stored = await chrome.storage.local.get(['apiBase', 'token'])
  return {
    apiBase: (stored.apiBase || 'http://127.0.0.1:8000/api').replace(/\/$/, ''),
    token: stored.token || '',
  }
}

// 后端端口自动发现:start-ai-memory.bat 用动态端口(8077 起),
// 逐个探测常见候选,找到健康的后端就记住,免得用户手填地址。
const CANDIDATE_PORTS = [8000, 8077, 8078, 8079, 8080, 8081, 8082, 8083, 8084, 8085]

async function probeBackend(apiBase) {
  try {
    const response = await fetch(`${apiBase}/health`, { signal: AbortSignal.timeout(1500) })
    return response.ok
  } catch {
    return false
  }
}

async function discoverBackend() {
  const config = await getConfig()
  if (await probeBackend(config.apiBase)) return config.apiBase
  for (const port of CANDIDATE_PORTS) {
    const candidate = `http://127.0.0.1:${port}/api`
    if (candidate === config.apiBase) continue
    if (await probeBackend(candidate)) {
      await chrome.storage.local.set({ apiBase: candidate })
      return candidate
    }
  }
  return null
}

// 心跳:让应用知道扩展"已安装且活着"(免 token,只上报版本号)。
async function sendHeartbeat() {
  const apiBase = await discoverBackend()
  if (!apiBase) return
  try {
    await fetch(`${apiBase}/extension/heartbeat`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ version: chrome.runtime.getManifest().version }),
    })
  } catch {
    // 后端不在线:下个周期再试
  }
}

chrome.alarms.create('heartbeat', { periodInMinutes: 5 })
chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === 'heartbeat') void sendHeartbeat()
})
chrome.runtime.onStartup?.addListener(() => void sendHeartbeat())
chrome.runtime.onInstalled?.addListener(() => void sendHeartbeat())
void sendHeartbeat() // service worker 每次被唤醒都补一次

async function backendFetch(path, options = {}) {
  const config = await getConfig()
  const headers = { 'Content-Type': 'application/json' }
  if (config.token) headers['X-AIMem-Token'] = config.token
  const response = await fetch(`${config.apiBase}${path}`, {
    method: options.method || 'GET',
    headers,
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

chrome.runtime.onMessage.addListener((message, _sender, sendResponse) => {
  if (message && message.type === 'backend') {
    backendFetch(message.path, { method: message.method, body: message.body })
      .then(sendResponse)
      .catch((error) => sendResponse({ ok: false, status: 0, data: { detail: String(error) } }))
    return true // 异步响应
  }
  if (message && message.type === 'get-config') {
    getConfig().then(sendResponse)
    return true
  }
  if (message && message.type === 'heartbeat') {
    sendHeartbeat().then(() => sendResponse({ ok: true }))
    return true
  }
  return false
})
