BEGIN;
ALTER TABLE public.fluxword_users ADD COLUMN IF NOT EXISTS session_version integer NOT NULL DEFAULT 0;
ALTER TABLE public.fluxword_users ADD COLUMN IF NOT EXISTS suspended boolean NOT NULL DEFAULT false;
ALTER TABLE public.fluxword_users ADD COLUMN IF NOT EXISTS email_verified boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS public.fluxword_email_codes (
    email text PRIMARY KEY, purpose text NOT NULL, digest text NOT NULL,
    attempts integer NOT NULL DEFAULT 0, sent_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.fluxexam_announcements (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, body text NOT NULL,
    visible boolean NOT NULL DEFAULT true, created_at timestamptz NOT NULL DEFAULT now()
);
COMMIT;
