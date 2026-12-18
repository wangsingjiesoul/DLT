"""Offline fixtures for a third-party format; no actual questions or credentials."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from modules.fluxexam.scripts import sync_henan as henan
from modules.fluxexam.scripts.import_henan import selection


def block(number, answer="A", stem="题干"):
    return f"""### 第 {number} 题
{stem}
A. 甲
B. 乙
C. 丙
D. 丁
<details><summary>第 {number} 题 · 答案与解析</summary>
**参考答案（示例）**
{answer}
**解析**
故正确答案为A。
**考点**：比重计算、其他
</details>
"""


BODY = ("""| 资料分析 | 5 | 1–5 |
<!-- gwy:overview:end -->
## 材料 1
测试材料
""" + block(1,stem="选择<ins>&nbsp;</ins>") + block(2,answer="AB") +
        block(3,answer="B")+block(4,stem="![](test.png)")+
        "## 材料 2\n![](图.png)\n"+block(5)).encode()
ROW = dict(area="河南",year="2026",subject="行测",paper_type="统考",
           path="省考/河南/2026/行测-统考.md",declared_questions=5,sha256=hashlib.sha256(BODY).hexdigest())


class HenanTests(unittest.TestCase):
    def test_filter_and_provenance(self):
        paper, check = henan.parse_paper(BODY.decode(),ROW)
        self.assertEqual(check["original_numbers"],[1])
        self.assertEqual(set(check["excluded"]),{2,3,4,5})
        self.assertEqual(paper["kind"],"recalled")
        q, = paper["questions"]
        self.assertEqual((q["stem"],q["material"],q["point"]),("选择____","测试材料","比重计算"))
        with self.assertRaises(ValueError):
            henan.parse_paper(BODY.decode().replace("### 第 2 题","### 第 3 题"),ROW)

    def test_sync_is_incremental_and_hash_mismatch_preserves_last_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(henan,"fetch") as fetch:
            root = Path(tmp)
            revision = json.dumps({"sha":"a"*40}).encode()
            manifest = json.dumps(ROW).encode()
            fetch.side_effect = [revision,manifest,BODY,revision,manifest]
            henan.sync(root)
            henan.sync(root)
            self.assertEqual(fetch.call_count,5)
            self.assertEqual(len(selection(root,2026)),1)
            snapshot = (root/"current.json").read_bytes()
            fetch.side_effect = [revision,json.dumps(dict(ROW,sha256="0"*64)).encode(),BODY]
            with self.assertRaisesRegex(ValueError,"摘要不符"):
                henan.sync(root)
            self.assertEqual(snapshot,(root/"current.json").read_bytes())
            next((root/"candidates").rglob("*.json")).write_bytes(b"{}")
            with self.assertRaisesRegex(ValueError,"候选"):
                selection(root)

    def test_reject_unknown_path(self):
        with self.assertRaises(ValueError):
            henan.index(json.dumps(dict(ROW,path="../outside.md")).encode())
