# Devlog: feature/browser-extension(Phase 4 浏览器扩展,ChatGPT 先行)

日期:2026-07-26
分支:`feature/browser-extension`(基于 main `dfa6a65`)
对应路线图:PLAN.md Phase 4「浏览器扩展(独立立项)」——已确认的**按需拉取模型**,不是自动化"点导出等邮件下载"。

## 架构(与 PLAN 第二/四节一致)

```
应用点「同步」→ POST /extension/sync-requests 登记任务(pending)
→ 用户打开 chatgpt.com(系统浏览器,已装扩展)
→ content script 领取任务(claim → running)
→ /api/auth/session 拿页面自己的 accessToken(不落盘、不回传)
→ backend-api/conversations?order=updated 按 update_time 游标增量列出
→ 逐场拉详情(间隔 ≥1.2s,429 退避 30s),每 10 场一批
→ POST /api/extension/ingest(X-AIMem-Token 配对鉴权)
→ 后端复用 ChatGPT 导入管道落库,游标推进
→ finish(done/failed)
```

## 改动

### 后端

- `app/db/schema.py`:新表 `extension_sync_requests`(platform/status/游标前后/导入计数/错误)。
- `app/db/repository.py`:token 与游标存 `app_settings`(`extension_token` / `extension_cursors`);同步任务 CRUD;同平台 pending/running 任务去重复用。
- `app/importers/chatgpt.py`:公开 `parse_conversation_payload`——ChatGPT 内部 API 的 conversation 详情与导出格式的 mapping 树**同构**,零新解析代码。
- `app/api/routes.py` 新端点(均主 router):
  - 应用侧:`POST /extension/token`(生成配对码)、`GET /extension/status`、`POST /extension/sync-requests`
  - 扩展侧(`X-AIMem-Token` 鉴权,401 拒绝):`GET /extension/tasks`、`POST /extension/tasks/{id}/claim`、`POST /extension/ingest`、`POST /extension/tasks/{id}/finish`
  - ingest 走与 ZIP 导入相同的 normalize + insert_conversation 管道,每批记一条 import_task → 「上次同步」随之更新;游标只前进不后退。
  - v1 仅接受 `platform=chatgpt`,DeepSeek/Gemini 返回 400(按 PLAN 优先级排队)。

### 扩展(`extension/`,MV3)

- `manifest.json`:permissions 仅 storage + activeTab;host_permissions 仅 localhost(后端)+ chatgpt 域 content script。
- `background.js`:localhost 代理(content script 受页面 CORS 限制,service worker 的 fetch 走 host_permissions)。
- `content/chatgpt.js`:核心适配器——领取任务、增量列表(单次上限 200 场)、限速拉详情、分批回传、游标随批推进(中断恢复不重复)、429 退避。未配对/后端不在线时静默空转。
- `popup.html/js`:后端地址 + 配对码配置、连接测试、「立即同步」。
- `README.md`:开发者模式加载步骤、配对流程、发布前手动验证清单。

### 应用 UI

- 导入页新增「浏览器扩展同步」面板:生成/重新生成配对码(等宽字体、点击全选)、同步 ChatGPT 按钮(登记任务 + 打开 chatgpt.com)、DeepSeek/Gemini 占位禁用、最近同步任务列表(等待领取/拉取中/完成/失败 + 导入计数)、游标时间显示(兼容 epoch 与 ISO 两种 update_time 格式)。

## 边界与安全

- 后端只监听 127.0.0.1;配对码在 `GET /extension/status` 中明文返回给**本机应用 UI** 用于展示复制——本地单用户场景可接受,若未来后端可远程访问需改为一次性显示。
- 扩展不保存平台账号/密码/Cookie,accessToken 只在页面内存中使用。
- 只读拉取、用户触发、限速——PLAN 第五节唯一放宽项的三个条件全部满足。

## 测试与验证

- `test_extension_pull_flow`:未配对 401 → 配对 → 任务登记去重 → 错误平台 400 → 错 token 401 → 领取 → mapping 格式 ingest 落库(消息顺序正确)→ 重复回传 skipped 不重复 → finish → 游标推进到下一任务 → 扩展拉取计入来源同步状态。
- `pytest backend`:29 passed;`npm run build` + oxlint:通过。
- 扩展本体无法在本环境端到端跑,README 附发布前手动验证清单(未配对静默、401 提示、领取-运行-完成、二次同步只拉增量、中断恢复、429 退避)。

## 遗留

- DeepSeek → Gemini 适配器(各自的会话列表/详情接口探明后照 chatgpt.js 模式加)。
- 商店发布 + 自动配对(PLAN:商店页一键安装,不做静默安装)。
- 任务卡在 running(标签页被关)目前靠重开页面继续;可加超时回退 pending。
- 合并到 main 后在 PLAN.md 进度日志补一行。
