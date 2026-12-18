"""Loopback-only verification for essay isolation, idempotency and random filters."""
from datetime import datetime, timezone, timedelta
from pathlib import Path
from uuid import uuid4
import psycopg
from psycopg.types.json import Jsonb
from preview_fluxexam_private import request,signup


def check():
    owner,other=signup(),signup()
    token=owner["token"]
    pwd=Path("runtime/fluxexam-dev/db-pass").read_text().strip()
    with psycopg.connect(host="127.0.0.1",port=55463,dbname="postgres",user="exam_dev",password=pwd) as db:
        paper,=db.execute("""
          INSERT INTO fluxexam_essay_papers(owner_id,source_path,source_sha,title,province,exam_year,level,materials,published)
          VALUES (%s,'fixture',repeat('a',64),'申论测试','河南',2026,'测试',%s,true) RETURNING id
          """,(owner["user"]["id"],Jsonb(["材料"])) ).fetchone()
        q,=db.execute("""
          INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,reference_text)
          VALUES (%s,1,'归纳概括','测试题','参考作答') RETURNING id
          """,(paper,)).fetchone()
        second,=db.execute("""
          INSERT INTO fluxexam_essay_papers(owner_id,source_path,source_sha,title,province,exam_year,level,materials,published)
          VALUES (%s,'national',repeat('b',64),'同题异卷','国考',2026,'测试',%s,true) RETURNING id
          """,(owner["user"]["id"],Jsonb(["材料"])) ).fetchone()
        db.execute("""
          INSERT INTO fluxexam_essay_questions(paper_id,position,category,prompt,reference_text)
          VALUES (%s,2,'归纳概括','测试题','参考作答')
          """,(second,))
    endpoint=f"exam/essays/{q}"
    study = "exam/plan"
    settings = dict(examDate=None, choiceGoal=5, essayGoal=1, version=0)
    initial = request(study, token, settings, "PUT")
    assert initial["nextEssay"]["id"] in {item["id"] for item in request("exam/essays", token)}
    assert request(study, token, settings, "PUT") == initial
    request(study, token, dict(settings, choiceGoal=6), "PUT", 409)
    request(study, token, dict(settings, essayGoal=11), "PUT", 400)
    request(study, token, dict(settings, examDate="bad"), "PUT", 400)
    assert request(study, other["token"])["settings"]["version"] == 0
    assert "reference_text" not in request(endpoint,token)
    request(endpoint,other["token"],expected=404)
    draw=dict(subject="essay",regions=["河南","国考"],categories=["归纳概括"],onlyNew=True,limit=10)
    assert [r["id"] for r in request("exam/random",token,draw)["rows"]]==[q]
    assert len(request("exam/essays",token))==2
    assert request("exam/random",token,dict(draw,limit=0))["groups"]==[dict(category="归纳概括",total=1)]
    assert not request("exam/random",other["token"],draw)["rows"]
    assert not request("exam/random",token,dict(draw,regions=["河北"]))["rows"]
    assert [r["id"] for r in request("exam/random",token,dict(draw,limit=200))["rows"]]==[q]
    request("exam/random",token,dict(draw,limit=201),expected=400)
    draft=dict(body="第一版",marks=[],elapsedMs=5000,version=0)
    request(endpoint,other["token"],draft,expected=404)
    assert request(endpoint,token,draft)["version"]==1
    assert request(study, token)["essays"] == 0
    assert request(study, token)["nextEssay"]["id"] == q
    request(endpoint,token,draft,expected=409)
    submit=dict(draft,body="最终版",version=1,elapsedMs=7250,eventId=str(uuid4()))
    result=request(endpoint,token,submit)
    assert request(endpoint,token,submit)==result
    assert request(study, token)["essays"] == 1
    assert request(study, token)["nextEssay"] is None
    request(endpoint,token,dict(submit,body="其他内容"),expected=409)
    assert request(endpoint,token)["body"]==""
    assert not request("exam/random",token,draw)["rows"]
    day=datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    page=request("exam/history/essay?day="+day,token)
    assert page["totals"]==dict(total=1,duration=7250)
    assert not request("exam/history/essay?day=2000-01-01",token)["rows"]
    detail="exam/history/essay/"+str(result["attempt"])
    request(detail,other["token"],expected=404)
    answer=request(detail,token)
    assert answer["body"]=="最终版" and answer["reference_text"]=="参考作答"
    assert answer["elapsed_ms"]==7250 and not answer["reviewEnabled"]
    request("exam/essays/review/"+str(result["attempt"]),token,{},"POST",expected=503)
    # Exercise the lazy choice endpoint against a private paper.
    with psycopg.connect(host="127.0.0.1",port=55463,dbname="postgres",user="exam_dev",password=pwd) as db:
        private=dict(key="random-fixture",title="测试",province="河南",year=2026,examType="省考",
            level="通用",source="fixture",kind="original",questions=[
                dict(category="测试题型",point="测试",stem="10+2",options=["10","11","12","13"],
                     answer="C",explanation="测试解析")])
        paper_id,=db.execute("SELECT fluxexam_import(%s,%s)",(Jsonb(private),owner["user"]["id"])).fetchone()
        question_id,=db.execute("SELECT question_id FROM fluxexam_paper_questions WHERE paper_id=%s",(paper_id,)).fetchone()
    choice_draw=dict(draw,subject="choice",categories=["测试题型"],limit=200)
    rows=request("exam/random",token,choice_draw)["rows"]
    assert len(rows)==1 and rows[0]["id"]==question_id
    assert not any(k in rows[0] for k in ("stem","material","answer","explanation","a"))
    ref=dict(id=question_id,paper_id=paper_id)
    batch="exam/random/batch"
    content,=request(batch,token,dict(questions=[ref]))
    assert content["stem"]=="10+2" and content["c"]=="12"
    assert "answer" not in content and "explanation" not in content
    request(batch,other["token"],dict(questions=[ref]),expected=404)
    request(batch,token,dict(questions=[dict(ref,id=question_id+1000000)]),expected=404)
    request(batch,token,dict(questions=[dict(ref,id=question_id+i) for i in range(21)]),expected=400)
    request(batch,token,dict(questions=[ref,ref]),expected=400)
    overview = request("exam/overview",token)
    assert overview["today"] == overview["wrong"] == 0
    plan = "exam/adaptive?limit=5"
    request("exam/adaptive?limit=21",token,expected=400)
    answer_path = f"exam/papers/{paper_id}/{question_id}/answer"
    for choice,elapsed,reason in [("A",5000,"retry"),("C",91000,"speed")]:
        request(answer_path,token,dict(choice=choice,elapsedMs=elapsed,eventId=str(uuid4())))
        selected = request(plan,token)
        assert len({item["id"] for item in selected}) == len(selected) <= 5
        assert selected[0]["id"] == question_id and selected[0]["reason"] == reason
        assert not any("answer" in item or "explanation" in item for item in selected)
    assert request("exam/overview",token) == dict(overview,done=1,today=1)
    assert request(study, token)["choices"] == 1
    assert all(row["id"] != question_id for row in request(plan+"&daily=true", token))
    assert all(item["id"] != question_id for item in request(plan,other["token"]))
    assert request("exam/overview",other["token"])["done"] == 0
    print("OK: 200-question limit, metadata-only random draw, bounded and isolated content requests")
    print("OK: isolated drafts, stale-version rejection, idempotent submission, recorded time and date, unseen filter")


if __name__=="__main__":
    check()
