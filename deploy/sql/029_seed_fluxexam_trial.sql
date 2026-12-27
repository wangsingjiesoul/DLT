-- Optional after 021 and 025. Only the built-in original sample qualifies.
BEGIN;
UPDATE public.fluxexam_papers p SET trial=true
FROM public.fluxexam_sources s, public.fluxexam_import_batches b
WHERE p.source_id=s.id AND b.paper_id=p.id AND b.batch_key='shared:henan-practice-01'
  AND s.owner_id IS NULL AND s.kind='original' AND s.label='知岸原创'
  AND s.permission_note='本项目自编练习，供站内账号共享' AND p.published;
WITH paper AS (
    INSERT INTO public.fluxexam_essay_papers
        (source_path,source_sha,title,province,exam_year,level,materials,published,permission_note)
    VALUES ('original-community-reading-v1',encode(sha256(convert_to('original-community-reading-v1','UTF8')),'hex'),
        '社区阅读服务 · 原创练习','河南',2026,'通用',
        '["松溪社区的自习室早九点开门、下午五点关门。居民留言说，下班后只能隔着玻璃看书架。周末有的座位放着书包，半天见不到人。社区尝试推出手机预约，几位老人却因不会使用小程序而在门外等候。","邻近社区将晚上值班交给轮班志愿者，空座超过半小时就重新开放，在服务台保留了一部分现场登记的名额。"]',
        true,'知岸自编虚构材料及参考要点，供站内免费练习')
    ON CONFLICT DO NOTHING RETURNING id
)
INSERT INTO public.fluxexam_essay_questions(paper_id,position,category,prompt,word_limit,reference_text)
SELECT id,1,'提出对策','结合两则材料，针对松溪社区自习室使用中存在的问题提出改进建议。要求具体可行，不超过 150 字。',150,
    '一、招募和培训志愿者轮班，延长工作日夜间开放时间。二、设置临时离座时限，超时释放座位并及时更新余位。三、保留现场名额，由服务台协助登记，为不熟悉手机操作的居民提供便利。'
FROM paper;

-- Register both original editions for the same retirement and republishing workflow as imports.
INSERT INTO public.fluxexam_publications(subject,document,permission_note,status,trial,paper_id)
SELECT 'choice',jsonb_build_object(
    'key','henan-practice-01','title',p.title,'province',p.province,'year',p.exam_year,
    'examType',p.exam_type,'level',p.level,'source',s.label,'kind',s.kind,
    'questions',jsonb_agg(jsonb_strip_nulls(jsonb_build_object(
        'category',q.category,'point',q.knowledge_point,'material',m.content,'stem',q.stem,
        'options',q.options,'answer',q.answer,'explanation',q.explanation)) ORDER BY pq.position)),
    s.permission_note,'published',true,p.id
FROM public.fluxexam_papers p
JOIN public.fluxexam_sources s ON s.id=p.source_id
JOIN public.fluxexam_import_batches b ON b.paper_id=p.id
JOIN public.fluxexam_paper_questions pq ON pq.paper_id=p.id
JOIN public.fluxexam_questions q ON q.id=pq.question_id
LEFT JOIN public.fluxexam_materials m ON m.id=q.material_id
WHERE b.batch_key='shared:henan-practice-01' AND s.owner_id IS NULL AND p.trial AND p.published
GROUP BY p.id,s.id
ON CONFLICT (subject,paper_id) DO NOTHING;

INSERT INTO public.fluxexam_publications(subject,document,permission_note,status,paper_id)
SELECT 'essay',jsonb_build_object(
    'title',p.title,'province',p.province,'year',p.exam_year,'level',p.level,'materials',p.materials,
    'questions',jsonb_agg(jsonb_build_object(
        'category',q.category,'prompt',q.prompt,'wordLimit',q.word_limit,
        'reference',q.reference_text) ORDER BY q.position)),
    p.permission_note,'published',p.id
FROM public.fluxexam_essay_papers p
JOIN public.fluxexam_essay_questions q ON q.paper_id=p.id
WHERE p.source_path='original-community-reading-v1' AND p.owner_id IS NULL AND p.published
GROUP BY p.id
ON CONFLICT (subject,paper_id) DO NOTHING;
COMMIT;
