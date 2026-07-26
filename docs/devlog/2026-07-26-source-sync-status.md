# Devlog: feature/source-sync-status(每来源同步状态)

日期:2026-07-26
分支:`feature/source-sync-status`(基于 main `76f6da9`)
对应路线图:PLAN.md Phase 2 第 3 条「每来源显示"上次同步 X 天前"」

## 背景

"数据不全"的第一步是让用户**看见**不全:每个来源上次什么时候同步过、库里已经存了多少场。此前导入页只有导入入口,没有任何状态反馈。

## 改动

### 后端

- `app/db/repository.py`
  - 新增 `KNOWN_SOURCE_KINDS`(chatgpt / gemini / deepseek / codex / claude_code)。
  - 新增 `source_sync_status(connection)`:每来源取最近一次 `success`/`partial` 导入任务(时间、状态、导入/跳过条数)+ 对话总数和最近 `imported_at`;`days_since_sync` 由后端按 UTC 计算(import_tasks 的时间戳是 SQLite `CURRENT_TIMESTAMP`,UTC)。已知五来源永远出现在结果里(没同步过则字段为 null),额外出现过的 kind 也会附加在后面。
- `app/models/schemas.py`:新增 `SourceSyncStatus` 模型。
- `app/api/routes.py`:新增 `GET /api/sources/status`(主 router,非进阶)。注意路径故意用 `/sources/status` 而不是 `/imports/status`,避免与 `GET /imports/{task_id}`(int 路径参数)纠缠。

### 前端(desktop/src/App.tsx + App.css)

- 新增 `SourceSyncStatus` 类型、`sourceStatus` state、`loadSourceStatus()`,并纳入 `refreshAll`(导入/扫描完成后本来就会 `refreshAll`,状态随之刷新)。
- `ImportView` 每张来源卡片显示同步状态行:`从未同步`(警示色)/ `今天已同步` / `昨天同步` / `上次同步 X 天前`,已有数据时追加`已存 N 场`。卡片与后端按 `provider.sourceKind`(如 `claude_code`)匹配。
- CSS:`.import-card .sync-hint`,未同步时用 `--warn` 色。

## 测试与验证

- 新增 `test_source_sync_status_reports_recent_import`:空库时五来源全部"从未同步";导入一个 ChatGPT ZIP 后 chatgpt 行的 `last_sync_at`/`status=success`/`imported=1`/`days_since_sync=0` 正确,未动过的 codex 仍为 null。
- `pytest backend`:26 passed。
- `npm run build`(tsc + vite):通过。

## 设计取舍

- "上次同步"的口径 = 最近一次**成功或部分成功**的导入任务,失败任务不算同步(失败不会让数据变全)。
- 天数在后端算,避免前端处理 SQLite UTC 字符串的时区坑。

## 遗留

- 合并到 main 后需在 `docs/PLAN.md` 进度日志补一行。
- Phase 4 浏览器扩展落地后,此接口是"每来源同步状态"的天然承载点(扩展拉取也写 import_tasks)。
