"""Local-only integration check for private paper import, scoped reads and writes."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen
from uuid import uuid4

BASE = "http://127.0.0.1:8037/flux-word/api/"


def request(path, token="", body=None, method=None, expected=200):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(BASE+path, json.dumps(body).encode() if body else None, headers, method=method)
    try:
        with urlopen(req, timeout=10) as res:
            assert res.status == expected
            return json.load(res)
    except HTTPError as error:
        assert error.code == expected, (error.code, expected)


def signup():
    name = "private-" + uuid4().hex
    fields = dict(username=name, email=name+"@example.invalid", password=uuid4().hex)
    request("auth/register", body=fields)
    return request("auth/login", body=fields)


if __name__ == "__main__":
    owner, other = signup(), signup()
    password = Path("runtime/fluxexam-dev/db-pass").read_text().strip()
    env = dict(os.environ, FLUXEXAM_DATABASE_URL=f"postgresql://exam_dev:{password}@127.0.0.1:55463/postgres")
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/"paper.json"
        file.write_text(Path("modules/fluxexam/docs/fluxexam.md").read_text("utf-8").split("```json")[1].split("```")[0], "utf-8")
        cmd = [sys.executable, "modules/fluxexam/scripts/import_fluxexam.py", str(file), "--owner", str(owner["user"]["id"])]
        subprocess.run(cmd, check=True, env=env)
        assert not any(p["personal"] for p in request("exam/papers", owner["token"]))
        subprocess.run([*cmd, "--apply"], check=True, env=env)
    paper, = [p for p in request("exam/papers", owner["token"]) if p["personal"]]
    assert not any(p["personal"] for p in request("exam/papers", other["token"]))
    for endpoint in ("exam/catalog?province=河南", "exam/practice?province=河南&category=数量关系"):
        own = request(quote(endpoint, safe="/?=&"), owner["token"])
        public = request(quote(endpoint, safe="/?=&"), other["token"])
        assert sum(row.get("total",1) for row in own) == sum(row.get("total",1) for row in public)+1
        assert not any("answer" in row or "explanation" in row for row in own)
    path = "exam/papers/" + str(paper["id"])
    question, = request(path, owner["token"])
    request(path, other["token"], expected=404)
    item = path + "/" + str(question["id"])
    request(item+"/favorite", other["token"], {"favorite": True}, "PUT", 404)
    request(item+"/answer", other["token"], {"eventId": str(uuid4()), "choice":"C", "elapsedMs":4}, "POST", 404)
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder)/"repeat.json"
        doc = json.loads(Path("modules/fluxexam/docs/fluxexam.md").read_text("utf-8").split("```json")[1].split("```")[0])
        doc.update(key="another-paper", title="同题异卷")
        file.write_text(json.dumps(doc), "utf-8")
        subprocess.run([*cmd[:2], str(file), *cmd[3:], "--apply"], check=True, env=env)
    assert sum(p["personal"] for p in request("exam/papers", owner["token"])) == 2
    unique = request(quote("exam/practice?province=河南&category=数量关系",safe="/?=&"),owner["token"])
    assert sum(row["id"] == question["id"] for row in unique) == 1
    assert sum(row["total"] for row in request("exam/catalog",owner["token"])) == 13
    print("OK: private scopes, access checks and deduplicated practice across papers")
