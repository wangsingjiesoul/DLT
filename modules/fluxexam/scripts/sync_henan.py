"""Fetch the Henan study archive locally. Never publish or connect to PostgreSQL."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.parse import quote
from urllib.request import Request, urlopen

REPO = "ProfessorZhi/gwy-zhenti"
HOME = Path(__file__).resolve().parents[3] / "runtime/fluxexam-henan"


def fetch(url, limit=6_000_000):
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers={"User-Agent": "FluxExam-study-sync"}), timeout=25) as r:
                data = r.read(limit+1)
            if len(data) > limit:
                raise ValueError("文件超出上限")
            return data
        except OSError:
            if attempt == 2:
                raise
            time.sleep(2**attempt)


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
    Path(handle.name).replace(path)


def write_json(path, value):
    save(path, (json.dumps(value, ensure_ascii=False, indent=2)+"\n").encode())


def index(data):
    selected = {}
    for line in data.splitlines():
        row = json.loads(line)
        if row.get("area") != "河南":
            continue
        path = row["path"]
        if (not re.fullmatch(r"省考/河南/20\d{2}/(?:行测|申论)-[\w（）()-]+\.md", path)
                or path != f"省考/河南/{row['year']}/{row['subject']}-{row['paper_type']}.md"
                or not re.fullmatch("[a-f0-9]{64}", row["sha256"]) or path in selected):
            raise ValueError(f"清单异常：{path!r}")
        selected[path] = row
    if not selected:
        raise ValueError("未发现河南卷，保留原清单")
    return selected


def plain(text):
    text = unescape(text).replace("\xa0", " ")
    text = re.sub(r"<ins>(.*?)</ins>", lambda m: f"【{m[1]}】" if m[1].strip() else "____", text, flags=re.S)
    return re.sub(r"\\([_~=\[\]-])", r"\1", text.replace("**","")).strip()


def parse_paper(text, row, *, illustrated=False):
    """Convert only self-contained text questions. Do not guess missing material or keys."""
    text = text.replace("\r\n","\n")
    overview, separator, body = text.partition("<!-- gwy:overview:end -->")
    categories = {}
    for name, size, first, last in re.findall(
            r"(?m)^\| ([^|\n]+) \| (\d+) \| (\d+)–(\d+) \|", overview):
        numbers = range(int(first), int(last)+1)
        if len(numbers) != int(size) or any(i in categories for i in numbers):
            raise ValueError(f"题号范围冲突：{row['path']}")
        categories.update(dict.fromkeys(numbers, name))
    expected = list(range(1, row["declared_questions"]+1))
    body = body.partition("## 未自动迁移的旧版答案")[0]
    headings = list(re.finditer(r"(?m)^#{2,3} (?:材料 (\d+)|第 (\d+) 题) *$", body))
    if (not separator or sorted(categories) != expected or
            [int(h[2]) for h in headings if h[2]] != expected):
        raise ValueError(f"题型或题号不完整：{row['path']}")

    questions, included, skipped = [], [], {}
    material = ""
    material_category = None
    for i, heading in enumerate(headings):
        end = headings[i+1].start() if i+1 < len(headings) else len(body)
        block = body[heading.end():end].strip()
        if heading[1]:
            material = block
            material_category = None
            continue
        number = int(heading[2])
        category = categories[number]
        if illustrated:
            if material_category and category != material_category:
                material = ""
            material_category = category
        full = material + "\n" + block
        if any(mark in full for mark in ("![", "<img", "图片缺失", "公式缺失", "�", "$$", "\\frac")):
            skipped[number] = "含图或缺字"
            continue
        if not illustrated and re.search(r"(?m)^\s*\|.*\|\s*$",full):
            skipped[number] = "表格待适配"
            continue
        if category == "资料分析" and not material:
            skipped[number] = "缺少材料"
            continue
        prompt, _, details = block.partition("<details>")
        if illustrated and (re.search(r"（缺）|题目正在全力|题干暂缺|试题暂缺|未收录|暂无题目|缺失占位|待补录|<sub>|<sup>", full)
                            or (category in ("公共基础知识-多项选择题","常识判断（多选题）","公共基础知识-判断题","判断题"))):
            skipped[number] = "缺题或题型未支持"
            continue
        key = re.fullmatch(
            rf"<summary>第 {number} 题 · 答案与解析</summary>\s*"
            r"\*\*参考答案[^\n]*\*\*\s+([A-D])\s+\*\*解析\*\*\s+(.+?)\s*</details>",
            details, re.S)
        parts = re.split(r"(?m)^([A-D])\. +",prompt)
        if not key or parts[1::2] != list("ABCD"):
            skipped[number] = "非标准单选或解析格式"
            continue
        choices = [plain(x) for x in parts[2::2]]
        point = re.search(r"(?m)^\*\*考点\*\*：([^、\n]+)",key[2])
        explanation = plain(re.split(r"(?m)^\*\*(?:考点|来源)\*\*：",key[2])[0])
        conclusions = set(re.findall(r"故正确答案为([A-D])(?:。|项)",explanation))
        if re.search("争议题|不严谨|设置有误|会存在争议|题目有误|本题有误|题干有误",explanation):
            skipped[number] = "解析提示争议"
            continue
        if (not plain(parts[0]) or not all(choices) or len(set(choices)) != 4 or
                not explanation or (conclusions and conclusions != {key[1]}) or
                re.search(r"(?m)^E\. |<details>|</details>|暂无解析|缺失题目",explanation+prompt)):
            skipped[number] = "内容异常或答案矛盾"
            continue
        item = {"category":category, "point":point[1].strip() if point else "综合",
                "stem":plain(parts[0]), "options":choices, "answer":key[1], "explanation":explanation}
        if material:
            item["material"] = plain(material)
        questions.append(item)
        included.append(number)
    if not questions:
        raise ValueError(f"没有可提取的题：{row['path']}")
    year, level = int(row["year"]), row["paper_type"]
    code = hashlib.sha256(row["path"].encode()).hexdigest()[:12]
    doc = {"key":f"henan-{year}-{code}", "title":f"{year} 河南行测 · {level}（回忆版文字选题）",
           "province":"河南","year":year,"examType":"选调生" if "选调" in level else "省考",
           "level":level,"source":f"粉笔参考答案 · {REPO} / {row['path']} · 非官方",
           "kind":"recalled","questions":questions}
    if illustrated:
        region = row["area"]
        level = Path(row["path"]).stem.split("-",1)[1]
        doc.update(key=f"cn-{year}-{code}",province=region,level=level,
                   title=f"{year} {region}行测 · {level}",
                   examType="国考" if region=="国考" else doc["examType"],
                   source=f"{REPO} / {row['path']} · 第三方参考答案")
    return doc, {"original_numbers":included,"excluded":skipped}


def convert(root, rows):
    reports = []
    stats = Counter()
    for path, row in rows.items():
        raw = Path("raw")/row["sha256"]/Path(path).name
        data = (root/raw).read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"本地原文校验失败：{path}")
        entry = {"source":path,"file":raw.as_posix(),"declared":row["declared_questions"]}
        if row["subject"] == "行测":
            doc, check = parse_paper(data.decode("utf-8"), row)
            target = Path("candidates")/row["sha256"]/(doc["key"]+".json")
            write_json(root/target,doc)
            entry.update(check, candidate=target.as_posix(), count=len(doc["questions"]),
                         sha256=hashlib.sha256((root/target).read_bytes()).hexdigest())
            stats.update(q["category"] for q in doc["questions"])
        reports.append(entry)
    print("行测文字候选",sum(stats.values()),dict(stats))
    return reports


def sync(root=HOME):
    revision = json.loads(fetch(f"https://api.github.com/repos/{REPO}/commits/main"))["sha"]
    if not re.fullmatch("[a-f0-9]{40}", revision):
        raise ValueError("版本号无效")
    base = f"https://raw.githubusercontent.com/{REPO}/{revision}/"
    rows = index(fetch(base+"catalog/manifest.jsonl", 16_000_000))
    latest = root/"current.json"
    old = json.loads(latest.read_text("utf-8"))["papers"] if latest.exists() else {}

    def download(row):
        target = root/"raw"/row["sha256"]/(Path(row["path"]).name)
        if target.exists() and hashlib.sha256(target.read_bytes()).hexdigest() == row["sha256"]:
            return 0
        data = fetch(base+quote(row["path"]))
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError(f"摘要不符：{row['path']}")
        data.decode("utf-8")
        save(target,data)
        return 1

    with ThreadPoolExecutor(max_workers=4) as pool:
        downloaded = sum(pool.map(download, rows.values()))
    changes = {
        "added": sorted(rows.keys()-old.keys()),
        "changed": sorted(k for k in rows.keys() & old.keys() if rows[k]["sha256"] != old[k]["sha256"]),
        "removed": sorted(old.keys()-rows.keys()),
    }
    report = {"revision": revision, "checked": datetime.now(timezone.utc).isoformat(),
              "repository": REPO, "papers": rows, "review": convert(root, rows)}
    write_json(root/"history"/f"{revision}.json",report)
    if any(changes.values()):
        write_json(root/"changes.json",{"revision":revision, **changes})
    write_json(latest,report)
    summary = ["# 河南题源核对表", "", f"上游版本：`{revision}`。仅供本地学习核对，非官方原卷，未自动发布。",
               "", "卷别 | 清单题量 | 文字候选 | 未提取", "---|---:|---:|---:"]
    for entry in reversed(report["review"]):
        name = entry["source"].removeprefix("省考/河南/").removesuffix(".md")
        line = f"[{name}]({quote(entry['file'])}) | {entry['declared']} | "
        if "candidate" in entry:
            line += f"[{entry['count']}]({entry['candidate']}) | {len(entry['excluded'])}"
        else:
            line += "仅存原文 | 申论"
        summary.append(line)
    save(root/"INDEX.md",("\n".join(summary)+"\n").encode())
    print(f"河南 {len(rows)} 卷，下载 {downloaded}，新增 {len(changes['added'])}，"
          f"修订 {len(changes['changed'])}，上游移除 {len(changes['removed'])}。未写入数据库。")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    sync()
