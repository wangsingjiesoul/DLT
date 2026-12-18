-- National archive: add immutable, content-addressed images and original source positions.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxexam_assets (
    digest text PRIMARY KEY CHECK (digest ~ '^[0-9a-f]{64}$'),
    content bytea NOT NULL CHECK (octet_length(content) BETWEEN 8 AND 4194304),
    CHECK (encode(sha256(content),'hex')=digest),
    CHECK (substring(content FROM 1 FOR 8)=decode('89504e470d0a1a0a','hex')
        OR substring(content FROM 1 FOR 3)=decode('ffd8ff','hex'))
);
ALTER TABLE public.fluxexam_paper_questions ADD COLUMN IF NOT EXISTS source_no integer CHECK (source_no>0);
CREATE INDEX IF NOT EXISTS fluxexam_paper_sort_idx ON public.fluxexam_paper_questions(paper_id,source_no);
COMMIT;
