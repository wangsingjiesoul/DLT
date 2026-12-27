# 知岸 · 行测与申论

## 考试倒计时与每日计划

登录后点击题库顶部「设置计划」。考试日期选填，按北京时间显示剩余自然日、考试当天和已结束状态。行测目标为每天 0–200 题，申论为 0–10 题，0 表示关闭该科目标。日期和目标按账号同步。「清空设置」需点「保存计划」才生效。调整设置后当天已做题量继续有效。

每日计划统计账号可见的全国题库。普通专项、随机练习和错题本中的作答同样计入。题库下方的地区筛选只影响常规练习。

首页知岸卡片中带下划线的科目进度和题库顶部的当日进度都可以进入练习。首页快捷入口 `/flux-exam/#daily-choice` 和 `/flux-exam/#daily-essay` 会重新读取当前账号的计划。目标已完成、已关闭或申论暂无可练题时会停在题库。

- 行测按当天作答过的题目 ID 去重。点击进度优先核对当天待确认的提交，再从本机当天的每日行测中继续未答题。本轮已答题保留反馈，未答题按剩余目标和原题序筛选，跳过当天已在其他练习或设备做过的题目。没有可续练的题目时新抽一组，最多 20 题。
- 申论以正式提交计数，点击进度会优先打开当天未提交的最近云端草稿，再安排未做题和较早练过的题。

开启行测目标后，完成每日行测、自适应训练、随机刷题、隔日巩固或这些练习的本轮订正，成绩下方会显示今日进度。点「继续今日计划」会重新核对其他设备提交的答案和目标变更，优先恢复今天的每日行测，再按剩余题量组题。例如目标为 26 题，做完 20 题后又订正了其中 1 题，当天仍需练习 6 道不同的题。

切回标签页或跨过北京时间零点时，成绩下方会刷新进度。目标已完成、已关闭或当天可练题已全部做完时，页面会保留本轮成绩和解析。读取失败时可点「重新加载」。从答题记录开始的错题重练保留返回复盘页的路径。

展开「近 7 天」可以查看今天及前六天的练习天数、行测题数和申论题数。每天单独去重，同一题跨天重做会分别计入两天。点击题数可查看对应日期和科目的逐次作答记录。记录按提交次数展示，重做同一道题时，记录条数可能多于计划题数。

这七天有练习时，点「复盘近 7 天」可查看整周的作答。两科都有记录时优先打开当前科目，只有一科有记录时直接打开该科目。

计划接口为 `GET /api/exam/plan`、`PUT /api/exam/plan`，网页统一使用 `/flux-word/api/` 代理。`recent` 按北京时间从早到晚返回七天的 `day`、`choices` 与 `essays`，无练习的日期补零。保存时带上读取到的版本号。其他设备先保存时会提示冲突，可先保留输入，或载入最新计划后重新编辑。

## 行测本机续练

行测随机刷题、自适应训练、隔日巩固、每日行测和本轮错题订正会在本机保存未完成的练习。刷新页面、关闭标签页或返回题库后，在同一浏览器登录原账号，打开行测题库的「本机续练」，选一组并点「继续练习」。恢复时保留原题序、题号、已答反馈和用时。随机练习的答题卡按本轮作答计分。跨天恢复的每日行测标注原始日期，新提交按实际提交日计入计划。

浏览器按账号保留最近三组未完成的练习，有提交待确认的组额外保留。完成整组后自动移除本机进度。手动移除会同时丢弃这组未送达的答案，服务器已保存的记录仍可回看。清除浏览器站点数据会清除本机进度。

本机保存题目和试卷编号、抽题条件、计时、提交编号及待确认的选项。恢复时，`POST /api/exam/round/resume` 按当前账号核对题目可见性和本轮提交编号。收到判分的题目直接显示反馈，未送达的题目优先打开，点「重试提交」沿用原提交编号和用时。已下架或失去访问权限的题目会跳过。题干和材料继续按每批最多 20 题读取。

## 本轮错题订正

每日行测、自适应训练、隔日巩固、随机刷题和从答题记录发起的错题重练，整组判分后在解析下方显示答对题数、总用时和平均用时。随机刷题需切回「练习」和「全部题型」查看整组结果。单题重新作答后，本轮成绩和用时取该题最后一次作答，答题记录保留每次提交。

点「重练本轮错题」开始一组独立的订正练习，按原题序排列，重新计时、计分。开始前会核对最新记录，跳过已经答对或下架的题。订正完仍有错题时可以再练一轮。同一天重做同一道题只计一次每日计划进度。

从答题记录进入时，直接返回会保留日期和考点。中途退出后，也可从行测题库的「本机续练」打开「本轮错题订正」。

## 按日期重练行测错题

行测和申论的「答题记录」都可以选单日、今天、近 7 天、近 30 天或全部日期。近 7 天和近 30 天均包含北京时间的今天，标题下显示具体起止日期。切换科目、翻页和重练返回时保留时段。

行测正确率按所选范围内答对次数占作答次数计算。同一题有多次作答时，另显示首次正确率，每道题只计时段内第一次作答。例如一道题周一答错、周二答对，选这两天时首次正确率为 0%，全部作答正确率为 50%。只选周二时显示正确率 100%。

「重练错题」从该范围的全部记录中选题，同题只出一次，每组最多 20 题，优先安排最久没有练过的题。也可选「全部日期」复习积累的错题。

「错题分布」按题型和考点汇总所选日期的全部记录。优先展示待订正题数多的三个考点，题数相同时优先展示答错次数多的考点。更多考点可用下拉框选择。同一题答错三次，计为答错 3 次、涉及 1 题。订正后保留答错次数，待订正数减一。

选中考点后，记录列表、正确率、用时和重练范围一起切换。正确率包含该考点答对的记录。点「查看全部考点」取消筛选，切换日期或科目也会清除考点筛选。

重练会在开始时重新核对错题。本轮从零计分，返回记录后保留日期和考点筛选。例如周一答错、周二订正、周三再次答错，周一的错题视为已订正，周三和「全部日期」仍可重练。历史记录保留每次判分。

`GET /api/exam/history/choice` 和 `GET /api/exam/history/essay` 用 `day` 和 `through` 指定起止日期，格式为 `YYYY-MM-DD`，包含首尾两天。只传 `day` 查询单日，两者都省略查询全部日期。

行测可同时传入 `category` 和 `point` 精确选择题型和考点。翻页时沿用日期和考点参数。`totals.correct` 为范围内答对次数，`totals.questions` 为不同题目数，`totals.first_correct` 为时段内首次答对的题目数。请求第一页时，`topics` 返回所选日期内各考点的答错次数、涉及题数和待订正题数，`retry` 返回当前筛选范围内本组题目编号、来源和收藏状态。题干和选项沿用批量取题接口。历史查询由 `HistoryRepository.java` 处理，记录页与作答详情在 `web/history.js`。

## 隔日巩固

行测错题订正后，按北京时间从次日起进入「我的复习 → 隔日巩固」。比如周一答错后订正，周一再答对几次也都算同一天。周二起，在任意练习中再答对一次就完成巩固。若再次答错，该题回到错题本，重新订正后从次日起再练。系统沿用账号已有的答题记录。

入口随题库地区筛选，显示待巩固的总题数。每组最多 20 题，先练最早订正的题，同题跨卷只出一次。当天再次进入会优先继续本机同一地区的未完成题组。仅有今天订正的题时，入口会显示明日题数。

`GET /api/exam/catalog` 按考点返回待巩固数 `due` 和明日新增数 `tomorrow`。`GET /api/exam/consolidation?province=河南` 返回本组题目编号、来源和收藏状态，省份留空为全国。筛选逻辑在 `PracticeRepository.java`，训练入口和提示在 `web/choice-training.js`。

## 练习与复盘

行测题库的「自适应训练」按当前地区组卷，每组最多 20 题。初次练习会分散到不同题型。自适应训练和每日行测会穿插安排错题、隔日巩固、同考点新题、上次答对但超过 90 秒的题和其他新题，题量不足时用已答对的题补足。90 秒是练习提示，判分仍只看选项。

页面最多显示三个需要关注的考点，按（错题数 × 2 + 需提速题数）÷（已做题数 + 2）排序。点击考点可直接专项练习。自适应训练的答题卡从零开始，重答后按本轮最后一次作答显示结果。返回题库会更新推荐。首页的「今日行测」按北京时间统计当天做过的不同题目，范围为账号有权访问的全国已发布试卷。

首页先选科目，再选专项、试卷或“随机刷题”。随机模式可同时选多个地区和多个题型，两个条件同时生效。抽题数量使用常用数量下拉框或自定义 1 至 200 题，支持“只练未做题”，可用数量不足时按实际数量抽取。行测同题按题目 ID 去重，申论按相同题干与整套材料去重。行测先取得本轮题目编号、顺序及作答卡状态，需要阅读时每批最多获取 20 道题干、选项及材料，已读取的批次在当前练习中复用。申论按单题获取材料及草稿。末题和单题练习都可以直接返回当前科目首页。

答题记录默认按北京时间显示当天的提交时间、单题用时、总用时和平均用时，可以切换科目、日期或全部日期，逐次回看。行测按可见作答时间计，切到其他题、切到后台、等待题图或答题完成时暂停。申论可以手动暂停，切题时保存草稿、标注和计时，交卷后才显示参考作答。字数统计忽略空白字符，解析出的字数限制仅作提示，具体以原题为准。

申论支持选中文字高亮和撤销，按题保存。草稿自动同步到账号，未确认的内容暂存在当前浏览器。发生版本冲突时可选保留本机稿或使用云端稿。手机可切换材料和作答视图。

`/flux-exam/` 登录后先展示题库，默认河南，支持国考、全国专项及按地区选择。可按年份或关键词找卷，专项每组最多 50 题，按题目 ID 翻组。整卷保留来源顺序号，跳号表示题目未收录。支持共享材料、可放大图片、Markdown 表格和图片形式的公式。原始 LaTeX 和非单选题不作为已支持的题型。

`/flux-word/api/exam/` 复用已有 Nginx 代理、Java 服务和 FluxWord JWT。正式站点需要 HTTPS。已执行 020 的站点需执行 022、023、024 并同步升级 Python 页面和 Java 服务。`GET /api/exam/catalog` 统计可见题目的分类、知识点和个人进度。`GET /api/exam/practice` 按 `province`、`category`、`point`、`mode`、`after` 和 `limit` 返回对应题目，不包含答案和解析。图片请求须登录并匹配试卷、题号及摘要，解析图片还须有作答记录。

## 建表

已有站点先备份并确认已完成 FluxWord 的 019 及此前迁移。Navicat 选中包含 `public.fluxword_users` 的 PostgreSQL 数据库，分别执行完整的 UTF-8 脚本：

1. `deploy/sql/020_fluxexam_tables.sql`：建表、索引、进度视图和导入函数。脚本只新增或更新公考对象，不会重建用户表。
2. `deploy/sql/021_seed_fluxexam_henan.sql`：可选，导入一套原创练习，非官方试题。使用与 020 相同的数据库角色。函数默认不授权 PUBLIC。
3. `deploy/sql/022_fluxexam_national.sql`：必需，增加题图表和上游顺序号。独立应用角色还需要 `fluxexam_assets` 的 SELECT 权限。
4. `deploy/sql/023_fluxexam_essays.sql` 新增申论试卷、问题、草稿、历史作答和时间索引。独立应用角色需对申论表有 SELECT 权限，对草稿有 INSERT、UPDATE 权限，对历史作答有 INSERT 权限及对应序列的 USAGE 权限。
5. `deploy/sql/024_fluxexam_study_plans.sql` 新增个人计划表。独立应用角色需要对 `fluxexam_study_plans` 有 SELECT、INSERT、UPDATE 权限。

全新站点的完整顺序见 `PACKAGING.md`。如迁移角色与 Java 运行角色不同，给后者授予公考表和视图 SELECT、attempts 表 INSERT、favorites 表 INSERT/DELETE、attempts 的 id 序列 USAGE。当前判分和收藏使用行锁，还需对试卷、来源、关联表、题目表各有至少一列的 UPDATE 权限。不要把数据库凭据交给浏览器。

```sql
SELECT p.title, count(*) AS questions, count(DISTINCT q.category) AS categories
FROM public.fluxexam_papers p
JOIN public.fluxexam_paper_questions pq ON pq.paper_id=p.id
JOIN public.fluxexam_questions q ON q.id=pq.question_id
GROUP BY p.id;
```

样卷应显示 12 题、6 类。进度按账号和题目的最后一次判分计算，重答正确即可移出错题；历史尝试仍保留。首页专项、错题和收藏跨卷按题目 ID 去重，整卷练习保留原题号。共用的完全相同题目共享个人进度，不同账号独立。

## 导入其他卷

管理员准备一卷一个 UTF-8 JSON 文件。`kind` 可为 `original`、`mock`、`recalled`、`official`；回忆版不要标为官方题。`material` 可省略，同一段材料可在多个题目中复用。题号按数组顺序从 1 开始。

```json
{
  "key":"henan-demo-02","title":"河南数量关系练习","province":"河南",
  "year":2026,"level":"通用","examType":"省考","kind":"original","source":"自编",
  "questions":[
    {"category":"数量关系","point":"工程问题","stem":"两组每天分别整理 4 份和 6 份材料。合作整理 60 份需要几天？",
     "options":["4 天","5 天","6 天","7 天"],"answer":"C","explanation":"60 ÷ (4 + 6) = 6 天。"}
  ]
}
```

在管理员进程的环境变量 `FLUXEXAM_DATABASE_URL` 中配置指向上述库的 `postgresql://` 连接串（不是 JDBC 地址）。不要提交密钥或原始资料。将下例的 42 换成实际账号 ID。

```bash
python modules/fluxexam/scripts/import_fluxexam.py paper.json --owner 42
python modules/fluxexam/scripts/import_fluxexam.py paper.json --owner 42 --apply
python modules/fluxexam/scripts/import_fluxexam.py paper.json --share-note "原创，允许全部站内账号使用" --apply
```

第一行仅测试并回滚，序列可能跳号。第二行只对指定用户可见。第三行是另一种选择，向所有已登录账号开放；站点支持注册，并非仅好友可见。未核实共享权限的资料不要执行第三行。成功导入立即可练习，请先人工核对题面、选项、答案和解析。

每卷 1 至 500 题，不支持含图题、PDF 直传或申论评分。同一账号或共享范围内，重复导入相同 `key` 和内容不新增题目；修改内容需新 `key`。同卷重复题、非法答案或字段格式错误会整卷回滚。下架请把对应试卷 `published` 改为 `false`，不要直接删除或覆盖答题历史。

## 全国题库更新

使用 `ProfessorZhi/gwy-zhenti` 清单，供有使用权的账号私下学习。第三方参考作答未经逐题人工核验。不要将本地缓存放入 web、Git 或部署包。两科分别更新，管理员需在进程中设置 `FLUXEXAM_DATABASE_URL`。

### 申论

```bash
python modules/fluxexam/scripts/sync_shenlun.py
python modules/fluxexam/scripts/import_shenlun.py --username "你的流词用户名"
python modules/fluxexam/scripts/import_shenlun.py --username "你的流词用户名" --apply
```

先检查 `runtime/fluxexam-national/shenlun/current.json` 和 `review.json`，确认排除原因和题量后再导入。脚本按题号匹配参考作答，按考点和题干推断五类专项。支持离线复核 `python modules/fluxexam/scripts/sync_shenlun.py --offline`。导入命令默认在事务中试跑并回滚，加 `--apply` 才会提交。重复导入跳过已有卷，来源摘要变化或已下架会中止。导入其他账号前请确认资料使用权限。

可选点评在 Java 服务端配置 `FLUXEXAM_REVIEW_ENDPOINT`（完整 HTTPS chat/completions 地址）、`FLUXEXAM_REVIEW_MODEL` 和 `FLUXEXAM_REVIEW_KEY`。三项默认留空。确认使用后才发送题干、个人答卷和参考文字，不发送整套材料或配图，反馈只作练习参考。每个服务实例按账号间隔至少 30 秒，调用可能计费。答题、保存和参考答案不依赖此服务。

### 行测

```bash
python modules/fluxexam/scripts/sync_national.py
python modules/fluxexam/scripts/import_national.py --username "你的流词用户名"
python modules/fluxexam/scripts/import_national.py --username "你的流词用户名" --apply
```

第一步按版本拉取并校验新增、变动的试卷及 PNG/JPEG，检查 `runtime/fluxexam-national/INDEX.md`、`review.json`（未收录原因）、`changes.json`（有变动时生成）。缓存路径可通过 `FLUXEXAM_ARCHIVE` 覆盖。`--offline` 只从已有缓存重新生成候选，缺图会排除对应题位。正式提交前须检查清单、提前备份，按上文设置 `FLUXEXAM_DATABASE_URL`。第二步整批试导后回滚，第三步才提交。二次导入检查卷摘要并复用相同图片；同卷内容变动会停止，不覆盖人工下架或已做试卷。请比对报告后人工处理修订卷。

跨省按材料、题干、选项顺序去重，优先保留河南及国考版本的考点与解析。答案冲突的题进入复核清单。选项重排、材料不同的变体分开保留。所有旧河南题 ID 在对应新卷中都能找到时，才隐藏该账号的旧文字版，保留历史。配图存入 PostgreSQL，数据库备份同步包含图像。增量导入先比对目标账号已发布试卷的内容摘要，相同卷仅传卷号、题号和校验信息，新增或有改动的卷由数据库校验全文。

### 两科周检

Windows 任务计划程序可每周依次执行 `python modules/fluxexam/scripts/sync_national.py` 和 `python modules/fluxexam/scripts/sync_shenlun.py`。Linux 模板为 `deploy/fluxexam-sync.service` 和 `deploy/fluxexam-sync.timer`，默认周一北京时间 04:10 起五分钟内。确认 `/opt/dlt` 及虚拟环境可访问，复制单元到 `/etc/systemd/system/` 后执行 `systemctl daemon-reload`、`systemctl enable --now fluxexam-sync.timer`。用 `journalctl -u fluxexam-sync.service` 查看结果。该模板不读取数据库配置、不自动发布。管理员审核和导入时应将 `FLUXEXAM_ARCHIVE` 指向同一 `/var/lib/fluxexam-sync`，不要同时运行同步和导入。

## 旧版河南文字题库（仅兼容）

已经升级全国版的账号不要再执行本节旧导入。以下仅针对单独维护河南纯文字版的旧站点。

资料源为 GitHub `ProfessorZhi/gwy-zhenti`，非官方、仅学习研究，题目和第三方解析未获全站共享授权。脚本不登录第三方平台、不抓取付费接口、不调用 AI。部署包只含工具和合成测试，不含下载的试卷、个人账号或密码。

1. 在 DLT 项目目录运行 `python modules/fluxexam/scripts/sync_henan.py`。固定本次上游提交，按清单 SHA-256 下载新增或改动的河南 Markdown，原始图片不下载。推荐每周检查一次；也可在本机任务计划程序里将此命令设为每周运行，设置项目根目录为起始目录。只安排同步，勿自动提交入库。需要网络和持久化的 `runtime/fluxexam-henan/`；不要在会被替换的容器临时目录里运行。
2. 打开 `runtime/fluxexam-henan/INDEX.md` 查看原文和候选，`changes.json` 记录上一次有变化时的新增、修订、移除，`current.json` 含当前版本、保留题的上游顺序号和排除原因。`history/` 保留按提交区分的清单。下载失败或题号异常时检查命令退出码，修复后重跑，不能把上次清单当成本次结果。
3. 仅限有权使用的私人练习。备份目标库，在管理员终端设置 `FLUXEXAM_DATABASE_URL` 指向已完成 020 的 PostgreSQL（需要已有账号）。先预检，核对候选后明确提交：

```bash
python modules/fluxexam/scripts/import_henan.py --username "你的流词用户名" --year 2026
python modules/fluxexam/scripts/import_henan.py --username "你的流词用户名" --year 2026 --apply
```

省略 `--year 2026` 处理全部年份，含选调生。默认不提交，序列可能跳号。导入前再次核对原文和转换结果，按使用者、上游路径生成稳定卷号。相同卷跳过，内容冲突或卷已下架会整批回滚。先用 `--year` 隔离不受影响的年份；比对原文后再决定是否用新版本号替换旧卷。移除上游文件不会删除本地记录。刷新网页后在“整卷练习”里选年份。

目前导入仅保留含完整四选项、单一参考答案、解析的行测文字题，卷内题号重新连续编号。机器检查不保证答案正确，老题可能涉及过时的知识。申论保留 Markdown；图片、复杂表格等暂不进入练习。共享内容请另用上方原创或授权流程。

## 本地联调

仅在独立测试库执行迁移。将 Java 服务指向该库，并绑定 `127.0.0.1:18087`；运行 `python modules/fluxexam/scripts/preview_fluxexam.py` 后访问 `http://127.0.0.1:8037/flux-exam/`。本地代理仅用于开发，不会启动预测、推送或采集任务。`node modules/fluxexam/tests/browser_fluxexam.cjs` 会在这套预览上注册临时测试账号，需要 Playwright 和 Edge。SQL 回归测试使用 `DLT_TEST_DATABASE_URL`，运行 `python -m unittest modules.fluxexam.tests.test_fluxexam`。
