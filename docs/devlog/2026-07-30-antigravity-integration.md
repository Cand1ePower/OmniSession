# Antigravity / Antigravity IDE 本地对话读取功能集成与问题总结

## 1. 背景与问题现象

在 OmniSession (ALL-ai-in) 本地 AI 对话集合项目中，尝试集成与读取本地 **Antigravity** 和 **Antigravity IDE** 的 Agent 对话时遇到以下问题：
- 在对话库页面的“全部平台”下拉筛选框中未显示 `Antigravity` 平台。
- 手动或自动扫描时未能正常读取到本机的 Antigravity 对话记录。

---

## 2. 根因排查与分析

经过对本机文件存储结构及 OmniSession 后端代码的深入分析，确认问题根因如下：

### (1) 本机 Antigravity 对话存储分布
在本机环境中，Antigravity / Antigravity IDE 的对话记录分散存储在以下多处位置：
1. `~/.gemini/antigravity/brain/` (存储 `transcript.jsonl` / `transcript_full.jsonl`)
2. `~/.gemini/antigravity-ide/brain/` (存储 `transcript.jsonl` / `transcript_full.jsonl`)
3. `~/.gemini/antigravity/conversations/` (存储轨迹数据库 `*.db`)
4. `~/.gemini/antigravity-ide/conversations/` (存储轨迹数据库 `*.db`)
5. `%APPDATA%/Antigravity/User/workspaceStorage/`
6. `%APPDATA%/Antigravity IDE/User/workspaceStorage/`

### (2) 旧解析逻辑搜寻路径过于狭窄
在 `backend/app/importers/antigravity.py` 原有逻辑中：
- 搜寻 `brain` 时仅检查了 `antigravity-ide/brain`，遗漏了 `antigravity/brain`。
- 搜寻 `conversations` 时仅检查了 `antigravity/conversations`，遗漏了 `antigravity-ide/conversations`。
- `default_workspace_storage()` 返回单一路径，无法跨多个存储位置综合搜寻。

### (3) 后台自动增量扫描未配置 Antigravity
在 `backend/app/core/auto_rescan.py` 后台轮询服务中：
- 默认扫描目录 `DEFAULT_AGENT_DIRS` 仅配置了 `codex` 和 `claude_code`，未配置 `antigravity`。
- `_fingerprint` 目录指纹函数仅扫描 `*.jsonl`，未能涵盖 `.db` 等数据库文件。

### (4) 平台下拉列表与数据库联动机制
前端对话库下拉选择框中的平台选项是从后端 `dashboard.platforms` 及已导入对话中提取的。由于先前数据库中没有 Antigravity 的对话，因此下拉列表中未呈现 `Antigravity`。

---

## 3. 技术修复方案

### (1) 重构 Antigravity 导入解析器 (`backend/app/importers/antigravity.py`)
- **多路径综合扫描**：遍历并收集 `brain`（包含 `antigravity/brain` 和 `antigravity-ide/brain`）、`conversations`（`antigravity/conversations` 和 `antigravity-ide/conversations`）以及 `workspaceStorage` 下的所有有效对话记录。
- **会话去重与质量优先合并**：当同一 `source_conversation_id` 同时存在于 `transcript.jsonl` 与 `.db` 轨迹中时，优先保留消息内容更完整、格式更规范的 `transcript` 格式或消息条数更多的记录。

### (2) 完善后台自动定时重扫 (`backend/app/core/auto_rescan.py`)
- 在 `DEFAULT_AGENT_DIRS` 中新增 `"antigravity": Path.home() / ".gemini"`。
- 扩展 `_fingerprint` 函数，使其在处理 `antigravity` 种类时能监控 `*.jsonl` 和 `*.db` 文件的变更。
- 在 `check_and_rescan_once()` 轮询中正确绑定 `_scan_antigravity` 任务。

---

## 4. 验证与效果

1. **扫描导入验证**：
   通过触发 `/api/imports/antigravity/scan` 接口，成功一次性扫描并导入 **17 场** (共 581 条消息) Antigravity / Antigravity IDE 对话。
2. **后端与前端联动**：
   `/api/dashboard` 与 `/api/conversations/page?platform=Antigravity` API 均能精准按 `Antigravity` 返回数据。前端下拉菜单在点击“刷新数据”或重新加载后展示 `Antigravity` 选项，用户可无缝筛选与阅读其对话记录。
3. **单元测试集**：
   运行 `pytest backend/tests` 测试通过率 100% (42/42 passed)。
