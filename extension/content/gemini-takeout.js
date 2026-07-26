// Google Takeout 自动勾选(Gemini 网页对话):
// 关键事实:Takeout 顶层的「Gemini」只导出 Gems 配置,不含对话!
// 真正的对话在「我的活动 / My Activity」→ 该行「包含所有活动数据」按钮 → 弹窗里只勾「Gemini Apps」。
// 本脚本自动完成:取消全选 → 勾选 My Activity → 打开其数据弹窗 → 弹窗内取消全选 → 只勾 Gemini Apps → 确定,
// 然后提示用户点「下一步」。打包完成邮件下载的 takeout-*.zip 会被应用自动导入。

;(() => {
  const PLATFORM = 'gemini'
  const POLL_INTERVAL_MS = 30000
  let running = false

  const { visible, sleep, findClickable, waitFor, realClick, visibleClickableTexts } = AIMemDom

  function backend(path, method, body) {
    return chrome.runtime.sendMessage({ type: 'backend', path, method: method || 'GET', body })
  }

  function log(...args) {
    console.info('[AI 对话记忆 Sync]', ...args)
  }

  function checkboxes(root = document) {
    // 注意:Google Material 的勾选框是 opacity:0 的透明 input 盖在样式层下,
    // 不能用常规可见性过滤(会全被滤掉,表现为"产品列表没加载出来")。
    // 判据改为:自身或父元素有几何尺寸即可。
    return Array.from(root.querySelectorAll('input[type="checkbox"], [role="checkbox"]')).filter((el) => {
      if (!el.isConnected) return false
      const rect = el.getBoundingClientRect()
      if (rect.width > 1 && rect.height > 1) return true
      const parent = el.parentElement
      if (!parent) return false
      const parentRect = parent.getBoundingClientRect()
      return parentRect.width > 1 && parentRect.height > 1
    })
  }

  function rowText(checkbox) {
    let container = checkbox.parentElement
    for (let hop = 0; hop < 8 && container; hop += 1) {
      const text = (container.textContent || '').trim()
      if (text.length > 3) return text
      container = container.parentElement
    }
    return ''
  }

  function isChecked(checkbox) {
    if (checkbox instanceof HTMLInputElement) return checkbox.checked
    return checkbox.getAttribute('aria-checked') === 'true'
  }

  function matchRow(checkbox, patterns) {
    const aria = `${checkbox.getAttribute('aria-label') || ''}`
    if (patterns.some((p) => p.test(aria))) return true
    return patterns.some((p) => p.test(rowText(checkbox).slice(0, 140)))
  }

  const MY_ACTIVITY_PATTERNS = [/my activity/i, /我的活动/]
  const GEMINI_PATTERNS = [/gemini/i]

  function rowContainer(checkbox) {
    let container = checkbox.parentElement
    for (let hop = 0; hop < 10 && container; hop += 1) {
      // 行容器特征:包含这一个 checkbox 且有若干按钮(多种格式 / 包含所有活动数据)。
      if (container.querySelectorAll('button, [role="button"]').length >= 1 && (container.textContent || '').length > 10) {
        return container
      }
      container = container.parentElement
    }
    return checkbox.parentElement
  }

  async function ensureChecked(checkbox, wantChecked) {
    if (isChecked(checkbox) === wantChecked) return
    realClick(checkbox)
    await sleep(400)
  }

  async function runTakeout(task) {
    AIMemHud.start()
    AIMemHud.step('found', `发现导出任务 #${task.id}(Gemini / Takeout)`, 'done')
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      AIMemHud.step('load', '等待产品列表加载…', 'doing')
      const loaded = await waitFor(() => checkboxes().length >= 5, 15000, 500)
      if (!loaded) throw new Error('Takeout 产品列表没有加载出来(可能需要先登录 Google 账号)')
      AIMemHud.step('load', `产品列表已加载(${checkboxes().length} 项)`, 'done')

      // 1. 取消全选。
      AIMemHud.step('deselect', '正在取消全选…', 'doing')
      const deselectAll = findClickable(['取消全选', '全部取消选择', 'Deselect all'])
      if (deselectAll) {
        realClick(deselectAll)
        await sleep(1200)
      } else {
        for (const checkbox of checkboxes()) {
          if (isChecked(checkbox)) {
            realClick(checkbox)
            await sleep(50)
          }
        }
      }
      AIMemHud.step('deselect', '已取消全选', 'done')

      // 2. 勾选「我的活动 / My Activity」(注意:顶层「Gemini」只含 Gems 配置,不是对话)。
      AIMemHud.step('activity', '正在勾选「我的活动 / My Activity」…', 'doing')
      const activityBox = await waitFor(
        () => checkboxes().find((c) => matchRow(c, MY_ACTIVITY_PATTERNS) && !matchRow(c, GEMINI_PATTERNS)) || null,
        6000,
        400,
      )
      if (!activityBox) {
        throw new Error(`没找到「我的活动 / My Activity」一行。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      }
      await ensureChecked(activityBox, true)
      AIMemHud.step('activity', '已勾选「我的活动」', 'done')

      // 3. 打开该行的「已包含所有活动数据」弹窗。
      // 注意:这个 chip 不是标准 <button>(实测行内 button 列表为空),
      // 改为全页找准确文案(取消全选后它是页面上唯一含"活动数据"的可点短文本);
      // 行内查找只作兜底。
      AIMemHud.step('config', '正在打开活动数据筛选弹窗…', 'doing')
      const configButton = await waitFor(() => {
        const pageWide = findClickable(
          ['已包含所有活动数据', '包含所有活动数据', '所有活动数据均包含在内', 'All activity data included'],
          { allowLoose: true },
        )
        if (pageWide) return pageWide
        const container = rowContainer(activityBox)
        return findClickable(['活动数据', 'activity data'], { root: container, allowLoose: true })
      }, 8000, 400)
      if (!configButton) {
        throw new Error(`没找到「已包含所有活动数据」入口。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      }
      realClick(configButton)
      const dialog = await waitFor(() => {
        const node = document.querySelector('[role="dialog"], [role="alertdialog"]')
        return node && checkboxes(node).length >= 3 ? node : null
      }, 8000, 400)
      if (!dialog) throw new Error('活动数据弹窗没有打开')
      AIMemHud.step('config', '弹窗已打开', 'done')

      // 4. 弹窗内:取消全选 → 只勾 Gemini Apps → 确定。
      AIMemHud.step('gemini', '正在只勾选 Gemini Apps…', 'doing')
      const dialogDeselect = findClickable(['取消全选', '全部取消选择', 'Deselect all'], { root: dialog })
      if (dialogDeselect) {
        realClick(dialogDeselect)
        await sleep(900)
      } else {
        for (const checkbox of checkboxes(dialog)) {
          if (isChecked(checkbox)) {
            realClick(checkbox)
            await sleep(40)
          }
        }
      }
      const geminiBox = await waitFor(() => checkboxes(dialog).find((c) => matchRow(c, GEMINI_PATTERNS)) || null, 6000, 400)
      if (!geminiBox) {
        throw new Error('弹窗里没找到「Gemini Apps」——若确实没有,说明账号未开启 Gemini Apps Activity,对话未被保存')
      }
      await ensureChecked(geminiBox, true)
      if (!isChecked(geminiBox)) throw new Error('点击了 Gemini Apps 勾选框但状态没变成已选中')
      // 复核:弹窗内除 Gemini Apps 外全部取消。
      for (const stray of checkboxes(dialog).filter((c) => isChecked(c) && !matchRow(c, GEMINI_PATTERNS))) {
        realClick(stray)
        await sleep(40)
      }
      AIMemHud.step('gemini', '已只勾选 Gemini Apps', 'done')

      const okButton = findClickable(['确定', 'OK', '完成', 'Done'], { root: dialog })
      if (okButton) {
        realClick(okButton)
        await sleep(600)
      }

      AIMemHud.finishOk('完成!已选中 我的活动 → 仅 Gemini Apps。请滚动到底部点「下一步」创建导出;打包完成邮件下载后应用会自动导入。', 0)
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已自动选中 我的活动→仅 Gemini Apps;等用户点「下一步」,打包完成邮件下载后自动导入。',
      })
    } catch (error) {
      log('Takeout 自动勾选失败:', error)
      log('页面可见按钮:', visibleClickableTexts(40))
      AIMemHud.finishError(`失败:${String(error).slice(0, 140)}`, () => void runTakeout(task))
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
        await runTakeout(response.data.task)
      }
    } catch (error) {
      console.debug('[AI 对话记忆 Sync] 空转:', error)
    } finally {
      running = false
    }
  }

  setTimeout(() => void checkOnce(), 3000)
  setInterval(() => void checkOnce(), POLL_INTERVAL_MS)
})()
