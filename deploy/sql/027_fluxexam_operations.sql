BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxexam_feedback (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    subject text NOT NULL CHECK(subject IN ('choice','essay','site')),
    question_id bigint, body text NOT NULL CHECK(length(body) BETWEEN 1 AND 1500),
    response text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS fluxexam_feedback_user ON public.fluxexam_feedback(user_id,id DESC);
CREATE TABLE IF NOT EXISTS public.fluxexam_admin_logs (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    actor bigint, action text NOT NULL, target bigint, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.fluxexam_review_quotas (
    attempt_id bigint PRIMARY KEY REFERENCES public.fluxexam_essay_attempts(id) ON DELETE CASCADE,
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    usage_day date NOT NULL, reserved_at timestamptz NOT NULL DEFAULT now(),
    cost_cents integer NOT NULL CHECK(cost_cents>0), feedback text,
    reservation uuid NOT NULL
);
CREATE INDEX IF NOT EXISTS fluxexam_review_day ON public.fluxexam_review_quotas(usage_day,user_id);
CREATE INDEX IF NOT EXISTS fluxexam_activity_day ON public.fluxexam_attempts(created_at,user_id);
CREATE INDEX IF NOT EXISTS fluxexam_essay_activity_day ON public.fluxexam_essay_attempts(created_at,user_id);
COMMIT;
