-- Additive morphology reference data. Does not alter account or learning records.
BEGIN;
CREATE TABLE IF NOT EXISTS public.fluxword_morphemes (
    key text PRIMARY KEY,
    form text NOT NULL,
    kind text NOT NULL CHECK (kind IN ('prefix','suffix','root','base')),
    meaning_zh text NOT NULL CHECK (length(meaning_zh)>0),
    source_name text NOT NULL,
    source_url text NOT NULL,
    license text NOT NULL,
    review_status text NOT NULL DEFAULT 'source_based' CHECK (review_status IN ('source_based','reviewed','hidden')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS public.fluxword_word_morphology (
    word_id bigint PRIMARY KEY REFERENCES public.fluxword_dictionary_words(id) ON DELETE CASCADE,
    parts jsonb NOT NULL CHECK (jsonb_typeof(parts)='array' AND jsonb_array_length(parts) BETWEEN 2 AND 8),
    steps jsonb NOT NULL CHECK (jsonb_typeof(steps)='array'),
    note_zh text NOT NULL DEFAULT '',
    analysis_type text NOT NULL CHECK (analysis_type IN ('derivation','etymological')),
    source_name text NOT NULL,
    source_url text NOT NULL,
    license text NOT NULL,
    source_version text NOT NULL,
    review_status text NOT NULL DEFAULT 'source_based' CHECK (review_status IN ('source_based','reviewed','hidden')),
    updated_at timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE public.fluxword_morphemes IS '前缀、后缀、词根、独立词基及中文含义；公共参考数据';
COMMENT ON TABLE public.fluxword_word_morphology IS '有出处的构词提示；source_based 为来源整理，reviewed 为人工审定，hidden 不向客户端展示';
-- Resolve meanings from the reference table so later corrections reach every word.
CREATE OR REPLACE VIEW public.fluxword_morphology_details AS
SELECT a.word_id, jsonb_build_object('parts',p.parts,'steps',a.steps,'note_zh',a.note_zh,
    'analysis_type',a.analysis_type,'source_name',a.source_name,'source_url',a.source_url,
    'license',a.license,'review_status',a.review_status) AS morphology
FROM public.fluxword_word_morphology a
CROSS JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object('form',m.form,'surface',part.value->>'surface','kind',m.kind,
        'meaning_zh',m.meaning_zh,'source_name',m.source_name,'source_url',m.source_url,'license',m.license) ORDER BY part.ordinality) AS parts,
        count(*) AS valid_count
    FROM jsonb_array_elements(a.parts) WITH ORDINALITY AS part(value,ordinality)
    JOIN public.fluxword_morphemes m ON m.key=part.value->>'key' AND m.review_status!='hidden'
) p
WHERE a.review_status!='hidden' AND p.valid_count=jsonb_array_length(a.parts);
COMMIT;
