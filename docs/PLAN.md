# AI 对话记忆 · 产品方案与开发交接

更新时间:2026-07-26。本文档由前期产品分析会话产出,是当前唯一权威的方向文档;与 `README.md`、`docs/PROJECT_STATE.local.md` 冲突时以本文档为准。开发前先通读全文,完成任务后更新文末「进度日志」。

## 一、产品定位(第一性原理)

用户的根本问题:**在多个 AI 平台聊过大量对话,分散、想找找不到。**

拆解后只有三个不可约环节:

1. **弄进来(聚合)**:导入成本要低,且能持续增量进来,不是一次性搬家。
2. **存得住(备份)**:平台可能删数据/封号/改政策,本地这份要永不丢、可带走。
3. **找得到(检索)**:需要的那一刻,10 秒内从几千段对话里捞出那一段。这是产品价值的兑现时刻。

**功能判据:每个功能要么降低"进来"的成本,要么提高"存住"的可靠性,要么缩短"找到"的时间;否则不属于这个产品的主干。**

复盘(看到自己每天/每周/每月在干什么)作为第二层保留,但形态改为:**统计优先、LLM 可选点睛**——报告主体由纯 SQL 统计生成(零配置离线可用),LLM 叙事总结只在用户配置了 API key 时作为增强段落出现。分析队列、worker、prompt 版本等全部属于实现细节,不再对用户暴露。

## 二、已确认的砍留决策

以下决策已与产品负责人逐条确认,不要回退:

- 界面从 12 个视图收敛为 **4 入口 + 设置**:搜索(默认首屏)、对话库、回顾、导入与备份、设置。
- **analysis(分析队列)、todos、knowledge、prompts、semantic(语义检索)从 UI 和默认路由中摘除**,后端代码保留并通过 `AIMEM_ADVANCED=1` 环境变量整体启用(进阶模式,默认关闭)。不删代码。
- **tags、projects 降级为过滤器**,不再是独立视图(搜索页和对话库的下拉筛选保留)。
- **dashboard、timeline、reports 合并为一个「回顾」视图**(内部子页签:概览/时间线/报告)。reports 的生成器(`generate_review_report`)已是纯 SQL 统计,正好是复盘 v1 的种子,保留。
- **备份功能从设置页移到「导入与备份」页**,显性化。
- 语义检索 UI 下架:本地 hashing embedding 本质是加权关键词匹配,FTS5 已覆盖;将来召回不够再上本地真向量模型,现在不做。
- LLM / Embedding 设置的后端 API 保留(进阶模式要用),但从主设置界面移除。
- 隐私表述修正:README 中"不会把对话内容上传到外部模型 API"必须改为准确表述(默认不上传;仅当用户主动配置远程模型并启用进阶分析时,按配置发送)。

## 三、路线图

- **Phase 1(本次):减法与收敛。** 详见第四节。
- **Phase 2:让数据自动是全的。** Codex/Claude Code 启动时自动增量重扫 + 文件监听;下载目录监听自动识别导出包(ChatGPT/Gemini/DeepSeek 用户点完导出,应用自动发现并导入);每来源显示"上次同步 X 天前"。
- **Phase 3:统计版复盘 v1。** 纯 SQL 生成周报/月报:每日对话数、时段活跃热力图、平台分布及环比、高频主题词(基于 FTS 分词)、亮点对话(最长/来回最多)、新增与消失的话题。一键生成 + 可选每周自动;LLM 叙事作为配置了 key 才出现的增强段落。
- **Phase 4(独立立项):浏览器扩展。**(2026-07-26 方向变更,产品负责人确认)**官方导出自动点击模型**:应用内点"导出"→ 后端登记任务(免 token)→ 打开平台页面 → content script 自动完成导出点击(ChatGPT 走 设置→数据控制→导出;DeepSeek 走 设置→数据→导出)→ 导出包下载落地 → 下载目录监听自动导入。用户只需保持登录;ChatGPT 的"点邮件下载链接"一步平台机制决定无法自动化,DeepSeek 直接下载全自动。不做静默安装(浏览器不允许)。~~旧按需拉取模型~~已放弃,相关端点降级至 AIMEM_ADVANCED=1。

## 四、Phase 1 实施清单

**开工前:`git add -A && git commit -m "snapshot before phase1"` 打快照。**

### 4.1 后端

1. `backend/app/config.py`:`Settings` 增加 `enable_advanced: bool = False`(env `AIMEM_ADVANCED`)。
2. `backend/app/api/routes.py`:新增 `advanced_router = APIRouter()`,把下列端点的装饰器从 `router` 改为 `advanced_router`(只改装饰器行,函数体不动):
   - `POST /analysis/enqueue`、`GET /analysis/jobs`、`GET /analysis-queue`、`POST /analysis/jobs/{job_id}/status`、`POST /analysis/jobs/{job_id}/run`、`POST /analysis-queue/run`、`POST /analysis-queue/control`、`GET /analysis-queue/worker`、`POST /analysis-queue/worker/start`、`POST /analysis-queue/worker/stop`、`GET /analysis/{conversation_id}`、`PATCH /analysis/{conversation_id}`
   - `GET /todos`、`PATCH /todos/{todo_id:path}`、`GET /knowledge`
   - `GET /prompts`
   - `GET /semantic/index`、`POST /semantic/index/rebuild`、`GET /semantic/search`、`GET /semantic/similar/{conversation_id}`
   - `GET /exports/todos/markdown`、`GET /exports/knowledge/markdown`
   - 保留在主 router:health、debug、imports、conversations 全套、dashboard、tags、projects、timeline、reports、search、search/enhanced、data-quality、settings 全套(含 llm/embedding)、backup、exports/conversations、exports/projects。
3. `backend/app/main.py`:`create_app()` 中 `if settings.enable_advanced: app.include_router(advanced_router, prefix="/api")`。
4. 测试:`backend/tests/test_api.py` 中涉及 analysis/todos/knowledge/prompts/semantic 的用例,在用例开头设 `settings.enable_advanced = True` 并用 `create_app()` 重新构建 `TestClient`(模块级 `app` 是在 import 时构建的,不会带上进阶路由);其余用例不动。跑 `pytest backend` 必须全绿。

### 4.2 前端(`desktop/src/App.tsx`,配套 `App.css`)

1. `ViewMode` 收窄为 `'search' | 'conversations' | 'review' | 'import' | 'settings'`,默认视图改为 `'search'`。导入完成后的跳转(原 `setView('dashboard')`)改为 `setView('conversations')`。
2. 侧边导航改为扁平 5 项:搜索、对话库、回顾、导入与备份、设置(不再分组)。品牌标题 `AI 对话复盘` 改为 `AI 对话记忆`。
3. 新增 `ReviewView`:内部 segmented 子页签「概览 / 时间线 / 报告」,分别复用现有 `DashboardView`、`TimelineView`、`ReportsView`(这三个组件保留,props 不变)。
4. 搜索页:改造 `EnhancedSearchView` 为单栏关键词搜索——删除语义搜索输入框、语义结果面板、`SemanticResultList`、语义索引状态条和重建索引按钮;保留关键词输入 + 平台/标签/项目三个过滤器 + `SearchResultList`。
5. 对话库 `ConversationWorkspace`:删除「将已加载项加入队列」按钮和 `analysis_status` 过滤下拉;其余(搜索框、平台/标签/项目过滤、排序、分页、多列卡片)不动。
6. `DetailView`:删除「AI 分析」区块(含未分析占位)、「保存分析修正」编辑区、「相似对话」区块;保留手动修正(标题/标签/摘要)、项目归属、消息流、导出 Markdown。
7. `ImportView`:底部追加「数据与备份」面板(从 SettingsView 迁来):数据库路径/大小/最近备份 readout、导出备份按钮、恢复 ZIP 上传。导航文案改为「导入与备份」。
8. `SettingsView` 瘦身:删除 LLM Provider 面板、Embedding Provider 面板、分析并发输入框(保存偏好时 `analysis_concurrency` 字段仍需带原值,后端模型必填)、备份面板(已迁走);保留应用偏好(隐私本地优先、备份提醒)、数据质量、规则管理、调试信息。
9. 删除组件:`TagsView`、`ProjectsView`、`TodosView`、`KnowledgeView`、`AnalysisView`、`SemanticResultList`。
10. 清理孤儿 state/loader/handler:`jobs`、`analysisQueue`、`analysisWorker`、`todos`、`knowledge`、`semanticResults`、`embeddingStatus`、`prompts`、`llm`、`embedding`、`semanticQuery`、`assetQuery`、`statusFilter`、`newProjectName/Summary` 及对应的 `loadJobs/loadAnalysisQueue/loadAnalysisWorker/loadTodos/loadKnowledge/loadEmbeddingStatus/loadPrompts/loadLLMSettings/loadEmbeddingSettings`、`enqueueVisible`、`runAnalysisJob`、`runAnalysisBatch`、`controlAnalysisQueue`、`controlAnalysisWorker`、`saveLLMSettings`、`saveEmbeddingSettings`、`validateConfig`、`rebuildSemanticIndex`、`runSemanticSearch`、`loadSimilarConversations`、`saveAnalysisEdits`、`updateTodoItem`、`createProject`、`exportProjectMarkdown`,以及 worker 轮询和 todos/knowledge 的 useEffect。`refreshAll` 收敛为:dashboard、conversations、tags、projects、timeline、reports、appSettings、backupInfo、dataQuality、rules、debugSnapshot。
    - 注意:`loadTags`/`loadProjects` 必须保留(过滤器和详情页项目归属要用)。`openTag`/`openProject` 保留,目标仍是 conversations 视图。
    - 相应删除不再使用的 type 定义,避免 `tsc` 报 unused(oxlint 也会查)。
11. `App.css` 中无引用样式可顺手清理,但不阻塞本阶段。

### 4.3 文档

1. `README.md`:当前能力改为四入口描述;隐私一节改为准确表述(见第二节);API 列表更新(注明进阶接口需 `AIMEM_ADVANCED=1`)。
2. `desktop/README.md`:从 Vite 模板重写为:开发启动方式、`VITE_API_BASE`/`apiBase` 说明、与后端的关系、打包入口。

### 4.4 验证(全部通过才算完成)

```powershell
.\.venv\Scripts\python -m pytest backend
cd desktop
npm run build
```

再用 `.\start-ai-memory.bat` 冒烟:确认默认打开搜索页、四入口可用、导入-列表-详情-备份链路正常、进阶功能不可见;设 `AIMEM_ADVANCED=1` 时后端进阶接口恢复。

## 五、开发原则

- 本地优先、不保存第三方凭据的边界不变;唯一放宽项见 Phase 4(只读、用户主动触发、限速的扩展拉取)。
- 导入器保持宽容解析,保留 raw/metadata,不写死第三方 schema。
- 砍功能 = 摘除 UI + 路由降级,不删除后端能力代码。
- 前端中文主语言;外部页面用系统浏览器打开。
- 不提交真实数据库、导出文件、`.env`;`data/`、`.playwright-cli/` 继续忽略。
- 大改动先跑现有测试;改完必须过 4.4 的全部验证。
- 已知环境问题:本机 PowerShell 中文输出偶发乱码(源文件是 UTF-8,以浏览器/编辑器为准);`rg` 曾报 Access denied,可用 `Get-ChildItem`/`Select-String` 替代。

## 六、进度日志(append-only,完成一项补一行)

- 2026-07-26 完成全项目分析:功能已远超文档(70+ API、12 视图),确认臃肿主因是复盘机器暴露给用户。
- 2026-07-26 确认产品定位(聚合/备份/检索三环节)与砍留决策(见第二节)。
- 2026-07-26 确认复盘形态:统计优先、LLM 可选;确认扩展按需拉取架构(见 Phase 4)。
- 2026-07-26 产出本交接文档与 Phase 1 实施清单。
- [x] Phase 1 后端:advanced_router 降级 + 测试通过(2026-07-26,22 个进阶端点移入 advanced_router,pytest 25 全绿)
- [x] Phase 1 前端:导航收敛 + 构建通过(2026-07-26,五入口 + ReviewView 子页签,tsc/vite/oxlint 通过)
- [x] Phase 1 文档:README / desktop README 更新(2026-07-26,隐私表述修正 + API 分层列表 + desktop README 重写)
- [x] Phase 1 验证:pytest + npm run build + 冒烟,提交 git(2026-07-26。冒烟为程序化验证:默认模式 health/search/backup 正常且 /api/todos 404,AIMEM_ADVANCED=1 时 todos/semantic/prompts 恢复 200;GUI 视角默认视图 'search' 由代码初始状态保证)
- 2026-07-26 清单外歧义记录:① `enable_advanced` 按 pydantic 默认会映射到 AIMEM_ENABLE_ADVANCED,为符合文档用 validation_alias 固定为 AIMEM_ADVANCED;② 对话卡片与详情页顶部的 analysis_status 徽标属于已摘除的分析功能残留,一并移除;③ 原设置页备份面板里的「导出待办/知识 Markdown」链接指向进阶接口,迁移备份面板时未保留;④ `desktop/index.html` 的 `<title>` 同步改为「AI 对话记忆」。
- [x] Phase 2 来源同步状态(2026-07-26,分支 feature/source-sync-status):`GET /api/sources/status`,导入页每来源显示「上次同步 X 天前 / 从未同步 + 已存 N 场」。详见 docs/devlog/2026-07-26-source-sync-status.md。
- [x] Phase 2 启动自动增量重扫(2026-07-26,分支 feature/agent-auto-rescan):启动 + 每 300 秒按 mtime 指纹增量重扫 Codex/Claude Code 目录,指纹没变不扫;`AIMEM_AUTO_RESCAN=0` 关闭;状态见 `GET /api/imports/auto-rescan/status`。详见 docs/devlog/2026-07-26-agent-auto-rescan.md。
- [x] Phase 2 下载目录监听(2026-07-26,分支 feature/download-watcher):监听 `~/Downloads`(`AIMEM_DOWNLOAD_DIR` 可改),保守识别 ChatGPT/Takeout/DeepSeek 导出包自动导入;只导入启动后新落地的文件,存量记 baseline;`watched_downloads` 表防重复;`AIMEM_DOWNLOAD_WATCH=0` 关闭。详见 docs/devlog/2026-07-26-download-watcher.md。
- 2026-07-26 Phase 2 三分支合并回 main:冲突(config/main/routes/schemas/tests/App.tsx/App.css)按"两边都保留"解决;合并时修复一个 Windows 时钟边界(新文件 mtime 可比 now 快 ~1µs,导致监听测试偶发跳过新文件,详见 download-watcher devlog)。验证:pytest 28 passed 连续 6 次、`npm run build` + oxlint 通过。文件监听均为轮询实现,零新依赖;Phase 2 的"每来源上次同步"与自动重扫/下载监听天然联动(自动导入也写 import_tasks)。
- [x] Phase 3 统计版复盘 v1(2026-07-26,分支 feature/review-v1):报告新增平台环比/每日节奏/活跃时段热力图/高频主题词/亮点对话/话题变化六个板块,全部纯 SQL + 本地聚合,统计同时存入 stats_json;LLM 叙事仅在配置齐 base_url/model/api_key 时追加且失败静默;新增 auto_weekly_report 偏好(默认关),启动时本周缺周报才生成。偏差记录:「基于 FTS 分词」的主题词改为标签(权重 2)+ 标题拉丁词——FTS5 unicode61 不切中文词,中文主题依赖标签规则,后续引入中文分词再升级。详见 docs/devlog/2026-07-26-review-v1.md。
- [x] Phase 4 浏览器扩展 v1(2026-07-26,分支 feature/browser-extension):按第二节确认的按需拉取模型落地 ChatGPT 先行版——token 配对、同步任务登记/领取/回传、/api/extension/ingest 复用 ZIP 导入管道(内部 API 的 mapping 树与导出格式同构)、update_time 游标增量、扩展侧限速 ≥1.2s + 429 退避、游标随批推进支持中断恢复;MV3 扩展在 extension/ 目录(开发者模式加载,商店发布后续);导入页新增配对与同步面板。DeepSeek/Gemini 适配器排队中。详见 docs/devlog/2026-07-26-browser-extension.md。
- 2026-07-26 Phase 3 + Phase 4 双分支合并回 main:仅 test_api.py 一处冲突(同锚点插入测试,两边保留);验证 pytest 30 passed 连续 4 次、npm run build + oxlint 通过。扩展本体需真实浏览器手动验证,清单见 extension/README.md。
- [x] 扩展安装检测与自动引导(2026-07-26,分支 feature/extension-detect):扩展每 5 分钟免 token 心跳 → 应用面板显示已连接/未检测到;扩展自动探测后端动态端口(8000/8077-8085);点同步发现未安装时自动打开本地安装引导页(chrome://extensions、扩展目录、配对码均一键复制)。边界:浏览器禁止静默安装,此为自动化上限;商店上架后引导页改一键安装。pytest 31 passed。详见 docs/devlog/2026-07-26-extension-detect.md。
- [x] **批次二:十项功能**(2026-07-26,四分支 A-D 并行,产品负责人圈定):①搜索命中定位到消息+上/下一处导航 ②多关键词 AND(发现 enhanced_search 本为子串扫描,jieba 计划撤销,详见 devlog)③搜索时间过滤 ⑤消息 Markdown 渲染 ⑥收藏(starred)⑦Codex/CC 按 cwd 自动归项目(含存量回填)⑧导入结果点击直达 ⑨同步逾期黄条 ⑩每周自动备份(可配置目录+滚动保留 5 份,默认关)⑪报告真图表(每日柱状+时段热力)。合并后 37 tests 全绿;ultracode 四维对抗审查随后执行。详见 docs/devlog/2026-07-26-batch2-ten-features.md。
- 2026-07-26 产品决策:**标签系统下线**——关键词子串匹配在全文上区分度过低(多数对话命中同样两三个标签,沦为噪声)。处理:UI 全部摘除(过滤器/卡片标签/详情编辑/规则管理标签半区/看板高频标签/时间线标签),`GET /tags` 与 tag-rules 端点降级 AIMEM_ADVANCED,数据层(tags_json 列、规则引擎)保留;复盘报告去掉「主题」行与「话题变化」板块,关键词只取标题词。替代方向:Codex/Claude Code 按 cwd 自动归项目(待做)。同日:项目更名 **OmniSession**(品牌/标题/打包名/扩展名/后端 app_name);vite 端口固定 5273 避开本机其他项目的 5173。
- [x] **Phase 4 方向变更 + 扩展重做为导出自动点击**(2026-07-26,分支 feature/extension-export-clicker,产品负责人试用后决策):放弃按需拉取("不希望去对话页拉取对话"),扩展改为自动完成官方导出流的页面点击(ChatGPT 接口优先/DOM 兜底,DeepSeek DOM 链路),与下载目录监听闭环;免配对(扩展不再回传对话数据);旧拉取端点降级 AIMEM_ADVANCED;同时修复"一直拉取中"(pending/running 超 30 分钟自动标失败)。pytest 32 passed。详见 docs/devlog/2026-07-26-extension-export-clicker.md。
