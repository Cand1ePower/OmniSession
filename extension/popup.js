const statusEl = document.getElementById('status')

function setStatus(text, kind) {
  statusEl.textContent = text
  statusEl.className = kind || ''
}

async function check() {
  setStatus('探测本机应用中…')
  const beat = await chrome.runtime.sendMessage({ type: 'heartbeat' })
  if (!beat || !beat.ok) {
    setStatus('没找到应用后端：请先启动 OmniSession 应用。', 'err')
    return
  }
  const config = await chrome.runtime.sendMessage({ type: 'get-config' })
  setStatus(`已连接:${config.apiBase}`, 'ok')
}

document.getElementById('check').addEventListener('click', () => void check())
void check()
