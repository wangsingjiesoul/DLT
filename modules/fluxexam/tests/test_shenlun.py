import json
import unittest
from modules.fluxexam.scripts.sync_shenlun import manifest,parse,word_limit,category


ROW=dict(path="省考/河南/2026/申论-测试.md",year="2026",area="河南",
         subject="申论",declared_questions=2,sha256="a"*64)
BODY="""# 本地测试卷
## 给定材料
### 材料 1
给定材料甲
### 材料 2
材料乙
## 题目
### 第 1 题
概括经验，不超过200字。
### 第 2 题
自拟题目，写一篇文章，800-1000字。
## 参考答案
<details>
<summary>第 2 题 · 答案与解析</summary>
**参考答案（测试）**
答案乙
</details>
<details><summary>第 1 题 · 答案与解析</summary>
**参考答案（测试）**
答案甲
**考点**：概括措施类
</details>
"""


class EssayTests(unittest.TestCase):
    def test_pairing_by_number(self):
        paper=parse(BODY,ROW,set())
        self.assertEqual(paper["materials"],["给定材料甲","材料乙"])
        a,b=paper["questions"]
        self.assertEqual([a["reference_text"],b["reference_text"]],["答案甲","答案乙"])
        self.assertEqual([a["category"],b["category"]],["归纳概括","文章写作"])
        self.assertEqual([a["word_limit"],b["word_limit"]],[200,1000])
        self.assertNotIn("答案",a["prompt"])

    def test_bad_numbers_and_missing_images(self):
        for text in (BODY.replace("第 2 题","第 1 题"),BODY.replace("材料 2","材料 4"),
                     BODY.replace("材料乙","![](图片/assets-a/"+"f"*64+".png)")):
            with self.assertRaises(ValueError):
                parse(text,ROW,set())

    def test_metadata(self):
        self.assertEqual(word_limit("写一份提纲，不超过 450 字"),450)
        self.assertIsNone(word_limit("200字左右"))
        self.assertEqual(category("词句解释类","解释"),"综合分析")
        self.assertEqual(category("","提出可行建议"),"提出对策")
        self.assertEqual(category("","拟写一份发言稿"),"公文写作")
        self.assertEqual(len(manifest(json.dumps(ROW).encode())),1)
        with self.assertRaises(ValueError):
            manifest(json.dumps(dict(ROW,path="../essay.md")).encode())
