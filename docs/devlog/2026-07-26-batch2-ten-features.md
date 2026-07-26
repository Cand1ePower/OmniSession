# Devlog: 批次二 —— 十项功能(2026-07-26)

产品负责人从功能盘点中圈定 1/2/3/5/6/7/8/9/10/11 十项(编号见当日盘点),按域拆四个分支并行推进,全部合并回 main。基线 `66f704b`,合并完成 `a696009`。

## 分支 A `feature/search-upgrade`(盘点 ①②③)

- **① 消息级命中定位**:`enhanced_search` 对内容命中(clean/raw_content)解析出第一条命中消息的 `message_id`;前端点搜索结果 → 详情页直接滚动到那条消息并闪烁高亮(命中在折叠的过程组里会先自动展开);sticky 命中导航条支持「上一处 / 下一处」在所有命中消息间跳转。
- **② 检索质量(实现与计划不同,重要发现)**:审读代码发现 `enhanced_search` 从未走过 FTS——它是对最多 5000 场对话的 Python 子串扫描,**中文匹配本来就是通的**,原计划的 jieba/FTS 重建对用户实际使用的搜索页零收益。改为落地真正有效的:**空格分隔多关键词 AND 匹配**(每个词都必须命中,评分叠加)。FTS 只服务于无 UI 使用的 `/api/search`,维持原状。
- **③ 时间过滤**:搜索页新增 全部时间/7/30/90/365 天下拉,后端 `days` 参数按创建/导入日期过滤。

## 分支 B `feature/reading-star`(盘点 ⑤⑥)

- **⑤ Markdown 渲染**:消息正文经 react-markdown + remark-gfm 渲染,代码块/列表/表格/引用终于可读;暗色适配、宽代码横向滚动。详情正文的纯文本关键词高亮被取代(定位由 ① 的命中导航承担)。
- **⑥ 收藏**:conversations 加 `starred` 列(增量迁移);列表/分页/详情/PATCH 全链路;每张卡片和详情页头部有 ★ 切换,对话库过滤行新增「仅收藏」。标签系统下线后,这是轻量的人工标记替代。

## 分支 C `feature/aggregation-flow`(盘点 ⑦⑧⑨)

- **⑦ cwd 自动归项目**:Codex/Claude Code 会话元数据里的工作目录末级目录名即项目——normalize 对新导入生效,`_backfill_agent_projects` 启动时幂等回填存量(并补 projects 表行);Windows/POSIX 分隔符都处理。
- **⑧ 导入结果直达**:侧栏导入结果通知变成按钮,点击清空过滤、按导入时间排序打开对话库。
- **⑨ 同步逾期提醒**:网页平台超过 14 天未同步(或有数据但从未经应用同步)时,一键导入面板顶部亮黄条点名。

## 分支 D `feature/backup-charts`(盘点 ⑩⑪)

- **⑩ 每周自动备份**:新 `core/auto_backup.py`,与手动导出共用同一构建函数(手动端点已改为复用);写入可配置目录(偏好 `backup_dir`,默认 `<data>/backups`,填 OneDrive/NAS 即自动异地);至多 7 天一次,滚动保留最近 5 份(只清理 `omnisession-backup-` 前缀文件);启动守护线程执行,压缩大库不阻塞启动;默认关闭,设置页开关 + 目录输入。
- **⑪ 报告图表化**:报告预览在 Markdown 上方渲染真图表——每日对话数柱状图 + 周 × 时段热力图(强度着色、悬停数值),纯 CSS 零依赖,数据取自已存的 stats_json;旧报告缺数据时整块隐藏。

## 合并记录

顺序 A→B→C→D。冲突:B 在 DetailView 的 props(A 的 targetMessageId/onTargetConsumed 与 B 的 onToggleStar 两边保留,并恢复 B 误删而 A 需要的 `query` prop——现在传 `enhancedQuery || query`,命中导航反映真正带你进来的搜索词);其余为 App.css 同锚点新增块(全部保留)。每步合并后 pytest + tsc + vite build 全绿,最终 37 passed。

## 验证与审查

- 新增测试 4 个:搜索定位/多词/时间过滤(走真实导入管道)、收藏往返与过滤、cwd 归项目(Windows 路径)、自动备份(默认关/包内容/间隔/滚动保留/手动导出共用)。
- 合并后启动 ultracode 多路对抗审查(后端正确性/React 正确性/跨层一致性/数据安全 四维 → 逐条对抗验证),确认项修复后记录于下方补充节。

## 对抗审查结果与修复(33 agents,29 条确认,去重后 14 个独立问题,全部修复)

**HIGH(4 个):**

1. **备份可能悄悄损坏**:原实现直接拷贝 WAL 模式下的库文件,并发写入(启动初扫)触发 checkpoint 时会得到撕裂的、无法恢复的备份——这正是备份功能存在的意义所在的反面。改用 sqlite 在线 backup API 做一致性快照;另加 `.tmp` 写入+改名,磁盘满/中途退出不会留下污染滚动清理的半截 zip。
2. **CSS 合并丢了两个闭合括号**(`@keyframes hit-flash` 与 `.notice.clickable small`):build 居然容忍(PostCSS 在文件尾自动闭合),但运行时其后约 780 行样式全部嵌进动画块失效——**审查抓到了 build 抓不到的真实产线问题**。已补齐,括号平衡回 0。
3. **恢复旧版本备份后全站 500**:restore 不跑 schema 迁移,恢复无 starred 列的旧备份后所有对话接口炸到重启。restore 完成后立即执行幂等 init_db。
4. **搜索定位对折叠消息静默失效**:定位 effect 声明在 UI 重置 effect 之前,同一提交里 `setShowProcess(true)` 被后执行的 `false` 覆盖。调整 effect 声明顺序(注释说明这是刻意的),滚动改为最多 10 次×150ms 的重试等待。

**MEDIUM(6 个):**

5. 自动备份只在启动时评估一次 → 改为每小时评估的常驻循环(7 天闸门在函数内部),长期运行的进程也守得住周节奏,开关改动即时生效。
6. cwd 回填每次启动都跑,会把用户刻意清空的项目填回去 → 改为一次性(app_settings 打标);重扫替换会覆盖用户手动改的项目 → `_replace_conversation` 保留已有非空项目。
7. cwd 垃圾项目名(`C:`、用户主目录名)→ 新增 `project_from_cwd` 守卫(盘符根/Users 与 home 直下/超长名返回空),normalize 与回填共用,配单测。
8. LIKE 转义漏反斜杠(含 `\` 的查询定位错乱)→ 消息定位改为 Python casefold 扫描(同时解决非 ASCII 大小写问题);`search_messages` 的转义补上反斜杠优先。
9. 星标切换整体替换 detail 对象 + effect 依赖数组里的 tags 数组恒新 → 收藏会清空编辑草稿、收起展开的过程记录。改为只 patch starred 字段;草稿同步与 UI 重置拆成两个 effect(后者只认 id 变化)。
10. 恢复旧备份/星标 bump updated_at 打乱"最近活动"排序 → 仅收藏变化不再更新 updated_at。

**LOW(修复的)**:命中导航词源(记录"带你进来的搜索词",不再用 `enhancedQuery || query` 的错误优先级)、可点击导入通知补 starredOnly 重置与错误信息展示、toggleStar 补 try/catch、hitIndex 换会话重置。**LOW(接受不改)**:滚动清理只删 `omnisession-backup-` 前缀文件(用户往备份目录放同前缀文件会被清理——已在此记录为设计边界);message_id 逐会话扫描的性能(限定单会话、命中路径,实测可忽略)。

修复后:37 tests 全绿,tsc + vite build 通过,CSS 括号平衡 0。
