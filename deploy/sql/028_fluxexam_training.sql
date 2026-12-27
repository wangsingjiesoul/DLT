BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxexam_profiles (
    user_id bigint PRIMARY KEY REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    direction text NOT NULL, region text NOT NULL, minutes int NOT NULL CHECK(minutes BETWEEN 5 AND 480),
    foundation text NOT NULL, updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.fluxexam_daily_challenges (
    day date NOT NULL, position int NOT NULL, paper_id bigint NOT NULL, question_id bigint NOT NULL,
    PRIMARY KEY(day,position), UNIQUE(day,question_id),
    FOREIGN KEY(paper_id,question_id) REFERENCES public.fluxexam_paper_questions(paper_id,question_id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS public.fluxexam_mock_sessions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    challenge_day date, title text NOT NULL, started_at timestamptz NOT NULL DEFAULT now(),
    deadline timestamptz NOT NULL, finished_at timestamptz, version integer NOT NULL DEFAULT 0,
    UNIQUE(user_id,challenge_day)
);
CREATE UNIQUE INDEX IF NOT EXISTS fluxexam_one_active_mock ON public.fluxexam_mock_sessions(user_id)
    WHERE finished_at IS NULL AND challenge_day IS NULL;
CREATE INDEX IF NOT EXISTS fluxexam_expiring_mock ON public.fluxexam_mock_sessions(deadline) WHERE finished_at IS NULL;
CREATE INDEX IF NOT EXISTS fluxexam_personal_mock ON public.fluxexam_mock_sessions(user_id,id DESC);
CREATE TABLE IF NOT EXISTS public.fluxexam_mock_answers (
    session_id bigint REFERENCES public.fluxexam_mock_sessions(id) ON DELETE CASCADE,
    position int NOT NULL, paper_id bigint NOT NULL, question_id bigint NOT NULL,
    choice text CHECK(choice IN ('A','B','C','D')), marked boolean NOT NULL DEFAULT false,
    elapsed_ms int NOT NULL DEFAULT 0 CHECK(elapsed_ms BETWEEN 0 AND 86400000),
    PRIMARY KEY(session_id,position),
    FOREIGN KEY(paper_id,question_id) REFERENCES public.fluxexam_paper_questions(paper_id,question_id) ON DELETE CASCADE
);
-- The first correct day starts a new cycle. Early repeats do not skip a step.
CREATE OR REPLACE FUNCTION public.fluxexam_next_review(days date[]) RETURNS date
LANGUAGE plpgsql IMMUTABLE STRICT AS $$
DECLARE
    intervals integer[] := ARRAY[1,2,4,8,15];
    step integer := 1;
    due date := days[1]+1;
    practiced date;
BEGIN
    FOREACH practiced IN ARRAY days LOOP
        IF practiced>=due THEN
            step := step+1;
            IF step>5 THEN RETURN NULL; END IF;
            due := practiced+intervals[step];
        END IF;
    END LOOP;
    RETURN due;
END $$;
COMMIT;
