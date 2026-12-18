-- Additive; old clients and personal review history remain compatible.
BEGIN;
ALTER TABLE public.fluxword_dictionary_words
  ADD COLUMN IF NOT EXISTS example_translation text,
  ADD COLUMN IF NOT EXISTS example_translation_source text;
ALTER TABLE public.fluxword_user_learning_progress
  ADD COLUMN IF NOT EXISTS personal_example_translation text;
COMMENT ON COLUMN public.fluxword_dictionary_words.example_translation IS '与当前英文例句对应的中文译文';
COMMIT;
