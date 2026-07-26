# Devlog: feature/agent-auto-rescan(启动自动增量重扫)

日期:2026-07-26
分支:`feature/agent-auto-rescan`(基于 main `76f6da9`)
对应路线图:PLAN.md Phase 2 第 1 条「Codex/Claude Code 启动时自动增量重扫 + 文件监听」

## 背景

本地 agent 会话(Codex / Claude Code)以前只能手动点"扫描默认目录"。Phase 2 的目标是让数据自动是全的:应用启动就把新会话收进来,之后有新会话也自动进。

## 改动(纯后端,无 UI 改动)

- `app/core/auto_rescan.py`(新模块)
  - 目录指纹 = 所有 `*.jsonl` 的 `(路径, mtime_ns, size)` 元组序列。**指纹没变就跳过,变了才扫**——这是"增量"的实现方式;扫描本身仍是全量解析,由导入层按 `source_conversation_id` 替换去重(已有测试保证不产生重复)。
  - `check_and_rescan_once(dirs)`:可注入目录做测试;首次调用无历史指纹必然重扫 = 启动时自动重扫。目录不存在 → `missing`,空目录 → `empty`(不会制造失败任务),扫描抛错 → `error` 且**不推进指纹**,下一轮自动重试。
  - `start()/stop()`:守护线程,启动先扫一轮,之后 `Event.wait(interval)` 轮询(默认 300 秒);单来源失败不会杀死线程。
  - "文件监听"用轮询 + mtime 指纹实现而不是 watchdog 之类的 inotify 库:零新依赖,300 秒粒度对"回来看对话"的场景足够。
- `app/config.py`:`auto_rescan_enabled`(env `AIMEM_AUTO_RESCAN`,默认开)、`auto_rescan_interval_seconds`(env `AIMEM_AUTO_RESCAN_INTERVAL`,默认 300)。
- `app/main.py`:lifespan 启动时 `auto_rescan.start()`(受开关控制),关闭时 `stop()`。
- `app/api/routes.py`:`GET /api/imports/auto-rescan/status` 返回开关、线程状态、每来源最近检查结果。路径是两段所以与 `GET /imports/{task_id}` 无冲突。
- `app/models/schemas.py`:`AutoRescanSource` / `AutoRescanStatus`。

## 测试与验证

- 新增 `test_auto_rescan_detects_changes_incrementally`:
  - 第一轮无指纹 → 重扫,imported=1;
  - 第二轮无变化 → `unchanged`,不产生任务;
  - 追加一行后 → 指纹变化 → 重扫,同一会话被替换(库里仍 1 场、message_count=2);
  - 缺失目录 → `missing` 不报错;
  - 状态端点返回 codex + claude_code 两行。
- `pytest backend`:26 passed。

## 设计取舍

- 每次自动重扫都会写一条 import_task 记录(复用 `_scan_agent_logs`),调试页可见,合并 sync-status 分支后"上次同步"也会随之更新——两个功能天然咬合。
- `auto_rescan` 在函数内延迟导入 `app.api.routes`,避免 core→api 的模块级循环依赖;正式分层重构留给以后(见遗留)。
- 现有测试用 `TestClient(app)` 不带 context manager,不触发 lifespan,所以测试里线程不会启动,不会扫到真实的 `%USERPROFILE%` 目录。

## 合并后真实数据验证(2026-07-26)

用本机真实目录 + 临时库同步跑了一次 `check_and_rescan_once()`:

- `~/.codex/sessions`(94 个 jsonl,363MB):status=partial,导入 91 个会话(个别损坏文件按宽容策略记入错误列表,不中断);
- `~/.claude/projects`(14 个 jsonl,11MB):status=success,导入 14 个;
- **首轮耗时 89 秒**(守护线程内运行,应用启动不被阻塞,期间 API 正常响应);
- **第二轮 0.02 秒**(指纹命中,完全跳过)——增量机制符合预期;
- 落库 76 场(imported 105 项中同一会话的多个 rollout 被按 source_conversation_id 替换合并),库文件 693MB(保留 raw_json/raw_content 是备份定位的既定设计)。

结论:首次启动会有一次分钟级的后台初扫(数据量大时),之后近乎零成本。

## 遗留

- `_scan_agent_logs`/`_persist_parse_result` 应从 routes.py 下沉到 core 层,让 auto_rescan 不必反向引用 API 模块。
- 目录指纹变了就全量重parse(363MB ≈ 89 秒):活跃使用 Codex 时每 5 分钟就会全量重扫一次。下一步优化方向是**按文件级指纹只重parse变化的文件**,预计把常态重扫降到秒级。
- UI 上暴露"自动重扫开关/状态"可以挂在导入页,等三个分支合并后统一做。
- 合并到 main 后需在 `docs/PLAN.md` 进度日志补一行。
