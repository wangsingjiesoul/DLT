-- Private essay editions preserve the original prompts and all past submissions.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxexam_essay_papers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    owner_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    source_path text NOT NULL,
    source_sha text NOT NULL CHECK (source_sha ~ '^[a-f0-9]{64}$'),
    title text NOT NULL,
    province text NOT NULL,
    exam_year smallint NOT NULL CHECK (exam_year BETWEEN 1990 AND 2100),
    level text NOT NULL,
    materials jsonb NOT NULL CHECK (jsonb_typeof(materials)='array' AND jsonb_array_length(materials)>0),
    published boolean NOT NULL DEFAULT false,
    UNIQUE(owner_id,source_path)
);
CREATE INDEX IF NOT EXISTS fluxexam_essay_region_idx
    ON public.fluxexam_essay_papers(owner_id,province,exam_year DESC);
CREATE TABLE IF NOT EXISTS public.fluxexam_essay_questions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    paper_id bigint NOT NULL REFERENCES public.fluxexam_essay_papers(id) ON DELETE CASCADE,
    position integer NOT NULL CHECK (position>0),
    category text NOT NULL,
    prompt text NOT NULL CHECK (btrim(prompt)<>''),
    word_limit integer CHECK (word_limit BETWEEN 1 AND 10000),
    reference_text text NOT NULL DEFAULT '',
    UNIQUE(paper_id,position)
);
CREATE TABLE IF NOT EXISTS public.fluxexam_essay_drafts (
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    question_id bigint NOT NULL REFERENCES public.fluxexam_essay_questions(id) ON DELETE CASCADE,
    body text NOT NULL DEFAULT '' CHECK (length(body)<=12000),
    marks jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(marks)='array' AND jsonb_array_length(marks)<=100),
    elapsed_ms integer NOT NULL DEFAULT 0 CHECK (elapsed_ms BETWEEN 0 AND 86400000),
    version bigint NOT NULL DEFAULT 0 CHECK (version>=0),
    updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(user_id,question_id)
);
CREATE TABLE IF NOT EXISTS public.fluxexam_essay_attempts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    question_id bigint NOT NULL REFERENCES public.fluxexam_essay_questions(id) ON DELETE CASCADE,
    event_id uuid NOT NULL,
    body text NOT NULL CHECK (length(body) BETWEEN 1 AND 12000),
    elapsed_ms integer NOT NULL CHECK (elapsed_ms BETWEEN 0 AND 86400000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE(user_id,event_id)
);
CREATE INDEX IF NOT EXISTS fluxexam_essay_draft_question_idx ON public.fluxexam_essay_drafts(question_id);
CREATE INDEX IF NOT EXISTS fluxexam_essay_history_idx ON public.fluxexam_essay_attempts(user_id,created_at DESC,id DESC);
CREATE INDEX IF NOT EXISTS fluxexam_essay_answer_idx ON public.fluxexam_essay_attempts(question_id,user_id,id DESC);
CREATE INDEX IF NOT EXISTS fluxexam_attempt_history_idx ON public.fluxexam_attempts(user_id,created_at DESC,id DESC);
COMMIT;
