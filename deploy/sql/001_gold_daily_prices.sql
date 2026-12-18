-- 国内 Au99.99 收盘日线；仅建表，不导入数据、不修改现有服务配置。
-- 首次安装执行一次。已有同名对象时主动报错，避免把旧表误认为已完成迁移。
BEGIN;

CREATE TABLE public.gold_daily_prices (
    instrument      text NOT NULL DEFAULT 'AU9999-CNY-SPOT',
    trade_date      date NOT NULL,
    open_price      numeric(18, 6) NOT NULL,
    high_price      numeric(18, 6) NOT NULL,
    low_price       numeric(18, 6) NOT NULL,
    close_price     numeric(18, 6) NOT NULL,
    volume_kg       numeric(24, 6),
    turnover_cny    numeric(28, 2),
    source          text NOT NULL DEFAULT 'sge',
    source_url      text NOT NULL,
    raw_payload     jsonb,
    fetched_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),

    CONSTRAINT gold_daily_prices_pk PRIMARY KEY (instrument, trade_date),
    -- 本表当前限定上金所 Au99.99：所有价格为人民币/克，避免混入国际美元报价。
    CONSTRAINT gold_daily_prices_instrument_ck CHECK (instrument = 'AU9999-CNY-SPOT'),
    CONSTRAINT gold_daily_prices_prices_ck CHECK (
        open_price > 0 AND open_price < 'Infinity'::numeric
        AND high_price > 0 AND high_price < 'Infinity'::numeric
        AND low_price > 0 AND low_price < 'Infinity'::numeric
        AND close_price > 0 AND close_price < 'Infinity'::numeric
    ),
    CONSTRAINT gold_daily_prices_ohlc_ck CHECK (
        low_price <= open_price AND open_price <= high_price
        AND low_price <= close_price AND close_price <= high_price
    ),
    CONSTRAINT gold_daily_prices_volume_ck CHECK (
        volume_kg IS NULL OR (volume_kg >= 0 AND volume_kg < 'Infinity'::numeric)
    ),
    CONSTRAINT gold_daily_prices_turnover_ck CHECK (
        turnover_cny IS NULL OR (turnover_cny >= 0 AND turnover_cny < 'Infinity'::numeric)
    ),
    CONSTRAINT gold_daily_prices_source_ck CHECK (btrim(source) <> ''),
    CONSTRAINT gold_daily_prices_source_url_ck CHECK (btrim(source_url) <> ''),
    CONSTRAINT gold_daily_prices_raw_payload_ck CHECK (
        raw_payload IS NULL OR jsonb_typeof(raw_payload) = 'object'
    )
);

COMMENT ON TABLE public.gold_daily_prices IS
    '上海黄金交易所 Au99.99 已收盘日线；价格人民币/克、成交量千克、成交额人民币元。';
COMMENT ON COLUMN public.gold_daily_prices.instrument IS '与现有金价接口一致的内部品种代码。';
COMMENT ON COLUMN public.gold_daily_prices.trade_date IS '交易所公布的交易日期；夜盘归属按交易所口径，不能用采集日期代替。';
COMMENT ON COLUMN public.gold_daily_prices.open_price IS '开盘价，人民币/克。';
COMMENT ON COLUMN public.gold_daily_prices.high_price IS '最高价，人民币/克。';
COMMENT ON COLUMN public.gold_daily_prices.low_price IS '最低价，人民币/克。';
COMMENT ON COLUMN public.gold_daily_prices.close_price IS '收盘价，人民币/克。';
COMMENT ON COLUMN public.gold_daily_prices.volume_kg IS '当日总成交量，千克；来源未提供时为 NULL，不填零。';
COMMENT ON COLUMN public.gold_daily_prices.turnover_cny IS '当日总成交金额，人民币元；来源未提供时为 NULL。';
COMMENT ON COLUMN public.gold_daily_prices.source IS '原始数据提供方，如 sge；AKShare 是采集工具，不替代原始来源。';
COMMENT ON COLUMN public.gold_daily_prices.source_url IS '本次采集的公开来源地址，不包含访问密钥。';
COMMENT ON COLUMN public.gold_daily_prices.raw_payload IS '可选原始字段对象；可按 ohlc/activity 等键保留不同接口的来源记录。';
COMMENT ON COLUMN public.gold_daily_prices.fetched_at IS '本条来源响应的采集完成时间，采集器应显式传入。';
COMMENT ON COLUMN public.gold_daily_prices.created_at IS '首次写入时间。';
COMMENT ON COLUMN public.gold_daily_prices.updated_at IS '数据库写入/修订时间，更新时由触发器维护。';

CREATE FUNCTION public.gold_daily_prices_touch_updated_at()
RETURNS trigger
LANGUAGE plpgsql
AS $function$
BEGIN
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END;
$function$;

CREATE TRIGGER gold_daily_prices_touch_updated_at
BEFORE UPDATE ON public.gold_daily_prices
FOR EACH ROW
EXECUTE FUNCTION public.gold_daily_prices_touch_updated_at();

-- 主键自带 (instrument, trade_date) B-tree 索引，支持指定品种按日期范围/倒序查询。
-- 当前日线数据量不需要额外重复索引、按年分表或分区。
COMMIT;
