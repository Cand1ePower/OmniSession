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
  return false
})
