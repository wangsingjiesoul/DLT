-- Incremental migration after 001/002/003. Safe to rerun.
BEGIN;
CREATE TABLE IF NOT EXISTS public.gold_hourly_settings (
    name text PRIMARY KEY, value bigint NOT NULL
);
CREATE TABLE IF NOT EXISTS public.gold_hourly_hours (
    hour bigint PRIMARY KEY, status text NOT NULL, updated_at timestamptz NOT NULL
);
-- Keep personal spellings/meanings and client timestamps separate from shared dictionary content.
ALTER TABLE public.fluxword_user_learning_progress
    ADD COLUMN IF NOT EXISTS personal_word varchar(160),
    ADD COLUMN IF NOT EXISTS personal_meaning text,
    ADD COLUMN IF NOT EXISTS client_updated_at_ms bigint NOT NULL DEFAULT 0;
COMMIT;
