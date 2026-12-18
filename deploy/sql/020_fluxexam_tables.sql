-- 知岸 / FluxExam：在已有 public.fluxword_users 的 PostgreSQL 库执行整份脚本。
-- 仅增加公考对象。可重复执行，不改动原账号、词库或学习记录。
BEGIN;

CREATE TABLE IF NOT EXISTS public.fluxexam_sources (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    label text NOT NULL CHECK (btrim(label) <> ''),
    kind text NOT NULL CHECK (kind IN ('original','recalled','official','mock')),
    owner_id bigint REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    permission_note text NOT NULL DEFAULT '',
    CHECK (owner_id IS NOT NULL OR btrim(permission_note) <> '')
);
CREATE INDEX IF NOT EXISTS fluxexam_sources_owner_idx ON public.fluxexam_sources(owner_id);
COMMENT ON COLUMN public.fluxexam_sources.owner_id IS '非空时仅该账号可见；共享资料必须有使用依据。';

CREATE TABLE IF NOT EXISTS public.fluxexam_papers (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source_id bigint NOT NULL REFERENCES public.fluxexam_sources(id) ON DELETE CASCADE,
    title text NOT NULL CHECK (btrim(title) <> ''),
    province text NOT NULL DEFAULT '河南',
    exam_year smallint NOT NULL CHECK (exam_year BETWEEN 1990 AND 2100),
    exam_type text NOT NULL DEFAULT '省考',
    subject text NOT NULL DEFAULT '行测',
    level text NOT NULL DEFAULT '通用',
    published boolean NOT NULL DEFAULT false,
    imported_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS fluxexam_papers_source_idx ON public.fluxexam_papers(source_id);
CREATE INDEX IF NOT EXISTS fluxexam_papers_region_idx ON public.fluxexam_papers(province,subject,exam_year DESC);

CREATE TABLE IF NOT EXISTS public.fluxexam_import_batches (
    batch_key text PRIMARY KEY CHECK (btrim(batch_key) <> ''),
    checksum bytea NOT NULL CHECK (octet_length(checksum)=32),
    paper_id bigint UNIQUE NOT NULL REFERENCES public.fluxexam_papers(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS public.fluxexam_materials (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    content text NOT NULL CHECK (btrim(content) <> ''),
    fingerprint bytea NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS public.fluxexam_questions (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    material_id bigint REFERENCES public.fluxexam_materials(id),
    category text NOT NULL CHECK (btrim(category) <> ''),
    knowledge_point text NOT NULL CHECK (btrim(knowledge_point) <> ''),
    stem text NOT NULL CHECK (btrim(stem) <> ''),
    options jsonb NOT NULL CHECK (jsonb_typeof(options)='array' AND jsonb_array_length(options)=4),
    answer text NOT NULL CHECK (answer IN ('A','B','C','D')),
    explanation text NOT NULL CHECK (btrim(explanation) <> ''),
    fingerprint bytea NOT NULL UNIQUE
);
CREATE INDEX IF NOT EXISTS fluxexam_questions_material_idx ON public.fluxexam_questions(material_id);
CREATE INDEX IF NOT EXISTS fluxexam_questions_topic_idx ON public.fluxexam_questions(category,knowledge_point);
CREATE TABLE IF NOT EXISTS public.fluxexam_paper_questions (
    paper_id bigint NOT NULL REFERENCES public.fluxexam_papers(id) ON DELETE CASCADE,
    position integer NOT NULL CHECK (position>0),
    question_id bigint NOT NULL REFERENCES public.fluxexam_questions(id),
    PRIMARY KEY (paper_id,position),
    UNIQUE (paper_id,question_id)
);
CREATE INDEX IF NOT EXISTS fluxexam_pq_question_idx ON public.fluxexam_paper_questions(question_id);

CREATE TABLE IF NOT EXISTS public.fluxexam_attempts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    event_id uuid NOT NULL,
    paper_id bigint NOT NULL,
    question_id bigint NOT NULL,
    choice text NOT NULL CHECK (choice IN ('A','B','C','D')),
    correct boolean NOT NULL,
    elapsed_ms integer NOT NULL CHECK (elapsed_ms BETWEEN 0 AND 86400000),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (user_id,event_id),
    FOREIGN KEY (paper_id,question_id) REFERENCES public.fluxexam_paper_questions(paper_id,question_id)
        ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS fluxexam_attempts_latest_idx ON public.fluxexam_attempts(user_id,question_id,id DESC);
CREATE INDEX IF NOT EXISTS fluxexam_attempts_paper_idx ON public.fluxexam_attempts(paper_id,question_id);
CREATE TABLE IF NOT EXISTS public.fluxexam_favorites (
    user_id bigint NOT NULL REFERENCES public.fluxword_users(id) ON DELETE CASCADE,
    question_id bigint NOT NULL REFERENCES public.fluxexam_questions(id),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(user_id,question_id)
);
CREATE INDEX IF NOT EXISTS fluxexam_favorites_question_idx ON public.fluxexam_favorites(question_id);

-- 同一账号的最新作答决定错题状态；每次尝试仍可回查。
CREATE OR REPLACE VIEW public.fluxexam_progress AS
    SELECT DISTINCT ON (user_id,question_id) user_id,question_id,correct,choice,created_at
    FROM public.fluxexam_attempts ORDER BY user_id,question_id,id DESC;

-- 管理员导入入口（调用者权限）。私有批次与共享批次分开去重。
CREATE OR REPLACE FUNCTION public.fluxexam_import(
    doc jsonb, owner_user bigint, share_note text DEFAULT ''
) RETURNS bigint LANGUAGE plpgsql AS $$
DECLARE
    batch text;
    digest bytea;
    existing public.fluxexam_import_batches%ROWTYPE;
    src bigint;
    paper bigint;
    item jsonb;
    material bigint;
    question bigint;
    pos integer := 0;
BEGIN
    IF jsonb_typeof(doc->'questions') IS DISTINCT FROM 'array'
       OR (doc - ARRAY['key','title','province','year','examType','level','source','kind','questions']) <> '{}'::jsonb
       OR EXISTS (SELECT FROM jsonb_each(doc - 'questions' - 'year')
                  WHERE jsonb_typeof(value)<>'string' OR btrim(value #>> '{}')='')
       OR NOT (jsonb_array_length(doc->'questions') BETWEEN 1 AND 500)
       OR coalesce(doc->>'key','') !~ '^[a-z0-9_-]{1,80}$'
       OR (owner_user IS NULL AND coalesce(btrim(share_note),'')='') THEN
        RAISE EXCEPTION '卷号、题量或共享依据无效';
    END IF;
    batch := coalesce(owner_user::text,'shared') || ':' || (doc->>'key');
    digest := sha256(convert_to(doc::text,'UTF8'));
    PERFORM pg_advisory_xact_lock(hashtextextended(batch,0));
    SELECT * INTO existing FROM public.fluxexam_import_batches WHERE batch_key=batch;
    IF FOUND THEN
        IF existing.checksum <> digest THEN
            RAISE EXCEPTION '卷号 % 已存在且内容不同，请使用新版本卷号',batch;
        END IF;
        RETURN existing.paper_id;
    END IF;
    INSERT INTO public.fluxexam_sources(label,kind,owner_id,permission_note)
    VALUES (doc->>'source',doc->>'kind',owner_user,share_note) RETURNING id INTO src;
    INSERT INTO public.fluxexam_papers(source_id,title,province,exam_year,exam_type,level)
    VALUES (src,doc->>'title',doc->>'province',(doc->>'year')::smallint,doc->>'examType',doc->>'level')
    RETURNING id INTO paper;

    FOR item IN SELECT value FROM jsonb_array_elements(doc->'questions') LOOP
        pos := pos+1;
        IF jsonb_typeof(item) <> 'object'
            OR (item - ARRAY['category','point','material','stem','options','answer','explanation']) <> '{}'::jsonb
            OR EXISTS (SELECT FROM jsonb_each(item - 'options') WHERE jsonb_typeof(value)<>'string')
            OR jsonb_typeof(item->'options') IS DISTINCT FROM 'array'
            OR (SELECT count(DISTINCT btrim(value #>> '{}')) FROM jsonb_array_elements(item->'options')
                WHERE jsonb_typeof(value)='string' AND btrim(value #>> '{}')<>'') <> 4 THEN
            RAISE EXCEPTION '第 % 题格式错误：只接受纯文字单选题和四个不同的选项',pos;
        END IF;
        material := NULL;
        IF item ? 'material' THEN
            INSERT INTO public.fluxexam_materials(content,fingerprint)
            VALUES (item->>'material',sha256(convert_to(item->>'material','UTF8')))
            ON CONFLICT (fingerprint) DO UPDATE SET fingerprint=excluded.fingerprint RETURNING id INTO material;
        END IF;
        -- 顺序、解析或答案有变化即保留独立版本，不能用新答案覆盖历史判分。
        INSERT INTO public.fluxexam_questions(material_id,category,knowledge_point,stem,options,answer,explanation,fingerprint)
        VALUES (material,item->>'category',item->>'point',item->>'stem',item->'options',item->>'answer',
                item->>'explanation',sha256(convert_to(item::text,'UTF8')))
        ON CONFLICT (fingerprint) DO UPDATE SET fingerprint=excluded.fingerprint RETURNING id INTO question;
        INSERT INTO public.fluxexam_paper_questions VALUES (paper,pos,question);
    END LOOP;
    INSERT INTO public.fluxexam_import_batches VALUES (batch,digest,paper);
    UPDATE public.fluxexam_papers SET published=true WHERE id=paper;
    RETURN paper;
END;
$$;
REVOKE ALL ON FUNCTION public.fluxexam_import(jsonb,bigint,text) FROM PUBLIC;
COMMIT;
