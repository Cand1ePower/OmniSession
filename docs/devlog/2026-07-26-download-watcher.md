# Devlog: feature/download-watcher(下载目录监听)

日期:2026-07-26
分支:`feature/download-watcher`(基于 main `76f6da9`)
对应路线图:PLAN.md Phase 2 第 2 条「下载目录监听自动识别导出包」

## 背景

ChatGPT / Gemini / DeepSeek 的导出都是"网页点导出 → 文件落到下载目录 → 手动拖进应用"。最后一步是纯粹的摩擦:文件已经在本机了,应用应该自己发现它。

## 改动

### 后端

- `app/core/download_watch.py`(新模块)
  - **识别规则(保守优先)**:名字含 `deepseek` → deepseek;zip 名含 `takeout` → gemini;其余 zip 打开看内容——含 `conversations.json` → chatgpt,含 `Takeout/` 目录 → gemini;`*conversations*.json` → chatgpt;识别不出**一律不导入**。跳过 `.crdownload/.part/.tmp/.download` 半成品,mtime 距今 < 5 秒的文件视为可能仍在写入,下一轮再处理。
  - **只导入启动后新落地的文件**:线程启动先 `record_baseline()`,把目录里已存在的候选记为 `baseline` 状态(界面可见但不导入),避免首次启动突然吞掉下载目录里的陈年文件。同名文件之后 mtime/size 变了(重新导出覆盖)会正常导入。
  - **防重复**:新表 `watched_downloads(path 主键, mtime_ns, size, detected_kind, status, task_id)`,重启后也不会重复导入;导入复用 `_persist_parse_result`,对话层再按内容 hash 去重,双保险。
  - 单个包解析失败记 `failed`(含失败 import_task,调试页可见),不影响监听线程。
  - `start()/stop()` 守护线程,默认 60 秒一轮;目录默认 `~/Downloads`,可用 `AIMEM_DOWNLOAD_DIR` 覆盖。
- `app/db/schema.py`:新增 `watched_downloads` 表(`CREATE TABLE IF NOT EXISTS`,旧库自动补)。
- `app/config.py`:`download_watch_enabled`(env `AIMEM_DOWNLOAD_WATCH`,默认开)、`download_watch_dir`(env `AIMEM_DOWNLOAD_DIR`)、`download_watch_interval_seconds`(env `AIMEM_DOWNLOAD_WATCH_INTERVAL`,默认 60)。
- `app/main.py`:lifespan 启停线程。
- `app/api/routes.py`:`GET /api/downloads/watch/status`(开关、目录、最近检查时间、最近 20 条文件记录)。
- `app/models/schemas.py`:`DownloadWatchItem` / `DownloadWatchStatus`。

### 前端(desktop/src/App.tsx + App.css)

- `ImportView` 新增「下载目录监听」面板:状态/目录/间隔/最近检查 readout + 最近发现的文件列表(`已自动导入`/`启动前已存在`/`导入失败` 徽标),并说明"启动前已存在的文件不会被自动导入"。
- `downloadWatch` state + `loadDownloadWatch()` 纳入 `refreshAll`。

## 测试与验证

- 新增 `test_download_watcher_imports_only_new_export_packages`:
  - 启动前已存在的包 → baseline,不导入;
  - 新落地的 ChatGPT zip → 识别为 chatgpt 并导入,库里出现对话;
  - 同一文件第二轮不重复导入;
  - 无关 zip(无 conversations.json)不导入;
  - `detect_kind` 对 takeout/deepseek/exe 的判定;
  - 状态端点返回 baseline 与 imported 两条记录。
- `pytest backend`:26 passed;`npm run build`:通过。

## 设计取舍

- 轮询而非文件系统事件:零依赖、跨平台稳,60 秒延迟对"导出后回到应用"的节奏无感。
- 只认"新文件":自动化的惊吓成本远高于收益,存量文件让用户手动拖(或以后加"一键导入已发现文件"按钮)。
- DeepSeek 只按文件名识别:其导出无稳定结构特征,内容嗅探误报风险高。

## 合并时发现并修复的问题

- 测试偶发失败(约 50%)暴露一个真实边界:Windows 上新写入文件的 mtime 可比 `datetime.now(UTC)` **快约 1µs**(NTFS 时间戳与 Python 时钟源不同,实测 500 个新文件中 340 个如此)。`min_age_seconds=0` 时 `now - mtime < 0` 成立,新文件被误判为"还在下载"而跳过。修复:`min_age_seconds <= 0` 时完全跳过年龄检查(生产路径用默认 5 秒,不受影响)。合并后全量测试连续 6 次 28 passed。

## 遗留

- 界面可加"把 baseline 文件手动导入"的按钮(数据已在状态接口里)。
- Phase 4 扩展落地后,监听与扩展拉取应共享"来源同步"的展示。
- 合并到 main 后需在 `docs/PLAN.md` 进度日志补一行。
