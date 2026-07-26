// ChatGPT 导出自动化(带悬浮状态窗):
// 发现应用登记的导出任务后,自动完成「设置 → 数据控制 → 导出数据 → 确认导出」。
// 优先调用页面自身的导出接口(与按钮同一动作),失败退回 DOM 点击。
// 每一步都显示在右下角 HUD;失败原因回报到应用面板,并把页面可点文案打进控制台便于修复。

;(() => {
  const PLATFORM = 'chatgpt'
  const POLL_INTERVAL_MS = 30000
  let running = false
  let lastTask = null

  const { sleep, findTextNode, buttonNearLabel, findClickable, waitFor, realClick, visibleClickableTexts } = AIMemDom

  function backend(path, method, body) {
    return chrome.runtime.sendMessage({ type: 'backend', path, method: method || 'GET', body })
  }

  function log(...args) {
    console.info('[OmniSession Sync]', ...args)
  }

  // ---------- 方式一:内部导出接口 ----------

  async function getAccessToken() {
    const response = await fetch('/api/auth/session', { credentials: 'include' })
    if (!response.ok) throw new Error(`session ${response.status}`)
    const data = await response.json()
    if (!data || !data.accessToken) throw new Error('未登录')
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
        if (response.status === 400 || response.status === 409) {
          const text = await response.text()
          if (/already|进行中|pending|exists/i.test(text)) return true
        }
      } catch {
        // 试下一个候选
      }
    }
    return false
  }

  // ---------- 方式二:DOM 自动点击 ----------

  async function ensureSettingsOpen() {
    // hash 直达数据控制页;若设置已开也无妨(幂等)。
    if (!window.location.hash.includes('settings')) {
      window.location.hash = '#settings/DataControls'
    }
    const dialog = await waitFor(
      () => document.querySelector('[role="dialog"], [data-testid*="settings" i]'),
      8000,
    )
    if (!dialog) throw new Error('设置窗口没有打开')
    await sleep(600)
    // 保险:数据控制 tab 若存在且未选中就点一下。
    const tab = findClickable(['数据控制', 'Data controls'])
    if (tab) {
      realClick(tab)
      await sleep(600)
    }
  }

  async function clickExportRow() {
    // 按「标签文本 → 所在行 → 行内按钮」定位:行标签是"导出数据",按钮通常只写"导出"。
    const label = await waitFor(
      () => findTextNode(['导出数据', 'Export data', '导出聊天记录']),
      8000,
    )
    if (!label) {
      throw new Error(`没找到「导出数据」这一行。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
    }
    const button = buttonNearLabel(label, { buttonTexts: ['导出', 'Export'] })
    if (!button) throw new Error('找到「导出数据」标签但同一行里没有可点的按钮')
    realClick(button)
  }

  async function clickConfirm() {
    const button = await waitFor(
      () => findClickable(['确认导出', 'Confirm export']) || (findTextNode(['确认导出', 'Confirm export']) && findClickable(['导出', 'Export'])),
      8000,
    )
    if (!button) {
      throw new Error(`没找到确认按钮。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
    }
    realClick(button)
  }

  async function tryExportViaDom() {
    AIMemHud.step('settings', '正在打开设置 → 数据控制…', 'doing')
    await ensureSettingsOpen()
    AIMemHud.step('settings', '设置已打开', 'done')
    AIMemHud.step('export', '正在点击「导出数据」…', 'doing')
    await clickExportRow()
    AIMemHud.step('export', '已点击「导出数据」', 'done')
    await sleep(800)
    AIMemHud.step('confirm', '正在确认导出…', 'doing')
    await clickConfirm()
    AIMemHud.step('confirm', '已确认导出', 'done')
  }

  // ---------- 主流程 ----------

  async function runExport(task) {
    lastTask = task
    AIMemHud.start()
    AIMemHud.step('found', `发现导出任务 #${task.id}(ChatGPT)`, 'done')
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      AIMemHud.step('api', '尝试通过平台接口直接触发…', 'doing')
      let ok = false
      try {
        ok = await tryExportViaApi()
      } catch (error) {
        log('接口方式不可用:', error)
      }
      if (ok) {
        AIMemHud.step('api', '已通过平台接口触发导出', 'done')
      } else {
        AIMemHud.step('api', '接口方式不可用,改用页面点击', 'info')
        await tryExportViaDom()
      }
      AIMemHud.finishOk('已触发导出!请留意邮箱,收到邮件后点里面的下载链接,文件会被应用自动导入。', 0)
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已触发导出;请留意邮箱,点邮件里的下载链接后自动导入。',
      })
      // 切回应用标签页,应用会弹出"留意邮箱"的提示。
      await AIMemDom.sleep(1200)
      void chrome.runtime.sendMessage({ type: 'focus-app' })
    } catch (error) {
      log('导出自动化失败:', error)
      log('页面可见按钮:', visibleClickableTexts(40))
      AIMemHud.finishError(`失败:${String(error).slice(0, 140)}`, () => void runExport(task))
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'failed',
        error_message: String(error).slice(0, 500),
      })
    }
  }

  async function checkOnce() {
    if (running) return
    running = true
    try {
      const response = await backend(`/extension/export-tasks?platform=${PLATFORM}`)
      if (response.ok && response.data && response.data.task) {
        await runExport(response.data.task)
      }
    } catch (error) {
      console.debug('[OmniSession Sync] 空转:', error)
    } finally {
      running = false
    }
  }

  setTimeout(() => void checkOnce(), 2500)
  setInterval(() => void checkOnce(), POLL_INTERVAL_MS)
})()
