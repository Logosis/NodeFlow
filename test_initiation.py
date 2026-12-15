"""立项摘要与证据分层导出。所有测试读写临时工作区。"""

import io
import re
import tempfile
import unittest
from contextlib import redirect_stdout

import record
import server


NOW = "2026-12-09T09:00:00Z"


class InitiationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = server.Store(tmp.name)
        self.root = {"id": "N000", "title": "立项研究", "parent": None}
        branch = {"id": "N001", "title": "对照", "parent": "N000"}
        self.project = {"id": "study", "title": "预测", "mainId": "N001", "nodes": [branch, self.root]}
        self.state = {"revision": 0, "projects": [self.project]}

    def export(self):
        self.store.save(self.state)
        self.assertEqual(self.store.read(), self.state)
        directory = self.store.root
        markdown = (directory / "projects" / server.project_file(self.project)).read_text(encoding="utf-8")
        index = (directory / "INDEX.md").read_text(encoding="utf-8")
        out = io.StringIO()
        with redirect_stdout(out):
            record.show(self.state["projects"])
        return markdown, index, out.getvalue()

    def test_partial_steps_and_collapsed_evidence(self):
        self.root["initiation"] = {
            "purpose": "提高准确率",
            "steps": {
                "question": {"summary": "校历是否有用", "details": "限定样本", "confirmedAt": NOW},
                "literature": {"summary": "初步调查", "details": "检索词", "confirmedAt": ""},
            },
            "papers": [
                {"title": "论文甲", "source": "出处甲", "locator": "表二", "verified": True},
                {"title": "论文乙", "notes": "未获得全文", "verified": False},
            ],
            "messages": [{"stage": "literature", "text": "交流原文", "question": "要扩大范围吗", "role": "agent", "time": NOW}],
            "decision": "尚待论证",
        }
        md, index, cli = self.export()
        visible = re.sub(r"<details>.*?</details>", "", md, flags=re.S)
        self.assertLess(visible.index("## 立项摘要"), visible.index("## 科研树"))
        self.assertIn("提高准确率", visible)
        self.assertIn("校历是否有用", visible)
        for text in (visible, index, cli):
            self.assertIn("已确认 1/5 步", text)
            self.assertIn("旧版立项存档", text)
            self.assertNotIn("待确认「文献现状」", text)
            self.assertIn("文献 2 篇（1 篇待核对原文）", text)
        for detail in ("初步调查", "限定样本", "检索词", "论文甲", "出处甲", "表二", "未获得全文",
                       "交流原文", "要扩大范围吗", "尚待论证"):
            self.assertIn(detail, md)
            for text in (visible, index, cli):
                self.assertNotIn(detail, text)

    def test_legacy_then_empty_then_confirmed(self):
        for text in self.export():
            self.assertNotIn("已确认", text)
        self.root["initiation"] = {"purpose": "明确范围", "steps": {"question": {}}}
        for text in self.export():
            self.assertIn("已确认 0/5 步", text)
        self.root["initiation"].update(
            steps={key: {"summary": label, "confirmedAt": NOW} for key, label in server.INITIATION_STEPS.items()},
            decision="继续研究",
        )
        md, index, cli = self.export()
        self.assertIn("继续研究", md)
        for text in (md, index, cli):
            self.assertIn("已确认 5/5 步", text)
            self.assertNotIn("待确认", text)
        self.assertNotIn("initiation", self.store.read(1)["projects"][0]["nodes"][1])

    def test_untrusted_markdown_in_agent_reply(self):
        self.root["initiation"] = {"messages": [{
            "role": "agent", "text": "</details><script>bad()</script>\r## 伪标题\n![图](https://example.org)",
        }]}
        md, _, _ = self.export()
        self.assertEqual(md.count("</details>"), 1)
        self.assertIn("&lt;/details&gt;&lt;script&gt;", md)
        self.assertIn(r"\## 伪标题", md)
        self.assertNotIn("![图]", md)

    def test_malformed_initiation_cannot_overwrite_workspace(self):
        self.export()
        original = self.store.read()
        for malformed in ([], {"purpose": []}, {"steps": []}, {"steps": {"question": 1}},
                          {"steps": {"literature": {"summary": []}}},
                          {"steps": {"gap": {"confirmedAt": "bad"}}}, {"papers": [{"verified": "no"}]},
                          {"messages": [{"stage": []}]}, {"pending": {"id": "bad", "stage": "question"}},
                          {"pending": {"id": "a" * 32, "stage": "missing"}}):
            self.root["initiation"] = malformed
            with self.subTest(malformed=malformed), self.assertRaises(server.Problem):
                self.store.save(self.state)
            self.assertEqual(self.store.read(), original)


if __name__ == "__main__":
    unittest.main()
