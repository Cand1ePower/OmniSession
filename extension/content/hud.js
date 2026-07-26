// 悬浮状态窗(HUD):让用户明确看到"扩展正在运行 + 当前步骤"。
// 两个平台适配器共用;通过 manifest 在适配器之前注入。

const AIMemHud = (() => {
  const HUD_ID = 'aimem-sync-hud'

  function ensureRoot() {
    let root = document.getElementById(HUD_ID)
    if (root) return root
    root = document.createElement('div')
    root.id = HUD_ID
    root.style.cssText = [
      'position:fixed', 'right:16px', 'bottom:16px', 'z-index:2147483647', 'width:300px',
      'background:#141518', 'color:#ececee', 'border:1px solid rgba(255,255,255,.16)',
      'border-radius:12px', 'box-shadow:0 12px 36px rgba(0,0,0,.5)',
      'font:13px/1.55 "Segoe UI","PingFang SC","Microsoft YaHei",sans-serif',
      'padding:12px 14px',
    ].join(';')
    root.innerHTML = `
      <div style="display:flex;align-items:center;gap:8px;margin-bottom:8px">
        <span id="aimem-hud-dot" style="width:8px;height:8px;border-radius:99px;background:#c4a27a;flex:none"></span>
        <b style="font-size:13px">OmniSession · 自动导出</b>
        <span id="aimem-hud-close" style="margin-left:auto;cursor:pointer;opacity:.55;padding:0 4px">✕</span>
      </div>
      <div id="aimem-hud-steps"></div>
      <div id="aimem-hud-actions" style="margin-top:8px;display:none">
        <button id="aimem-hud-retry" style="width:100%;padding:6px 0;border:0;border-radius:8px;background:#ececee;color:#141518;cursor:pointer;font-size:12.5px">重试</button>
      </div>`
    ;(document.body || document.documentElement).appendChild(root)
    root.querySelector('#aimem-hud-close').addEventListener('click', () => root.remove())
    return root
  }

  const ICONS = { doing: '⏳', done: '✅', error: '❌', info: 'ℹ️' }

  function step(id, text, state) {
    const root = ensureRoot()
    const steps = root.querySelector('#aimem-hud-steps')
    let line = steps.querySelector(`[data-step="${id}"]`)
    if (!line) {
      line = document.createElement('div')
      line.dataset.step = id
      line.style.cssText = 'display:flex;gap:7px;align-items:flex-start;margin:3px 0;color:#c9c9cd'
      steps.appendChild(line)
    }
    line.innerHTML = `<span style="flex:none">${ICONS[state] || ''}</span><span>${text}</span>`
    if (state === 'error') line.style.color = '#d9a09a'
    if (state === 'done') line.style.color = '#a9c4b0'
    return line
  }

  function setDot(color) {
    const dot = document.getElementById('aimem-hud-dot')
    if (dot) dot.style.background = color
  }

  function start() {
    ensureRoot()
    setDot('#c4a27a')
  }

  function finishOk(message, autoCloseMs = 15000) {
    step('finish', message, 'done')
    setDot('#7d9b84')
    if (autoCloseMs > 0) {
      setTimeout(() => document.getElementById(HUD_ID)?.remove(), autoCloseMs)
    }
  }

  function finishError(message, onRetry) {
    step('finish', message, 'error')
    setDot('#c48888')
    const root = ensureRoot()
    const actions = root.querySelector('#aimem-hud-actions')
    if (onRetry && actions) {
      actions.style.display = 'block'
      const retry = root.querySelector('#aimem-hud-retry')
      retry.onclick = () => {
        actions.style.display = 'none'
        root.querySelector('#aimem-hud-steps').innerHTML = ''
        onRetry()
      }
    }
  }

  function reset() {
    const root = document.getElementById(HUD_ID)
    if (root) root.querySelector('#aimem-hud-steps').innerHTML = ''
  }

  return { start, step, finishOk, finishError, reset }
})()
