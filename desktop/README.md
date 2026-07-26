# Desktop（AI 对话记忆前端）

React + TypeScript + Vite 单页应用，也是 Electron 桌面壳的渲染层。界面为五入口：搜索 / 对话库 / 回顾 / 导入与备份 / 设置，全部逻辑在 `src/App.tsx`。

## 开发启动

先启动后端（见仓库根 `README.md`），然后：

```powershell
npm install
npm run dev            # 纯浏览器开发，默认 http://localhost:5173
npm run dev:desktop    # Vite + Electron 一起启动
```

仓库根目录的 `.\start-ai-memory.bat` 会自动挑选空闲端口并同时拉起后端和前端。

## 与后端的关系

前端本身不存数据，全部数据来自 FastAPI 后端（`backend/`）。API 地址解析顺序（见 `src/App.tsx` 顶部）：

1. URL 查询参数 `?apiBase=http://127.0.0.1:8078/api`（`start-ai-memory.bat` 和 Electron 壳用这种方式注入动态端口）；
2. 环境变量 `VITE_API_BASE`（构建期注入，写在 `.env` 或命令行）；
3. 默认值 `http://127.0.0.1:8000/api`。

后端进阶接口（分析队列 / 语义检索等）默认关闭，与本前端无关；详见根 README「进阶模式」。

## 构建与打包

```powershell
npm run build       # tsc -b 类型检查 + vite build，产物在 dist/
npm run lint        # oxlint
npm run pack:win    # 先 build，再用 electron-builder 打 Windows 目录包（release/）
```

打包入口：

- Electron 主进程为 `electron-main.cjs`（`package.json` 的 `main`）。它负责找空闲端口、拉起打包好的后端（`extraResources` 里的 `../release-backend/aimem-backend`）、等健康检查通过后加载 `dist/index.html` 并带上 `?apiBase=` 参数。
- electron-builder 配置内联在 `package.json` 的 `build` 字段。
