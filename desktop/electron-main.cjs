const { app, BrowserWindow, Menu, shell } = require('electron')

// 去掉 File / Edit / View 应用菜单栏(快捷键如 Ctrl+C/V、F11 仍由系统处理)。
Menu.setApplicationMenu(null)
const { spawn } = require('node:child_process')
const path = require('node:path')
const fs = require('node:fs')
const http = require('node:http')
const net = require('node:net')

const isDev = Boolean(process.env.VITE_DEV_SERVER_URL)
let backendProcess = null

if (!app.requestSingleInstanceLock()) {
  app.quit()
  process.exit(0)
}

if (process.platform === 'win32') {
  app.setAppUserModelId('local.aimemory.desktop')
}

function portIsFree(port) {
  return new Promise((resolve) => {
    const server = net.createServer()
    server.once('error', () => resolve(false))
    server.once('listening', () => {
      server.close(() => resolve(true))
    })
    server.listen(port, '127.0.0.1')
  })
}

async function findPort(start, end) {
  for (let port = start; port <= end; port += 1) {
    if (await portIsFree(port)) return port
  }
  throw new Error(`No free port between ${start} and ${end}`)
}

function waitForHealth(url, timeoutMs = 15000) {
  const startedAt = Date.now()
  return new Promise((resolve, reject) => {
    const tick = () => {
      const request = http.get(url, (response) => {
        response.resume()
        if (response.statusCode && response.statusCode >= 200 && response.statusCode < 300) {
          resolve()
          return
        }
        retry(new Error(`Health returned ${response.statusCode}`))
      })

      request.on('error', retry)
      request.setTimeout(1000, () => {
        request.destroy(new Error('Health check timed out'))
      })

      function retry(error) {
        if (Date.now() - startedAt > timeoutMs) {
          reject(error)
          return
        }
        setTimeout(tick, 400)
      }
    }

    tick()
  })
}

function backendPaths() {
  const root = path.resolve(__dirname, '..')
  const devPython = path.join(root, '.venv', 'Scripts', 'python.exe')
  const packagedBackend = path.join(process.resourcesPath, 'backend', 'aimem-backend.exe')
  const userData = app.getPath('userData')
  const database = path.join(userData, 'data', 'conversations.sqlite3')
  return { root, devPython, packagedBackend, database }
}

async function startBackendIfNeeded() {
  if (isDev) return process.env.VITE_API_BASE || process.env.VITE_BACKEND_ORIGIN

  const port = await findPort(8077, 8177)
  const apiBase = `http://127.0.0.1:${port}/api`
  const { root, devPython, packagedBackend, database } = backendPaths()

  if (fs.existsSync(packagedBackend)) {
    fs.mkdirSync(path.dirname(database), { recursive: true })
    backendProcess = spawn(packagedBackend, ['--host', '127.0.0.1', '--port', String(port), '--database', database], {
      cwd: path.dirname(packagedBackend),
      windowsHide: true,
      stdio: 'ignore',
    })
    backendProcess.unref()
    await waitForHealth(`${apiBase}/health`)
    return apiBase
  }

  if (!fs.existsSync(devPython)) {
    throw new Error(`Backend runtime not found. Expected packaged backend at ${packagedBackend} or dev Python at ${devPython}`)
  }

  backendProcess = spawn(
    devPython,
    ['-m', 'uvicorn', 'app.main:app', '--app-dir', 'backend', '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: root,
      env: {
        ...process.env,
        AIMEM_CORS_ORIGINS: '["app://local"]',
      },
      windowsHide: true,
      stdio: 'ignore',
    },
  )
  backendProcess.unref()
  await waitForHealth(`${apiBase}/health`)
  return apiBase
}

function showStartupError(error) {
  const window = new BrowserWindow({
    width: 720,
    height: 360,
    backgroundColor: '#f7f8f5',
  })
  const message = error instanceof Error ? error.message : String(error)
  window.loadURL(
    `data:text/html;charset=utf-8,${encodeURIComponent(`
      <main style="font-family: system-ui, sans-serif; padding: 28px; color: #1b1f1a">
        <h1 style="font-size: 22px">启动失败</h1>
        <p>本地后端没有启动成功。开发模式请确认 .venv 已安装依赖；打包版本需要内置后端运行时。</p>
        <pre style="white-space: pre-wrap; background: #eef2ea; padding: 12px; border-radius: 8px">${message}</pre>
      </main>
    `)}`,
  )
}

function createWindow(apiBase) {
  const icon = isDev ? path.join(__dirname, 'public', 'favicon.svg') : path.join(__dirname, 'dist', 'favicon.svg')
  const window = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 980,
    minHeight: 640,
    show: false,
    icon,
    backgroundColor: '#f7f8f5',
    webPreferences: {
      contextIsolation: true,
      nodeIntegration: false,
    },
  })

  window.once('ready-to-show', () => {
    window.show()
    window.focus()
    window.moveTop()
  })

  if (isDev) {
    window.loadURL(process.env.VITE_DEV_SERVER_URL)
  } else {
    window.loadFile(path.join(__dirname, 'dist', 'index.html'), {
      query: apiBase ? { apiBase } : {},
    })
  }

  window.webContents.setWindowOpenHandler(({ url }) => {
    shell.openExternal(url)
    return { action: 'deny' }
  })

  window.webContents.on('will-navigate', (event, url) => {
    const currentUrl = window.webContents.getURL()
    if (url !== currentUrl && /^https?:\/\//.test(url)) {
      event.preventDefault()
      shell.openExternal(url)
    }
  })

  window.webContents.on('did-fail-load', (_event, _errorCode, errorDescription) => {
    console.error(`Window failed to load: ${errorDescription}`)
    window.show()
  })
}

app.whenReady().then(async () => {
  try {
    const apiBase = await startBackendIfNeeded()
    createWindow(apiBase)

    app.on('activate', () => {
      if (BrowserWindow.getAllWindows().length === 0) createWindow(apiBase)
    })
  } catch (error) {
    showStartupError(error)
  }
})

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit()
})

app.on('before-quit', () => {
  if (backendProcess && !backendProcess.killed) {
    backendProcess.kill()
  }
})
