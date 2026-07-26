// DOM 定位工具:按"标签文本 → 所在行 → 行内按钮"的方式找目标,比猜按钮文案稳。
// 失败时能吐出页面上实际可见的可点击文案,用于快速修选择器。

const AIMemDom = (() => {
  function visible(el) {
    if (!el || !el.isConnected) return false
    const rect = el.getBoundingClientRect()
    if (rect.width < 2 || rect.height < 2) return false
    const style = window.getComputedStyle(el)
    return style.visibility !== 'hidden' && style.display !== 'none' && Number(style.opacity || 1) > 0.05
  }

  function sleep(ms) {
    return new Promise((resolve) => setTimeout(resolve, ms))
  }

  // 找"自身文本恰好是候选之一"的最深元素(避免命中整个容器)。
  function findTextNode(candidates, root = document) {
    const matches = []
    const walker = document.createTreeWalker(root.body || root, NodeFilter.SHOW_ELEMENT)
    let node = walker.currentNode
    while (node) {
      if (node instanceof HTMLElement && visible(node)) {
        const text = (node.textContent || '').trim()
        if (text && text.length <= 30 && candidates.some((c) => text === c)) {
          matches.push(node)
        }
      }
      node = walker.nextNode()
    }
    if (!matches.length) return null
    // 最深的匹配 = 后代最少的那个
    matches.sort((a, b) => a.querySelectorAll('*').length - b.querySelectorAll('*').length)
    return matches[0]
  }

  // 从标签元素往上找,取同一行/卡片里的可见按钮。
  function buttonNearLabel(labelEl, { buttonTexts = [], maxHops = 7 } = {}) {
    let container = labelEl.parentElement
    for (let hop = 0; hop < maxHops && container; hop += 1) {
      const buttons = Array.from(container.querySelectorAll('button, [role="button"]')).filter(visible)
      if (buttons.length) {
        if (buttonTexts.length) {
          const preferred = buttons.find((b) => buttonTexts.some((t) => (b.textContent || '').trim() === t))
            || buttons.find((b) => buttonTexts.some((t) => (b.textContent || '').includes(t)))
          if (preferred) return preferred
        }
        if (buttons.length === 1) return buttons[0]
        if (!buttonTexts.length) return buttons[0]
      }
      container = container.parentElement
    }
    return null
  }

  // 直接按文案找可点元素(button/角色元素优先,短文本兜底)。root 可传弹窗节点做局部查找。
  function findClickable(candidates, { allowLoose = false, root = document } = {}) {
    const strict = root.querySelectorAll('button, [role="button"], [role="menuitem"], [role="tab"], a')
    for (const node of strict) {
      const text = (node.textContent || '').trim()
      if (!text || !visible(node)) continue
      if (candidates.some((c) => text === c)) return node
    }
    for (const node of strict) {
      const text = (node.textContent || '').trim()
      if (!text || text.length > 24 || !visible(node)) continue
      if (candidates.some((c) => text.includes(c))) return node
    }
    if (allowLoose) {
      const loose = root.querySelectorAll('div, span, li')
      for (const node of loose) {
        const text = (node.textContent || '').trim()
        if (!text || text.length > 20 || !visible(node)) continue
        // 允许带 1-4 个装饰字符(图标字形/空白)的包含匹配
        if (candidates.some((c) => text === c || (text.includes(c) && text.length <= c.length + 4))) return node
      }
    }
    return null
  }

  // 按 aria-label / title 找(头像、图标按钮这类没文字的入口)。
  function findByAria(candidates) {
    const nodes = document.querySelectorAll('[aria-label], [title]')
    for (const node of nodes) {
      if (!visible(node)) continue
      const label = `${node.getAttribute('aria-label') || ''} ${node.getAttribute('title') || ''}`
      if (candidates.some((c) => label.includes(c))) return node
    }
    return null
  }

  async function waitFor(finder, timeoutMs, intervalMs = 350) {
    const deadline = Date.now() + timeoutMs
    while (Date.now() < deadline) {
      const found = finder()
      if (found) return found
      await sleep(intervalMs)
    }
    return null
  }

  function realClick(el) {
    el.scrollIntoView({ block: 'center' })
    const rect = el.getBoundingClientRect()
    const x = rect.left + rect.width / 2
    const y = rect.top + rect.height / 2
    for (const type of ['pointerdown', 'mousedown', 'pointerup', 'mouseup', 'click']) {
      el.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y }))
    }
  }

  // 诊断:当前页面可见的可点文案(修选择器用)。
  function visibleClickableTexts(limit = 40) {
    const texts = []
    const nodes = document.querySelectorAll('button, [role="button"], [role="menuitem"], [role="tab"], a')
    for (const node of nodes) {
      const text = (node.textContent || '').trim().replace(/\s+/g, ' ')
      if (text && text.length <= 30 && visible(node) && !texts.includes(text)) texts.push(text)
      if (texts.length >= limit) break
    }
    return texts
  }

  return { visible, sleep, findTextNode, buttonNearLabel, findClickable, findByAria, waitFor, realClick, visibleClickableTexts }
})()
