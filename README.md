# OmniSession

本地优先的 AI 对话记忆库：把散落在各平台的 AI 对话**聚合**进来、**备份**在本地、需要时快速**检索**出来。不做平台账号登录、Cookie 保存或网页逆向。

## 当前能力（四入口 + 设置）

界面收敛为五个入口：

- **搜索**（默认首屏）：关键词全文检索，多关键词 AND、平台 / 项目 / 时间范围过滤；点结果直达命中的那条消息（详情页内可在命中间上下跳转）。
- **对话库**：统一对话列表，支持搜索、过滤、排序、触底自动翻页、收藏（★ 与仅收藏过滤）；详情页 Markdown 渲染消息流（代码块 / 表格可读）、工具调用 / 思考过程 / 系统注入等过程记录默认折叠（Codex 与 Claude Code 只保留真实用户输入和 AI 回复为主线）、超长消息默认只显示前段可展开、消息按 50 条分页触底自动续载、手动修正标题 / 摘要、项目归属、导出 Markdown。
- **回顾**：概览（平台分布、活跃趋势）/ 时间线 / 报告三个子页签；报告含每日对话数柱状图与活跃时段热力图（数据来自纯 SQL 统计）。
- **导入与备份**：各平台导入入口 + 数据库备份导出 / 恢复。
- **设置**：应用偏好、数据质量修复、项目归档规则、调试信息。

支持的导入来源：

- ChatGPT 官方导出 ZIP 或 `conversations.json`。
- Gemini / Google Takeout ZIP、JSON、HTML、TXT、Markdown 宽容导入。
- DeepSeek 手动保存的 ZIP、JSON、HTML、TXT、Markdown 宽容导入。
- Codex 本地 JSONL 会话目录扫描，默认 `%USERPROFILE%\.codex\sessions`。
- Claude Code 本地 JSONL 会话目录扫描，默认 `%USERPROFILE%\.claude\projects`。
- Grok CLI 本地会话目录扫描，默认 `%USERPROFILE%\.grok\sessions`，读取 `updates.jsonl`（旧格式回退到 `chat_history.jsonl`）。

存储：SQLite 单文件，默认路径 `data/conversations.sqlite3`。

自动同步（Phase 2，默认开启）：

- **启动自动重扫**：应用启动时及之后每 5 分钟，按目录指纹增量重扫 Codex / Claude Code / Grok CLI 会话目录（没变化不扫）；`AIMEM_AUTO_RESCAN=0` 关闭，`AIMEM_AUTO_RESCAN_INTERVAL` 调周期。
- **下载目录监听**：每 60 秒检查下载目录（默认 `~/Downloads`，`AIMEM_DOWNLOAD_DIR` 可改），自动识别并导入新落地的 ChatGPT / Google Takeout / DeepSeek 导出包；应用启动前已存在的文件不会被自动导入；`AIMEM_DOWNLOAD_WATCH=0` 关闭。
- **每来源同步状态**：导入页每个来源显示「上次同步 X 天前 / 从未同步」和已存对话数；网页平台超过 14 天未同步会亮黄条提醒。
- **cwd 自动归项目**：Codex / Claude Code / Grok CLI 会话按工作目录末级目录自动归入项目（存量启动时回填）。
- **每周自动备份**（设置里开启）：自动导出备份 ZIP 到可配置目录（填 OneDrive / NAS 路径即自动异地），滚动保留最近 5 份。
- **浏览器扩展一键导出（ChatGPT / DeepSeek）**：装好 `extension/` 目录的 MV3 扩展（免配对，自动探测应用端口）后，应用里点「导出」，扩展会在平台页面自动完成导出点击；导出包下载落地即被自动导入。ChatGPT 需点一次平台确认邮件里的下载链接，DeepSeek 全自动。安装与验证见 `extension/README.md`。

复盘（回顾 → 报告）：纯 SQL 统计生成日报 / 周报 / 月报——平台环比、每日节奏、活跃时段热力图、高频主题词、亮点对话、话题变化；设置里可开「每周自动生成周报」；配置了 LLM key 时报告末尾追加可选的 AI 叙事总结（失败不影响统计主体）。

## 进阶模式（默认关闭）

分析队列、待办、知识沉淀、prompt 版本、语义检索等进阶后端接口默认不挂载。设置环境变量 `AIMEM_ADVANCED=1` 后重启后端即可恢复这些 API（无对应 UI）。

## 快捷导入流程

网页产品：

1. 在「导入与备份」页选择 ChatGPT、Gemini 或 DeepSeek。
2. 点击“打开导出页面”进入对应产品或 Takeout 页面。
3. 用户自行登录并导出数据。
4. 下载到文件后，拖入导入区域或选择文件。

本地 Agent：

1. 选择 Codex、Claude Code 或 Grok CLI。
2. 点击扫描默认目录。
3. 系统将 JSONL 会话解析为可读对话并写入 SQLite。

说明：

- ChatGPT 导出入口通常在 ChatGPT 设置的 Data controls 中。
- Gemini 使用 Google Takeout。
- DeepSeek 当前没有稳定的官方批量导出 API；只导入用户手动获得的文件。

## 隐私

所有导入文件都在本机解析，内容默认只写入本地 SQLite，**默认不会把对话内容上传到任何外部模型 API**。仅当用户主动配置了远程模型（LLM / Embedding 设置）并启用进阶分析（`AIMEM_ADVANCED=1`）时，才会按该配置把对话内容发送给所配置的服务。

不要提交 `.env`、SQLite 文件或真实 API key。它们已经在 `.gitignore` 中。

## Backend

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r backend\requirements.txt
.\.venv\Scripts\python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
```

Health check:

```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

## Desktop

In a second terminal:

```powershell
cd desktop
npm install
npm run dev:desktop
```

The desktop app expects the backend at `http://127.0.0.1:8000/api`. Override with `VITE_API_BASE` if needed.

一键启动（自动选端口、起后端和前端）：`.\start-ai-memory.bat`。

## Runtime safety and remote access

`.\start-ai-memory.bat` is idempotent: repeated launches reuse the healthy backend and Vite server recorded in `.playwright-cli\active-instance.json` instead of creating another SQLite writer. The backend also holds an OS-level `data\conversations.sqlite3.instance.lock` for its lifetime, so a manually started duplicate exits with a clear error.

If an older version has already left duplicate processes running, use `.\stop-ai-memory.bat` once, then start again. It stops only ALL-ai-in launcher process trees and never deletes the database.

For direct Tailscale access, run `.\start-ai-memory.bat tailscale`; the frontend binds to `0.0.0.0` and the printed `Tailscale IP:port` is the address to open from another device.

## API

主 API（默认可用）：

- `GET /api/health`、`GET /api/debug/logs`
- `POST /api/imports/chatgpt` / `gemini` / `deepseek`、`POST /api/imports/codex/scan` / `claude-code/scan` / `grok/scan`、`GET /api/imports/{task_id}`
- `GET /api/sources/status`(每来源同步状态)、`GET /api/imports/auto-rescan/status`、`GET /api/downloads/watch/status`
- 扩展(免 token):`GET /api/extension/status`、`POST /api/extension/heartbeat`、`GET /api/extension/install-guide`、`POST /api/extension/sync-requests`、`GET /api/extension/export-tasks`、`POST /api/extension/export-tasks/{id}/status`
- `GET /api/conversations`、`GET /api/conversations/page`、`GET /api/conversations/{id}`、`PATCH /api/conversations/{id}`、`PATCH /api/conversations/{id}/project`、`DELETE /api/conversations/{id}`、`DELETE /api/conversations?source=...`、`POST /api/conversations/delete`
- `GET /api/search`、`GET /api/search/enhanced`
- `GET /api/dashboard`、`GET /api/timeline`、`GET /api/reports`、`POST /api/reports/generate`、`GET /api/reports/{id}/markdown`
- `GET /api/projects`、`POST /api/projects`、`GET /api/projects/{name}`
- `GET /api/data-quality/mojibake`、`POST /api/data-quality/mojibake/repair`
- `GET/PUT /api/settings/*`（app、preferences、tag-rules、project-rules、llm、embedding 等）
- `GET /api/backup/info`、`GET /api/backup/export`、`POST /api/backup/restore`
- `GET /api/exports/conversations/{id}/markdown`、`GET /api/exports/projects/{name}/markdown`

进阶 API（需 `AIMEM_ADVANCED=1`）：

- `POST /api/analysis/enqueue`、`GET /api/analysis/jobs`、`GET /api/analysis-queue`、analysis jobs / queue / worker 全套控制接口、`GET/PATCH /api/analysis/{conversation_id}`
- `GET /api/todos`、`PATCH /api/todos/{id}`、`GET /api/knowledge`、`GET /api/prompts`
- `GET /api/semantic/index`、`POST /api/semantic/index/rebuild`、`GET /api/semantic/search`、`GET /api/semantic/similar/{id}`
- 旧扩展拉取模型(已弃用):`POST /api/extension/token`、`GET /api/extension/tasks`、claim / ingest / finish
- `GET /api/exports/todos/markdown`、`GET /api/exports/knowledge/markdown`

## Tests

```powershell
.\.venv\Scripts\python -m pytest backend
cd desktop
npm run build
```

测试使用合成样例，不需要真实用户数据。

## 方向文档

产品方向与路线图见 `docs/PLAN.md`（当前唯一权威文档）。
