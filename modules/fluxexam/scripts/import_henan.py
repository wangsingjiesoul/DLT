"""Import the checked Henan text selection into one private study account only."""
import argparse
import hashlib
import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb

if __package__:
    from .sync_henan import HOME, index, parse_paper
else:
    from sync_henan import HOME, index, parse_paper


def selection(root, year=None):
    current = json.loads((root/"current.json").read_text("utf-8"))
    rows = index(b"\n".join(json.dumps(row).encode() for row in current["papers"].values()))
    if sorted(row["source"] for row in current["review"]) != sorted(rows):
        raise ValueError("核对表与原卷目录不一致")
    papers = []
    for entry in current["review"]:
        row = rows[entry["source"]]
        if row["subject"] != "行测" or (year and int(row["year"]) != year):
            continue
        raw = root/"raw"/row["sha256"]/Path(row["path"]).name
        data = raw.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("原文已改变，请重新同步")
        doc, _ = parse_paper(data.decode("utf-8"),row)
        candidate = root/"candidates"/row["sha256"]/(doc["key"]+".json")
        body = candidate.read_bytes()
        if hashlib.sha256(body).hexdigest() != entry["sha256"] or json.loads(body) != doc:
            raise ValueError("候选与核对表不一致，请重新同步")
        papers.append(doc)
    if not papers or len(papers) != len({p["key"] for p in papers}):
        raise ValueError("无匹配试卷或卷号重复")
    return papers


def import_private(db, papers, username):
    user = db.execute("SELECT id FROM public.fluxword_users WHERE username=%s", (username,)).fetchone()
    if not user:
        raise ValueError("找不到指定账号，请先注册或核实数据库")
    owner = user[0]
    db.execute("SET LOCAL lock_timeout='5s'")
    db.execute("SET LOCAL statement_timeout='30s'")
    db.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s,0))",(f"henan:{owner}",))
    added, unchanged = 0, 0
    for doc in papers:
        # Existing papers stay immutable. Never automatically republish a withdrawn paper.
        key = f"{owner}:{doc['key']}"
        result = db.execute("""
            SELECT b.checksum=sha256(convert_to(%s::jsonb::text,'UTF8')),
                   s.owner_id=%s AND p.published AND s.kind='recalled'
            FROM public.fluxexam_import_batches b
            JOIN public.fluxexam_papers p ON p.id=b.paper_id
            JOIN public.fluxexam_sources s ON s.id=p.source_id WHERE b.batch_key=%s
            """, (Jsonb(doc),owner,key)).fetchone()
        if result:
            if result != (True, True):
                raise ValueError(f"{doc['key']} 已变更或下架，整批回滚；请核对原文和版本")
            unchanged += 1
            continue
        paper_id, = db.execute("SELECT public.fluxexam_import(%s,%s)",(Jsonb(doc),owner)).fetchone()
        count, = db.execute("""
            SELECT count(*) FROM public.fluxexam_papers p
            JOIN public.fluxexam_sources s ON s.id=p.source_id
            JOIN public.fluxexam_paper_questions pq ON pq.paper_id=p.id
            WHERE p.id=%s AND s.owner_id=%s AND p.published AND s.kind='recalled'
            """,(paper_id,owner)).fetchone()
        if count != len(doc["questions"]):
            raise ValueError("题量或权限校验失败")
        added += count
    return added, unchanged


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--username",required=True,help="精确匹配 FluxWord 用户名，只创建私有卷")
    parser.add_argument("--year",type=int,help="只选指定年份")
    parser.add_argument("--apply",action="store_true",help="确认导入，省略时回滚")
    args = parser.parse_args()
    dsn = os.getenv("FLUXEXAM_DATABASE_URL")
    if not dsn:
        parser.error("需要显式设置 FLUXEXAM_DATABASE_URL")
    papers = selection(HOME,args.year)
    with psycopg.connect(dsn,connect_timeout=8) as db:
        added, unchanged = import_private(db,papers,args.username)
        if not args.apply:
            db.rollback()
    print(f"{'已提交' if args.apply else '预检已回滚'}：新增 {len(papers)-unchanged} 卷、{added} 个题位，跳过 {unchanged} 卷")


if __name__ == "__main__":
    try:
        main()
    except psycopg.Error as error:
        raise SystemExit(f"导入失败，请核对目标库、权限和 020 迁移。SQLSTATE: {error.sqlstate}") from None
