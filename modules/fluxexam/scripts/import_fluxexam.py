"""向 FluxWord 所在的 PostgreSQL 导入一份 JSON 格式的行测练习卷。"""
import argparse
import json
import os
from pathlib import Path

import psycopg
from psycopg.types.json import Jsonb


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paper", type=Path)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--owner", type=int, help="私有卷所属的 FluxWord 账号 ID")
    scope.add_argument("--share-note", help="共享依据；仅用于已获授权或原创内容")
    parser.add_argument("--apply", action="store_true", help="确认写入；默认校验后回滚")
    args = parser.parse_args()
    dsn = os.getenv("FLUXEXAM_DATABASE_URL")
    if not dsn:
        parser.error("请设置 FLUXEXAM_DATABASE_URL，指向 FluxWord 所在库（非 JDBC URL）")
    doc = json.loads(args.paper.read_text(encoding="utf-8-sig"))
    with psycopg.connect(dsn) as db:
        paper_id, = db.execute("SELECT public.fluxexam_import(%s,%s,%s)",
                               (Jsonb(doc), args.owner, args.share_note or "")).fetchone()
        if not args.apply:
            db.rollback()
    print(f"{doc['title']}：{len(doc['questions'])} 题，" +
          (f"卷 ID {paper_id}" if args.apply else "校验通过，已回滚"))


if __name__ == "__main__":
    main()
