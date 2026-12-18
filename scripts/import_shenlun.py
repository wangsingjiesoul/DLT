"""Validate and import private essay editions. Dry run unless --apply is passed."""
import argparse
import os
import json
import hashlib
import re
import psycopg
from psycopg.types.json import Jsonb

if __package__:
    from .sync_shenlun import BASE,ROOT,MARKER
else:
    from sync_shenlun import BASE,ROOT,MARKER


def snapshot():
    info=json.loads((BASE/"current.json").read_text("utf8"))
    docs={}
    assets=set()
    for entry in info["files"]:
        digest=entry["digest"]
        if not re.fullmatch("[0-9a-f]{64}",digest):
            raise ValueError("卷摘要错误")
        data=(BASE/"ready"/(digest+".json")).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError("申论试卷内容已改变")
        doc=json.loads(data)
        if (doc["source_path"]!=entry["path"] or entry["path"] in docs or not doc["materials"]
                or [q["position"] for q in doc["questions"]]!=list(range(1,entry["count"]+1))):
            raise ValueError("试卷目录异常")
        docs[entry["path"]]=doc
        assets.update(MARKER.findall(data.decode()))
    if not docs or sum(len(d["questions"]) for d in docs.values())!=sum(info["counts"].values()):
        raise ValueError("试卷题量核对失败")
    return docs,assets


def load(db,username,batch):
    docs,assets=batch
    account=db.execute("SELECT id FROM public.fluxword_users WHERE username=%s",(username,)).fetchone()
    if not account:
        raise ValueError("未找到学习账号")
    uid=account[0]
    db.execute("SET LOCAL statement_timeout='300s'")
    db.execute("SET LOCAL lock_timeout='5s'")
    db.execute("CREATE TEMP TABLE essay_stage(payload jsonb NOT NULL) ON COMMIT DROP")
    db.execute("CREATE TEMP TABLE essay_assets(digest text PRIMARY KEY,content bytea) ON COMMIT DROP")
    known=set(r[0] for r in db.execute("SELECT digest FROM public.fluxexam_assets"))
    with db.cursor().copy("COPY essay_assets FROM STDIN (FORMAT BINARY)") as stream:
        stream.set_types(["text","bytea"])
        for i,digest in enumerate(sorted(assets-known),1):
            data=(ROOT/"images"/digest).read_bytes()
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError("题图摘要不一致")
            stream.write_row((digest,data))
            if i%500==0:
                print(f"暂存题图 {i}/{len(assets-known)}",flush=True)
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(f"essay:{uid}",))
    if not db.execute("SELECT 1 FROM public.fluxword_users WHERE id=%s AND username=%s FOR SHARE",
                      (uid,username)).fetchone():
        raise ValueError("目标学习账号已变化")
    existing={path:(sha,active) for path,sha,active in db.execute("""
        SELECT source_path,source_sha,published FROM public.fluxexam_essay_papers WHERE owner_id=%s
        """,(uid,))}
    added=0
    with db.cursor().copy("COPY essay_stage FROM STDIN") as stream:
        for path,doc in docs.items():
            if path in existing:
                if existing[path]!=(doc["source_sha"],True):
                    raise ValueError(f"{path} 版本变更或已下架，请人工复核")
                continue
            stream.write_row((Jsonb(doc),))
            added+=1
    db.execute("INSERT INTO public.fluxexam_assets SELECT * FROM essay_assets ON CONFLICT DO NOTHING")
    db.execute("""
        WITH new AS (
          INSERT INTO public.fluxexam_essay_papers
            (owner_id,source_path,source_sha,title,province,exam_year,level,materials,published)
          SELECT %s,payload->>'source_path',payload->>'source_sha',payload->>'title',payload->>'province',
            (payload->>'exam_year')::int,payload->>'level',payload->'materials',true FROM essay_stage
          RETURNING id,source_path
        )
        INSERT INTO public.fluxexam_essay_questions(paper_id,position,category,prompt,word_limit,reference_text)
        SELECT new.id,(q->>'position')::int,q->>'category',q->>'prompt',(q->>'word_limit')::int,q->>'reference_text'
        FROM new JOIN essay_stage s ON s.payload->>'source_path'=new.source_path
        CROSS JOIN LATERAL jsonb_array_elements(s.payload->'questions') AS q
        """,(uid,))
    actual=dict(db.execute("""
        SELECT p.source_path,count(*) FROM public.fluxexam_essay_papers p
        JOIN public.fluxexam_essay_questions q ON p.id=q.paper_id
        WHERE p.published AND p.owner_id=%s GROUP BY p.source_path
        """,(uid,)).fetchall())
    if any(actual.get(k)!=len(d["questions"]) for k,d in docs.items()):
        raise ValueError("申论逐卷题量校验失败")
    print(f"新增 {added} 卷，核对 {len(docs)} 卷、{sum(actual[k] for k in docs)} 题、{len(assets)} 张图")


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username",required=True)
    parser.add_argument("--apply",action="store_true")
    args=parser.parse_args()
    if not os.getenv("FLUXEXAM_DATABASE_URL"):
        parser.error("请设置 FLUXEXAM_DATABASE_URL")
    batch=snapshot()
    try:
        with psycopg.connect(os.environ["FLUXEXAM_DATABASE_URL"],connect_timeout=8) as db:
            load(db,args.username,batch)
            if not args.apply:
                db.rollback()
    except psycopg.Error as e:
        raise SystemExit(f"申论导入失败，请核对连接和 023 迁移。SQLSTATE {e.sqlstate}") from None
    print("已提交" if args.apply else "预检已回滚")
