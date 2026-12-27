# 发布与部署

当前完整交付文件始终是 `dist/dlt-server.zip` 和 `dist/dlt-server.tar.gz`。两者内容一致，包含 Python 服务、FluxWord Java 源码与网页、SQL、部署说明和逐文件校验清单，不包含真实 `.env`、恢复归档、运行数据或密钥。

## 模块目录升级

从旧布局升级时请使用新目录完整解压，按下文迁入配置和数据卷，使用包内的 Compose 文件重建两个服务。Java 构建入口为 `server/learning/pom.xml`，Docker 构建上下文为项目根目录。模块目录调整本身无需数据库变更。

已安装知岸周检服务的服务器需要用包内 `deploy/fluxexam-sync.service` 更新 systemd 单元后执行 `sudo systemctl daemon-reload`。Windows 计划任务的两条脚本路径改为 `modules/fluxexam/scripts/sync_national.py`、`modules/fluxexam/scripts/sync_shenlun.py`。流词同步命令使用 `python modules/fluxword/scripts/sync_fluxword.py --source <流词项目目录> --frontend-only`。

## 已有服务器升级

升级前备份 **FluxWord 所在库**。已完成 020 的站点先补齐 `deploy/sql/022_fluxexam_national.sql`，再执行 `deploy/sql/023_fluxexam_essays.sql`。已完成 023 的站点执行 `deploy/sql/024_fluxexam_study_plans.sql`，继续执行 025_fluxexam_public.sql、026_fluxexam_accounts.sql、027_fluxexam_operations.sql、028_fluxexam_training.sql 后再同时更新 Python 和 Java 服务，沿用 `/flux-word/api/` 代理。登录 `/flux-exam/` 验证考试倒计时、行测与申论每日计划、草稿和答题记录。不要在已有库重跑 002。第三方试卷、配图和账号不随包分发。详细步骤见 [知岸题库](modules/fluxexam/docs/fluxexam.md)。

1. 停止旧应用任务，保存现有 `.env`、`runtime/admin_token`、FluxWord 数据卷及 `jwt.key`。在旧数据卷没有迁移核对前不要删除它。
2. 将完整包解压到一个新目录。不要覆盖叠加旧源码目录，避免旧策略文件残留。迁入真实 `.env` 和密钥；保留原容器命名卷。
3. 在目标 PostgreSQL 按顺序执行 `deploy/sql/006_postgres_cutover.sql`、`007_gold_history_ingestion.sql`、`008_fluxword_learning_details.sql`、`009_seed_fluxword_details.sql`、`010_fluxword_example_translations.sql` 、`011_seed_fluxword_translations.sql`、`012_fluxword_morphology.sql`、`013_seed_fluxword_morphology.sql`、`014_fluxword_spelling_shortcut.sql`、`015_fluxword_practice_events.sql` 、`016_seed_fluxword_additional_details.sql` 、`017_fluxword_custom_shortcuts.sql` 、`018_fluxword_learning_tools.sql` 和 `019_fluxword_independent_review.sql`。若黄金使用独立数据库，007 在黄金库执行，008–019 在 FluxWord 库执行。均可重复执行；当前配置数据库已执行 008–019，其他部署目标仍需核对。当前四本词书已导入，不需重放 004、005。
4. 完成 019 后执行 020、可选的 021 样题、022、023、024、025、026、027、028。配置下面的数据库变量。使用从部署服务器可达的地址；本机 SSH 隧道的 `127.0.0.1:15432` 只适用于本机运行，不能用于 Docker 容器。密码含特殊字符时正确编码 PostgreSQL URL；JDBC 密码单独配置。

```dotenv
DLT_DATABASE_URL=postgresql://USER:PASSWORD@DATABASE_HOST:5432/susoul
GOLD_DATABASE_URL=postgresql://USER:PASSWORD@DATABASE_HOST:5432/susoul
FLUXWORD_DATABASE_URL=jdbc:postgresql://DATABASE_HOST:5432/susoul?reWriteBatchedInserts=true
FLUXWORD_DATABASE_USER=susoul
FLUXWORD_DATABASE_PASSWORD=YOUR_PASSWORD
PREDICTION_POLICY=ai_seeded
GOLD_HISTORY_ENABLED=true
GOLD_HISTORY_INTERVAL_MINUTES=60
GOLD_HISTORY_RETRY_MINUTES=15
```

5. 在新目录验证并重建：

```bash
python -m pip install -r requirements.txt
python scripts/verify_postgres_cutover.py
python main.py doctor --deployment
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

`doctor` 读取数据库，检查模型与推送配置，不调用模型或发送通知。正常服务启动会按既有规则尝试发送启动状态/有效缓存，并独立启动黄金日线自动采集。只读验收使用 `python main.py serve --no-scheduler --admin-port 0`；只启用黄金采集使用 `python main.py serve --gold-history-only --admin-port 0`。手动补数用 `python main.py gold-update`，不调用 AI 或通知，规则见 `modules/gold/docs/gold-history-ingestion.md`。不要为了验收执行 `predict` 或 `ai-check`，它们可能产生真实费用。

6. 在 Nginx 的 `http` 段引入一次 `deploy/nginx-fluxexam.http.conf` 定义限流区域，再将 `deploy/nginx-unified.locations.conf` 合并到原 HTTPS server。独立知岸域名在对应 HTTPS server 引入 `deploy/nginx-fluxexam.locations.conf`，两处共用限流区域。独立域名需在 `APP_CORS_ORIGINS` 中以英文逗号追加 HTTPS 来源，并重建学习服务容器。执行 `nginx -t` 通过后重载。保持原证书与域名；Python 页面端口使用实际 `DLT_PORT`，`/flux-word/api/` 代理至本机 8081。管理端口 8010 仅允许 SSH 本地转发，不配置公网代理。
7. 检查 `/api/health`、`/api/history?page=1&page_size=10`、`/api/journal`、`/api/gold/history`，并用现有账号登录 FluxWord 检查词书与跨客户端进度。没有已保存预测时 `/api/prediction` 返回 503 `prediction_pending` 是预期行为，不触发生成。

远程应用当前未部署；这里给出经过本地验证的完整交付源码包。若远程旧 FluxWord 数据卷存在账号，必须先取得并迁移原账号/个人进度，保留原密码哈希与 JWT 密钥，再切换；迁移前后的账号与进度数量应实时查询核对，不使用旧交付报告中的历史数量作为当前状态。

## 全新空数据库

按 001、002、003、006、007、008、010、012、014、015、017、018、019、020、022、023、024、025、026、027、028 顺序执行建表 SQL，再执行 004、005、009、011、013、016 数据 SQL，公开原创试练时依次执行 021 和 029。001/002/003 只用于首次建表；006–028 可重复执行。生产应用不会自动建表或回退到 JSON/SQLite/H2。词库许可见 `modules/fluxword/docs/THIRD-PARTY-LICENSES.md`。

## 重新打包

```bash
python scripts/build_server_release.py
```

脚本先验证源码清单、FluxWord 文件摘要和归档内容，再覆盖固定名称。版本日期与功能记录位于包内 `RELEASE-INFO.json` 和 `dist/LATEST-RELEASE.json`，摘要位于 `dist/SHA256SUMS`。不要改为日期或版本后缀的包名。

## 学习工具、语音与运行维护

升级前用 `python scripts/postgres_backup.py` 备份；恢复验证、03:20 定时备份模板、可选 AI 语音的环境变量和额度、版本摘要核对见 `modules/fluxword/docs/fluxword-reliability.md`。AI 语音默认关闭；远程应用与备份定时器需部署启用。FluxWord 新客户端依赖 019 和配套新后端，应一起升级。

已有 018 的部署只需备份后执行 `019_fluxword_independent_review.sql`，或使用 `python modules/fluxword/scripts/apply_fluxword_independent_review.py` 执行并核对旧表校验。019 只从真实分类事件初始化独立计划；旧混合进度保留。
