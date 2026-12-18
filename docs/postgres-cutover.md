# PostgreSQL 切换与清理

2026-12-03：应用业务读写已改为 PostgreSQL。DLT 使用 `dlt_` 表，FluxWord 使用 `fluxword_` 表，黄金使用 `gold_` 表。缺少连接或数据库不可用时拒绝业务操作，不创建文件数据库。

已有数据库需要执行 `deploy/sql/006_postgres_cutover.sql` 和 `deploy/sql/007_gold_history_ingestion.sql`。首次安装按 001、002、003、006、007 建表，004、005 导入当前公共数据及已审计 DLT 历史。首次建表 SQL 不应在已有表上重复执行；006/007 可以重复执行。黄金日线自动采集见 `modules/gold/docs/gold-history-ingestion.md`。

DLT 使用有界连接池、参数化 SQL、会话操作锁和短事务领取次数。领取在 AI 调用之前提交；失败、配置变化、重启不退还次数。完成回写必须匹配 UUID。通知渠道独立保存次数和发送状态。预测、核对、复盘表保留数据库不可变约束。

FluxWord 账号使用 `fluxword_users`，密码哈希保持 BCrypt，JWT 文件密钥保留。学习同步继续兼容 `/api/learning/sync`，共享词典与个人释义分开，同时间戳由服务器优先，旧客户端可同步。词书接口为 `/api/books`、`/api/books/{id}/words` 和 `/api/books/{id}/subscribe`，均要求账号登录。词书分页最高 200 词，订阅不批量复制个人进度，点击加入学习后由客户端导入。网页不再内置 50 个示例单词。浏览器原有本地离线缓存仍会在该账号下同步，不能替用户清空浏览器记录。

未提供且未发现原 FluxWord H2 数据卷或账号备份；目标库账号与个人学习记录当前均为 0。因此没有可声称“已迁移”的个人账号。不要删除远程 FluxWord 数据卷：它可能保存尚未接入的个人数据及 JWT 密钥。发现旧 H2 文件时清理工具会停止，不会直接丢弃账号。

旧混合选号、证据门控及历史研究运行代码已退役，当前只保留 AI 先验十注生成和它所需的公共统计函数。真实研究结果及额度账本在 `outputs` 中保留。旧代码和业务文件的恢复副本在项目外 `../DLT-recovery/`，不进入部署包。

验证命令：

```powershell
python scripts/check_postgres.py
python scripts/check_postgres.py --java --maven C:/Users/susou/tools/apache-maven-3.9.16/bin/mvn.cmd
node --test modules/dlt/tests/test_frontend.js modules/gold/tests/test_frontend.js modules/gold/tests/test_gold_history_frontend.js
python scripts/verify_postgres_cutover.py
```

数据库写入测试只在 `dlt_test_*` 临时 schema 中执行，结束删除临时 schema，不修改正式次数或推送状态。测试不调用真实 AI，也不向通知渠道发送消息。`DLT_TEST_DATABASE_URL` 可显式指定测试 PostgreSQL。

已授权的旧业务文件清理使用 `python scripts/verify_postgres_cutover.py --cleanup-legacy`：核对原开奖、账本 body/checksum、AI 次数、通知发送状态与词库释义顺序；生成项目外 ZIP 恢复归档并逐文件核对 SHA256，再删除原文件。只清理业务存储及其原始导入快照，保留配置清单、SQL、审计报告、密钥、日志和研究导出。

本地数据库连接通过 SSH 隧道。部署容器必须另外配置从服务器可达的 PostgreSQL 地址；不能照搬本机 `127.0.0.1:15432`。本次交付不代表已经更新远程应用容器。
