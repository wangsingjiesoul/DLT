# DLT · FluxWord · 黄金 · 知岸

[知岸免费公开版实施进度](modules/fluxexam/docs/public-progress.md)

## 项目目录结构

```text
DLT/
├── modules/                 # 业务模块
│   ├── home/                # 首页与个人仪表盘
│   ├── dlt/                 # 大乐透
│   ├── gold/                # 黄金行情
│   ├── fluxword/            # 流词
│   └── fluxexam/            # 知岸，含试练、模考、学习报告、个人中心与运营管理
│
├── server/                  # 公共服务
│   ├── learning/            # Java 统一构建
│   ├── web/                 # 公共网页资源
│   ├── config.py            # 配置管理
│   ├── database.py          # 数据库连接池
│   ├── notifications.py     # 公共通知
│   ├── doctor.py            # 系统体检
│   ├── site.py              # 路由管理
│   └── web.py               # HTTP 服务
│
├── deploy/                  # 部署与数据库迁移
├── scripts/                 # 全站维护工具
├── tests/                   # 跨模块测试
├── docs/                    # 系统级文档
├── runtime/                 # 运行数据
├── outputs/                 # 研究结果
├── dist/                    # 发布包
└── main.py                  # 统一启动入口
```

## 按功能找代码

| 功能 | 开发目录 | 网页入口 |
| --- | --- | --- |
| 首页、今日概览与备考计划快捷入口 | [modules/home](modules/home/) | `/` |
| 大乐透预测、留档和通知 | [modules/dlt](modules/dlt/) | `/dlt/` |
| 黄金行情、日线和推送 | [modules/gold](modules/gold/) | `/gold/` |
| 流词账号、词书和复习 | [modules/fluxword](modules/fluxword/) | `/flux-word/` |
| 知岸公开试练、运营管理、个人中心、行测与申论、备考路线、每日挑战、限时模考、学习报告、本机续练、订正与间隔巩固 | [modules/fluxexam](modules/fluxexam/) | `/flux-exam/` |

知岸的[模考与每日挑战](modules/fluxexam/web/mock/)由[模考服务](modules/fluxexam/backend/src/main/java/com/fluxword/exam/mock/)计时和交卷。刷新后可[核对待保存操作](modules/fluxexam/web/mock/recovery.js)，两个入口各显示最近 20 场记录。[备考路线与学习报告](modules/fluxexam/web/dashboard/)分别由[路线设置](modules/fluxexam/backend/src/main/java/com/fluxword/exam/StudyRouteController.java)和[学习统计](modules/fluxexam/backend/src/main/java/com/fluxword/exam/statistics/)提供个人数据。

知岸新增 [公开首页样式](modules/fluxexam/web/landing/) 和 [账号与游客交互](modules/fluxexam/web/account/)，后端 [题库](modules/fluxexam/backend/src/main/java/com/fluxword/exam/catalog/) 管理试练接口。[运营页面](modules/fluxexam/web/admin/) 对应后端 [发布](modules/fluxexam/backend/src/main/java/com/fluxword/exam/admin/)、[反馈](modules/fluxexam/backend/src/main/java/com/fluxword/exam/feedback/) 与 [申论预算](modules/fluxexam/backend/src/main/java/com/fluxword/exam/essay/)。

每个模块按需设置 `backend/`、`web/`、`scripts/`、`tests/`、`docs/`。站点入口是 `main.py`，共用服务在 [server](server/)，全站数据库迁移按编号放在 [deploy/sql](deploy/sql/)。

## 功能与运行

四个模块的业务状态统一保存到 PostgreSQL，部署入口见 [PACKAGING.md](PACKAGING.md)，切换和清理记录见 [docs/postgres-cutover.md](docs/postgres-cutover.md)。

- DLT：2,956 期开奖已导入，AI 提供十组参考先验，系统生成十注互异前区组合。十注全追加模拟预算 30 元。留档不可覆盖，逐注复盘只追加修订。
- FluxWord：7,731 个共享词条，四本词书（高中 3,743 / 四级 4,544 / 六级 3,991 / 考研 5,047），账号、词书订阅和个人学习进度均使用 `fluxword_` 表；网页可选词书加入学习。
- 黄金：PostgreSQL 日线 OHLC、K 线/收盘线切换、放大、缩放和平移；正式服务自动补数，每小时复查、失败十五分钟重试，规则见 [采集说明](modules/gold/docs/gold-history-ingestion.md)；小时推送状态存入 `gold_` 表。

- [知岸 · FluxExam](modules/fluxexam/docs/fluxexam.md) 支持全国行测与申论，默认河南。可按地区、题型随机抽题，查看答题用时，保存[申论草稿和材料标注](modules/fluxexam/web/essay-drafts.js)。在「我的草稿」找回本机稿或重试待确认的交卷，版本冲突时可对照云端原文。复用流词账号及 `fluxexam_` 表。

网页路由为 `/`、`/dlt/`、`/flux-word/`、`/gold/`、`/flux-exam/`。流词与知岸 API 由 Nginx 转发到同一个 Java 服务。

首页「今日概览」展示最近开奖及首版留档核对状态、Au99.99 最近交易日收盘价和较前收涨跌幅。登录学习账号后还能查看流词当日目标、释义与拼写待练量、知岸行测进度和错题数。切回首页标签页时自动更新两张学习卡片，跨过北京时间零点后刷新全部概览。统计以已同步记录为准。

知岸支持考试倒计时、行测与申论每日计划。在个人中心选择「备考路线」可按每天可用时间和全国可练题量预览目标，应用后可直接开始今日练习。点击计划进度可以继续练习，展开「近 7 天」可按天或整周复盘。「答题记录」支持单日、近 7 天、近 30 天和全部日期。行测有重复作答时，可对照时段内首次正确率与全部作答正确率。在「错题分布」选中考点后，点「重练错题」即可针对性练习。已完成 023 的站点需在学习库执行 `deploy/sql/024_fluxexam_study_plans.sql`，继续执行 `025_fluxexam_public.sql`、`026_fluxexam_accounts.sql`、`027_fluxexam_operations.sql` 和 `028_fluxexam_training.sql` 后更新两个服务。

首页知岸卡片中带下划线的行测、申论进度可直达当天练习。行测优先核对[本机每日行测](modules/fluxexam/web/round-storage.js)中当天待确认的提交，达标后仍可核对。继续练习时会跳过当天已在其他练习中做过的题目。申论优先核对待确认的交卷，再按[本机草稿](modules/fluxexam/web/essay-storage.js)、云端草稿的顺序继续写当天未提交的题。

开启申论目标后，提交单题即可查看今日进度，点「继续今日申论」可接着写下一题。参考答案加载失败时可单独重试。系统会重新核对目标和草稿，同一天重写同一道题只计一次。

完成一组每日行测、自适应训练、随机刷题或隔日巩固后，可在解析下方查看本轮成绩和用时。今日行测目标尚未完成时，点「继续今日计划」即可接着练。也可点「重练本轮错题」按原题序订正，未完成的订正可从「本机续练」继续。记录页的错题重练也支持本轮订正。详见[知岸练习与复盘](modules/fluxexam/docs/fluxexam.md#本轮错题订正)。

行测错题订正后，从次日起可在「我的复习」中做[隔日巩固](modules/fluxexam/docs/fluxexam.md#隔日巩固)。随机刷题、自适应训练、隔日巩固和每日行测支持[本机续练](modules/fluxexam/docs/fluxexam.md#行测答题卡与本机续练)。答题卡可按未答、待确认、错误和正确四种状态跳转。在同一浏览器登录原账号后，从行测题库选择未完成的练习即可接着做。整卷、专项、错题本、收藏及答题记录重练中的单题提交如遇断网，也可在「本机续练」中按原卷题号核对。换设备仍可在答题记录中查看已提交的作答。

FluxWord 卡片和拼写答案支持浏览器朗读，可选美式/英式，已有例句可单独朗读；无需 OSS 或语音密钥，详见 [发音说明](modules/fluxword/docs/fluxword-pronunciation.md)。

配置 `DLT_DATABASE_URL` 和 `FLUXWORD_DATABASE_*` 后运行：

```bash
python -m pip install -r requirements.txt
python main.py doctor
python main.py serve --no-scheduler --admin-port 0
```

正式服务使用 Docker Compose。缺少数据库配置时会明确失败，不读取旧业务 JSON 或创建 SQLite/H2。网页 GET/HEAD 只读；付费生成只从调度、CLI 或鉴权管理页触发，每基准期最多三次，重试冷却十分钟。测试只使用假 AI 和假推送。

旧混合选号、证据门控、研究任务及增量更新包入口已经退役；原研究结果和额度记录保留在 `outputs`，恢复副本在项目外。密钥文件、配置 JSON、依赖/来源清单与审计报告不属于旧业务存储。

模块边界与发布清单见 [系统架构](docs/architecture.md)。在配置好测试库后可一次运行 Python、Node 和 Java 检查，详见下方命令。

```bash
python scripts/check_postgres.py --all
python scripts/verify_postgres_cutover.py
python scripts/build_server_release.py
```

当前可访问项目未发现原 FluxWord H2 用户库，目标用户数为 0；不能据此宣称远程账号已迁移。原远程数据卷与 JWT 密钥需要保留。当前包是本地完成的交付，远程应用尚未部署。

历史统计和 AI 不保证中奖，评分与采样权重不代表真实开奖概率。

FluxWord 界面、词书预览与学习偏好说明见 [modules/fluxword/docs/fluxword-ui.md](modules/fluxword/docs/fluxword-ui.md)。
