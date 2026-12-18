"""Load a reviewed national snapshot into one account. Dry run by default."""
import argparse
import hashlib
import json
import os
import re

import psycopg

if __package__:
    from .sync_national import ROOT, IMAGES, MARKER
else:
    from sync_national import ROOT, IMAGES, MARKER


def _ordered_fields(record):
    # The import function hashes jsonb::text. Only use this ordering for a cache hit.
    return {k:record[k] for k in sorted(record, key=lambda s:(len(s.encode()), s))}


def stage_rows(documents, known):
    for text in documents:
        packet = json.loads(text, object_hook=_ordered_fields)
        doc = packet["doc"]
        code = doc["key"]
        cached = known.get(code)
        if cached is not None and hashlib.sha256(json.dumps(doc, ensure_ascii=False).encode()).digest() == cached:
            yield code, doc["province"], json.dumps(packet["numbers"]), cached, None
        else:
            # For new/changed papers the server always checks the original document.
            yield code, doc["province"], json.dumps(packet["numbers"]), None, text


def read_snapshot(root=ROOT):
    report = json.loads((root/"current.json").read_text("utf8"))
    images = set()
    documents = []
    for entry in report["files"]:
        digest = entry["digest"]
        if not re.fullmatch("[a-f0-9]{64}",digest):
            raise ValueError("摘要无效")
        data = (root/"ready"/(digest+".json")).read_bytes()
        if hashlib.sha256(data).hexdigest()!=digest:
            raise ValueError("待导入卷已改变")
        text = data.decode()
        packet = json.loads(text)
        doc = packet["doc"]
        nums = packet["numbers"]
        if (doc["kind"]!="recalled" or not re.fullmatch(r"cn-20\d\d-[a-f0-9]{12}",doc["key"])
                or doc["key"]!=entry["key"] or packet["path"]!=entry["path"]
                or not nums or nums!=sorted(set(nums)) or min(nums)<1
                or len(nums)!=entry["count"] or len(nums)!=len(doc["questions"])):
            raise ValueError(f"卷号或题量异常：{entry['path']}")
        images.update(MARKER.findall(text))
        documents.append(text)
    if not documents or len(images)!=report["images"]:
        raise ValueError("候选卷或配图清单不符")
    return report,documents,images


def load(db, username, snapshot):
    report,documents,images = snapshot
    account = db.execute("SELECT id FROM public.fluxword_users WHERE username=%s",(username,)).fetchone()
    if not account:
        raise ValueError("该学习账号不存在")
    owner = account[0]
    db.execute("SET LOCAL lock_timeout='5s'")
    db.execute("SET LOCAL statement_timeout='300s'")
    db.execute("""CREATE TEMP TABLE exam_stage (
        packet jsonb, paper_id bigint, fresh boolean DEFAULT false, cached bytea,
        code text PRIMARY KEY, nums jsonb NOT NULL, region text NOT NULL
    ) ON COMMIT DROP""")
    db.execute("CREATE TEMP TABLE exam_images (digest text PRIMARY KEY, content bytea) ON COMMIT DROP")
    known_papers = dict(db.execute("""
        SELECT split_part(b.batch_key,':',2), b.checksum
        FROM public.fluxexam_import_batches b
        JOIN public.fluxexam_papers p ON p.id=b.paper_id
        JOIN public.fluxexam_sources s ON s.id=p.source_id
        WHERE s.owner_id=%s AND p.published AND starts_with(b.batch_key,%s)
        """, (owner,f"{owner}:cn-")).fetchall())
    known = {r[0] for r in db.execute("SELECT digest FROM public.fluxexam_assets")}
    with db.cursor().copy("COPY exam_images FROM STDIN (FORMAT BINARY)") as stream:
        stream.set_types(["text","bytea"])
        for i,digest in enumerate(sorted(images-known),1):
            data = (IMAGES/digest).read_bytes()
            if hashlib.sha256(data).hexdigest()!=digest:
                raise ValueError("图像已改变")
            stream.write_row((digest,data))
            if i%1000==0:
                print(f"暂存配图 {i}/{len(images-known)}",flush=True)
    sent = 0
    with db.cursor().copy("COPY exam_stage(code,region,nums,cached,packet) FROM STDIN") as stream:
        for row in stage_rows(documents,known_papers):
            stream.write_row(row)
            sent += row[-1] is not None
    print(f"本次传输试卷正文 {sent}/{len(documents)}",flush=True)

    db.execute("ANALYZE exam_stage")
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(f"henan:{owner}",))
    if not db.execute("SELECT id FROM public.fluxword_users WHERE id=%s AND username=%s FOR SHARE",
                      (owner,username)).fetchone():
        raise ValueError("账号已变化")
    db.execute("INSERT INTO public.fluxexam_assets SELECT * FROM exam_images ON CONFLICT DO NOTHING")
    db.execute("""
        UPDATE exam_stage t SET paper_id=b.paper_id FROM public.fluxexam_import_batches b
        JOIN public.fluxexam_papers p ON p.id=b.paper_id
        JOIN public.fluxexam_sources s ON s.id=p.source_id
        WHERE b.batch_key=%s || t.code AND p.published AND s.owner_id=%s
          AND b.checksum=coalesce(t.cached,sha256(convert_to((t.packet->'doc')::text,'UTF8')))
        """,(f"{owner}:",owner))
    if db.execute("SELECT 1 FROM exam_stage WHERE packet IS NULL AND paper_id IS NULL LIMIT 1").fetchone():
        raise ValueError("试卷状态在同步期间发生变化，已停止，请重新核对")
    added = db.execute("""
        UPDATE exam_stage SET paper_id=public.fluxexam_import(packet->'doc',%s), fresh=true
        WHERE paper_id IS NULL
        """,(owner,)).rowcount
    db.execute("CREATE UNIQUE INDEX ON exam_stage(paper_id)")
    db.execute("""
        UPDATE public.fluxexam_paper_questions pq
        SET source_no=(t.nums->>(pq.position-1))::int
        FROM exam_stage t WHERE t.paper_id=pq.paper_id AND t.fresh
        """)
    # Only retire a previous private text edition if every original question ID survives.
    legacy = db.execute("""
        SELECT b.paper_id, t.paper_id FROM exam_stage t JOIN public.fluxexam_import_batches b
          ON b.batch_key=%s || substring(t.code FROM 4)
        JOIN public.fluxexam_papers p ON p.id=b.paper_id
        JOIN public.fluxexam_sources s ON s.id=p.source_id
        WHERE s.owner_id=%s AND p.published AND p.province='河南' AND t.region='河南'
        """,(f"{owner}:henan-",owner)).fetchall()
    for old,new in legacy:
        missing = db.execute("""
            SELECT question_id FROM public.fluxexam_paper_questions WHERE paper_id=%s
            EXCEPT SELECT question_id FROM public.fluxexam_paper_questions WHERE paper_id=%s
            """,(old,new)).fetchall()
        if missing:
            raise ValueError(f"旧卷 {old} 有 {len(missing)} 题无法保留，停止切换")
    if legacy:
        db.execute("UPDATE public.fluxexam_papers SET published=false WHERE id=ANY(%s)",([p[0] for p in legacy],))
    actual = db.execute("""
        SELECT count(distinct p.id),count(*),count(distinct pq.question_id),count(distinct p.province)
        FROM exam_stage t JOIN public.fluxexam_papers p ON p.id=t.paper_id
        JOIN public.fluxexam_sources s ON s.id=p.source_id
        JOIN public.fluxexam_paper_questions pq ON pq.paper_id=p.id
        WHERE s.owner_id=%s AND p.published AND s.kind='recalled'
          AND pq.source_no=(t.nums->>(pq.position-1))::int
        """,(owner,)).fetchone()
    expected = (len(documents),report["positions"],report["unique"],len(report["areas"]))
    if actual!=expected:
        raise ValueError(f"逐卷归属、题号或数量不符：{actual} / {expected}")
    print("新增卷",added,"切换旧卷",len(legacy),"卷、题位、去重题、地区",actual,flush=True)
    return actual


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username",required=True)
    parser.add_argument("--apply",action="store_true")
    args = parser.parse_args()
    dsn = os.getenv("FLUXEXAM_DATABASE_URL")
    if not dsn:
        parser.error("请设置 FLUXEXAM_DATABASE_URL")
    snapshot = read_snapshot()
    with psycopg.connect(dsn,connect_timeout=8) as db:
        load(db,args.username,snapshot)
        if not args.apply:
            db.rollback()
    print("已提交" if args.apply else "预检已回滚")


if __name__=="__main__":
    try:
        main()
    except psycopg.Error as e:
        raise SystemExit(f"数据库操作失败，检查连接、022 迁移或旧卷冲突。SQLSTATE: {e.sqlstate}") from None
