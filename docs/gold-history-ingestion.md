# 黄金日线自动更新

正式服务 `python main.py serve` 自动启用黄金日线采集，与 AI、开奖调度、实时金价及微信开关独立。启动会检查补数是否到期；成功后每 60 分钟复查，失败后 15 分钟重试。重启保留数据库中的下次执行时间，避免密集重复请求。

首次升级在黄金数据库执行 `deploy/sql/007_gold_history_ingestion.sql`，创建 `gold_history_ingestion_state`。此表与 `gold_daily_prices` 必须位于同一个数据库，采集账号需要行情表 SELECT/INSERT/UPDATE、采集状态表 SELECT/INSERT/UPDATE，以及临时表权限。程序不会自动建表。

```dotenv
GOLD_HISTORY_ENABLED=true
GOLD_HISTORY_INTERVAL_MINUTES=60
GOLD_HISTORY_RETRY_MINUTES=15
```

使用 `GOLD_DATABASE_URL`，留空则使用 `DLT_DATABASE_URL`。默认启用，有效采集间隔为 5–1440 分钟，失败重试为 1–1440 分钟。关闭采集设 `GOLD_HISTORY_ENABLED=false`；历史只读 API 继续工作。

来源固定为上金所 `https://www.sge.com.cn/graph/Dailyhq`，POST `instid=Au99.99`，数组字段按日期、开、收、低、高映射。日期由来源给出，不以抓取自然日归档；北京时间 16:30 前延后处理当日日线，未来日期、非正数、超出精度及矛盾的 OHLC 拒绝写入。休市不造空记录，来源没有的成交量/金额保持 NULL，已有值保留。当前接口存在少量异常旧行，拒绝数量保存在采集状态中。

每次读取来源可用历史，补齐中间缺口并更新合法修订，相同内容不触发 UPDATE。五分钟租约跨进程排他领取，HTTP 请求在数据库事务外执行。只有有效租约持有者才能提交；行情和成功状态在同一事务保存，失败整批回滚。数据库不可用时日志只记录异常类型，恢复后继续检查，不创建业务 JSON/SQLite 文件。

手动补数（不调用 AI、不发送通知）：

```bash
python main.py gold-update
```

只启用黄金历史自动采集的本地验收：

```bash
python main.py serve --host 127.0.0.1 --port 18646 --gold-history-only --admin-port 0
```

此模式不启动 DLT 自动生成或小时推送。`--no-scheduler` 则关闭全部调度，仅提供只读页面，两参数不能同时使用。

`/api/health` 返回 `gold_history_auto_update`、`gold_history_scheduler_alive` 和 `gold_history_collection`。数据库状态表记录最近尝试、成功、最新交易日、新增/修订/拒绝数量及下次执行时间。网页 GET/HEAD 不触发采集或付费生成。

已有服务器需部署新包并重建服务才会启用。当前本地采集专用预览进程运行期间持续检查；关闭本机或进程后停止，远程容器尚未更新。
