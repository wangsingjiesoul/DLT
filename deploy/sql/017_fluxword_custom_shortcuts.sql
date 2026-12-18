-- Preserve existing account preferences; support custom opening, closing and navigation keys.
BEGIN;
CREATE OR REPLACE FUNCTION public.fluxword_valid_shortcut(value text) RETURNS boolean
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS $$
 SELECT value = '' OR (length(value) <= 64
   AND value ~ '^(Ctrl\+)?(Alt\+)?(Shift\+)?(Meta\+)?([A-Z0-9]|F[1-9]|F1[0-2]|Space|Escape|Enter|ArrowLeft|ArrowRight|ArrowUp|ArrowDown|Home|End|PageUp|PageDown)$'
   AND value NOT IN ('Alt+F4','Ctrl+R','Ctrl+L','Ctrl+T','Ctrl+W','Ctrl+N','Ctrl+Shift+R','Ctrl+Shift+T','Ctrl+Shift+W','Ctrl+Shift+N','Meta+R','Meta+L','Meta+T','Meta+W','Meta+N','Meta+Shift+R','Meta+Shift+T','Meta+Shift+W','Meta+Shift+N'));
$$;
ALTER TABLE public.fluxword_user_preferences
 DROP CONSTRAINT IF EXISTS fluxword_user_preferences_spelling_shortcut_check,
 ALTER COLUMN spelling_shortcut TYPE varchar(64),
 ADD COLUMN IF NOT EXISTS spelling_close_shortcut varchar(64) NOT NULL DEFAULT 'Escape',
 ADD COLUMN IF NOT EXISTS previous_word_shortcut varchar(64) NOT NULL DEFAULT 'ArrowLeft',
 ADD COLUMN IF NOT EXISTS next_word_shortcut varchar(64) NOT NULL DEFAULT 'ArrowRight';
ALTER TABLE public.fluxword_user_preferences
 DROP CONSTRAINT IF EXISTS fluxword_preferences_custom_shortcuts_check;
ALTER TABLE public.fluxword_user_preferences ADD CONSTRAINT fluxword_preferences_custom_shortcuts_check
 CHECK (public.fluxword_valid_shortcut(spelling_shortcut) AND public.fluxword_valid_shortcut(spelling_close_shortcut)
   AND public.fluxword_valid_shortcut(previous_word_shortcut) AND public.fluxword_valid_shortcut(next_word_shortcut));
COMMENT ON COLUMN public.fluxword_user_preferences.spelling_close_shortcut IS 'FluxWord 关闭当前词拼写快捷键，允许与打开键相同；空字符串表示停用。';
COMMENT ON COLUMN public.fluxword_user_preferences.previous_word_shortcut IS 'FluxWord 上一词快捷键，默认左方向键。';
COMMENT ON COLUMN public.fluxword_user_preferences.next_word_shortcut IS 'FluxWord 下一词快捷键，默认右方向键。';
COMMIT;
