// ChatGPT 导出自动化:发现应用登记的导出任务后,自动完成"设置 → 数据控制 → 导出数据 → 确认导出"。
// 优先走 ChatGPT 自己的导出接口(和页面按钮触发的是同一个动作),接口路径变了再退回 DOM 点击。
// 用户只需保持登录;导出确认后 ChatGPT 会发邮件,点邮件里的下载链接,ZIP 落地即被应用自动导入。

;(() => {
  const PLATFORM = 'chatgpt'
  const POLL_INTERVAL_MS = 30000
  let running = false

  function backend(path, method, body) {
    return chrome.runtime.sendMessage({ type: 'backend', path, method: method || 'GET', body })
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms))
  }

  function log(...args) {
    console.info('[AI 对话记忆 Sync]', ...args)
  }

  // ---------- 方式一:内部导出接口 ----------

  async function getAccessToken() {
    const response = await fetch('/api/auth/session', { credentials: 'include' })
    if (!response.ok) throw new Error(`session 请求失败: ${response.status}(可能未登录)`)
    const data = await response.json()
    if (!data || !data.accessToken) throw new Error('未登录 ChatGPT')
    return data.accessToken
  }

  async function tryExportViaApi() {
    const accessToken = await getAccessToken()
    const candidates = ['/backend-api/accounts/data_export', '/backend-api/me/export']
    for (const path of candidates) {
      try {
        const response = await fetch(path, {
          method: 'POST',
          credentials: 'include',
          headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
          body: '{}',
        })
        if (response.ok) return true
        // 已有一个进行中的导出:平台通常返回 4xx + 说明,同样视为"导出已在路上"。
        if (response.status === 400 || response.status === 409) {
          const text = await response.text()
          if (/already|进行中|pending/i.test(text)) return true
        }
      } catch {
        // 试下一个候选路径
      }
    }
    return false
  }

  // ---------- 方式二:DOM 自动点击 ----------

  function visible(el) {
    if (!el) return false
    const rect = el.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  }

  function findClickable(candidates, root = document) {
    const nodes = root.querySelectorAll('button, [role="button"], [role="menuitem"], [role="tab"], a')
    for (const node of nodes) {
      const text = (node.textContent || '').trim()
      if (!text || !visible(node)) continue
      if (candidates.some((candidate) => text === candidate || text.includes(candidate))) return node
    }
    return null
  }

  async function waitAndClick(candidates, timeoutMs, description) {
    const deadline = Date.now() + timeoutMs
    while (Date.now() < deadline) {
      const node = findClickable(candidates)
      if (node) {
        node.click()
        log(`已点击:${description}`)
        return true
      }
      await sleep(400)
    }
    throw new Error(`没找到「${description}」按钮(界面可能改版,请手动导出一次)`)
  }

  async function tryExportViaDom() {
    // 打开设置的「数据控制」页(ChatGPT 支持 hash 直达)
    window.location.hash = '#settings/DataControls'
    await sleep(1500)
    await waitAndClick(['导出数据', 'Export data'], 8000, '导出数据')
    await sleep(800)
    await waitAndClick(['确认导出', 'Confirm export'], 8000, '确认导出')
    return true
  }

  // ---------- 主流程 ----------

  async function runExport(task) {
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      let ok = false
      try {
        ok = await tryExportViaApi()
        if (ok) log('已通过平台接口触发导出')
      } catch (error) {
        log('接口方式失败,改用页面点击:', error)
      }
      if (!ok) {
        await tryExportViaDom()
        log('已通过页面点击触发导出')
      }
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已触发导出;ChatGPT 会发确认邮件,点邮件里的下载链接后应用会自动导入。',
      })
    } catch (error) {
      log('导出自动化失败:', error)
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'failed',
        error_message: String(error),
      })
    }
  }

  async function checkOnce() {
    if (running) return
    running = true
    try {
      const response = await backend(`/extension/export-tasks?platform=${PLATFORM}`)
      if (response.ok && response.data && response.data.task) {
        log(`发现导出任务 #${response.data.task.id}`)
        await runExport(response.data.task)
      }
    } catch (error) {
      console.debug('[AI 对话记忆 Sync] 空转:', error)
    } finally {
      running = false
    }
  }

  setTimeout(() => void checkOnce(), 2500)
  setInterval(() => void checkOnce(), POLL_INTERVAL_MS)
})()
