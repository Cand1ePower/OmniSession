# Devlog: feature/extension-export-clicker(扩展改为官方导出自动点击)

日期:2026-07-26
分支:`feature/extension-export-clicker`(基于 main `b2d8abf`)
背景:产品负责人试用后**放弃按需拉取模型**("我也不是希望去对话页拉取对话"),改为:扩展自动完成官方导出流的页面点击,用户只需登录;与下载目录监听(Phase 2)形成闭环。同时报告了"一直显示拉取中"的卡死问题。

## 方向变更(产品决策,PLAN Phase 4 描述随之更新)

| | 旧:按需拉取 | 新:导出自动点击 |
|---|---|---|
| 数据通道 | 平台内部 API → POST 回后端 | 官方导出 ZIP → 下载目录监听自动导入 |
| 配对 | 需要 token | **免配对**(扩展不回传对话数据) |
| ChatGPT | 全自动增量 | 自动触发导出,**点邮件链接一步无法自动化**(平台机制) |
| DeepSeek | 未实现 | 直接下载,**全自动** |
| 平台改版风险 | 内部 API 变更 | DOM 文案变更(失败会明确报告) |

旧拉取端点(token/tasks/claim/ingest/finish)按"砍功能=降级不删码"原则移入 `advanced_router`(`AIMEM_ADVANCED=1` 可恢复)。

## 改动

### 后端

- `expire_stale_extension_requests`:pending/running 超 30 分钟自动标失败——**修掉"一直拉取中"**;登记新任务和扩展领取任务时都会先过期清理。
- 新增免 token 端点:`GET /extension/export-tasks?platform`(领取待办)、`POST /extension/export-tasks/{id}/status`(running/done/failed 回报)。免 token 的依据:只暴露"用户想导出哪个平台"这一事实,后端仅监听本机,扩展不再传输任何对话内容。
- `POST /extension/sync-requests` 保留为应用侧登记入口(语义变为导出请求)。
- 安装引导页去掉配对步骤(三步装完)。
- 旧拉取端点 5 个降级 advanced。

### 扩展(v0.2.0)

- 删除 `content/chatgpt.js`(拉取适配器)。
- 新增 `content/chatgpt-export.js`:优先 POST 页面自身的导出接口(候选 `/backend-api/accounts/data_export`、`/backend-api/me/export`,与设置页按钮同一动作;400/409 且带 already 字样视为"导出已在路上");失败退回 DOM 点击(`#settings/DataControls` → 「导出数据/Export data」→「确认导出/Confirm export」,文案中英匹配、每步限时)。
- 新增 `content/deepseek-export.js`:「设置 → 数据 → 导出数据 → 确认」DOM 链路(DeepSeek 大量用 div 当按钮,匹配放宽到短文本可点元素;确认弹窗可选)。
- 两个适配器都:页面加载 2.5s 后查一次任务 + 每 30 秒轮询(标签页开着就能接新任务),失败原因回报到应用面板。
- popup 简化为"检查与应用的连接"(去掉 token/地址输入);manifest 去掉 activeTab。
- 保留:心跳(5 分钟)、端口自动发现、localhost 代理。

### 应用 UI

- 面板改名「浏览器扩展 · 一键导出」:去掉配对码整套 UI;按钮改为 导出 ChatGPT / 导出 DeepSeek / Gemini(打开 Takeout);任务状态文案 等待扩展执行/正在自动导出/已触发导出/失败,失败原因直接显示;右上角常驻「安装引导」。

## 测试与验证

- `test_extension_export_task_flow`:登记去重 → 免 token 领取 → running → done → 队列清空 → 非法状态 400 → **2 小时前的 running 任务被自动标失败**。
- `test_extension_pull_flow` 改为进阶模式客户端(端点降级后仍全绿,能力未删)。
- 引导页测试断言"配对码"不再出现。
- `pytest backend`:32 passed;`npm run build`:通过。

## 已知风险

- DOM 自动点击天然脆弱:平台改版后需要更新文案候选/选择器。设计上失败必显式回报,绝不静默。
- ChatGPT 导出接口候选路径未经线上验证,失败会自动退回 DOM 方式,再失败会在面板报错——首次真实测试时留意面板信息。
- ChatGPT 邮件链接一步无法自动化;DeepSeek 全自动。
