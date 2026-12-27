-- Existing editions remain private. A public edition has independent ownership and permission evidence.
BEGIN;
ALTER TABLE public.fluxexam_essay_papers ADD COLUMN IF NOT EXISTS permission_note text NOT NULL DEFAULT '';
ALTER TABLE public.fluxexam_essay_papers ALTER COLUMN owner_id DROP NOT NULL;
ALTER TABLE public.fluxexam_essay_papers DROP CONSTRAINT IF EXISTS fluxexam_essay_permission;
ALTER TABLE public.fluxexam_essay_papers ADD CONSTRAINT fluxexam_essay_permission
    CHECK (owner_id IS NOT NULL OR btrim(permission_note)<>'');
CREATE UNIQUE INDEX IF NOT EXISTS fluxexam_public_essay_key
    ON public.fluxexam_essay_papers(source_path) WHERE owner_id IS NULL;
ALTER TABLE public.fluxexam_papers ADD COLUMN IF NOT EXISTS trial boolean NOT NULL DEFAULT false;
CREATE TABLE IF NOT EXISTS public.fluxexam_publications (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    subject text NOT NULL CHECK (subject IN ('choice','essay')),
    document jsonb NOT NULL,
    permission_note text NOT NULL CHECK (btrim(permission_note)<>''),
    status text NOT NULL DEFAULT 'draft' CHECK(status IN ('draft','pending','published','retired')),
    trial boolean NOT NULL DEFAULT false,
    paper_id bigint,
    version bigint NOT NULL DEFAULT 0,
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE(subject,paper_id)
);
CREATE OR REPLACE VIEW public.fluxexam_trial_questions AS
    SELECT p.id AS paper_id,q.id,q.category,q.stem,q.options::text AS options,
           m.content AS material,q.answer,q.explanation
    FROM public.fluxexam_papers p JOIN public.fluxexam_sources s ON s.id=p.source_id
    JOIN public.fluxexam_paper_questions pq ON pq.paper_id=p.id
    JOIN public.fluxexam_questions q ON q.id=pq.question_id
    LEFT JOIN public.fluxexam_materials m ON m.id=q.material_id
    WHERE p.published AND p.trial AND s.owner_id IS NULL
      AND strpos(concat(q.stem,q.options::text,m.content,q.explanation),'[[img:')=0;
COMMIT;
