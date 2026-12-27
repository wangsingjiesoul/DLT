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
COMMIT;
