# 国内金价 PostgreSQL 表设计

状态：2026-12-03 已实现 PostgreSQL 分页、图表查询和自动补数；正式服务启动后按持久化计划检查交易所日线。配置、增量 SQL 007 和验收命令见 [自动采集说明](gold-history-ingestion.md)，查询接口见 [历史金价 API](gold-history-api.md)。

连接参数、客户端兼容问题、Docker 转发与建表权限处理见 [PostgreSQL 连接与建表排障记录](../../../docs/postgresql-connection-troubleshooting.md)。

建表脚本：`deploy/sql/001_gold_daily_prices.sql`，适用 PostgreSQL 16。只保存上金所 Au99.99 已收盘日线，实时快照继续使用现有金价接口。表名 `public.gold_daily_prices`，一交易日一条记录。

## 字段与口径

| 字段 | PostgreSQL 类型 | 说明 |
| --- | --- | --- |
| `instrument` | `text` | 默认且限定 `AU9999-CNY-SPOT`，与项目现有接口一致 |
| `trade_date` | `date` | 来源公布的交易日期，与品种构成主键 |
| `open_price` / `high_price` / `low_price` / `close_price` | `numeric(18,6)` | 开、高、低、收，均为人民币/克 |
| `volume_kg` | `numeric(24,6)` | 总成交量，千克，可为空 |
| `turnover_cny` | `numeric(28,2)` | 总成交金额，人民币元，可为空 |
| `source` | `text` | 原始数据提供方，默认 `sge` |
| `source_url` | `text` | 对应公开来源地址，必填 |
| `raw_payload` | `jsonb` | 可选原始字段，必须为对象 |
| `fetched_at` | `timestamptz` | 此次来源响应的采集完成时间 |
| `created_at` / `updated_at` | `timestamptz` | 首次入库/最近修订时间 |

## 采集约定

- 首次补齐历史，之后仅收盘后增量补数。交易日期使用上金所公布值，夜盘不能简单按抓取的自然日分组；休市日不造空记录。
- `Dailyhq` 日线数组映射为：日期、开盘、收盘、最低、最高；AKShare 对应 `date/open/close/low/high`。映射后再写入明确字段，不能按数组顺序直接套开高低收。
- 没有成交量或成交金额时使用 NULL，不能写成 0；单位来自上金所每日行情：价格为元/克、总成交量为千克、总成交金额为元。采集器遇到其他单位必须显式转换。
- 价格先从响应按 `Decimal` 读取，避免经二进制浮点后误差放大。入库价格最多保留六位小数，成交额最多保留两位；多余精度应按采集规范显式处理。
- 表约束拒绝非正价格、NaN、开收盘超出高低范围、负成交量/成交额及错误品种。若出现源记录缺失或不满足约束，采集器应记录错误并跳过，不拼凑数据。
- `source` 记录原始提供方；通过 AKShare 采集上金所数据时仍填写 `sge`。`source_url` 用于追溯地址。两个来源接口可在 `raw_payload` 中分别使用 `ohlc`、`activity` 子对象保留字段和来源地址。
- 当前设计保存每个交易日的最新修订，不保存所有历史修订版本。以后做严格的“当时可知”回测时，需要额外保存首次观测及修订历史。

## 首次建表

在目标数据库执行 SQL 文件即可。脚本不创建数据库、账号或配置连接。首次执行一次；同名对象已存在时整段事务报错回滚，以后调整结构使用单独迁移。

```bash
psql -X --set=ON_ERROR_STOP=1 --dbname=你的数据库名 --file=deploy/sql/001_gold_daily_prices.sql
```

历史查询现可连接 PostgreSQL；执行建表不会自动启动历史采集，也不会把现有 SQLite 运行记录迁入 PostgreSQL。

## 幂等写入示例

下面 SQL 使用 Python psycopg 的参数占位符，必须由驱动绑定参数，不用字符串拼接。`fetched_at` 为采集完成时间；同一天补采以更新而非新增处理，较早响应不能覆盖较晚响应。缺失的可选成交字段保留已有值。

```sql
INSERT INTO public.gold_daily_prices AS current_row (
    instrument, trade_date, open_price, high_price, low_price, close_price,
    volume_kg, turnover_cny, source, source_url, raw_payload, fetched_at
) VALUES (
    %(instrument)s, %(trade_date)s, %(open_price)s, %(high_price)s,
    %(low_price)s, %(close_price)s, %(volume_kg)s, %(turnover_cny)s,
    %(source)s, %(source_url)s, %(raw_payload)s, %(fetched_at)s
)
ON CONFLICT (instrument, trade_date) DO UPDATE SET
    open_price = EXCLUDED.open_price,
    high_price = EXCLUDED.high_price,
    low_price = EXCLUDED.low_price,
    close_price = EXCLUDED.close_price,
    volume_kg = COALESCE(EXCLUDED.volume_kg, current_row.volume_kg),
    turnover_cny = COALESCE(EXCLUDED.turnover_cny, current_row.turnover_cny),
    source = EXCLUDED.source,
    source_url = EXCLUDED.source_url,
    raw_payload = COALESCE(current_row.raw_payload, '{}'::jsonb)
                  || COALESCE(EXCLUDED.raw_payload, '{}'::jsonb),
    fetched_at = EXCLUDED.fetched_at
WHERE EXCLUDED.fetched_at >= current_row.fetched_at;
```

`raw_payload` 在 psycopg 中使用 `Jsonb` 适配器绑定，价格、成交量、成交额使用 `Decimal`。上面按 `fetched_at` 防止乱序覆盖，只接受可信采集器数据；若来源另有正式修订版本时间，后续应优先比较来源版本。

## 查询近 60 个交易日

```sql
SELECT trade_date, open_price, high_price, low_price, close_price,
       volume_kg, turnover_cny
FROM public.gold_daily_prices
WHERE instrument = 'AU9999-CNY-SPOT'
ORDER BY trade_date DESC
LIMIT 60;
```

升序提供给趋势模型时将结果反转，或在子查询取最近 60 条后外层升序。主键已经提供适合按品种与日期查询的索引，不另加相同索引。

## 设计取舍

- 使用一个业务主键，无额外自增 ID、品种字典表或分区，便于当前单品种日线场景直接落地。
- 涨跌额、涨跌幅和技术指标先查询计算，不和原始行情混存。前收盘是上一条实际交易日记录，可用 `LAG(close_price)` 获取，不能直接按自然日减一天。
- 目前限定国内 Au99.99；未来加入国际黄金、汇率或其他计价单位时再设计品种元数据，不直接把美元/盎司报价写入本表。
- `timestamptz` 用于保存时间点，查看北京时间可在会话设置 `SET TIME ZONE 'Asia/Shanghai'`；交易日期仍为独立的 `date` 字段。

## 核实来源

验证结果：已在独立 PostgreSQL 16.14 临时实例执行建表 SQL 和上面的 UPSERT 示例。通过精确小数、13 个非法/重复记录拦截场景、缺失成交字段保留、较早采集响应拦截、自动更新时间及 NULL 存储检查。使用两条人工测试数据，未连接任何现有数据库；验证实例已停止。

- PostgreSQL 数值类型与特殊值：https://www.postgresql.org/docs/16/datatype-numeric.html
- PostgreSQL 主键与检查约束：https://www.postgresql.org/docs/16/ddl-constraints.html
- PostgreSQL 时间类型：https://www.postgresql.org/docs/16/datatype-datetime.html
- PostgreSQL 原子插入或更新：https://www.postgresql.org/docs/16/sql-insert.html
- 上金所每日行情与单位：https://www.sge.com.cn/sjzx/mrhq
- AKShare 上金所采集映射：https://github.com/akfamily/akshare/blob/main/akshare/spot/spot_sge.py
