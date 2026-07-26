// DeepSeek 导出自动化:自动完成"设置 → 数据 → 导出数据 → 确认"。
// DeepSeek 的导出是直接下载(不发邮件),ZIP 落地后应用的下载目录监听会自动导入——全程无需手动。
// DOM 结构可能随版本变化:每一步按钮都按多语言候选文案匹配,失败会把原因回报到应用面板。

;(() => {
  const PLATFORM = 'deepseek'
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

  function visible(el) {
    if (!el) return false
    const rect = el.getBoundingClientRect()
    return rect.width > 0 && rect.height > 0
  }

  function findClickable(candidates) {
    // DeepSeek 大量用 div 当按钮,放宽到常见可点元素 + 短文本节点。
    const nodes = document.querySelectorAll('button, [role="button"], [role="menuitem"], [role="tab"], a, div, span')
    for (const node of nodes) {
      const text = (node.textContent || '').trim()
      if (!text || text.length > 24 || !visible(node)) continue
      if (candidates.some((candidate) => text === candidate)) return node
      if (candidates.some((candidate) => text.includes(candidate) && text.length <= candidate.length + 6)) return node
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
    throw new Error(`没找到「${description}」入口(界面可能改版,请手动导出一次)`)
  }

  async function runExport(task) {
    await backend(`/extension/export-tasks/${task.id}/status`, 'POST', { status: 'running' })
    try {
      await waitAndClick(['设置', 'Settings', '系统设置'], 10000, '设置')
      await sleep(900)
      await waitAndClick(['数据', 'Data', '数据管理'], 8000, '数据')
      await sleep(700)
      await waitAndClick(['导出数据', '导出所有数据', 'Export data', '导出'], 8000, '导出数据')
      await sleep(700)
      // 部分版本有确认弹窗,没有也不算失败。
      try {
        await waitAndClick(['确认', '确定', 'Confirm', 'OK'], 4000, '确认')
      } catch {
        log('没有确认弹窗,视为已直接开始导出')
      }
      await backend(`/extension/export-tasks/${task.id}/status`, 'POST', {
        status: 'done',
        error_message: '已触发导出;文件下载完成后应用会自动导入(下载目录监听)。',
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
