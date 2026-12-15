"""Exercise the exploration rules against disposable in-memory records."""

import copy
import unittest

import record
from exploration import validate_append, validate_node


def node_in(state):
    return state["projects"][0]["nodes"][0]


def example():
    node = {
        "id": "N000", "title": "立项", "summary": "对照偏弱", "comments": [],
        "runs": [{"id": "R01", "name": "基线", "status": "已完成", "output": "old.csv",
                  "params": "a=1", "code": "v1", "data": "D1", "env": "E1",
                  "metric": "0.4", "note": "旧记录"}],
    }
    return {"projects": [{"id": "p", "title": "测试", "nodes": [node]}]}


def add(state, action, *args):
    return record.append(state, record.arguments([action, "p", "N000", *args]))


class ExplorationTests(unittest.TestCase):
    def test_conversations_are_separate_from_comments_and_append_only(self):
        state = example()
        entries = [{"id": key, "title": key, "text": "第一轮\n第二轮", "time": "2026-12-14T12:00:00Z"}
                   for key in ("first", "second")]
        node_in(state)["conversations"] = entries
        validate_node(node_in(state))
        validate_append(example(), state)
        for rows in (entries[:1], entries[::-1], [{**entries[0], "text": "改写"}, entries[1]]):
            new = copy.deepcopy(state)
            node_in(new)["conversations"] = rows
            with self.assertRaises(ValueError):
                validate_append(state, new)
        for bad in ({"text": " "}, {"time": "无"}, {"id": "second"}, {"title": ""}, {"summary": []}):
            with self.assertRaises(ValueError):
                validate_node({"conversations": [{**entries[0], **bad}, entries[1]]})

    def test_verify_reuses_configuration_not_evidence(self):
        state = example()
        previous = copy.deepcopy(state)
        add(state, "verify", "R01", "变化很小", "--author", "小林", "--params", "a=2")
        validate_append(previous, state)
        node = node_in(state)
        self.assertEqual(node["runs"][0], node_in(previous)["runs"][0])
        result = node["runs"][-1]
        self.assertEqual((result["id"], result["verifies"]), ("R02", "R01"))
        self.assertEqual((result["code"], result["data"], result["env"]), ("v1", "D1", "E1"))
        self.assertEqual((result["params"], result["output"], result["metric"], result["note"]), ("a=2", "", "", ""))
        self.assertEqual(node["comments"][0]["author"], "小林")
        self.assertEqual(node["comments"][0]["runId"], "R02")
        add(state, "verify", "node", "独立复验失败", "--status", "失败", "--output", "error.log")
        self.assertEqual(node["runs"][-1]["output"], "error.log")
        self.assertEqual(node["runs"][-1]["code"], "")

    def test_ordinary_edits_and_restored_copy(self):
        old = example()
        node_in(old).pop("summary")
        node_in(old).pop("comments")
        validate_node(node_in(old))
        new = copy.deepcopy(old)
        node_in(new)["runs"][0].update(status="已完成", output="new.csv")
        validate_append(old, new)
        add(new, "verify", "R01", "新结果")
        # A restored copy has its own identity and may contain older immutable rows.
        restored = copy.deepcopy(old["projects"][0])
        restored["id"] = "restored"
        after = copy.deepcopy(new)
        after["projects"].append(restored)
        validate_append(new, after)

    def test_replies_are_ordered_and_immutable(self):
        old = example()
        comment = add(old, "comment", "是否需要对照？", "--author", "A")
        add(old, "comment", "需要", "--author", "B", "--reply-to", comment)
        new = copy.deepcopy(old)
        add(new, "comment", "已安排")
        validate_append(old, new)
        for mutation in (lambda rows: rows.pop(), lambda rows: rows.reverse(),
                         lambda rows: rows[0].update(text="更改原话")):
            state = copy.deepcopy(old)
            mutation(node_in(state)["comments"])
            with self.assertRaises(ValueError):
                validate_append(old, state)

    def test_frozen_runs(self):
        old = example()
        add(old, "verify", "R01", "独立验证")
        for i in (0, 1):
            for mutate in (lambda rows: rows.pop(i), lambda rows: rows[i].update(metric="篡改")):
                new = copy.deepcopy(old)
                mutate(node_in(new)["runs"])
                with self.assertRaises(ValueError):
                    validate_append(old, new)
        new = example()
        node_in(new)["runs"][0]["metric"] = "新值"
        add(new, "verify", "R01", "独立验证")
        with self.assertRaises(ValueError):
            validate_append(example(), new)
        add(old, "verify", "node", "再次验证")
        new = copy.deepcopy(old)
        node_in(new)["runs"][1:] = reversed(node_in(new)["runs"][1:])
        with self.assertRaises(ValueError):
            validate_append(old, new)

    def test_invalid_relationships(self):
        old = example()
        add(old, "verify", "R01", "验证了")
        for change in (lambda n: n.update(summary={}), lambda n: n.update(comments=[]),
                       lambda n: n["comments"][0].update(runId="R01"),
                       lambda n: n["comments"][0].update(replyTo=n["comments"][0]["id"]),
                       lambda n: n["comments"][0].update(author="另一个人"),
                       lambda n: n["runs"][1].update(verifies="R03"),
                       lambda n: n["runs"][1].update(status="运行中"),
                       lambda n: n["runs"][0].update(status="运行中")):
            node = copy.deepcopy(node_in(old))
            change(node)
            with self.assertRaises(ValueError):
                validate_node(node)


if __name__ == "__main__":
    unittest.main()
