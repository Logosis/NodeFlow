"""Node history, independent of the rolling workspace backups."""
import tempfile
import unittest
from copy import deepcopy

import node_versions
import server
from test_server import workspace


class ResearchVersions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = server.Store(temp.name)
        state = workspace()
        node = self.node(state)
        node.update(conclusion="旧摘要", initiation={"purpose": "旧背景"}, next="查阅文献")
        self.store.save(state)

    @staticmethod
    def node(state):
        return state["projects"][0]["nodes"][1]

    def edit(self, author, **changes):
        state = self.store.read()
        self.node(state).update(_edit={"author": author}, **changes)
        self.store.save(state)
        return self.node(state)

    def test_legacy_first_edit_and_independent_restore(self):
        first = self.edit("甲", method="补充对照")
        self.assertEqual(len(first["versions"]), 2)
        self.assertTrue(first["summaryStale"])
        baseline = node_versions.snapshot(first, 1)
        self.assertEqual(baseline["summary"], "旧摘要")
        self.assertEqual(baseline["goal"], "旧背景")
        self.assertEqual((baseline["conclusion"], baseline["next"]), ("", ""))
        second = self.edit("乙", summary="新摘要", conclusion="不确定", goal="新背景", next="复核")
        self.assertNotIn("summaryStale", second)
        state = self.store.read()
        original = self.node(state)
        original["_edit"] = {"author": "丙", "restore": 1}
        state["projects"][0]["nodes"][0]["title"] = "独立修订"
        self.store.save(state)
        self.assertEqual(node_versions.body(original), baseline)
        self.assertEqual(original["versions"][:-1], second["versions"])
        self.assertEqual(original["versions"][-1]["restoredFrom"], 1)
        self.assertEqual(node_versions.snapshot(original, 3), node_versions.body(second))
        self.assertTrue(original["summaryStale"])
        self.assertEqual(len(state["projects"][0]["nodes"][0]["versions"]), 2)

    def test_concurrent_authors_cannot_erase_each_other_or_rewrite_history(self):
        before = self.store.read()
        self.node(before).update(method="旧窗口", _edit={"author": "乙"})
        self.edit("甲", method="更新")
        with self.assertRaises(server.Problem) as conflict:
            self.store.save(before)
        self.assertEqual(conflict.exception.status, 409)
        current = self.store.read()
        for attempt in ("rewrite", "clear", "invalid", "mixed"):
            state = deepcopy(current)
            node = self.node(state)
            if attempt == "rewrite":
                node["versions"][0]["author"] = "陌生人"
            elif attempt == "clear":
                del node["versions"]
            else:
                node["_edit"] = {"restore": 1 if attempt == "mixed" else True}
                if attempt == "mixed":
                    node["method"] = "同时写入"
            with self.assertRaises(server.Problem) as rejected:
                self.store.save(state)
            self.assertEqual(rejected.exception.status, 400)
            self.assertEqual(self.store.read(), current)

    def test_comments_and_conversation_archives_are_separate_from_body(self):
        node = self.edit("甲", summary="初稿", conclusion="")
        stamp = "2026-12-14T01:12:00Z"
        row = {"id": "C1", "author": "乙", "text": "存疑", "time": stamp}
        comment = self.edit("乙", comments=[row], conversations=[dict(row, title="讨论")])
        self.assertEqual(comment["versions"], node["versions"])
        self.assertFalse(comment.get("summaryStale"))
        evidence = self.edit("丙", materials=[{"id": "M1", "title": "修正数据"}])
        self.assertTrue(evidence["summaryStale"])
        self.assertEqual(evidence["versions"], node["versions"])
        forged = self.edit("丁", summaryStale=False)
        self.assertTrue(forged["summaryStale"])
        self.assertTrue(self.edit("戊", next="继续核实")["summaryStale"])

    def test_project_copy_keeps_independent_history_and_checks_prior_sections(self):
        self.edit("甲", sections=[{"id": "S1", "title": "初查", "text": "记录"}])
        self.edit("乙", sections=[])
        state = self.store.read()
        restored = deepcopy(state["projects"][0])
        restored["id"] = "restored"
        state["projects"].append(restored)
        invalid = deepcopy(state)
        versions = invalid["projects"][1]["nodes"][1]["versions"]
        versions[1]["changes"]["sections"]["after"] = [None]
        versions[2]["changes"]["sections"]["before"] = [None]
        with self.assertRaises(server.Problem):
            self.store.save(invalid)
        self.store.save(state)
        self.edit("丙", title="修改原项目")
        live, copy = self.store.read()["projects"]
        self.assertEqual(live["nodes"][1]["versions"][:-1], copy["nodes"][1]["versions"])
