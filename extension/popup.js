const apiBaseInput = document.getElementById('apiBase')
const tokenInput = document.getElementById('token')
const statusEl = document.getElementById('status')

function setStatus(text, kind) {
  statusEl.textContent = text
  statusEl.className = kind || ''
}

chrome.storage.local.get(['apiBase', 'token']).then((stored) => {
  apiBaseInput.value = stored.apiBase || 'http://127.0.0.1:8000/api'
  tokenInput.value = stored.token || ''
})

document.getElementById('save').addEventListener('click', async () => {
  const apiBase = apiBaseInput.value.trim().replace(/\/$/, '')
  const token = tokenInput.value.trim()
  await chrome.storage.local.set({ apiBase, token })
  void chrome.runtime.sendMessage({ type: 'heartbeat' })
  setStatus('测试连接中…')
  const response = await chrome.runtime.sendMessage({ type: 'backend', path: '/extension/tasks?platform=chatgpt' })
  if (response.ok) {
    setStatus('已连接,配对成功。', 'ok')
  } else if (response.status === 401) {
    setStatus('后端在线,但配对码不正确。', 'err')
  } else {
    setStatus(`连不上后端(${response.status}):确认应用已启动、地址正确。`, 'err')
  }
})

document.getElementById('sync').addEventListener('click', async () => {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab || !/https:\/\/(chatgpt\.com|chat\.openai\.com)\//.test(tab.url || '')) {
    setStatus('请先切到 ChatGPT 标签页再点同步。', 'err')
    return
  }
  await chrome.tabs.sendMessage(tab.id, { type: 'sync-now' })
  setStatus('已通知页面开始检查同步任务(进度见页面控制台)。', 'ok')
})
