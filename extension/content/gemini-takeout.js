// Google Takeout 自动勾选(Gemini):
// 应用点「导出 Gemini」→ 打开 takeout.google.com → 本脚本自动「取消全选 → 只勾选 Gemini」,
// 然后提示用户点「下一步」完成导出创建(Takeout 打包完成后 Google 会发邮件,
// 下载的 takeout-*.zip 会被应用的下载目录监听自动导入)。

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

  function productCheckboxes() {
    // Takeout 产品列表:每行一个 checkbox(input 或 role=checkbox 的 Material 元素)。
    return Array.from(document.querySelectorAll('input[type="checkbox"], [role="checkbox"]')).filter(visible)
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

  function isGeminiRow(checkbox) {
    const aria = `${checkbox.getAttribute('aria-label') || ''}`
    if (/gemini/i.test(aria)) return true
    return /gemini/i.test(rowText(checkbox).slice(0, 120))
  }

  async function runTakeout(task) {
    AIMemHud.start()
    AIMemHud.step('found', `发现导出任务 #${task.id}(Gemini / Takeout)`, 'done')
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      AIMemHud.step('load', '等待产品列表加载…', 'doing')
      const loaded = await waitFor(() => productCheckboxes().length >= 5, 15000, 500)
      if (!loaded) throw new Error('Takeout 产品列表没有加载出来(可能需要先登录 Google 账号)')
      AIMemHud.step('load', `产品列表已加载(${productCheckboxes().length} 项)`, 'done')

      // 第一步:取消全选(有现成按钮就用,没有就逐个取消)。
      AIMemHud.step('deselect', '正在取消全选…', 'doing')
      const deselectAll = findClickable(['取消全选', '全部取消选择', 'Deselect all'])
      if (deselectAll) {
        realClick(deselectAll)
        await sleep(1200)
      } else {
        for (const checkbox of productCheckboxes()) {
          if (isChecked(checkbox) && !isGeminiRow(checkbox)) {
            realClick(checkbox)
            await sleep(60)
          }
        }
      }
      AIMemHud.step('deselect', '已取消其他所有产品', 'done')

      // 第二步:勾上 Gemini。
      AIMemHud.step('gemini', '正在勾选 Gemini…', 'doing')
      const gemini = await waitFor(() => productCheckboxes().find((c) => isGeminiRow(c)) || null, 6000, 400)
      if (!gemini) {
        throw new Error(`产品列表里没找到 Gemini 一行。可见按钮:${visibleClickableTexts(20).join(' | ')}`)
      }
      if (!isChecked(gemini)) {
        realClick(gemini)
        await sleep(600)
      }
      if (!isChecked(gemini)) throw new Error('点击了 Gemini 勾选框但状态没有变成已选中')
      AIMemHud.step('gemini', '已只勾选 Gemini', 'done')

      // 复核:除 Gemini 外不应有已选项。
      const strays = productCheckboxes().filter((c) => isChecked(c) && !isGeminiRow(c))
      for (const stray of strays) {
        realClick(stray)
        await sleep(60)
      }

      AIMemHud.finishOk('已只勾选 Gemini!请滚动到底部点「下一步」完成导出创建;Takeout 打包好会发邮件,下载后应用自动导入。', 0)
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已自动只勾选 Gemini;等用户点「下一步」,打包完成邮件下载后自动导入。',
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
