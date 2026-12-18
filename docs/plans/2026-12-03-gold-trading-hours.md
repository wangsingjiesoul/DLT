# 国内金价交易时段推送 Implementation Plan

> 按 writing-plans 技能记录；在当前工作区直接完成授权修改，保留已有未提交工作。

**Goal:** 只在上海黄金交易所 Au99.99 交易时段、有本场新鲜报价时推送国内金价。

**Architecture:** 在小时任务访问来源前检查北京时间交易日和日/夜盘，领取状态继续用原 SQLite 表保存。获取后再次检查是否收盘，要求国内报价时间属于本场、距当前不超过十分钟、未标记陈旧且未推送过；网页继续返回两个市场。通知单独使用公开来源，不消耗可选国际 API。

**Tech Stack:** Python 标准库 datetime / sqlite3 / unittest；原 PushPlus 微信通知；固定名称源码发布包。

## Task 1: 交易日及跨日夜盘

- 新增 `dlt/gold_calendar.py`，实现 `domestic_session_start(now)`。
- 日盘 09:00–15:30 连续交易；夜盘 20:00–次日 02:30，周五正常夜盘延续到周六。19:50 集合竞价不作为可推送的连续交易时段。
- 纳入上金所 2026 全年休市安排，节前最后一个交易日不开放夜盘；调休工作周末不开盘。其他年份先排除周末及固定法定休市日，再依靠本场报价新鲜度保护；年度公告发布后应维护休市表。
- 在 `tests/test_gold.py` 覆盖开收盘边界、午间、周五/周六/周一、节前和节后、UTC 与北京时间。

## Task 2: 小时任务与国内通知

- 修改 `dlt/gold.py`：休市小时记录 `skipped_market_closed`；无国内新鲜报价记录 `skipped_no_fresh_quote`，相同时间戳记录 `skipped_unchanged_quote`；均不发送微信。发送前原子领取报价时间，保留失败和重启去重语义。
- 修改 `main.py`：通知使用公开客户端，网页仍按 GOLD_SOURCE 选择国际源。
- 测试闭市不请求来源、不发送；过期、未来、本场以前、无国内报价均跳过；慢请求跨过收盘跳过；发送、并发领取、重启、错误隔离继续有效。

## Task 3: 文档与交付

- 同步 `GOLD-UPDATE.md`、`PACKAGING.md`、`README.md`、`.env.example` 和发布元数据，说明通知国内口径及年度日历维护。
- 运行 `python -m unittest tests.test_gold tests.test_main tests.test_site tests.test_release_package` 和 Node 前端测试。
- 运行 `python scripts/build_server_release.py` 覆盖 `dist/dlt-server.zip`、`dist/dlt-server.tar.gz`，验证归档与本次源码一致，不触发真实微信和生产部署。

## 核实来源（2026-12-03）

- 上金所《2026年度部分节假日休市安排的公告》：https://www.sge.com.cn/jjsnotice/10007108
- 上金所《关于延长交易时间的通知》（2019-05-28，2019-06-10 起实施）：https://www.sge.com.cn/jjsnotice/5145453
- 上金所《关于增加周五夜间交易时段的公告》：https://www.sge.com.cn/jjsnotice/505229
- 上金所《Au99.99详情》：https://www.sge.com.cn/cpfw/Au9999

以上交易时段不等于行情来源保证及时更新；年度日历之外的临时停盘由本场报价时间检查兜底。

## 完成验证

- 国内交易日历、通知过滤与主程序、HTTP 站点、固定发布包共 53 项 Python 测试通过，其中金价测试 29 项；21 项 Node 前端测试通过。
- 全程使用模拟来源及通知器，没有请求真实金价接口、发送真实微信或部署生产服务器。
- 使用固定名称发布脚本重新生成并校验 ZIP / TAR.GZ，包含最新交易日历、通知逻辑及原有 FluxWord 背词资源。
