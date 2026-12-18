# 黄金日线持续采集 Implementation Plan

**Goal:** 正式服务启动自动补数，之后每小时检查上金所 Au99.99 已收盘日线，失败十五分钟重试，写入现有 PostgreSQL 表。

**Architecture:** 独立采集线程，不依赖 AI、通知或实时金价开关；抓取交易所 Dailyhq，直接按 Decimal 校验开收低高、交易日期和价格范围。同日 16:30 前不收当日日线，休市不补空数据。每次复核来源全部可用历史，补齐中间缺口并修正合法变更。PostgreSQL 短事务领取五分钟租约，网络请求在事务外；持有有效租约才能原子写入行情和采集结果。相同内容不更新行，旧响应不覆盖新结果。

**Tech Stack:** Python urllib / Decimal / psycopg，已有 gold_daily_prices，新增 gold_history_ingestion_state。

1. 新建 `deploy/sql/007_gold_history_ingestion.sql` 保存租约、下次执行时间、成功/失败状态、拒绝行数和新增/修订数量；不保存业务 JSON 文件。
2. 新建 `dlt/gold_ingestion.py`：来源请求、严格解析、幂等仓储、领取/回写、可停止后台线程。参数化 SQL，不向日志输出数据库地址或异常原文。
3. 在 `main.py` 接入正式服务、只启动采集器的本地模式、手动 `gold-update` 和 `doctor`/健康状态。配置进入 `.env.example` 和 Compose。
4. 新建 `tests/test_gold_ingestion.py`，覆盖精度与字段顺序、未收盘/未来/损坏数据、网络错误、去重补缺和修订、失败重试、租约并发/过期、重启调度及只读启动边界。集成测试仅用独立 schema。
5. 应用增量 SQL，真实采集两次核对新增/修订/去重和原始行数；不调用 AI 或推送。启动本地采集专用模式验证自动任务确实运行。
6. 更新文档和发布白名单，执行相关测试及包校验，覆盖固定 ZIP/TAR.GZ。远程容器仍需用户部署新包。
