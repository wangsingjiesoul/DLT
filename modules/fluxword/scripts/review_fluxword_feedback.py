"""Review FluxWord corrections without automatically modifying public dictionary data."""
import argparse
import json
import os
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--id',type=int)
    parser.add_argument('--status',choices=['pending','accepted','resolved','rejected'])
    parser.add_argument('--resolution')
    args=parser.parse_args()
    if args.status and (not args.id or not args.resolution or len(args.resolution)>1000):
        parser.error('A status update requires --id and --resolution (1–1000 characters)')
    from server.config import load_env_file
    import psycopg
    load_env_file()
    url=os.environ.get('DATA_IMPORT_DATABASE_URL') or os.environ.get('DLT_DATABASE_URL')
    with psycopg.connect(url) as db:
        if args.status:
            if db.execute('UPDATE fluxword_content_feedback SET status=%s,resolution=%s,reviewed_at=clock_timestamp() WHERE id=%s',(args.status,args.resolution,args.id)).rowcount!=1:
                raise ValueError('Feedback not found')
        rows=db.execute("SELECT f.id,w.word,f.category,f.message,f.status,f.resolution FROM fluxword_content_feedback f JOIN fluxword_dictionary_words w ON w.id=f.word_id WHERE (%s::bigint IS NULL OR f.id=%s) AND (%s::bigint IS NOT NULL OR f.status='pending') ORDER BY f.id LIMIT 100",(args.id,args.id,args.id)).fetchall()
    print(json.dumps([dict(zip(['id','word','category','message','status','resolution'],row)) for row in rows],ensure_ascii=False,indent=2))

if __name__=='__main__':
    try:main()
    except Exception:
        print('Feedback review failed; check database configuration and the feedback identifier.',file=sys.stderr)
        raise SystemExit(1)
