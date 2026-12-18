"""Check and cache national essay papers. No database or model calls."""
import argparse
import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen

if __package__:
    from .sync_national import ROOT, HOME, REPO, IMAGE, MARKER, save, write_json
    from .sync_henan import plain
else:
    from sync_national import ROOT, HOME, REPO, IMAGE, MARKER, save, write_json
    from sync_henan import plain

BASE = ROOT/"shenlun"


def get(url, limit=5000000):
    with urlopen(Request(url, headers={"User-Agent":"FluxExam-study-sync"}),timeout=12) as resp:
        data = resp.read(limit+1)
        if len(data)>limit:
            raise ValueError("文件过大")
        return data


def manifest(data):
    result = {}
    for line in data.splitlines():
        row = json.loads(line)
        if row["subject"] != "申论":
            continue
        path = row["path"]
        m = re.fullmatch(r"(国考|省考/(\w+))/(20\d\d)/申论-([\w（）()、+-]+)\.md",path)
        if (not m or (m[2] or "国考",m[3]) != (row["area"],row["year"]) or path in result
                or not re.fullmatch("[a-f0-9]{64}",row["sha256"])):
            raise ValueError("申论清单路径或摘要异常")
        result[path]=row
    if not result:
        raise ValueError("未发现申论试卷")
    return result


def sync(pinned=None):
    if pinned:
        rev, blob = pinned
        data = base64.b64decode(blob["content"])
        if hashlib.sha1(f"blob {len(data)}\0".encode()+data).hexdigest()!=blob["sha"]:
            raise ValueError("清单校验失败")
    else:
        api = "https://api.github.com/repos/"+REPO
        rev = json.loads(get(api+"/commits/main"))["sha"]
        if not re.fullmatch("[a-f0-9]{40}",rev):
            raise ValueError("无效的上游版本")
        data = get(f"https://cdn.jsdelivr.net/gh/{REPO}@{rev}/catalog/manifest.jsonl",16000000)
    rows = manifest(data)
    previous = BASE/"download.json"
    old = json.loads(previous.read_text("utf8"))["rows"] if previous.exists() else {}
    def cache(entry):
        path,row=entry
        digest = row["sha256"]
        target = BASE/"raw"/(digest+".md")
        local = HOME/"raw"/digest/Path(path).name
        for file in [target,local] if HOME.parent==ROOT.parent else [target]:
            if file.exists() and hashlib.sha256(file.read_bytes()).hexdigest()==digest:
                if file!=target:
                    save(target,file.read_bytes())
                return "cached"
        for host in ("cdn","fastly","gcore","api"):
            try:
                if host=="api":
                    blob=json.loads(get(f"https://api.github.com/repos/{REPO}/contents/{quote(path)}?ref={rev}"))
                    raw=base64.b64decode(blob["content"])
                else:
                    raw = get(f"https://{host}.jsdelivr.net/gh/{REPO}@{rev}/"+quote(path))
                if hashlib.sha256(raw).hexdigest()==digest:
                    raw.decode("utf8")
                    save(target,raw)
                    return "fetched"
            except (OSError,ValueError):
                continue
        return "failed"
    state=Counter()
    with ThreadPoolExecutor(max_workers=12) as pool:
        for n,status in enumerate(pool.map(cache,rows.items()),1):
            state[status]+=1
            if n%100==0 or n==len(rows):
                print(n,dict(state),flush=True)
    info={"revision":rev,"rows":rows}
    if state["failed"]:
        write_json(BASE/"incomplete.json",info)
        raise ValueError("部分文件下载失败，已保留缓存供重试")
    changes={"added":sorted(rows.keys()-old.keys()),"removed":sorted(old.keys()-rows.keys()),
             "changed":sorted(k for k in rows.keys() & old.keys() if old[k]["sha256"]!=rows[k]["sha256"])}
    if any(changes.values()):
        write_json(BASE/"changes.json",dict(revision=rev,**changes))
    write_json(previous,info)


def raw(row):
    data=(BASE/"raw"/(row["sha256"]+".md")).read_bytes()
    if hashlib.sha256(data).hexdigest()!=row["sha256"]:
        raise ValueError("申论原文摘要不匹配")
    return data.decode().replace("\r\n","\n")


def collect(report):
    rev=report["revision"]
    urls={}
    for material in (True,False):
        for path,row in report["rows"].items():
            parts=raw(row).partition("## 题目")
            for rel,digest in IMAGE.findall(parts[0 if material else 2]):
                urls.setdefault(digest,quote(Path(path).parent.as_posix()+"/"+rel))
    def download(pair):
        digest,rel=pair
        target=ROOT/"images"/digest
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==digest:
            return "cached"
        for host in ("cdn","fastly","gcore","api"):
            try:
                if host=="api":
                    blob=json.loads(get(f"https://api.github.com/repos/{REPO}/contents/{rel}?ref={rev}"))
                    data=base64.b64decode(blob["content"])
                else:
                    data=get(f"https://{host}.jsdelivr.net/gh/{REPO}@{rev}/{rel}",4194304)
                if (hashlib.sha256(data).hexdigest()==digest and
                        data.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff"))):
                    save(target,data)
                    return "fetched"
            except (OSError,ValueError,KeyError):
                continue
        return "failed"
    state=Counter()
    with ThreadPoolExecutor(max_workers=24) as pool:
        for n,status in enumerate(pool.map(download,urls.items()),1):
            state[status]+=1
            if n%250==0 or n==len(urls):
                print(n,dict(state),flush=True)
    if state["failed"]:
        raise ValueError("配图下载未完成，保留上一次候选清单。请重试。")


def category(point,prompt):
    if point=="文章写作题" or re.search("自拟题目|自拟标题|写一篇文章|一篇议论文",prompt):
        return "文章写作"
    if point in ("总结类","宣传类","方案类","公文写作题") or re.search("提纲|建议书|发言稿|倡议书|短评|简报|写一篇|拟写|撰写",prompt):
        return "公文写作"
    if point=="提出对策类" or re.search("提出.{0,12}(建议|措施|对策)",prompt):
        return "提出对策"
    if point in ("词句解释类","评论类","观点现象分析类","对比分析类","焦点阐释类") or re.search("分析|理解|解释|评析|谈谈你的看法",prompt):
        return "综合分析"
    return "归纳概括"


def word_limit(prompt):
    value=re.sub(r"\s+","",prompt)
    limits=re.findall(r"(?:不超过|至多|最多|不多于|限于|不得超过|[-—～~至])(\d{2,4})字|(\d{2,4})字(?:以内|以下)",value)
    if len(limits)==1:
        return int(limits[0][0] or limits[0][1])
    return None


def parse(text,row,available):
    if "[[img:" in text:
        raise ValueError("原文含保留标记")
    text=IMAGE.sub(lambda m:f"[[img:{m[2]}]]",text)
    _,_,body=text.partition("\n## 给定材料")
    materials,sep,content=body.partition("\n## 题目")
    if not sep:
        raise ValueError("材料或题目章节缺失")
    sections=re.split(r"(?m)^### 材料 (\d+)[ \t]*$",materials)
    if list(map(int,sections[1::2]))!=list(range(1,len(sections)//2+1)):
        raise ValueError("材料序号异常")
    parts=[plain(t) for t in sections[2::2]]
    if not parts or any(not t or "正在全力以赴征集" in t for t in parts):
        raise ValueError("缺少材料")
    if any(i not in available for i in MARKER.findall(materials)) or "![" in materials or "<img" in materials:
        raise ValueError("材料缺图")
    refs={}
    for number,t in re.findall(r"<details>\s*<summary>第 (\d+) 题[^<]*</summary>(.*?)</details>",content,re.S):
        if int(number) in refs:
            raise ValueError("重复参考答案")
        answer=re.split(r"(?m)^\*\*(?:考点|来源|证明|解析状态)[：*]",t)[0]
        answer=re.sub(r"(?m)^\*\*参考答案（[^\n]*）\*\*","",answer)
        answer=re.sub(r"\*\*解析\*\*\s*$","",answer.strip())
        answer=MARKER.sub(lambda m:m[0] if m[1] in available else "【参考插图暂缺】",answer)
        point=re.search(r"(?m)^\*\*考点\*\*：([^、\n]+)",t)
        refs[int(number)]=(plain(answer),point[1] if point else "")
    prompts=re.split(r"(?m)^### 第 (\d+) 题[ \t]*$",content.partition("\n## 参考答案")[0])
    if list(map(int,prompts[1::2]))!=list(range(1,row["declared_questions"]+1)):
        raise ValueError("题号不连续")
    qs=[]
    for n,t in zip(prompts[1::2],prompts[2::2]):
        prompt=plain(t.partition("<details>")[0])
        if not prompt or "正在全力以赴" in prompt or "![" in prompt or any(i not in available for i in MARKER.findall(prompt)):
            raise ValueError("题干缺失")
        answer,point=refs.get(int(n),("",""))
        qs.append(dict(position=int(n),category=category(point,prompt),prompt=prompt,
                       word_limit=word_limit(prompt),reference_text=answer))
    region=row["area"]
    level=Path(row["path"]).stem.split("-",1)[1]
    return dict(title=f"{row['year']} {region}申论 · {level}",province=region,exam_year=int(row["year"]),
                level=level,source_path=row["path"],source_sha=row["sha256"],materials=parts,questions=qs)


def prepare(report):
    required={d for row in report["rows"].values() for _,d in IMAGE.findall(raw(row))}
    available={d for d in required if (ROOT/"images"/d).exists() and
               hashlib.sha256((ROOT/"images"/d).read_bytes()).hexdigest()==d}
    if available!=required:
        raise ValueError("缺少校验通过的申论配图")
    ready,issues,counts=[],{},Counter()
    for path,row in report["rows"].items():
        try:
            paper=parse(raw(row),row,available)
        except ValueError as error:
            issues[path]=str(error)
            continue
        data=json.dumps(paper,ensure_ascii=False,separators=(",",":")).encode()
        digest=hashlib.sha256(data).hexdigest()
        target=BASE/"ready"/(digest+".json")
        if not target.exists() or target.read_bytes()!=data:
            save(target,data)
        counts.update(q["category"] for q in paper["questions"])
        ready.append(dict(path=path,digest=digest,count=len(paper["questions"]),
                          refs=sum(bool(q["reference_text"]) for q in paper["questions"])))
    if not ready:
        raise ValueError("没有可导入的申论卷")
    print("试卷",len(ready),"有参考答案",sum(p["refs"] for p in ready),dict(counts),"排除",Counter(issues.values()))
    write_json(BASE/"review.json",issues)
    write_json(BASE/"current.json",dict(revision=report["revision"],files=ready,counts=counts))


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline",action="store_true")
    args=parser.parse_args()
    if not args.offline:
        sync()
    report=json.loads((BASE/"download.json").read_text("utf8"))
    if not args.offline:
        collect(report)
    prepare(report)
