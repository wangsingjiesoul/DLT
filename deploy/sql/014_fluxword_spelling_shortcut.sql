-- Additive, repeatable account preference. Existing progress is not modified.
BEGIN;
ALTER TABLE public.fluxword_user_preferences
  ADD COLUMN IF NOT EXISTS spelling_shortcut varchar(24) NOT NULL DEFAULT 'Alt+S'
    CHECK (spelling_shortcut IN ('Alt+S', 'F2', 'Shift+Enter', ''));
COMMENT ON COLUMN public.fluxword_user_preferences.spelling_shortcut IS 'FluxWord 当前词拼写快捷键；空字符串表示关闭快捷键。';
COMMIT;
