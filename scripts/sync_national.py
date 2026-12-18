"""Fetch a pinned national exam snapshot for personal review; no DB access."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
from urllib.parse import quote

if __package__:
    from .sync_henan import HOME, REPO, fetch, save, write_json, parse_paper
else:
    from sync_henan import HOME, REPO, fetch, save, write_json, parse_paper

ROOT = Path(os.getenv("FLUXEXAM_ARCHIVE", HOME.parent/"fluxexam-national"))
IMAGE = re.compile(r"!\[[^\]\n]*\]\((图片/assets-[\w-]+/([0-9a-f]{64})\.(?:jpg|png))\)")
IMAGES = ROOT/"images"
MARKER = re.compile(r"\[\[img:([a-f0-9]{64})\]\]")
ALIASES = {
    "言语理解与表达": "言语理解与表达能力 言语理解 言语表达与理解 言语能力与表达 选词填空 语句表达 段落阅读 阅读理解 实词填空",
    "判断推理": "判断推理能力 推理判断 逻辑推理 逻辑判断 类比推理 图形推理 演绎推理 定义判断",
    "常识判断": "常识应用能力 常识应用 常识部分 常识 基本常识 常识判断（单选题）",
    "数量关系": "数理能力 数字推理 数学运算 数量关系（数字推理） 数量关系（数学运算）",
    "资料分析": "资料分斩 资科分析",
}
NORMAL = {alias:name for name,aliases in ALIASES.items() for alias in aliases.split()}


def manifest(data):
    rows = {}
    for line in data.splitlines():
        row = json.loads(line)
        path = row["path"]
        match = re.fullmatch(r"(国考|省考/(\w+))/(20\d\d)/(行测|申论)-([\w（）()、+-]+)\.md",path)
        if (not match or (match[2] or "国考",match[3],match[4]) !=
                (row["area"],row["year"],row["subject"]) or path in rows or
                not re.fullmatch("[0-9a-f]{64}",row["sha256"])):
            raise ValueError(f"清单路径或摘要异常：{path!r}")
        if row["subject"] == "行测":
            rows[path] = row
    if not rows:
        raise ValueError("空清单")
    return rows


def raw_file(row):
    return ROOT/"raw"/(row["sha256"]+".md")


def download():
    revision = json.loads(fetch(f"https://api.github.com/repos/{REPO}/commits/main"))["sha"]
    if not re.fullmatch("[0-9a-f]{40}",revision):
        raise ValueError("版本号无效")
    base = f"https://raw.githubusercontent.com/{REPO}/{revision}/"
    rows = manifest(fetch(base+"catalog/manifest.jsonl",16_000_000))
    print(f"版本 {revision}，{len(rows)} 套行测",flush=True)

    def retrieve(row):
        path = raw_file(row)
        previous = HOME/"raw"/row["sha256"]/Path(row["path"]).name
        try:
            if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == row["sha256"]:
                return "cached"
            data = previous.read_bytes() if ROOT.parent==HOME.parent and previous.exists() else fetch(base+quote(row["path"]))
            if hashlib.sha256(data).hexdigest() != row["sha256"]:
                raise ValueError("摘要错误")
            data.decode("utf-8")
            save(path,data)
            return "fetched"
        except (OSError, ValueError) as error:
            print(row["path"],type(error).__name__,flush=True)
            return "failed"

    state = Counter()
    with ThreadPoolExecutor(max_workers=12) as pool:
        for n,status in enumerate(pool.map(retrieve,rows.values()),1):
            state[status]+=1
            if n%100==0:
                print(n,dict(state),flush=True)
    print(dict(state),flush=True)
    if state["failed"]:
        raise ValueError("部分文件获取失败，请重试；已保留校验成功的缓存")
    if (ROOT/"download.json").exists():
        old = json.loads((ROOT/"download.json").read_text("utf8"))["rows"]
        changed = [k for k in rows.keys() & old.keys() if rows[k]["sha256"] != old[k]["sha256"]]
        if old.keys()!=rows.keys() or changed:
            write_json(ROOT/"changes.json",dict(revision=revision, added=sorted(rows.keys()-old.keys()),
                       changed=sorted(changed), removed=sorted(old.keys()-rows.keys())))
    write_json(ROOT/"download.json",{"revision":revision,"rows":rows})


def source(row):
    data = raw_file(row).read_bytes()
    if hashlib.sha256(data).hexdigest() != row["sha256"]:
        raise ValueError("原文缓存损坏")
    return data.decode("utf-8")


def collect_images(report):
    urls = {}
    for path,row in sorted(report["rows"].items(),key=lambda p:(
            {"河南":0,"国考":1}.get(p[1]["area"],2),-int(p[1]["year"]))):
        for relative,digest in IMAGE.findall(source(row)):
            urls.setdefault(digest,quote(str(Path(path).parent.as_posix()+"/"+relative)))
    revision = report["revision"]
    if not re.fullmatch("[0-9a-f]{40}",revision):
        raise ValueError("版本号无效")
    def retrieve(pair):
        digest,rel = pair
        target = IMAGES/digest
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest()==digest:
            return "cached"
        try:
            data = fetch(f"https://raw.githubusercontent.com/{REPO}/{revision}/{rel}",4_194_304)
        except (ValueError, OSError):
            return "failed"
        if hashlib.sha256(data).hexdigest()!=digest:
            return "invalid"
        if not data.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff")):
            return "unsupported"
        save(target,data)
        return "fetched"
    state = Counter()
    print("配图",len(urls),flush=True)
    with ThreadPoolExecutor(max_workers=20) as pool:
        for i, status in enumerate(pool.map(retrieve,urls.items()),1):
            state[status]+=1
            if i%500==0 or i==len(urls):
                print(i,dict(state),flush=True)
    if state["failed"] or state["invalid"] or state["unsupported"]:
        raise ValueError("配图不完整，保留上次可导入清单；请检查后重试")


def question_key(q):
    # Keep option order: moving a choice changes the grading key.
    parts = [q.get("material",""),q["stem"],*q["options"]]
    return hashlib.sha256(json.dumps([re.sub(r"\s+"," ",x).strip() for x in parts],
                                     ensure_ascii=False).encode()).digest()


def verified_images():
    for path in IMAGES.glob("*"):
        if not re.fullmatch("[0-9a-f]{64}",path.name):
            continue
        data = path.read_bytes()
        if (len(data)<=4_194_304 and data.startswith((b"\x89PNG\r\n\x1a\n",b"\xff\xd8\xff"))
                and hashlib.sha256(data).hexdigest()==path.name):
            yield path.name


def build(report, images):
    canonical, conflicts, papers, issues = {}, set(), [], {}
    # Keep the original Henan version as the canonical copy of a repeated question.
    for path,row in sorted(report["rows"].items(), key=lambda p:(
            {"河南":0,"国考":1}.get(p[1]["area"],2),p[0])):
        text = source(row)
        if "[[img:" in text:
            raise ValueError("原文包含保留标记")
        text = IMAGE.sub(lambda m:f"[[img:{m[2]}]]",text)
        try:
            doc, check = parse_paper(text,row,illustrated=True)
        except ValueError as e:
            issues[path] = {"paper":str(e)}
            continue
        excluded = check["excluded"]
        selected = {}
        for n,q in zip(check["original_numbers"],doc.pop("questions"),strict=True):
            content = json.dumps(q,ensure_ascii=False)
            if any(i not in images for i in MARKER.findall(content)):
                excluded[n] = "缺少已验证图片"
                continue
            if q["options"] == list("ABCD") and not MARKER.search(q["stem"]+q.get("material","")):
                excluded[n] = "图形选项缺失"
                continue
            q["category"] = NORMAL.get(q["category"],q["category"])
            key = question_key(q)
            if key in selected:
                excluded[n] = "同卷重复"
                if canonical[key]["answer"] != q["answer"]:
                    conflicts.add(key)
                continue
            if canonical.setdefault(key,q)["answer"] != q["answer"]:
                conflicts.add(key)
            selected[key] = n
        issues[path] = excluded
        papers.append((path,doc,selected))

    result = []
    for path,doc,selected in papers:
        keep = []
        for key,n in selected.items():
            if key in conflicts:
                issues[path][n] = "跨卷答案冲突"
            else:
                keep.append((n,canonical[key]))
        if keep:
            doc["questions"] = [q for _,q in keep]
            result.append({"path":path,"numbers":[n for n,_ in keep],"doc":doc})
    return result,issues


def prepare():
    report = json.loads((ROOT/"download.json").read_text("utf8"))
    images = set(verified_images())
    papers, issues = build(report,images)
    counts = Counter()
    unique = set()
    used = set()
    details = []
    for p in papers:
        doc = p["doc"]
        counts[doc["province"]] += len(doc["questions"])
        for q in doc["questions"]:
            unique.add(question_key(q))
        data = json.dumps(p,ensure_ascii=False,separators=(",",":")).encode()
        used.update(MARKER.findall(data.decode()))
        digest = hashlib.sha256(data).hexdigest()
        target = ROOT/"ready"/(digest+".json")
        if not target.exists() or target.read_bytes()!=data:
            save(target,data)
        details.append({"digest":digest,"path":p["path"],"key":doc["key"],
                        "area":doc["province"],"count":len(doc["questions"])})
    summary = dict(revision=report["revision"],declared=sum(r["declared_questions"] for r in report["rows"].values()),
                   unique=len(unique),positions=sum(counts.values()),images=len(used),
                   areas=counts,files=details)
    write_json(ROOT/"review.json",issues)
    index = ["# 全国行测题源核对表","",f"版本 `{report['revision']}` · 第三方整理，非官方答案。",
             "",f"{len(papers)} 套可练习选卷，{summary['positions']} 个题位，去重 {len(unique)} 道。未覆盖整卷的题号见 review.json。",
             "","地区 | 可练卷 | 题位（跨卷未去重）","---|---:|---:"]
    for name,count in counts.items():
        index.append(f"{name} | {sum(p['area']==name for p in details)} | {count}")
    index.extend(["","## 分卷核对","","试卷 | 原题位 | 保留 | 排除","---|---:|---:|---:"])
    by_path = {entry["path"]:entry for entry in details}
    for path,row in report["rows"].items():
        entry = by_path.get(path)
        num = entry["count"] if entry else 0
        name = f"[{path}](ready/{entry['digest']}.json)" if entry else path
        index.append(f"{name} | {row['declared_questions']} | {num} | {row['declared_questions']-num}")
    save(ROOT/"INDEX.md",("\n".join(index)+"\n").encode())
    write_json(ROOT/"current.json",summary)
    print("卷数",len(details),"题位",sum(counts.values()),"去重",len(unique),"配图",len(used),dict(counts))
    print("待复核",Counter(reason for excluded in issues.values() for reason in excluded.values()).most_common(12))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline",action="store_true")
    parser.add_argument("--images",action="store_true")
    args = parser.parse_args()
    if not args.offline:
        download()
    if args.images or not args.offline:
        collect_images(json.loads((ROOT/"download.json").read_text("utf8")))
    prepare()
