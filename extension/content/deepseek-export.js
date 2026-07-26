// DeepSeek 导出自动化(带悬浮状态窗):
// 「侧栏个人入口(头像,无文字)→ 系统设置 → 数据 → 导出数据 → 确认」。
// 设置入口可能是无文字的头像按钮,按 aria/title/头像启发式多路查找。
// 每一步显示在右下角 HUD;失败原因回报应用面板,并把页面可点文案打进控制台。

;(() => {
  const PLATFORM = 'deepseek'
  const POLL_INTERVAL_MS = 30000
  let running = false

  const { visible, sleep, findTextNode, buttonNearLabel, findClickable, findByAria, waitFor, realClick, visibleClickableTexts } = AIMemDom

  function backend(path, method, body) {
    return chrome.runtime.sendMessage({ type: 'backend', path, method: method || 'GET', body })
  }

  function log(...args) {
    console.info('[OmniSession Sync]', ...args)
  }

  // 侧栏底部的头像入口:img 或圆形元素,位于视口左侧下半部。
  function findSidebarAvatar() {
    const images = Array.from(document.querySelectorAll('img')).filter(visible)
    const candidates = images.filter((img) => {
      const rect = img.getBoundingClientRect()
      return rect.left < 320 && rect.top > window.innerHeight * 0.5 && rect.width <= 48 && rect.height <= 48
    })
    if (!candidates.length) return null
    const img = candidates[candidates.length - 1]
    return img.closest('button, [role="button"], a, div') || img
  }

  async function openSettingsEntry() {
    // 1) 直接可见的「设置」字样
    let entry = findClickable(['系统设置', '设置', 'Settings'], { allowLoose: true })
    if (entry) {
      realClick(entry)
      return
    }
    // 2) aria-label / title
    entry = findByAria(['设置', 'Settings', '个人', 'Profile', 'profile', 'setting'])
    if (entry) {
      realClick(entry)
      await sleep(700)
      const menuItem = findClickable(['系统设置', '设置', 'Settings'], { allowLoose: true })
      if (menuItem) realClick(menuItem)
      return
    }
    // 3) 侧栏头像 → 弹出菜单 → 系统设置
    const avatar = findSidebarAvatar()
    if (!avatar) {
      throw new Error(`没找到设置入口(设置文字/aria 标签/侧栏头像都没匹配)。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
    }
    realClick(avatar)
    const menuItem = await waitFor(() => findClickable(['系统设置', '设置', 'Settings'], { allowLoose: true }), 5000)
    if (!menuItem) {
      throw new Error(`点开了侧栏入口但菜单里没找到「系统设置」。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
    }
    realClick(menuItem)
  }

  async function runExport(task) {
    AIMemHud.start()
    AIMemHud.step('found', `发现导出任务 #${task.id}(DeepSeek)`, 'done')
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      AIMemHud.step('settings', '正在打开设置…', 'doing')
      await openSettingsEntry()
      await sleep(900)
      AIMemHud.step('settings', '设置已打开', 'done')

      AIMemHud.step('tab', '正在切到「数据」页…', 'doing')
      const dataTab = await waitFor(() => findClickable(['数据', '数据管理', 'Data'], { allowLoose: true }), 8000)
      if (!dataTab) throw new Error(`设置里没找到「数据」页签。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      realClick(dataTab)
      await sleep(700)
      AIMemHud.step('tab', '已进入「数据」页', 'done')

      AIMemHud.step('export', '正在点击「导出数据」…', 'doing')
      // 标签行 → 行内按钮;找不到标签就直接找导出按钮。
      const label = findTextNode(['导出数据', '导出所有数据', 'Export data'])
      let exportButton = label ? buttonNearLabel(label, { buttonTexts: ['导出', 'Export'] }) : null
      if (!exportButton) exportButton = findClickable(['导出数据', '导出所有数据', 'Export data', '导出'], { allowLoose: true })
      if (!exportButton) throw new Error(`没找到「导出数据」按钮。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      realClick(exportButton)
      AIMemHud.step('export', '已点击「导出数据」', 'done')
      await sleep(800)

      // 部分版本有确认弹窗,没有也不算失败。
      const confirm = await waitFor(() => findClickable(['确认', '确定', 'Confirm', 'OK']), 4000)
      if (confirm) {
        realClick(confirm)
        AIMemHud.step('confirm', '已确认', 'done')
      }

      AIMemHud.finishOk('已触发导出。文件下载完成后,应用会自动导入(下载目录监听),无需其他操作。')
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已触发导出;文件下载完成后自动导入。',
      })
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
