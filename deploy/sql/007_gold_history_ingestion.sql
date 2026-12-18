-- 幂等增量迁移：黄金历史采集租约和运行状态，数据库与 gold_daily_prices 相同。
BEGIN;
CREATE TABLE IF NOT EXISTS public.gold_history_ingestion_state (
    job_name text PRIMARY KEY,
    lease_token uuid,
    lease_until timestamptz,
    next_run_at timestamptz NOT NULL DEFAULT '-infinity',
    status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','running','success','failed')),
    last_attempt_at timestamptz,
    last_success_at timestamptz,
    latest_trade_date date,
    added integer NOT NULL DEFAULT 0,
    revised integer NOT NULL DEFAULT 0,
    rejected integer NOT NULL DEFAULT 0,
    deferred integer NOT NULL DEFAULT 0,
    last_error text,
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
COMMIT;
