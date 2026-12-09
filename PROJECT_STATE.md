# PROJECT_STATE


## 当前（2026-12-08）：AI HOT 采集改用 aihot-api/2.0.0（已合，已采通）

- master `b30df1d`。`scripts/radar/common.py` 的 `AIHOT_API_UA` 从带 `aihot-skill/0.2.0` 的浏览器伪装，改成 `aihot-api/2.0.0`。站点认这个旧身份就回 567 `blocked`，同一台机器换掉这段就能拿到条目。
- 根因：不是整机被封，也不是 `aihot.news` 挂了。只拒绝 User-Agent 里的 `aihot-skill/0.2.0`。列表最后一次采到停在 2026-11-29，12 月没有新精选。
- 验收：`tests/test_topic_filter.py` 里 `test_fetch_aihot_uses_v1_all_pool_without_score_gate` 通过。未跑全量 pytest，未做双轴评审。2026-12-08 23:52 北京在 NUC 手动跑 `collect-at-home.ps1`，结果 0。`aihot` ok，本轮 19 条。公开列表 `generated_at` `2026-12-08T15:52:05Z`，AI HOT 14 条，发布日为 12 月 6 日 3 条、7 日 6 条、8 日 5 条。
- 部署：GitHub `master` 已是 `b30df1d`。NUC `C:\AI-news-reader\ai-news-radar-run` 没有整仓快进，工作区仍有 `data/**` 等未提交改动。正在跑的 `scripts/radar/common.py` 只改了这一行身份。下次不要在这份脏工作区上 `git pull --ff-only` 或 reset。
- 当前无活跃 SPEC/PLAN/TASK/TEST。轻量热修，无四文件可归档。不要把 Cookie、Token 写进仓库、日志或对话。

## 此前（2026-11-29）：GitHub 无 Release 仓库看最近几条提交（#76 已合，已上生产）

- master `d0677c5`：[PR #76](https://github.com/kunkunzi996/ai-news-radar/pull/76)。提交兜底抽成 `_github_commit_fallback_items`：读最近 20 条，挑最新一条够 70 分的；最新一条总会参评，更早的只看 7 天内（短于归档 14 天）；Merge / 文档 / 无功能意图不发详情请求，详情每仓库每轮至多 3 次；每轮每仓库仍至多一条，按日合并不变。
- 根因：原先只评最上面一条提交。PR 合并提交、改 README 在最上面时，同批 feat 看不见（`biuworks/bilibili-digest` 11-21 的 feat 被 `Merge pull request #20` 盖住）。打分规则、release 路径、`empty_repository` / `no_important_update` 语义都没改。
- 验收：`tests/test_github_importance.py` + `tests/test_topic_filter.py` 242 passed（新增 4 条，2 条改前红）。全量 `pytest -q` 896 passed、14 failed，这 14 条在干净 `origin/master` 同样失败（bridge 采集、github_stars、public_blog_feeds、local_server 真实配置、we_mp_rss workflow），与本 diff 无关。真实 GitHub：`bilibili-digest` 以 11-22 为当前时间能抓到那条 feat。
- 部署：NUC `C:\AI-news-reader\ai-news-radar-run` 已 `git pull --ff-only` 到 `d0677c5`，工作区只有 `data/**` 和一个未跟踪 `RESTORE-xsel-20261029.txt`，没有代码手改。2026-11-29 13:57 手动跑 `RadarHomeCollect`：结果 0，`failed_sites` 空，GitHub 41 仓库全部 ok、无错误码、耗时 42 秒（上一轮 33 秒）。本轮没有新增 GitHub 条目，最近 7 天没有够分的新提交。
- 生产采集现在是 NUC `RadarHomeCollect`（每 30 分钟，:15 / :45）。云端 Actions「Update AI News Snapshot」已 disabled_manually，`RadarAutoFF`、`RadarSnapshotNudge` 也是 Disabled，合 master 后要手动快进 NUC。
- 未改：补丁版本门槛、`shadcn@x.y.z` / `x.y-stable` 版本号识别、高频发版仓库占栏。当前无活跃 SPEC/PLAN/TASK/TEST，小修无四文件可归档。

## 此前（2026-11-09）：油管频道地址按订阅去拉（#73 已合，红标已消失）

- master `6a852b67`：[PR #73](https://github.com/kunkunzi996/ai-news-radar/pull/73)。`type=rss` 的频道地址单独请求，不再写入 OPML 文件路径；`type=opmlrss` 仍用清单文件。同一地址只拉一次。
- 根因：频道地址和清单文件共用一个路径格子。地址被当成 Windows 文件路径后，采集还没请求油管就失败，页面油管通道一直异常。官方订阅地址本身是通的。
- 验收：`tests/test_direct_rss_feeds.py` 3 passed，既有油管 RSS 测试 4 passed。2026-11-09 01:07 家里采集后 `opmlrss` ok，脑总、小岛大浪吹都是 `live_rss`、各 5 条。用户确认雷达页红标消失。
- NUC `C:\AI-news-reader\ai-news-radar-run` 的 master 已快进到 `6a852b67`。工作区仍有未提交改动（含抖音 `LocalBridgeOnly`、GitHub 小结和 `data/**`）。下次 pull 不要 reset，先看重叠文件。
- 当前无活跃 SPEC/PLAN/TASK/TEST。不要把 Cookie、Token 写进仓库、日志或对话。仍不要改用公共 RSSHub。

## 此前（2026-11-08）：抖音定时采集改读本机订阅名单（#71 已合，正式已看到）

- master `11c4827`：[PR #71](https://github.com/kunkunzi996/ai-news-radar/pull/71)。`collect-douyin-and-push.ps1` 与 `collect-at-home.ps1` 同一口径：`.local/online-sources.json` 存在时整份使用，没有才回退 `config/online-sources.json`。
- 根因：网页订阅写在本机 overlay，抖音定时脚本仍读 2026-10-19 的 `config/online-sources.json`，之后从网页新加的抖音号不会被抓。B 站 / RSS / GitHub 走家里采集，本来就读 overlay。
- 验收：`tests/test_douyin_collect_source_config.py` 3 passed。2026-11-08 23:25 正式 `DouyinCollectAndPush` 结果 0，6 位含 Vincent，该号 completed、写入 10 条。`RadarHomeCollect` 结果 0，`data/archive.json` 里该号 10 条。用户确认正式页能看到。
- NUC `C:\AI-news-reader\ai-news-radar-run` 没有整仓快进。路径选择已按这个提交补进正在跑的脚本；目录仍有未提交改动（含 `LocalBridgeOnly` 和 `data/**`）。下次不要在这份脏工作区上 `git pull --ff-only`。
- 当前无活跃 SPEC/PLAN/TASK/TEST。不要把 Cookie、Token 写进仓库、日志或对话。

## 此前（2026-11-02）：overlay/Star 同步后自动重写公开订阅名单（#68 已合）

- master 最新 `857f5c8`：[PR #68](https://github.com/kunkunzi996/ai-news-radar/pull/68) 已合。`write_local_online_overlay` 与 `github_star_autosync._write_config_pair` 写完配置后，按生效配置（本地 overlay 存在时整份替代基础 `config/online-sources.json`）重写 `data/subscription-members.json`。该文件在 `.gitignore`，只留本机/运行仓，不进仓库。
- 原先只有直接写公开配置对（`write_online_source_config` / 同步事务）会刷名单；只改 overlay 或 Star 自动同步改配置时，工作台读到的公开成员名单会旧。本轮补上这两条写后路径。
- 用户验收通过。当前无活跃 SPEC/PLAN/TASK/TEST。轻量轮次，无四文件可归档。不要把 Cookie、Token、签名材料写进仓库、日志或对话。
- 未做：不改工作台匹配逻辑（见工作台 #538/#539）；不部署本轮文档。

## 抖音作品改读页面自己的列表（2026-10-06，已部署并验收）

- **现象**：网页抖音从 2026-10-03 08:17 北京起没有新内容。计划任务在跑，登录还在，五个号的主页都通，作品列表被标成 `douyin_risk_control`，桥接不覆盖。
- **根因**：人看见的作品来自浏览器自己的请求。采集又在浏览器外发了一次，并把这台 Windows 机器说成 Mac Chrome。这次请求被拦。启动参数里的 `AutomationControlled` 只是页面顶上的白字，不是列表为空的原因。
- **修法**：有页面时只读页面自己的 `/aweme/v1/web/aweme/post/`，列表项直接当详情。去掉该启动参数。没有页面时仍走原来的请求。超时仍是 `douyin_risk_control`，留旧行规则不变。不拆 Argus，不加账号池。
- **Git**：功能 `a49c189`，合并 `d1a21844`，已在 `master`。本地 `master` 随后快进到快照 `d4007f6`。NUC `C:\AI-news-reader\ai-news-radar-run` 已含该修法。
- **验收**：2026-10-06 09:17 北京触发一次 `DouyinCollectAndPush`，09:20 结束：`state=succeeded`，`stage=completed_pushed`，`login_state=logged_in`。五个创作者都是 `completed`，每人 listed 10、written 10、missing 0。追加 50 行，其中 6 条是新作品，桥接已推送。`manifest.json` 的 `generated_at` 为 `2026-10-06T01:19:57Z`。失败日志没有新行。快照 `d4007f6` 里 `mediacrawler_douyin` 为 `ok=true`、`partial=false`、`item_count=50`，`collection_generated_at` 与这份清单相同。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量热修，无四文件。
- **未做**：已经开着的浏览器仍是旧启动，顶上白字要关掉重开才消失。不要为白字或补一条连跑采集。

## AI HOT 全部动态作未读收件箱（2026-09-14，已部署并验收）

- **做了什么**：启用 `online_aihot`，读 `https://aihot.news/api/v1/items?mode=all&window=24h`，URL 用 `links.original`。独立雷达站有 AI HOT 栏。工作台原生列表的过滤在工作台仓，不在本仓预筛。后续已收窄为只留 X 原文，见上节。
- **Git**：`5cb5529f` 已合 `master`（经 `7251af2c`）；随后数据快照继续快进。页面脚本戳 `aihot-inbox-0914a`。
- **验收**：实现时 Python 检查与 `npm run test:e2e` 已跑。生产快照约 339 条中 227 条 `site_id=aihot`。用户 2026-09-14 确认工作台网页「有了」、Mate X6「没问题，确实是在涨的」。
- **当前无本轮四文件**。轻量接入，无四文件归档。
- **未做**：不要为填满主榜加公开新闻源；AIHOT 不是订阅成员，禁止用昵称清归档。工作台过滤与调试包见工作台仓收尾报告。

## 死前端与雷达页面文案清理（2026-09-09，已部署并验收）

- **做了什么**：去掉页面已无 DOM 的伯乐精选、WaytoAGI 空壳、旧订阅管理器；统计条改为条目/未阅/来源；卡片只留作者和平台；小红书与微信栏目常驻。采集器、微信 `enabled: false`、归档未动。默认不跑的 `public.py` / `paid.py` 不当死代码删。
- **Git**：PR #49 合入 `master`，合并提交 `8fd21d2f`。页面脚本戳 `dead-ui-0909e`。
- **验收**：P5 `npx playwright test` **89 passed**。P6 用户口头通过并授权生产。GitHub Pages 已返回 `render-list.js?v=dead-ui-0909e`。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量清理，无四文件。
- **未做**：第二档采集器删除；工作台仍用的综合/高分/AI强相关按钮。

## 油管 RSS 抽风时重试并沿用上一轮条目（2026-09-08，已部署）

- **现象**：原生列表把油管「小岛大浪吹」写成没采到。快照 `16bbfb6`（UTC 04:12）两个油管号一起 404。频道还在，本机后来 `200`。
- **根因**：官方 `feeds/videos.xml` 会集体间歇 404/500，尤其 GitHub Actions 云 IP。采集只请求一次，失败就把成员标失败。
- **修法**：油管官方 RSS 404/429/5xx 隔 2 秒再试，最多 3 次；仍失败则从归档留下该频道上一轮油管条目，`fetch_mode=keep_last_rss`，`ok=true`。其它 RSS 不重试。不换 RSSHub。
- **Git**：`a3b93ec` 已合 `master`。NUC `C:\AI-news-reader\ai-news-radar-run` 已快进到含该提交的快照 `3f9cd7e`。
- **验收**：定向 OPML/油管测试 6 绿。生产 Actions `34227157604` 成功；小岛、脑总 `ok=true`、`fetch_mode=live_rss`、`keep_last_restored=0`（当轮没抽风）。用户要求合主线并部署生产。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量热修，无四文件。
- **未做**：留旧行/重试的真 404 现场。连续 1～2 天还不恢复才另开备用。

## B站投稿备用与抖音风控留旧行（2026-09-08，已部署并验收）

- **现象**：工作台原生列表 12:12 胶囊 `1/4 正常 · 部分 2 · 失败 1`。抖音「芙芙家的洗碗君」、B站「杰森的效率工坊」显示「没采到内容」；油管「小岛大浪吹」失败。本轮不修油管。
- **根因**：芙芙家主页仍在，当轮 `listed_count=0` + `douyin_risk_control`，空列表被当成号没了。杰森有投稿，cookie 完整动态和公开 opus 都空，`bilibili_dynamic_no_items`。
- **修法**：抖音空号隔 3 秒再试一次；桥接发布前把上一轮好行补回（只补本轮 0 行且报风控的号）。B站 opus 失败后走空间投稿 `/x/space/wbi/arc/search`，`fetch_mode=space_video_fallback`。不拆 Argus，不加账号池。
- **Git**：`master` `a49ac49`。NUC `C:\AI-news-reader\ai-news-radar-run` 已 `git pull --ff-only`。计划任务 `DouyinCollectAndPush`。
- **验收**：定向测试 107 绿。全量 `pytest -q` 733 passed / 4 failed（3 条本机 `Get-FileHash` 环境问题，1 条公开博客配置 vs 测试，均非本 diff）。生产抖音一轮 `failed_creator_count=0`，芙芙家 listed 10 / written 9；`keep_last_restored=0`（当轮没有 0 行号，留旧行和重试路径未现场证明）。公开快照杰森 `ok=true`、`fetch_mode=space_video_fallback`。用户 2026-09-08 确认本轮通过。17:02 胶囊 `3/4 正常 · 部分 1` 且说明「采集正常」是抖音少采详情，不是通道失败。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量热修，无四文件。
- **未做**：油管；账号池；Argus；留旧行/空号重试的真风控现场。不要为补一条连跑采集。

## 抖音采集窗挪不到屏幕外不再整轮作废（2026-09-02，已部署）

- **现象**：公网看板更新时间仍在刷新，抖音内容停在 8 月 29 日。计划任务 `DouyinCollectAndPush` 每天 08:10 / 13:10 / 20:10 都在跑，`LastTaskResult=0`，回执却是 `state=failed`。
- **根因**：NUC 虚拟屏幕当时是 1024×768，专用 Chrome 无法精确放到 `left=-1700`。`ensure_dedicated_browser` 把挪窗失败当致命错误，约 10 秒退出，桥接不推。登录态仍在。
- **修法**：CDP 健康且确认是本采集浏览器后，挪窗改为尽力而为，失败只打 `browser_window_mode_skipped`，继续采集。
- **Git**：PR #46 `6270a3e` 已合 `master`。NUC `C:\AI-news-reader\ai-news-radar-run` 已含该提交（随后数据快照继续快进）。
- **验收**：`tests/test_mediacrawler_runner.py` **51 passed**。全量 `pytest -q` **728 passed**；3 条 `Get-FileHash` 失败为本机 PowerShell 环境问题，与本 diff 无关。NUC 手工触发一轮：`state=succeeded`、`login_state=logged_in`、`bridge_changed=true`、manifest `2026-09-02T09:14:47Z`。Actions `33613106068` 成功。
- **未做**：本轮珍妮丁丁被抖音风控（`listed=0`），视频 `7680138787892022537` 仍未入库。不要为补这一条连续重跑采集。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量热修，无四文件。

## 搜索框打字不被工作台旧回执覆盖（2026-09-02，已部署并验收）

- **做了什么**：搜索框每键立刻同步并整表重画，工作台回执会把输入框写回更早的字。打字中保留本地搜索词、焦点上不改输入框；停 250ms 再保存和筛列表；中文输入法拼写过程不中途刷新。脚本戳 `search-query-echo-0902a`。曾试整表重画先留旧卡，TEST-022 节点脱落，已收回。
- **Git**：雷达 PR #44 `1b5c472` 已合 `master`。工作台嵌页戳另仓 PR #55，`wb=search-query-echo-0902a`。
- **验收**：P5 雷达 e2e 79 passed（含打 `abc` 不被写回 `a`）。P6 用户口头通过（生产工作台远程版打字不再反复刷新、字不再被写回）。NUC `C:\AI-news-reader\ai-news-radar-run` 与 `C:\OMNIA\app` 已快进；`radar.wanyouomnia.cn` 已带新戳。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量修复，无四文件。
- **未做**：无。

## 短列表滚到底按当前视口停留（2026-08-31，已部署并验收）

- **做了什么**：无参 `requestListStayRestore()` 只记当前视口（滚过最后一张时记最后一张）；`consumeListStayRestore` 二次校正跟这次还原的格子，并取消未完成的旧校正。连点已阅卡槽未改。脚本戳 `stay-current-viewport-0831a`。
- **Git**：PR #41 `a501193` 已合 `master`。工作台嵌页戳另仓 PR #51，`wb=stay-current-viewport-0831a`。
- **验收**：P5 短列表 7 条 + TEST-018～024 通过。P6 用户口头通过。NUC `C:\AI-news-reader\ai-news-radar-run` 已快进；`radar.wanyouomnia.cn` 已带新戳。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量修复，无四文件。
- **未做**：无。

## 继续看剩余条目保持当前位置（2026-08-30，已部署并验收）

- **做了什么**：点「继续看剩余 N 条」不再调用 `renderList()` 整表清空。剩余条目接到当前日期后面，视口不动；「收起」只删多出来的节点。时间线分页常量 `TIMELINE_PAGE_SIZE = 80`。油管夹具改成小岛大浪吹 / 脑总MrBrain，使 81 条期望重新成立。
- **Git**：PR #37 `832fcdd` 已合 `master`。工作台嵌页戳另仓 PR #48，`wb=continue-watch-0830a`。
- **验收**：P5「统一时间口径」与「继续看剩余条目时不整表重画、不跳回顶部」通过。全量 e2e 67 条中 2 条为 18080 启动竞态，单独重跑通过。P6 用户口头通过：点剩余条目就地展开，不跳顶部。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量修复，无四文件。
- **未做**：无。

## 已阅后立刻下滚不再被二次校正拽回（2026-08-30，已部署并验收）

- **做了什么**：`consumeListStayRestore` 两帧后再校正时，若滚动位置已变，视为人已经开始滚，不再 `scrollBy` 拽回。新增 TEST-024。当时脚本戳 `stay-noscroll-0830a`；随后 continue-watch 把 `render-list.js?v=` 换成 `continue-watch-0830a`，守卫仍在。
- **Git**：PR #36 `131c4ec` 已合 `master`。工作台嵌页戳另仓 PR #47，随后 PR #48 换成 `continue-watch-0830a`。
- **验收**：P5 `TEST-024` 与 TEST-018/019/021/022 通过。全量 e2e 15 红为油管订阅过滤 vs 旧夹具 81 条，本轮未改那些期望；夹具已由 continue-watch PR #37 对齐。P6 用户口头通过。NUC 生产仓已含 #36。
- **当前无活跃 SPEC/PLAN/TASK/TEST**。轻量修复，无四文件。
- **未做**：无（81 条断言已由 PR #37 恢复）。

## App 我的订阅对齐并停采公开博客（2026-08-30，已部署并验收）

- **做了什么**：公开博客 RSS（OpenAI / Hugging Face / Simon Willison / Google AI / DeepMind / Microsoft AI Blog）`enabled: false`，`feeds/online-sources.opml` 只留小岛大浪吹与脑总MrBrain。网页「我的订阅 / 油管」不再把 HighLevelz 当订阅；已阅只按工作台链接键计数。脚本 `?v=` 与工作台 iframe `wb=` 已换戳。
- **Git**：PR #30～#34 已合 `master`（含停采、油管口径、缓存戳、已阅链接键）。NUC `C:\AI-news-reader\ai-news-radar-run` 已 `git pull --ff-only`。
- **验收**：工作台侧 P5 `test:core` 173、P6 模拟器+Mate X6 通过。用户确认订阅内容对齐；已阅网页 145 / App 142 可接受。
- **当前无活跃 SPEC/PLAN/TASK/TEST**（本仓本轮无独立四文件；规格在工作台 `docs/archive/2026-08-30-App我的订阅对齐网页并停采公开博客/`）。
- **未做**：不要用采集范围清归档里这些博客的历史。

## 整理收口、微信采集下线、对外身份独立（2026-08-23～2026-08-26，已部署并验收）

- **做了什么**：清外围施工残骸；Git 里过期 `计划/` 与旧 docs 已删；微信采集下线（停抓新、留历史）；NUC 停 sidecar/看门狗并去掉计划任务里的微信 action；页面与 README 改为「我的订阅」/个人订阅聚合器。
- **Git**：`90b470c` 下线微信采集；`1af46f2` 对外身份。均已快进进 `master`。
- **验收**：Python 相关 `437 passed`；E2E 50 条中 49 过、1 条端口抢占失败后重跑通过；用户确认合并部署；NUC `auto-ff.sh` `ff-ok`，`DouyinCollectAndPush` 只剩抖音，`8001` 已关闭。
- **GitHub 仍显示 fork**：`LearnPrompt/ai-news-radar`。仓库 GitHub `diskUsage` 显示约 7GB（与本地 pack ~63MB 不符），脱离 fork 网络未做成。clone 地址未改。
- **未做**：四文件正式轮次（本轮无 `docs/spec.md` 等）；未拆当前整理 worktree；未迁 `E:\Ai-coding`。
- **当前无活跃 SPEC/PLAN/TASK/TEST。**

## GitHub Actions 采集卡满 15 分钟整轮停更（BUG-03，2026-08-26，已部署并验收）

- **现象**：公开快照停在 `2026-08-22T19:27:39Z`（北京时间 8 月 23 日凌晨）。定时任务 `Update AI News Snapshot` 从 19:36 UTC 起每次在 Update data 卡满 15 分钟被杀，数据提交不出去。采集脚本那之后没有改过。
- **根因**：job 上限 15 分钟；`create_session()` 自动重试 3 次；B 站 6 个号 × 最多 8 页没有总预算。最坏约 64 分钟。一个号卡住，整轮作废。
- **修法**：采集会话禁止自动重试；B 站总预算 90 秒，超时跳过剩余号；翻译预算 45 秒；`[collect]` 进度日志。
- **提交 / 合并**：`3a5ae6c` / `05a39f3`（PR #26）。
- **验收**：生产 run `32917647783` **成功 1 分 29 秒**（Update data 67 秒）；B 站 51 条 / 4.2 秒 / `deferred=0`；抖音 52 条；`generated_at=2026-08-26T01:05:45Z`；用户确认能看见最新。新增预算测试通过。全量 `pytest -q` **723 passed**；3 条 `Get-FileHash` 失败为本机 PowerShell 环境问题，与本 diff 无关。
- **过程文档**：`docs/bugs/BUG-03-GitHub采集卡满15分钟整轮停更.md`。施工约束在 `CLAUDE.md`「GitHub Actions 采集超时的禁区」。
- **同期事实（不是本 bug 根因）**：NUC 当时在 WiFi「多乐之家-5G」、`192.168.1.3`；开发机网线 `192.168.3.47`。UU 能连、旧 SSH `192.168.3.66` 不通。抖音桥接 8 月 25 日 20:44 仍有成功推送。

## 抖音风控容错与部分成功发布（2026-08-08，已部署并验收）

- **背景**：抖音详情接口（`/aweme/v1/web/aweme/detail/`）带 `ArgusSecurityPlugin` 风控，
  每轮 52 条里偶发拦 0~5 条。原回执口径要求「6 个号全部一条不少」，导致 2026-08-05 起
  **连续 10 轮 `state=failed`**，桥接仓库从 08-06 13:14 停更两天——而本机 JSONL 一直是完好的，
  纯粹是「采到了但不让发」。详见 `docs/bugs/BUG-02-抖音采集回执不完整导致整轮作废.md`。
- **修法**（用户拍板「采到多少发多少 + 缺失要能看见」）：创作者互相隔离、详情退避重试
  （3 次尝试 / 2s→5s）、回执改 `completed`/`partial`/`failed` 三态、发布门槛放宽为
  「至少一个号有产出」、缺失经桥接 `manifest.json`（schema 2）上云并在看板显示「部分完成」。
  保留 fail-safe：**六个号全失败仍不发布**。
- **数据安全**：全程不写 `data/archive.json`，与所有清理逻辑零交集；回滚只需 `git revert`。
- **验收证据**（NUC + 桥接 + 云端 + 浏览器四处实测）：
  - NUC：`state=succeeded`、6/6 号 `completed`、`crawl_output_rows=52`；
    `[DetailRetry]` 触发 2 次（均 `attempt=2/3`），**验收当轮就真的救回 2 条**。
  - 桥接：`d0d1e5a`(08-06 13:14) → `c27f20e`(08-08 17:20)，`manifest.schema_version=2`。
  - 云端：`source-status.json` 抖音条目含 `partial` / `missing_rows` /
    `collection_manifest_available` / `collection_generated_at`。
  - 浏览器：源状态表抖音行显示「正常」；注入 `partial=true` 后变黄色「部分完成」。
  - 测试：全量 **769 passed, 0 failed**（743 基线 + 26 条新增，精确吻合）。
- **遗留局限**：验收当轮 `Argus=0`，**未取得真实风控下的现场证据**；「一个号被拦 → 其余号
  照采 → 看板标黄」这条完整链路目前只由自动化测试与浏览器注入模拟覆盖。
- **过程教训**（已写入 `CLAUDE.md`「给源状态加字段的必查清单」）：真机验收抓出两个
  「单测全绿但线上不可用」的缺陷——fetcher 有两条分支只改了一条；`cli.py` 逐字段重构
  statuses 把新字段丢了。二者同源：验证了代码路径，没验证产品路径。

## 采集结束后清理残留标签页（BUG-01，2026-08-08，已部署并验收）

- 根因：从计划任务 → `deploy/cloud-pc/collect-douyin-and-push.ps1` → `scripts/run_mediacrawler_douyin.py`
  整条采集链路**没有任何浏览器收尾环节**。专用 Chrome（端口 9333）启动后常驻复用，
  MediaCrawler 每轮新开一个标签页且从不关闭，标签页与内存随轮次单调增长。
  NUC 实测修复前 tabs `1→2→3`，采集结束后不回落，稳态 756 MB 且持续上涨。
- 修复：`main()` 在采集前记录标签页 id 快照，`finally` 中只关闭本轮新增的那些
  （按 id 差集、只认 `type=page`、保留至少一个页面、`--browser-only` 跳过、
  清理失败只告警不改返回码、全程在 `collection_lock_context` 内）。
  提交 `f982675`，合并 `3896552`，验收文档 `e128885`；当前主线与 NUC 均已部署。
- 验收证据：全量 `python -m pytest -q` **743 passed**（改动前基线 729，新增 14 条，
  基线 729 条无一失败）；NUC 真实采集两轮，tabs 由 `1→2→3` 变为 `1→2→1`，
  稳态内存 756 MB → 341 MB，每轮产生一条 `[TabCleanup] closed 1 leaked tab(s), failed 0`；
  失败轮次（`state=failed`）同样完成清理，异常路径一并验证；用户人工验收通过。
- 过程文档：`docs/bugs/BUG-01-采集后浏览器窗口不关闭.md`（现象/根因/验收证据）。
  施工约束已固化进 `CLAUDE.md`「采集浏览器收尾的禁区」。
- **遗留的独立问题 → 已闭环**：`partial_creator_failure` 已由 BUG-02 于 2026-08-08 修复并验收，
  详见本文件顶部「抖音风控容错与部分成功发布」一节与 `docs/bugs/BUG-02-抖音采集回执不完整导致整轮作废.md`。

## NUC 脏工作区护栏与旧脚本迁移（2026-08-04，已部署并验收）

- 线上信源保存与同步已收敛为事务：保存阶段失败会回滚配置、OPML、待清理台账和自动采集登记；同步阶段失败会保留可识别的错误原因，不再把半完成状态当成成功。当前主线和 NUC HEAD 均为 `900c34b`；NUC 运行工作区干净，本地当前仅有本轮文档未提交改动。
- NUC `RadarAutoFF` 已改为执行 Git 跟踪的 `scripts/windows/auto-ff.sh`。成功写入 `event=ff-ok`，失败写入退出码、旧/新 HEAD、stderr 摘要和分类 `reason`；遇到脏工作区只记录并退出，不覆盖本机采集产物。
- 旧的未跟踪脚本已迁移完成。原脚本及 `previous-worktree` 副本保留在 NUC 的 `_deploy-backups\auto-ff-migration-20260804` 下，仅作回退依据，未删除运行时数据或凭据。
- 验收证据：NUC `tests/test_auto_ff.py` **4 passed**；保存同步专项 **8 passed**；`py_compile`、`node --check`、本地前端 E2E **31 passed**；API 配置读取 HTTP 200、CORS 预检 204、非法保存 409、本地状态 200；用户人工验收通过。

## 微信采集已下线（2026-08-23 NUC 停机，代码 2026-08-22 合入）

- 产品：公众号历史仍可看，不再抓新。`online_we_mp_rss_maobidao` 为 `enabled: false`，配置条目保留以免误清历史。
- 管线不再打开 `WE_MP_*` / `WEWE_*` 采集开关；维护接口 `start_we_mp_rss_sidecar` / `start_wewe_rss_sidecar` 返回 `wechat_collection_retired`。
- NUC：`WechatHealthWatchdog` 已禁用；we-mp 进程已停，`8001` 关闭；`DouyinCollectAndPush` 只留抖音；`start-server.cmd` 里微信公网地址已注释（备份 `start-server.cmd.bak-wechat-retire-20260823`）。sidecar 目录和数据库未删。
- Cloudflare `wechat.wanyouomnia.cn` 路由可能仍在，后端已无监听。不要把它当采集还活着。
- 归档清理窄例外与 `restore_we_mp_cleanup.py` 仍有效，禁止用「源已停用」去扫 `archive.json`。

## 工作台 AI 雷达配置页来源校验修复（2026-08-03，已部署并验收）

- 根因：工作台 iframe 的 `Origin/Referer` 可能来自 `radar.wanyouomnia.cn` 或
  `app.wanyouomnia.cn`，NUC 启动脚本当时只信任 GitHub Pages，接口返回 `403 non_local_origin`；
  服务端同时补充了带路径/query 的 iframe Referer 规范化匹配。
- 修复提交 `f7b2241` 已合入 `master`；当前主线与 NUC 部署点为 `900c34b`；NUC 实际白名单为
  `https://kunkunzi996.github.io`、`https://radar.wanyouomnia.cn`、`https://app.wanyouomnia.cn`。
- 验收证据：`tests/test_local_server.py` **155 passed**；`py_compile`、`git diff --check` 通过；
  公网 API 返回 200、线上信源 53 条；用户已实际打开工作台配置页并成功修改信源。

## GitHub 重大更新筛选与 NUC 同步（2026-08-03，已完成施工与部署验收）

- 任务等级：中型；流水线挡位：手动挡。
- 施工分支：`feature/github-important-updates`；独立工作区：
  `E:\AI-news-reader\ai-news-radar-important-updates`；基线：`origin/master@e59f366`。
- 用户已确认采用保守的“GitHub 重大更新可信度分”：满分 100，70 分展示；commit 必须同时具备
  功能意图和实质产品代码改动，预发布及纯文档/测试/CI/格式/依赖/自动同步噪音直接隐藏。
- 用户已复核设计并授权开始施工。该功能已合入主线，过期施工稿已从工作区移除。
- 已按失败用例优先完成最小实现；V1 Python 回归与 V2 本地浏览器检查均已通过。
- 验收证据：相关回归 **275 passed**；`py_compile`、`git diff --check` 通过；真实归档只读预览为
  GitHub `303 → 36` 条可见，历史归档未改写。Playwright 页面确认 `Partner 2.0.0`、`v8.5.0`
  可见，补丁版、预发布和“反应测试”提交隐藏；B 站栏目仍为 405 条。
- 施工约束：不删除历史归档、不安装依赖、不改前端交互、GitHub 星标同步或取消订阅清理契约；
  部署同步沿用既有 Pages/NUC 机制，不改部署契约。
- 当前流水线状态：`DONE`；功能提交 `e3d5983` 已通过 PR #18 合并（`2249cc7`），历史归档展示修复
  `551362a` 已通过 PR #19 合并（`53378af`），随后数据快照合并提交为 `fe1dcde`，当前
  `master` / `origin/master` 已继续推进到 `900c34b`。
- NUC `omnia-nuc`（`DESKTOP-H9RAKEH`）已部署并继续快进到 `900c34b`；NUC 专项
  `pytest -q tests/test_topic_filter.py` 为 **112 passed**。本机 `8080`、公网管理后台和 Pages
  均返回 HTTP 200。`scripts/windows/auto-ff.sh` 已纳入 Git 跟踪，旧脚本副本仅作为回退备份保留。
- Pages 部署和数据 Actions 均成功；feature 分支与 worktree 暂保留，未执行删除清理。

## 更早历史

2026-08-02 及以前的施工状态、下一轮入口与历史闭环记录已不在工作区保留，需要时从 Git 历史查看。

## 维护规则

- `PROJECT_STATE.md` 只记录当前状态与最近一周的关键交接。
- 刷新、采集等操作手册放入 `docs/guides/refresh-playbooks.md`。
