// ChatGPT 适配器:页面加载后询问本地后端是否有待办同步任务;
// 有则用 ChatGPT 自己的内部接口按 update_time 游标增量拉取(只读、限速),回传给后端落库。
// 原则:用户触发(应用里点「同步」才会有任务)、只读、限速(每次详情请求间隔 >= 1.2 秒)。

;(() => {
  const PLATFORM = 'chatgpt'
  const LIST_PAGE_SIZE = 50
  const MAX_CONVERSATIONS_PER_RUN = 200
  const DETAIL_INTERVAL_MS = 1200
  const BATCH_SIZE = 10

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

  async function getAccessToken() {
    const response = await fetch('/api/auth/session', { credentials: 'include' })
    if (!response.ok) throw new Error(`session 请求失败: ${response.status}`)
    const data = await response.json()
    if (!data || !data.accessToken) throw new Error('未登录 ChatGPT,无法拉取')
    return data.accessToken
  }

  async function chatgptApi(path, accessToken) {
    const response = await fetch(`/backend-api${path}`, {
      credentials: 'include',
      headers: { Authorization: `Bearer ${accessToken}` },
    })
    if (response.status === 429) {
      log('被限速,等待 30 秒重试一次')
      await sleep(30000)
      return chatgptApi(path, accessToken)
    }
    if (!response.ok) throw new Error(`ChatGPT 接口 ${path} 失败: ${response.status}`)
    return response.json()
  }

  async function listUpdatedConversations(accessToken, cursor) {
    // order=updated 按更新时间倒序;翻页直到条目不再新于游标。
    const results = []
    for (let offset = 0; offset < MAX_CONVERSATIONS_PER_RUN; offset += LIST_PAGE_SIZE) {
      const page = await chatgptApi(`/conversations?offset=${offset}&limit=${LIST_PAGE_SIZE}&order=updated`, accessToken)
      const items = (page && page.items) || []
      if (!items.length) break
      let reachedCursor = false
      for (const item of items) {
        const updated = String(item.update_time || '')
        if (cursor && updated && updated <= cursor) {
          reachedCursor = true
          break
        }
        results.push(item)
      }
      if (reachedCursor || items.length < LIST_PAGE_SIZE) break
      await sleep(DETAIL_INTERVAL_MS)
    }
    return results
  }

  async function runTask(task, cursor) {
    const accessToken = await getAccessToken()
    const updatedItems = await listUpdatedConversations(accessToken, cursor)
    log(`发现 ${updatedItems.length} 场新/更新对话(游标 ${cursor || '无'})`)
    if (!updatedItems.length) {
      await backend(`/extension/tasks/${task.id}/finish`, 'POST', { status: 'done' })
      return
    }

    // 旧的在前:游标推进过程中断掉也不会漏
    updatedItems.reverse()
    let batch = []
    let maxUpdated = cursor || ''
    for (const item of updatedItems) {
      const detail = await chatgptApi(`/conversation/${item.id}`, accessToken)
      if (!detail.id && !detail.conversation_id) detail.conversation_id = item.id
      batch.push(detail)
      const updated = String(item.update_time || '')
      if (updated > maxUpdated) maxUpdated = updated
      if (batch.length >= BATCH_SIZE) {
        const response = await backend('/extension/ingest', 'POST', {
          task_id: task.id,
          platform: PLATFORM,
          conversations: batch,
          cursor: maxUpdated,
        })
        if (!response.ok) throw new Error(`回传失败: ${JSON.stringify(response.data)}`)
        log(`已回传 ${batch.length} 场(imported=${response.data.imported}, skipped=${response.data.skipped})`)
        batch = []
      }
      await sleep(DETAIL_INTERVAL_MS)
    }
    if (batch.length) {
      const response = await backend('/extension/ingest', 'POST', {
        task_id: task.id,
        platform: PLATFORM,
        conversations: batch,
        cursor: maxUpdated,
      })
      if (!response.ok) throw new Error(`回传失败: ${JSON.stringify(response.data)}`)
      log(`已回传 ${batch.length} 场(imported=${response.data.imported}, skipped=${response.data.skipped})`)
    }
    await backend(`/extension/tasks/${task.id}/finish`, 'POST', { status: 'done' })
    log('同步完成')
  }

  async function checkAndRun() {
    if (running) return
    running = true
    try {
      const response = await backend(`/extension/tasks?platform=${PLATFORM}`)
      if (!response.ok || !response.data || !response.data.task) return
      const task = response.data.task
      log(`领取同步任务 #${task.id}`)
      await backend(`/extension/tasks/${task.id}/claim`, 'POST')
      try {
        await runTask(task, response.data.cursor || task.cursor_before || '')
      } catch (error) {
        log('同步失败', error)
        await backend(`/extension/tasks/${task.id}/finish`, 'POST', { status: 'failed', error_message: String(error) })
      }
    } catch (error) {
      // 后端不在线或未配对:静默,不打扰页面
      console.debug('[AI 对话记忆 Sync] 空转:', error)
    } finally {
      running = false
    }
  }

  // 页面加载后检查一次;popup 的「立即同步」也会发消息触发。
  chrome.runtime.onMessage.addListener((message) => {
    if (message && message.type === 'sync-now') void checkAndRun()
  })
  setTimeout(() => void checkAndRun(), 3000)
})()
