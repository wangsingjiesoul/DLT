import json
import unittest
import hashlib
from unittest.mock import patch

from modules.fluxexam.scripts import sync_national as national
from modules.fluxexam.scripts.import_national import stage_rows
from modules.fluxexam.tests.test_henan_sync import ROW, block


class NationalTests(unittest.TestCase):
    def test_incremental_payload_only_omits_verified_hits(self):
        packet = {"numbers":[1,4],"doc":{"province":"河南","key":"cn-2026-demo","questions":[{"stem":"甲","answer":"B"}]}}
        text = json.dumps(packet)
        cached = hashlib.sha256(
            '{"key": "cn-2026-demo", "province": "河南", "questions": [{"stem": "甲", "answer": "B"}]}'.encode()
        ).digest()
        existing = {"cn-2026-demo":cached}
        self.assertEqual(list(stage_rows([text],existing)),[("cn-2026-demo","河南","[1, 4]",cached,None)])
        self.assertEqual(next(stage_rows([text],{}))[-1],text)
        changed = text.replace('"B"','"A"')
        self.assertEqual(next(stage_rows([changed],existing))[-1],changed)

    def test_manifest(self):
        national_row = dict(ROW,area="国考",path="国考/2026/行测-统考.md")
        rows = national.manifest(b"\n".join(json.dumps(row).encode() for row in [ROW,national_row]))
        self.assertEqual(len(rows),2)
        with self.assertRaises(ValueError):
            national.manifest(json.dumps(dict(ROW,path="省考/../2026/行测-统考.md")).encode())

    def test_repeated_question_reuses_henan_and_conflict_is_quarantined(self):
        other = dict(ROW,area="湖北",path="省考/湖北/2026/行测-统考.md")
        rows = {r["path"]:dict(r,declared_questions=3) for r in (other,ROW)}
        def fake(row):
            henan = row["area"]=="河南"
            return ("| 判断推理 | 3 | 1–3 |\n<!-- gwy:overview:end -->\n" +
                    block(1).replace("比重计算","河南考点" if henan else "湖北考点")+
                    block(2,stem="不同答案",answer="A" if henan else "D").replace("故正确答案为A。","解析文字")+
                    block(3,stem="![](图片/assets-1/"+"a"*64+".png)"))
        with patch.object(national,"source",fake):
            papers,issues = national.build({"rows":rows},set())
            self.assertEqual(len(papers),2)
            for p in papers:
                self.assertEqual(p["numbers"],[1])
                self.assertEqual(p["doc"]["questions"][0]["point"],"河南考点")
                self.assertEqual(issues[p["path"]][2],"跨卷答案冲突")
                self.assertEqual(issues[p["path"]][3],"缺少已验证图片")
            ready,_ = national.build({"rows":rows},{"a"*64})
            self.assertEqual(ready[0]["numbers"],[1,3])

    def test_position_and_material_are_part_of_identity(self):
        q = dict(stem="题干",options=["甲","乙","丙","丁"])
        self.assertNotEqual(national.question_key(q), national.question_key(dict(q,material="甲")))
        self.assertNotEqual(national.question_key(q), national.question_key(dict(q,options=list(reversed(q["options"])))))
