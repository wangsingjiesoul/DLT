-- Daily counts are derived from attempts. Only the user's settings are stored here.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxexam_study_plans (
    user_id bigint PRIMARY KEY REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    exam_date date,
    choice_goal integer NOT NULL CHECK (choice_goal BETWEEN 0 AND 200),
    essay_goal integer NOT NULL CHECK (essay_goal BETWEEN 0 AND 10),
    version bigint NOT NULL CHECK (version > 0)
);
COMMIT;
