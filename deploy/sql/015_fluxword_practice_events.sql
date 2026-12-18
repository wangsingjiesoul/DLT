-- FluxWord classified practice history; additive and safe to replay.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxword_user_practice_events (
  user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
  event_id uuid NOT NULL,
  word_id bigint NOT NULL REFERENCES public.fluxword_dictionary_words(id),
  kind varchar(12) NOT NULL CHECK (kind IN ('meaning','spelling')),
  correct boolean NOT NULL,
  answer varchar(200),
  error_position integer CHECK (error_position BETWEEN 1 AND 201),
  occurred_at_ms bigint NOT NULL CHECK (occurred_at_ms>=0),
  created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
  PRIMARY KEY (user_id,event_id)
);
CREATE INDEX IF NOT EXISTS fluxword_practice_latest_idx
  ON public.fluxword_user_practice_events(user_id,kind,word_id,occurred_at_ms DESC,event_id DESC);
COMMENT ON TABLE public.fluxword_user_practice_events IS 'FluxWord 释义/拼写作答历史；按账号和事件幂等同步，独立答对解除对应待巩固状态。';
COMMENT ON COLUMN public.fluxword_user_practice_events.error_position IS '拼写首个不匹配字符的 1 起始位置；不是错误词序号。';
COMMIT;
