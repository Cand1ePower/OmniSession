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

## v0.2.1 修复(首次真实测试反馈,2026-07-26)

实测结果:ChatGPT 设置被自动打开、能看到导出按钮但没点击;DeepSeek 只打开了对话页。诊断与修复:

1. **ChatGPT 没点击**:「导出数据」是行标签(div),真正的按钮只写「导出」——原来的"按钮文案匹配"找不到目标。改为**标签文本 → 所在行 → 行内按钮**的三段定位(`findTextNode` 找最深文本节点 → `buttonNearLabel` 向上最多 7 层找行内 button)。
2. **DeepSeek 无动作**:设置入口是**无文字的头像按钮**,文本匹配必然失败。新增三路入口查找:可见「设置」文字 → aria-label/title 匹配 → 侧栏下半部小尺寸头像启发式(img ≤48px、left<320、下半屏)→ 点开后再找「系统设置」。
3. **用户看不到扩展在干嘛**(需求):新增右下角**悬浮状态窗(HUD)**——发现任务/打开设置/点击导出/确认导出逐步打勾,成功绿点自动关闭,失败红点显示原因并带「重试」按钮。
4. **可修复性**:每次失败把页面上实际可见的可点击文案(前 20 个)写进错误信息回报应用面板 + 完整列表进控制台——用户把失败信息发回来即可一轮修准选择器。
5. 点击改用完整鼠标事件序列(`pointerdown→mousedown→pointerup→mouseup→click`)+ `scrollIntoView`,兼容 React 合成事件监听。
6. 公共代码抽到 `content/hud.js` / `content/dom-utils.js`,manifest 按顺序注入。

## v0.3.0(2026-07-26,第二轮反馈:ChatGPT 链路已跑通)

1. **导出成功后回到应用**:ChatGPT 确认导出点击成功 → 扩展 background 用 `chrome.tabs.query` 找到本机应用标签页(127.0.0.1/localhost)并聚焦;应用侧新增任务状态轮询(有 pending/running 时每 8 秒),任务转 done 时按平台弹提示——ChatGPT:"📧 留意邮箱,点邮件里的下载链接后自动导入";失败转 error 提示并带原因。首次加载只记录历史状态,不为旧任务弹窗。
2. **Gemini Takeout 自动勾选**(新适配器 `content/gemini-takeout.js`):应用「导出 Gemini」登记任务 → 打开 takeout.google.com → 等产品列表加载 → 「取消全选」按钮(中英)或逐个取消 → 按 aria-label/行文本找到 Gemini 行勾上 → 复核清掉漏网已选项 → HUD 提示"请点下一步"。Takeout 打包完成邮件下载的 takeout-*.zip 本来就会被下载监听识别为 gemini 自动导入(Phase 2 已有)。
3. 应用面板 Gemini 按钮从"打开 Takeout 链接"升级为正式导出任务。

## v0.3.1(2026-07-26,Takeout 选项勘误)

查证(llmnesia / xtrace / univik 一致):**Takeout 顶层「Gemini」只导出 Gems 配置,不含对话**;网页对话在「我的活动 My Activity → 该行"包含所有活动数据"按钮 → 弹窗只勾 Gemini Apps」,导出为 `Takeout/My Activity/Gemini Apps/MyActivity.html`。适配器重写为嵌套流程:取消全选 → 勾 My Activity(排除 Gemini 行误匹配)→ 打开行内活动数据弹窗 → 弹窗内取消全选 → 只勾 Gemini Apps → 复核 → 确定 → 提示点「下一步」。弹窗没有 Gemini Apps 时明确报"账号未开启 Gemini Apps Activity"。`findClickable` 支持弹窗局部查找(root 参数)。

已知质量缺口:MyActivity.html 目前走通用 HTML 转录解析,拆不出多轮就整文件保底导入(数据不丢);待第一个真实 Takeout 包落地后按实际结构写专用解析器。

## v0.4.0(2026-07-26,第三轮反馈 + Claude 支持)

1. **Takeout"产品列表没加载出来"修复**(用户截图定位):列表明明已渲染,但 Google Material 勾选框是 **opacity:0 的透明 input** 盖在样式层下,原可见性过滤(要求 opacity>0.05)把它们全滤掉,导致误判"没加载"。`checkboxes()` 改为"自身或父元素有几何尺寸即可",不看透明度。
2. **Claude 网页导出全链路**(新):
   - 扩展 `content/claude-export.js`:任务 → 跳 `claude.ai/settings/data-privacy-controls`(SPA 整页跳转后脚本重启会重新领取 running 任务续跑)→ 标签行/按钮双路找「导出数据」→ 可选确认 → 完成后回应用 + 邮箱提醒。
   - 后端:`POST /api/imports/claude`(手动导入入口)、`KNOWN_SOURCE_KINDS`/扩展平台白名单/schema 平台名迁移加 claude。
   - **识别去歧义**:ChatGPT 和 Claude 的导出包都含 conversations.json——Claude 特征是 `users.json`/`projects.json`,以此区分;文件名含 claude 也直接判定。
   - 导入器:`_extract_message_values` 加 `chat_messages` key(Claude 的 uuid/name/sender/text 本来就被宽容解析覆盖);跳过 Claude 的 users.json/projects.json 元数据文件;空 JSON 不再兜底成"文档对话"。
   - 应用:导入页新增 Claude 上传卡片 + 扩展面板「导出 Claude」按钮 + 完成提示(留意邮箱)。

## v0.5.0(2026-07-26,第四轮反馈)

1. **Takeout 勾成 Ads 而不是 Gemini Apps**:`rowText` 从勾选框向上爬容器取文本时,"Ads" 只有 3 个字符被 `>3` 的判断跳过,继续爬到整个列表层——列表文本里含 "Gemini Apps",于是第一行 Ads 被误判为 Gemini 行。修复:爬层时**遇到第二个勾选框立即停**(说明已越过行级),文本长度阈值放宽到 ≥2;目标行查找改为 **aria-label 优先**;弹窗内复核改按元素身份而非文本二次匹配,并在重渲染后重新定位做最终确认。
2. **自动点「下一步」**(需求):弹窗确定后自动滚到底、点「下一步/Next step」,HUD 提示确认默认选项后点「创建导出」。
3. 这轮同时落地的应用侧改进(非扩展):
   - **过程记录折叠**:详情页消息流把非对话角色(tool/system/event:*/reasoning 等)按连续段折叠为"N 条过程记录"占位,点击展开,顶部有全局开关;对话主线(用户/AI)优先展示。
   - **Codex / Claude Code 真实标题**:Codex 从 `~/.codex/session_index.jsonl`(thread_name)、Claude Code 从 `~/.claude/sessions/*.json`(name)读取会话真实标题,取代"第一句话当标题";标题纳入会话 content_hash,重启后的全量重扫会自动把存量会话标题替换掉。索引文件本身不在扫描指纹内,标题更新依赖下次内容变化或重启触发的重扫。

## 已知风险

- DOM 自动点击天然脆弱:平台改版后需要更新文案候选/选择器。设计上失败必显式回报,绝不静默。
- ChatGPT 导出接口候选路径未经线上验证,失败会自动退回 DOM 方式,再失败会在面板报错——首次真实测试时留意面板信息。
- ChatGPT 邮件链接一步无法自动化;DeepSeek 全自动。
