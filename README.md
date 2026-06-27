# AI Conversation Memory

本地优先的 AI 对话记忆与复盘软件。当前 MVP 聚焦导入、浏览和关键字检索，不做平台账号登录、Cookie 保存或网页逆向。

## 当前能力

已支持：

- 中文桌面界面，左侧按供应商选择导入来源。
- ChatGPT 官方导出 ZIP 或 `conversations.json` 导入。
- Gemini / Google Takeout ZIP、JSON、HTML、TXT、Markdown 宽容导入。
- DeepSeek 手动保存的 ZIP、JSON、HTML、TXT、Markdown 宽容导入。
- Codex 本地 JSONL 会话目录扫描，默认扫描 `%USERPROFILE%\.codex\sessions`。
- Claude Code 本地 JSONL 会话目录扫描，默认扫描 `%USERPROFILE%\.claude\projects`。
- SQLite 本地存储，默认路径 `data/conversations.sqlite3`。
- 对话列表、完整对话详情和消息关键字搜索。

暂不支持：

- 自动登录 ChatGPT、Gemini、DeepSeek。
- 保存第三方平台账号、密码或 Cookie。
- Claude 官方云端导出导入。
- Qdrant / embedding 语义检索。
- LLM 摘要、周报、月报、年报。

## 快捷导入流程

网页产品：

1. 在左侧选择 ChatGPT、Gemini 或 DeepSeek。
2. 点击“打开导出页面”进入对应产品或 Takeout 页面。
3. 用户自行登录并导出数据。
4. 邮箱或页面下载到文件后，拖入导入区域或选择文件。

本地 Agent：

1. 在左侧选择 Codex 或 Claude Code。
2. 点击扫描默认目录。
3. 系统将 JSONL 会话解析为可读对话并写入 SQLite。

说明：

- ChatGPT 导出入口通常在 ChatGPT 设置的 Data controls 中。
- Gemini 使用 Google Takeout。
- DeepSeek 当前没有在项目中依赖稳定的官方批量导出 API；本 MVP 只导入用户手动获得的文件。

## 隐私

所有导入文件都在本机解析，内容默认只写入本地 SQLite。当前 MVP 不会把对话内容上传到外部模型 API。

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

## API

- `GET /api/health`
- `POST /api/imports/chatgpt`
- `POST /api/imports/gemini`
- `POST /api/imports/deepseek`
- `POST /api/imports/codex/scan`
- `POST /api/imports/claude-code/scan`
- `GET /api/imports/{task_id}`
- `GET /api/conversations`
- `GET /api/conversations/{conversation_id}`
- `GET /api/search?q=...`

## Tests

```powershell
.\.venv\Scripts\python -m pytest backend
cd desktop
npm run build
```

测试使用合成样例，不需要真实用户数据。
