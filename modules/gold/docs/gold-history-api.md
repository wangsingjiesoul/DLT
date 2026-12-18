# 历史金价查询、日 K 与收盘线

`/gold/` 保留国际/国内现货报价，提供 Au99.99 日线查询。默认近 90 个自然日，可切换近 30 天、365 天、全部或自定义起止日期。图表默认日 K，可切换收盘线；默认显示完整查询区间，可缩放查看其中一段，表格按查询日期分页。休市不补点，成交字段缺失显示 `—`。本次日 K 及图表放大、缩放改动已在本地验证，尚未部署。

## 配置与部署

数据读取已经建立并导入的 `public.gold_daily_prices`，不自动建表。正式服务已接入独立的自动采集，升级先执行增量 SQL 007，详见 [黄金自动采集](gold-history-ingestion.md)。真实数据库连接只在服务器 `.env` 配置：

```dotenv
GOLD_DATABASE_URL=postgresql://用户名:经过URL编码的密码@数据库主机:5432/数据库名
```

用户名和密码内的特殊字符须进行 URL 百分号编码；若原密码含 `%`，也需要编码为 `%25`。数据库主机需能从 DLT 容器内访问；容器中的 `127.0.0.1` 指向 DLT 容器自身。使用已有安全网络或已有隧道地址，不需因本功能开放数据库公网端口。库名与账号分别使用实际值，不能把表所有者自动视为数据库名。

查询接口主动设置只读事务、连接超时 5 秒、单条查询超时 5 秒，单进程最多同时建立 4 个查询连接。启用采集的同一账号还需行情表和采集状态表读写及临时表权限；仅查询部署可关闭 `GOLD_HISTORY_ENABLED` 并使用 SELECT 账号。既有 `(instrument, trade_date)` 主键覆盖固定品种的日期过滤和排序，无需增加重复索引。

安装本次固定部署包并修改配置后，在项目目录执行：

```bash
docker compose config --quiet
docker compose build dlt
docker compose run --rm --no-deps dlt python main.py doctor --deployment
docker compose up -d --no-build dlt
```

完整覆盖升级流程见 `PACKAGING.md`。依赖已固定在 `requirements.txt`，仅重启旧镜像无法更新代码。未填写 `GOLD_DATABASE_URL` 时回退到 `DLT_DATABASE_URL`；两者均缺失时历史查询不可用。现货接口继续独立工作。

## 分页接口

```http
GET /api/gold/history?page=1&page_size=20&order=desc&start_date=2026-01-01&end_date=2026-12-03
```

| 参数 | 默认值 | 约定 |
| --- | --- | --- |
| page | 1 | 整数 1 至 1000000 |
| page_size | 20 | 整数 1 至 100 |
| order | desc | desc 最新在前，asc 最早在前 |
| start_date | 不限制 | YYYY-MM-DD，含当天 |
| end_date | 不限制 | YYYY-MM-DD，含当天 |

响应结构如下，示意价格不代表真实行情：

```json
{
  "instrument": "AU9999-CNY-SPOT",
  "unit": "CNY/gram",
  "filters": {"start_date": "2026-01-01", "end_date": "2026-12-03"},
  "items": [{
    "instrument": "AU9999-CNY-SPOT",
    "trade_date": "2026-12-03",
    "open_price": "780.000000", "high_price": "790.000000",
    "low_price": "775.000000", "close_price": "785.000000",
    "volume_kg": null, "turnover_cny": null,
    "source": "sge", "source_url": "https://www.sge.com.cn/graph/Dailyhq",
    "fetched_at": "2026-12-03T08:23:17+00:00",
    "updated_at": "2026-12-03T08:30:00+00:00"
  }],
  "page": 1, "page_size": 20, "order": "desc", "total": 1, "total_pages": 1
}
```

价格、成交量和成交额输出十进制字符串，缺失值为 JSON null。时间含时区，交易日为来源交易日。空结果返回 `items: []`、`total: 0`、`total_pages: 1`。超过末页返回空 items，保留所请求页码；前端会重新定位到最后一页。

## 历史图表接口

```http
GET /api/gold/history/series?start_date=2026-01-01&end_date=2026-12-03
```

只接受 `start_date/end_date`。返回 `instrument`、`unit`、`filters`、`total` 和按日期升序的 `items`；每个 item 包含 `trade_date`、`open_price`、`close_price`、`high_price`、`low_price`。高低价用于区间最高/最低指标；区间涨跌为首末交易日收盘价的变化，单点不计算涨跌。超过 10000 个交易日返回 400，要求缩小范围，不静默截断。

日 K 的影线表示最高/最低，实体表示开盘/收盘；收盘高于开盘为红色，低于为绿色，持平为金色。日 K 纵轴包含可见范围内的所有高低价；收盘线只按可见收盘价缩放。按交易日等距排列，休市不补值，长区间不自动聚合为周/月 K。视图切换使用已加载数据，不额外请求接口。支持鼠标、触控指针和方向键，Home/End 选择可见首末交易日；日 K 显示开高低收详情，收盘线显示收盘价。缺少开高低收或价格顺序异常时提示数据异常，不生成蜡烛。

## 图表放大与缩放

- “放大查看”将现有图表移入铺满窗口的模态视图，保留日 K/收盘线模式、日期窗口和选中交易日。点击关闭或按 Esc 返回，恢复入口焦点；放大窗口打开时页面背景不滚动。
- 鼠标滚轮或 ＋/− 按钮缩放可见日期；滚轮以指针位置为中心。最少显示五个交易日，不足五条时显示全部。到缩放边界后滚轮交还页面滚动；Ctrl/Command 滚轮保留浏览器行为。
- 放大后可水平拖动、点击左右箭头，或拖动“时间位置”滑块平移。触屏纵向手势保留页面滚动。双击图表或点击“还原”恢复完整查询区间。
- 图表聚焦时，加减号缩放、0 还原；左右方向键逐日查看并在必要时平移窗口。上方统计和表格仍按查询日期范围计算，图表文字明确显示可见交易日数/总数。更改日期筛选重置缩放，表格翻页不改变缩放。

以上操作均使用已加载行情，不增加数据库查询。浏览器已验证放大、缩放、拖动及 Esc 恢复；前端行为测试覆盖窗口边界、异常和空数据、状态保留及查询隔离。

## 错误与验证

- 400：无效日期、起止倒置、页码/容量越界、重复或未知参数。
- 429：当前历史查询连接名额已满，可稍后重试。
- 503：历史服务未配置，或数据库/表/权限/驱动暂不可用。

错误为 `{"code": "...", "error": "..."}`，不返回底层数据库异常或连接 URL。HEAD 验证参数和是否启用后仅返回响应头，不查询数据库；POST 不受支持。所有响应禁止缓存。

```bash
python -m unittest modules.gold.tests.test_gold_history modules.gold.tests.test_gold tests.test_site tests.test_web tests.test_main -q
node --test modules/dlt/tests/test_frontend.js modules/gold/tests/test_frontend.js modules/gold/tests/test_gold_history_frontend.js
```
