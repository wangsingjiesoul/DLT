-- Additive and repeatable. Existing accounts, dictionary and review history remain intact.
BEGIN;
ALTER TABLE public.fluxword_dictionary_words
  ADD COLUMN IF NOT EXISTS example text,
  ADD COLUMN IF NOT EXISTS example_source text,
  ADD COLUMN IF NOT EXISTS phonetic_source text;
ALTER TABLE public.fluxword_user_learning_progress
  ADD COLUMN IF NOT EXISTS personal_phonetic varchar(255),
  ADD COLUMN IF NOT EXISTS personal_example text;
CREATE TABLE IF NOT EXISTS public.fluxword_user_preferences (
  user_id bigint PRIMARY KEY REFERENCES public.fluxword_users(id),
  daily_goal integer NOT NULL DEFAULT 30 CHECK (daily_goal IN (10,20,30,50,100)),
  accent varchar(5) NOT NULL DEFAULT 'en-US' CHECK (accent IN ('en-US','en-GB')),
  speech_rate numeric(2,1) NOT NULL DEFAULT 0.9 CHECK (speech_rate IN (0.7,0.9,1.0,1.2)),
  locale varchar(2) NOT NULL DEFAULT 'zh' CHECK (locale IN ('zh','en')),
  avatar_index integer NOT NULL DEFAULT 0 CHECK (avatar_index BETWEEN 0 AND 7),
  custom_avatar text NOT NULL DEFAULT '' CHECK (length(custom_avatar) <= 200000),
  active_book_id bigint REFERENCES public.fluxword_vocabulary_books(id),
  version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
  updated_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS fluxword_preferences_book_idx ON public.fluxword_user_preferences(active_book_id);
COMMENT ON TABLE public.fluxword_user_preferences IS 'FluxWord 账号偏好；version 用于跨设备并发检查。';
COMMIT;
