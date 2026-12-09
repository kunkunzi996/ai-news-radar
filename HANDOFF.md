# HANDOFF.md

> 跨窗口接力用，只写下一轮必须知道的。长期施工规则在 `CLAUDE.md`，完整状态在 `PROJECT_STATE.md`。


## 当前入口（2026-12-08）：AI HOT 采集改用 aihot-api/2.0.0（已合，已采通）

- master `b30df1d`。采集身份是 `aihot-api/2.0.0`，不要再写回 `aihot-skill/0.2.0` 或浏览器伪装。站点对旧身份回 567。
- 2026-12-08 23:52 北京手动采集已成功，公开列表有 12 月 6 日至 8 日的精选。NUC 运行目录没有整仓快进，只有 `scripts/radar/common.py` 这一行是手改；工作区还有 `data/**`。不要在那里 `git pull --ff-only` 或 reset。
- 本仓无活跃四文件。未做评审，未跑全量 pytest。

## 此前（2026-11-29）：GitHub 无 Release 仓库看最近几条提交（#76 已合，已上生产）

- master `d0677c5`：[PR #76](https://github.com/kunkunzi996/ai-news-radar/pull/76)。没有 Release 的仓库读最近 20 条提交，挑最新一条够分的；更早的只看 7 天内，详情每仓库每轮至多 3 次，每轮每仓库仍至多一条。
- NUC 运行目录已快进到 `d0677c5`，工作区只剩 `data/**` 和未跟踪的 `RESTORE-xsel-20261029.txt`，没有代码手改，可以 `git pull --ff-only`；仍不要 reset。生产采集是 `RadarHomeCollect`，Actions 采集与 `RadarAutoFF` 都已停用，合 master 后要手动快进。
- 本仓无活跃四文件。补丁版本门槛、非标准版本号识别、高频发版占栏仍是待议的打分取舍。

## 此前（2026-11-09）：油管频道地址按订阅去拉（#73 已合）

- master `6a852b67`：[PR #73](https://github.com/kunkunzi996/ai-news-radar/pull/73)。频道 `rss` 地址按订阅请求；清单文件只来自 `opmlrss`。不要再把 `https://` 写进 OPML 路径。
- 用户已确认雷达页油管红标消失。油管官方订阅偶发 404 仍走原来的 3 次重试和 `keep_last_rss`，不要换 RSSHub。
- NUC master 已是这份代码。工作区还有未提交改动，下次 pull 不要 reset。本仓无活跃四文件。

## 此前（2026-11-08）：抖音定时采集改读本机订阅名单（#71 已合）

- master `11c4827`：[PR #71](https://github.com/kunkunzi996/ai-news-radar/pull/71)。本机生效名单是 `.local/online-sources.json`，存在则整份替代 `config/`。新的 NUC 采集入口必须和 `collect-at-home.ps1` 一样读，禁止写死 `config/online-sources.json`。
- 正式页用户已看到新加的抖音号。NUC 运行目录没有整仓快进，工作区是脏的；不要在那里直接改代码，也不要 `git pull --ff-only`。
- 本仓无活跃四文件。下一需求先读本入口和 `CLAUDE.md`「本机订阅名单」一节。

## 此前（2026-11-02）：overlay/Star 同步后自动重写公开订阅名单（#68 已合）

- [PR #68](https://github.com/kunkunzi996/ai-news-radar/pull/68) `857f5c8` 已合 master。本地 overlay 写入与 Star 自动同步写配置对之后，都会按生效配置重写 `data/subscription-members.json`（gitignore，不进仓）。
- 改订阅成员可见性时：先确认生效配置（overlay 优先），再看运行仓里的 `subscription-members.json` 是否跟着刷；不要只查 `config/online-sources.json`。
- 本仓无活跃四文件。工作台侧抖音/B 站稳定 ID 匹配见工作台 #538/#539。下一需求先读本入口与 `CLAUDE.md`。

## 抖音作品改读页面自己的列表（2026-10-06，已验收）

- 人看见的作品来自页面自己的请求。不要再发把这台 Windows 机器说成另一套浏览器的第二次请求，也不要把 `AutomationControlled` 加回启动参数。
- 有页面时读 `/aweme/v1/web/aweme/post/`，列表项直接当详情。超时仍是 `douyin_risk_control`，留旧行，不要连跑，不要拆 Argus。
- 功能 `a49c189`，合并 `d1a21844`。2026-10-06 09:20 北京那一班五个号都采全，桥接已推送。快照 `d4007f6` 已收下这份清单。
- 本仓无活跃四文件。白字要等专用浏览器关掉重开才消失。下一需求先读 PROJECT_STATE.md 和 `CLAUDE.md`「抖音空号与 B 站动态空的禁区」。

## AI HOT 全部动态作未读收件箱（2026-09-14，已验收）

- 采公开池 `mode=all`，不是精选。`siteId=aihot`。已阅用原文链接。后续已收窄为只留 X 原文，见上节。
- `5cb5529f` 已合 `master`。独立雷达站能看见；工作台原生列表还要客户端按 siteId 放行，单换嵌页 `wb=` 不够。
- 工作台侧已合 PR #117、NUC 快进、Mate X6 调试包装上，用户确认计数在涨。细节在工作台仓，不要在本仓改工作台 JS。
- 本仓无活跃四文件。下一需求先读 PROJECT_STATE.md、CONTEXT.md、`docs/SOURCE_COVERAGE.md`。

## 死前端与雷达页面文案清理（2026-09-09，已验收）

- 读者页已无伯乐精选 / WaytoAGI 空壳；统计条是条目/未阅/来源；卡片只留作者和平台。
- 小红书、微信栏目常驻，空着显示 0。采集器不要当死代码删。
- PR #49 已合 `master`（`8fd21d2f`）。脚本戳 `dead-ui-0909e`。Pages 已带新戳。
- 删前端前先搜活脚本引用：页面没按钮 ≠ JS 常量可删（`onlineSourceSyncBtnEl`、`normalizeSourceConfigToken`）。
- 本仓无活跃四文件。

## 油管 RSS 抽风时重试并沿用上一轮条目（2026-09-08，已部署）

- 两个油管号一起 404 是官方 RSS 抽风，不是频道被掐。先看 `source-status.json` 历史，不要改 channel_id。
- 现已 3 次重试；仍失败则 `fetch_mode=keep_last_rss`，沿用归档旧条目，不要标没采到。
- `a3b93ec` 已合 `master`。NUC 生产仓已快进。本仓无活跃四文件。
- 生产当轮是 `live_rss`，`keep_last_restored=0`。下次集体 404 再核对留旧行。
- 不要先换成公共 RSSHub。改这块前读 `CLAUDE.md`「油管 RSS 抽风的禁区」。

## B站投稿备用与抖音风控留旧行（2026-09-08，已验收）

- 列表空不等于号没了。抖音 `listed=0` + `douyin_risk_control` 时留上一轮好行，空号只隔 3 秒再试一次；不要连跑 `DouyinCollectAndPush`，不要拆 Argus。
- B站 cookie 动态和公开 opus 都空时走空间投稿，`fetch_mode=space_video_fallback`。杰森已在生产用这条备用。
- `master` `a49ac49`。NUC 生产仓已快进。本仓无活跃四文件。
- 留旧行和空号重试还没有真风控现场：下次某个号 `listed=0` 时看 `keep_last_restored` 和是否隔 3 秒重试。
- 工作台胶囊 `3/4 · 部分 1` 且探出「采集正常」= 抖音少采详情，不是通道失败。

## 抖音采集窗挪不到屏幕外不再整轮作废（2026-09-02，已部署）

- 看板「更新时间」新，只说明快照在刷新，不说明抖音 JSONL 在更新。对 `collection_generated_at` 和 NUC `C:\AI-news-reader\douyin-collect-status.json` 的 `state`。
- 计划任务包在 `conhost` 里，`LastTaskResult=0` 不等于成功。
- PR #46 已合 `master`：挪窗失败不再整轮作废。NUC 已拉到该提交。
- 本轮采集已通（`succeeded` / 已登录 / 桥接已推），珍妮丁丁仍被风控，Grok Bot 那条还没进库。不要连跑补采。
- 本仓无活跃四文件。

## 搜索框打字不被工作台旧回执覆盖（2026-09-02，已验收）

- 正在输入时，工作台视图回执不得覆盖搜索框；停 250ms 再同步、再筛列表。
- PR #44 已合 `master`。工作台嵌页 `wb=search-query-echo-0902a`（工作台 PR #55）。
- 改 JS 仍必须 bump `index.html` 的 `?v=`；嵌页 HTML 靠工作台 `wb=` 破缓存。
- 本仓无活跃四文件。

## 短列表滚到底按当前视口停留（2026-08-31，已验收）

- 整表重画必须按用户现在看见的格子还原，禁止拿上一次已阅的 `lastListStay` 顶替。
- 二次校正必须跟这次还原的格子，并取消还没跑完的旧校正。
- PR #41 已合 `master`。工作台嵌页 `wb=stay-current-viewport-0831a`（工作台 PR #51）。
- 改 JS 仍必须 bump `index.html` 的 `?v=`；嵌页 HTML 靠工作台 `wb=` 破缓存。
- 本仓无活跃四文件。

## 继续看剩余条目保持当前位置（2026-08-30，已验收）

- 点「继续看剩余 N 条」必须就地补条，禁止 `renderList()` 整表清空把人打回顶部。
- PR #37 已合 `master`。随后工作台嵌页已换成 `wb=stay-current-viewport-0831a`（PR #51）。
- 改 JS 仍必须 bump `index.html` 的 `?v=`；嵌页 HTML 靠工作台 `wb=` 破缓存。
- 本仓无活跃四文件。

## 已阅后立刻下滚不再被二次校正拽回（2026-08-30，已验收）

- 点「已阅」后如果人已经开始滚，停留二次校正不得再 `scrollBy` 拽回。
- PR #36 已合 `master` 并在 NUC 生产仓。工作台嵌页当前戳是 `stay-current-viewport-0831a`（PR #51），二次校正守卫仍在。
- 改 JS 仍必须 bump `index.html` 的 `?v=`；嵌页 HTML 靠工作台 `wb=` 破缓存。
- 本仓无活跃四文件。

## App 我的订阅对齐并停采公开博客（2026-08-30，已验收）

- 油管订阅只认小岛大浪吹、脑总MrBrain。HighLevelz 与六路公开博客不是订阅成员。
- 已阅只按工作台链接键；网页 145 / App 142 用户已接受，不要当未修 bug。
- 改 JS 必须 bump `index.html` 的 `?v=`，工作台 iframe 必须换 `wb=`，否则嵌套页继续用旧脚本。
- 停采不等于清历史。禁止用采集范围扫 `archive.json`。
- 规格在工作台仓归档：`docs/archive/2026-08-30-App我的订阅对齐网页并停采公开博客/`。本仓无活跃四文件。

## GitHub Actions 采集卡满 15 分钟（BUG-03，2026-08-26，已验收）

- 网站停在 8 月 23 日，是云端 `Update AI News Snapshot` 卡满 15 分钟，不是 NUC 关机。
- 已合入 `master`：`3a5ae6c` → PR #26 → `05a39f3`。生产 run `32917647783` 成功 **1 分 29 秒**；快照 `2026-08-26T01:05:45Z`；用户已看见最新。
- 改采集会话重试、B 站预算、`[collect]` 日志前必读 `CLAUDE.md`「GitHub Actions 采集超时的禁区」。详情 `docs/bugs/BUG-03-GitHub采集卡满15分钟整轮停更.md`。
- **NUC SSH**：别名 `omnia-nuc`，主机 `DESKTOP-H9RAKEH` / `beelink-pc`。IP 会随 WiFi/网线变（2026-08-23 与 2026-08-30 部署实测 `192.168.3.66` 通；`omnia-nuc` 配置的 `192.168.1.3` 在 2026-08-30 对 22 端口超时）。连不上先核对当前 IP，不要沿用旧 HostName。UU 能连 ≠ 局域网 SSH 能连。用 Windows 原生 `ssh.exe`；NUC sshd 默认 Git bash，PowerShell 用 `-EncodedCommand`。生产 `C:\OMNIA\app` 拉 `main` 时，不要用会带上已删分支的裸 `git fetch origin`（曾因 `codex/nuc-web-migration` 整次失败）；应 `git fetch origin refs/heads/main:refs/remotes/origin/main`。
- 抖音计划任务 `DouyinCollectAndPush` 仍是 08:10 / 13:10 / 20:10，**只保留抖音 action**。微信采集已下线。NUC `RadarAutoFF` 跟随 `origin/master`。

## 抖音风控容错与部分成功发布（BUG-02，2026-08-08，已验收）

- 抖音详情接口偶发风控，原口径「6 个号一条不少才发布」导致 2026-08-05 起**连续 10 轮 failed**、
  桥接停更两天。现已改为：创作者互相隔离、详情退避重试（3 次 / 2s→5s）、回执三态、
  **采到多少发多少**；仅「六个号全失败」才不发布。
- 主线与 NUC 均已部署（验收轮 NUC 为 `44ecd6b`，采集侧代码已就位）。
- **看板黄标含义**：抖音行显示「部分完成」= 本轮被风控少采了几条，属正常自愈范围，
  下轮通常补回；显示「异常」才需要查。缺失明细在 NUC 的
  `logs/bridge-collection-failures.jsonl`（`stage=partial_collection`）。
- **改这块前必读 `CLAUDE.md`「给源状态加字段的必查清单」**——本轮真机验收抓出两个
  「单测全绿但线上不可用」的缺陷（fetcher 两条分支只改一条、`cli.py` 逐字段重构丢字段）。
- **尚未取得的证据**：验收轮 `Argus=0`，「真被风控 → 其余号照采 → 看板变黄」这条链路
  **没有真实现场证据**。下次真碰上风控时，去看板确认抖音行是否变黄即可完成这一验证。

## 采集结束后清理残留标签页（BUG-01，2026-08-08，已验收）

- 主线与 NUC 均已部署本修复；修复提交 `f982675`、合并 `3896552`、验收文档 `e128885`。
  NUC 靠 `RadarAutoFF` 每 10 分钟跟随 `origin/master`，本轮已确认同步成功。
- 采集浏览器现在会在每轮结束时自动关掉**本轮新开的**标签页，日志行是
  `[TabCleanup] closed N leaked tab(s), failed N`。排查内存先看这行在不在。
- **改这块前必读 `CLAUDE.md`「采集浏览器收尾的禁区」**六条，尤其第 1 条：
  不许改成关整个浏览器进程（会丢抖音登录态）。完整方案与放弃理由见 `docs/bugs/BUG-01-采集后浏览器窗口不关闭.md`。
- ~~已知未处理：`partial_creator_failure`~~ → **已由 BUG-02 于同日修复验收**，见本文件第一节。
- NUC 远程取证要用 Windows 原生 `ssh.exe`（Git Bash 的 ssh 读不到 ssh-agent），
  且 NUC 的 sshd 默认 shell 是 bash，传 PowerShell 命令要用 `-EncodedCommand`。

## NUC 脏工作区护栏与旧脚本迁移（2026-08-04，已部署并验收）

- 当前主线、`origin/master` 与 NUC `omnia-nuc` 均为 `900c34b`；NUC 运行工作区干净，本地当前仅有本轮文档未提交改动。
- 保存信源与同步线上已是事务流程；失败会回滚或留下可识别错误，不再把半完成状态留在 NUC 工作区。
- `RadarAutoFF` 现在执行 Git 跟踪的 `scripts/windows/auto-ff.sh`：成功记 `event=ff-ok`，失败记退出码、旧/新 HEAD、stderr 摘要和 `reason`。遇到 `worktree_dirty` 只记录，不覆盖采集产物。
- 旧未跟踪脚本已迁移，原件和 `previous-worktree` 副本保留在 NUC `_deploy-backups\auto-ff-migration-20260804` 下，仅作回退依据。
- 验收：NUC auto-ff **4 passed**、保存同步专项 **8 passed**、本地 E2E **31 passed**；API 与人工验收均通过。

## 微信采集已下线（2026-08-23）

- 不再抓新公众号；历史仍可看。不要再启 `we-mp-rss`、不要把微信 action 加回 `DouyinCollectAndPush`。
- NUC 上 sidecar 已停、`8001` 已关、看门狗已禁用。目录和数据库还在，未删登录数据。
- 维护接口对微信启动返回 `wechat_collection_retired`。页面上已无「启动微信采集」。
- `wechat.wanyouomnia.cn` 若还能解析，只是旧隧道，不是采集还在跑。

## 工作台 AI 雷达配置页来源校验修复（2026-08-03）

- 修复提交 `f7b2241` 已合入 `master`；当前主线与 NUC 部署点为 `900c34b`。
- 根因是工作台 iframe 的 `Origin/Referer` 可能来自雷达域名或工作台域名，而 NUC 只信任
  GitHub Pages；服务端现已规范化带路径/query 的 Referer。NUC 白名单为
  `https://kunkunzi996.github.io`、`https://radar.wanyouomnia.cn`、`https://app.wanyouomnia.cn`。
- `tests/test_local_server.py` **155 passed**，`py_compile`、`git diff --check` 通过；公网 API 返回
  200、线上信源 53 条，用户已实际修改信源成功。
- 下一轮入口：若再次出现配置页加载失败，先核对 NUC `start-server.cmd` 的三项白名单、
  `RadarAdminServer` 日志和 `/api/online-source-config` 的 HTTP 状态，不要先改 iframe 传参。

## GitHub 重大更新筛选与 NUC 同步（2026-08-03）

- GitHub 重大更新过滤已合入 `master`：功能合并提交 `2249cc7`，历史归档展示修复合并提交
  `53378af`；随后数据快照继续推进，当前 `master` / `origin/master` 为 `900c34b`。
- NUC `omnia-nuc`（`DESKTOP-H9RAKEH`）已部署并继续快进到 `900c34b`。NUC 专项
  `pytest -q tests/test_topic_filter.py` 为 **112 passed**；本机管理服务 `8080`、公网管理后台和
  GitHub Pages 均返回 HTTP 200。
- `scripts/windows/auto-ff.sh` 已在 2026-08-04 纳入 Git 跟踪；旧脚本原件和 `previous-worktree` 副本
  仅作为回退备份保留，不删除、不覆盖。采集任务每次启动时加载过滤代码，管理服务当前正常。
- 下一轮入口：若发现 NUC 不再跟随主线，先在 NUC 核对 `git status --short`、
  `git ls-remote origin refs/heads/master` 和 `logs/auto-ff.log`，根据结构化 `reason` 定位；
  不要用 reset、强推或手工覆盖 `data/**` 代替诊断。

## 更早的交接记录

2026-08-02 及以前的交接条目已不在工作区保留，需要时从 Git 历史查看。本文件只保留最近一周与仍然生效的实测事实。

## 本机保护存档（2026-08-01 实测订正，以本节为准）

**当前实有 1 个 stash**，不是旧文档说的两份或三份：

- `stash@{0}` = `0e94dbf`「On master: 收尾前保护：本机旧数据与临时文件（2026-07-18）」：
  旧数据快照、临时截图和实测脚本。不要整批恢复、提交或丢弃；需要时只按单个文件恢复并重新评估。
  （它就是旧清单里的 `stash@{1}`；`stash list` 曾因 reflog 丢失而显示为空，reflog 已手工重建。）

以下两条**旧记载已作废**，下一轮不要再去找它们：

- ~~`stash@{0}`：本轮同步前的本机数据、配置和计划草稿保护存档~~ —— 已不存在。
- ~~`stash@{2}`（原 `a8d0acd`）：包含工作区已缺失的 6 条 `github_foundation_sunshine_releases`
  历史，是唯一备份，严禁丢弃，是否恢复待定~~ —— 该 stash 已不存在（`git fsck --unreachable
  --no-reflogs` 的 60 个不可达 commit 里也没有任何 stash 型 commit），**但那 6 条数据没丢**：
  已提交进版本库（工作区 / HEAD / `origin/master` 三处 `data/archive.json` 实测均为 6 条），
  完整 70 条在 `d85b916^`。「待用户决定是否恢复」这个悬案就此关闭。

## 下一轮入口

1. 当前无活跃四文件，无进行中功能窗口。抖音页面读取已在 `master` `d1a21844`，生产 2026-10-06 09:20 那一班已通过。新需求另开一轮。
2. 网站若再停更：先看 NUC `logs/auto-ff.log` 最后一行的 `reason`（`worktree_dirty` = 本机有人写了 `data/**`，`fetch_failed` = 网络），再比本地 `data/latest-24h-all.json` 与 `git show origin/master:data/latest-24h-all.json` 的 `generated_at`——**不要只看 `source-status.json`**，2026-09-11 它是新的而列表是旧的。云端是否在出数据看 `gh run list`（Update AI News Snapshot）。抖音单独停更时再看 `mediacrawler_douyin.collection_generated_at` 和 NUC `douyin-collect-status.json`，不要只看看板更新时间或计划任务 `LastTaskResult`。
3. 下次油管两个号一起 404：看 `fetch_mode` / `keep_last_restored`，不要改频道地址、不要连跑快照。下次抖音某个号 `listed=0`：先确认走的是页面自己的作品列表，再核对 `keep_last_restored` 和 3 秒重试，不要连跑补采。
4. NUC SSH 连不上时，先核对当前 IP / WiFi，不要沿用旧 HostName。
5. 改采集会话重试或源预算前，读 `CLAUDE.md`「GitHub Actions 采集超时的禁区」。改油管 RSS 前读「油管 RSS 抽风的禁区」。改抖音空号/B站备用前，读「抖音空号与 B 站动态空的禁区」。
6. 改历史清理逻辑前，读 `CLAUDE.md`「清理历史条目的禁区」。改线上同步前，恢复工作区只用 `git restore`。
7. 本仓库禁止随手 `git gc --prune=now`。`stash list` 为空时先查 `refs/stash` 本体。
