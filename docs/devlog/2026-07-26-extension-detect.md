# Devlog: feature/extension-detect(扩展安装检测与自动引导)

日期:2026-07-26
分支:`feature/extension-detect`(基于 main `24c6cb7`)
需求:应用自动检查扩展是否已安装;没装则自动打开浏览器完成安装。

## 能力边界(先说清)

浏览器**禁止静默安装扩展**(PLAN 第四节也明确不做),所以"全自动装"不存在。本分支把自动化推到边界之内的最大值:

1. **自动检测**:扩展 service worker 每 5 分钟(chrome.alarms)+ 启动/安装/配置保存时向 `POST /api/extension/heartbeat` 发心跳(免 token,只上报版本号——后端仅监听本机,记录"装了"不暴露数据);后端存入 `app_settings.extension_runtime`,6 分钟内有心跳即 `online=true`。
2. **后端端口自动发现**:扩展探测候选端口(8000、8077-8085)的 `/api/health`,找到即写入 storage——解决 bat 动态端口导致用户要手改地址的问题。
3. **未安装自动引导**:点「同步 ChatGPT」时后端返回 `online=false` → 自动打开本地安装引导页(`GET /api/extension/install-guide`,后端渲染的中文 HTML:chrome://extensions 复制按钮、扩展目录路径复制按钮、配对码直接展示、后端地址取 `location.origin`);面板上也常驻「打开安装引导页」入口和 已连接/未检测到 状态。

## 改动

- 后端:`record_extension_heartbeat`/`get_extension_runtime`(repository);`POST /extension/heartbeat`、`GET /extension/install-guide`,`GET /extension/status` 增加 `online`/`last_seen_at`/`extension_version`。
- 扩展:manifest 加 `alarms` 权限;background.js 加 `discoverBackend()`(候选端口探测,1.5s 超时)与 `sendHeartbeat()`;popup 保存配置后立即补一次心跳。
- 前端:面板显示扩展状态(已连接 vX / 未检测到,警示色);`requestExtensionSync` 登记任务后取**新鲜**状态判断(避免闭包旧值),离线走引导页、在线开平台页;未配对文案也带引导页链接。

## 测试与验证

- `test_extension_heartbeat_and_install_guide`:无心跳时 online=false → 心跳后 online=true + 版本记录 → 配对后 heartbeat 响应 paired=true → 引导页 200/HTML/含 chrome://extensions 与配对码。
- `pytest backend`:31 passed;`npm run build`:通过。
- 心跳周期 5 分钟 vs 在线窗口 6 分钟:刚装好时点保存会立即心跳,面板刷新即可见。

## 遗留

- 商店上架后引导页改成"商店一键安装"链接,开发者模式段落降级为备选。
- "自动配对"(免粘贴 token 的短时 claim 窗口)可做,但 token 粘贴一次成本很低,暂不加攻击面。
- 合并到 main 后在 PLAN.md 进度日志补一行。
