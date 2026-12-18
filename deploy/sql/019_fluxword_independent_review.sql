-- Independent schedules are a projection of classified events; legacy mixed progress is preserved.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxword_user_skill_progress (
  user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
  word_id bigint NOT NULL REFERENCES public.fluxword_dictionary_words(id),
  kind varchar(12) NOT NULL CHECK (kind IN ('meaning','spelling')),
  interval_days integer NOT NULL DEFAULT 1 CHECK (interval_days BETWEEN 1 AND 36500),
  repetitions integer NOT NULL DEFAULT 0 CHECK (repetitions BETWEEN 0 AND 100000),
  next_review_at timestamptz NOT NULL,
  last_event_at_ms bigint NOT NULL CHECK (last_event_at_ms>=0),
  PRIMARY KEY (user_id,word_id,kind)
);
CREATE INDEX IF NOT EXISTS fluxword_skill_due_idx ON public.fluxword_user_skill_progress(user_id,kind,next_review_at,word_id);
CREATE INDEX IF NOT EXISTS fluxword_practice_replay_idx ON public.fluxword_user_practice_events(user_id,word_id,kind,occurred_at_ms,event_id);
-- Conservative initial schedule uses only an actual event for the specific skill.
-- Never infer spelling mastery from the old shared interval. Replay never overwrites an upgraded schedule.
INSERT INTO public.fluxword_user_skill_progress(user_id,word_id,kind,interval_days,repetitions,next_review_at,last_event_at_ms)
SELECT user_id,word_id,kind,1,CASE WHEN correct THEN 1 ELSE 0 END,
  LEAST(to_timestamp(4102444800),to_timestamp(occurred_at_ms/1000.0)+CASE WHEN correct THEN interval '1 day' ELSE interval '10 minutes' END),occurred_at_ms
FROM (SELECT DISTINCT ON(user_id,word_id,kind) user_id,word_id,kind,correct,occurred_at_ms
      FROM public.fluxword_user_practice_events ORDER BY user_id,word_id,kind,occurred_at_ms DESC,event_id DESC) latest
ON CONFLICT(user_id,word_id,kind) DO NOTHING;
COMMENT ON TABLE public.fluxword_user_skill_progress IS 'FluxWord 释义与拼写独立复习计划；基于实际作答事件重建，保留旧混合进度供兼容与每日去重计数。';
COMMIT;
