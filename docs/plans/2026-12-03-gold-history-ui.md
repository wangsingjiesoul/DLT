# Gold History and Chart Implementation Plan

**Goal:** 为 `/gold/` 增加 Au99.99 日线查询、分页表格和整个筛选区间的收盘折线图。

**Architecture:** 继续使用 Python HTTP 服务与原生 JS。读取既有 `public.gold_daily_prices`，通过服务端 `GOLD_DATABASE_URL` 配置；无配置时历史接口明确返回 503，实时行情独立运行。分页和时间序列拆分，避免翻页改变图表口径。

**Tech Stack:** PostgreSQL、psycopg 3、Python unittest、原生 SVG、Node test runner。

## 实施与验证

1. 新增 `dlt/gold_history.py`：严格验证日期、页码、页容量与排序；参数化查询，固定品种、只读事务、连接/语句超时和并发上限。价格输出十进制字符串，缺失成交字段保持 null。
2. 在 `dlt/web.py` 增加 `GET /api/gold/history` 和 `GET /api/gold/history/series`，接入 `main.py`、Compose 和 `.env.example`。HEAD 不查询数据库，错误不返回连接信息。
3. 在 `web/gold.html`、独立 `web/gold-history.js`、`web/styles.css` 增加日期筛选、快捷区间、SVG 曲线、区间指标及分页表格。曲线按完整筛选区间升序绘制；表格默认倒序每页 20 条。处理加载、空记录、失败、快速切换和移动端。
4. 增加 Python HTTP/参数验证测试、JS 交互测试；在临时 PostgreSQL 用实际导出的历史数据验证分页、筛选、排序、精度和只读事务；浏览器验证桌面及手机布局。
5. 补充接口与配置说明，更新发布白名单并执行定向测试及现有回归。使用 `python scripts/build_server_release.py` 覆盖固定部署包，核验包中新增文件。

## 查询约定

- 日期参数 `start_date/end_date` 均含边界；不传为全部可用数据。
- 分页参数 `page>=1`、`page_size=1..100`、`order=asc|desc`；超过末页返回空 items，不伪造数据。
- 折线图最多 10,000 个交易日；超过时明确要求缩小日期范围，不截断或插值。
- 公共 API 不暴露数据库地址、原始 payload 或凭证。不创建表、不自动采集或导入、不改真实 `.env`。
- 数据来自已有导入；缺少数据时呈现真实空状态。部署后需在服务端配置数据库连接才能查询。

## 验证记录

- 临时 PostgreSQL 16.14 导入实际 2399 条历史数据；SELECT-only 账号通过分页、首末日期、含边界筛选、升降序、超出末页、NULL 和精度检查。
- 实际浏览器通过全区间 2399 点、翻页曲线保持、末页 19 条、单日、空区间；控制台无错误。
- 390px 与 320px 布局无整页横向溢出，680px 表格在独立容器内横向滚动。
- 未连接生产数据库、未改真实 `.env`、未部署线上、未调用 AI 或发送通知。
