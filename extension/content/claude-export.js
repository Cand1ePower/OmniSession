// Claude 导出自动化(带悬浮状态窗):
// 「设置 → 数据管理/隐私 → 导出数据」。Claude 触发导出后会发邮件,
// 点邮件里的下载链接,ZIP 落地后应用的下载目录监听自动导入。

;(() => {
  const PLATFORM = 'claude'
  const POLL_INTERVAL_MS = 30000
  const SETTINGS_PATH = '/settings/data-privacy-controls'
  let running = false

  const { sleep, findTextNode, buttonNearLabel, findClickable, waitFor, realClick, visibleClickableTexts } = AIMemDom

  function backend(path, method, body) {
    return chrome.runtime.sendMessage({ type: 'backend', path, method: method || 'GET', body })
  }

  function log(...args) {
    console.info('[OmniSession Sync]', ...args)
  }

  async function runExport(task) {
    AIMemHud.start()
    AIMemHud.step('found', `发现导出任务 #${task.id}(Claude)`, 'done')
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      if (!window.location.pathname.startsWith('/settings')) {
        AIMemHud.step('nav', '正在跳转到设置 → 数据管理…', 'doing')
        await sleep(800)
        window.location.href = SETTINGS_PATH
        return // 页面刷新后 content script 会重新领取这个 running 任务继续执行
      }

      AIMemHud.step('export', '正在点击「导出数据」…', 'doing')
      const clicked = await waitFor(() => {
        // 优先:标签行 → 行内按钮;兜底:直接找按钮文案。
        const label = findTextNode(['导出数据', 'Export data'])
        const rowButton = label ? buttonNearLabel(label, { buttonTexts: ['导出数据', '导出', 'Export data', 'Export'] }) : null
        return rowButton || findClickable(['导出数据', 'Export data'])
      }, 12000)
      if (!clicked) {
        throw new Error(`没找到「导出数据」按钮。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      }
      realClick(clicked)
      AIMemHud.step('export', '已点击「导出数据」', 'done')
      await sleep(1000)

      // 部分版本有确认弹窗,没有也不算失败。
      const confirm = await waitFor(() => findClickable(['确认导出', '确认', '导出', 'Confirm export', 'Confirm', 'Export']), 4000)
      if (confirm) {
        realClick(confirm)
        AIMemHud.step('confirm', '已确认', 'done')
      }

      AIMemHud.finishOk('已触发导出!请留意邮箱:Claude 会发送下载链接,点击下载后应用会自动导入。', 0)
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已触发导出;请留意邮箱,点 Claude 邮件里的下载链接后自动导入。',
      })
      await sleep(1200)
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
