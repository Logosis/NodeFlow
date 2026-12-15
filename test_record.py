"""Check CLI writes against a disposable local NodeFlow service."""

import contextlib
import copy
import io
import subprocess
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import UUID

import record
import server
from test_server import workspace


class RecordTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.http = server.LocalServer(("127.0.0.1", 0), server.Handler)
        self.http.store = server.Store(temp.name)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()
        self.port = self.http.server_port
        state = workspace()
        project = state["projects"][0]
        project["question"] = "校历是否有用？"
        node = project["nodes"][1]
        node.update(repeat="禁止重复", runCounter=7)
        node["runs"][0].update(time="2026-11-03T10:00:00Z", status="运行中")
        self.original = self.http.store.save(state)

    def cli(self, *args, expected=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = record.main([*args, "--port", str(self.port)])
        self.assertEqual(status, expected, stderr.getvalue())
        return stdout.getvalue() if not status else stderr.getvalue()

    def test_list_and_note(self):
        message = self.cli("list")
        for token in ("campus", "校历是否有用？", "进行中", "禁止重复", "运行中 R01"):
            self.assertIn(token, message)
        self.cli("note", "用电预测", "N001", "有异常", "--type", "观察", "--author", "Agent A")
        saved = self.http.store.read()
        project = saved["projects"][0]
        node = project["nodes"][1]
        entry = node["events"][-1]
        self.assertEqual(saved["revision"], 2)
        self.assertEqual(len(node["events"]), 2)
        self.assertEqual((entry["text"], entry["type"], entry["author"]), ("有异常", "观察", "Agent A"))
        self.assertEqual(UUID(entry["id"]).version, 4)
        self.assertEqual(datetime.fromisoformat(entry["time"]).tzinfo, timezone.utc)
        self.assertEqual(project["updatedAt"], node["updatedAt"])

    def test_conversation_batch_and_stdin(self):
        files = [self.http.store.root / name for name in ("讨论 1.md", "复核.txt")]
        texts = ["  研究者：原文甲\r\n同事：是的\r\n\r\n", "\n原文乙\n  "]
        files[0].write_bytes(texts[0].encode("utf-8-sig"))
        files[1].write_bytes(texts[1].encode("utf-8"))
        with patch.object(subprocess, "run", side_effect=AssertionError("不执行对话内容")):
            self.cli("conversation", "用电预测", "N001", "--file", str(files[0]),
                     "--file", str(files[1]), "--author", "A 与 B")
        saved = self.http.store.read()
        self.assertEqual(saved["revision"], 2)
        node = saved["projects"][0]["nodes"][1]
        batch = node["conversations"]
        self.assertEqual([row["text"] for row in batch], texts)
        self.assertEqual(len({row["id"] for row in batch}), 2)
        for row, path in zip(batch, files):
            self.assertEqual((row["title"], row["filename"]), (path.name, path.name))
            self.assertEqual(row["author"], "A 与 B")
            self.assertEqual(UUID(row["id"]).version, 4)
            self.assertEqual(datetime.fromisoformat(row["time"]).tzinfo, timezone.utc)
        listing = self.cli("list")
        self.assertIn("正文 v1", listing)
        self.assertNotIn("场对话", listing)
        self.assertNotIn(files[-1].name, listing)

        raw = "\n原文丙\r\n"
        stream = io.TextIOWrapper(io.BytesIO(raw.encode("utf-8")))
        with stream, patch.object(record.sys, "stdin", stream):
            self.cli("conversation", "campus", "N001", "--file", "-", "--title", "定稿",
                     "--summary", "已核实数据")
        latest = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertEqual(latest["conversations"][:2], batch)
        third = latest["conversations"][2]
        self.assertEqual(third["text"], raw)
        self.assertNotIn("filename", third)
        for key, value in self.original["projects"][0]["nodes"][1].items():
            if key != "updatedAt":
                self.assertEqual(latest[key], value)
        detail = self.cli("show", "campus", "N001")
        for token in ("3 场对话", "A 与 B", "定稿", "已核实数据", third["id"], files[0].name):
            self.assertIn(token, detail)
        for token in ("原文甲", "原文乙", "原文丙"):
            self.assertNotIn(token, listing + detail)

    def test_invalid_conversation_batch_is_atomic(self):
        good = self.http.store.root / "正常.md"
        good.write_bytes(b"ok")
        bad = self.http.store.root / "无效.md"
        for payload in (None, b"\xff", b"\r\n  ", b"abc\x00"):
            if payload is not None:
                bad.write_bytes(payload)
            self.cli("conversation", "campus", "N001", "--file", str(good), "--file", str(bad), expected=1)
        for option in ("--title", "--summary"):
            self.cli("conversation", "campus", "N001", "--file", str(good), "--file", str(good),
                     option, "不可共用", expected=1)
        self.cli("conversation", "campus", "N001", "--file", "-", "--file", "-", expected=1)
        self.assertEqual(self.http.store.read(), self.original)

    def test_old_messages_do_not_count_as_conversations(self):
        projects = copy.deepcopy(self.original["projects"])
        node = projects[0]["nodes"][0]
        node["discussion"] = {"messages": [{"text": "旧消息甲"}]}
        node["initiation"] = {"steps": {}, "messages": [{"text": "旧消息乙"}]}
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            record.show(projects)
            record.show_node(node)
        self.assertNotIn("对话索引", out.getvalue())
        self.assertNotIn("场对话", out.getvalue())
        self.assertNotIn("旧消息", out.getvalue())

    def test_unstarted_project_list_and_no_implicit_node(self):
        state = self.http.store.read()
        state["projects"][0].update(nodes=[], mainId=None, proposals=[])
        self.http.store.save(state)
        message = self.cli("list")
        self.assertIn("尚无节点", message)
        self.assertNotIn("立项", message)
        self.assertNotIn("None", message)
        for command, fields in (("note", ["试验"]), ("run", ["试验"]), ("update", ["--next", "试验"])):
            error = self.cli(command, "campus", "N000", *fields, expected=1)
            self.assertIn("尚无节点", error)
            self.assertNotIn("立项", error)
        self.assertEqual(self.http.store.read(), state)

    def test_run_keeps_node_and_history(self):
        with patch.object(record, "git_info", side_effect=AssertionError("Git not requested")):
            self.cli("run", "campus", "N001", "重跑", "--author", "Agent B", "--status", "失败", "--note", "内存不足")
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][1]
        self.assertEqual(node["status"], "进行中")
        self.assertEqual(node["runCounter"], 8)
        self.assertEqual(node["runs"][0], self.original["projects"][0]["nodes"][1]["runs"][0])
        self.assertEqual(node["runs"][1]["id"], "R08")
        self.assertEqual(node["runs"][1]["note"], "内存不足")
        self.assertEqual(node["runs"][1]["author"], "Agent B")
        node["runCounter"] = 0
        self.http.store.save(state)
        with patch.object(subprocess, "run") as git:
            git.side_effect = [subprocess.CompletedProcess([], 0, value)
                               for value in (b"D:/models", b"abc123", b" M script.py")]
            self.cli("run", "campus", "N001", "对照", "--metric", "0.95", "--params", "a=1",
                     "--code", "train.py", "--data", "v2", "--env", "cpu", "--git")
        run = self.http.store.read()["projects"][0]["nodes"][1]["runs"][-1]
        self.assertEqual(run["id"], "R09")
        self.assertEqual(run["metric"], "0.95")
        self.assertEqual(run["code"], "train.py · D:/models @ abc123（有未提交改动）")

    def test_verify_and_reply(self):
        self.cli("run", "campus", "N001", "对照", "--params", "a=1", "--output", "first.csv")
        self.cli("verify", "campus", "N001", "R08", "仍需检验", "--author", "复核人", "--metric", "85%")
        saved = self.http.store.read()
        node = saved["projects"][0]["nodes"][1]
        comment = node["comments"][0]
        self.assertEqual((node["runs"][-1]["author"], comment["author"]), ("复核人", "复核人"))
        self.assertTrue(node["summaryStale"])
        self.assertIn(comment["id"], self.cli("show", "campus", "N001"))
        self.cli("comment", "campus", "N001", "收到", "--reply-to", comment["id"])
        text = self.cli("list")
        self.assertIn("2 条评论", text)
        self.assertIn("└─ N001", text)
        self.cli("comment", "campus", "N001", "不存在", "--reply-to", "missing", expected=1)
        self.cli("verify", "campus", "N001", "R01", "进行中", expected=1)
        self.assertEqual(self.http.store.read()["revision"], 4)

    def test_legacy_summary(self):
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][1]
        node["conclusion"] = "旧结论"
        self.http.store.save(state)
        detail = self.cli("show", "campus", "N001")
        self.assertIn("摘要\n旧结论", detail)
        self.assertNotIn("实验总结", detail)

    def test_update_five_fields_and_signed_revision(self):
        first = "分别记录 A 与 B。\n\n第二行保留换行。"
        with patch.object(subprocess, "run", side_effect=AssertionError("不运行程序")):
            self.cli("update", "campus", "N001", "--author", "观察者", "--if-revision", "1",
                     "--summary", "初步摘要", "--background", "为比较 A、B", "--content", first,
                     "--conclusion", "证据不足", "--next", "先检查对照")
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][1]
        self.assertEqual([node[key] for key in ("summary", "goal", "method", "conclusion", "next")],
                         ["初步摘要", "为比较 A、B", first, "证据不足", "先检查对照"])
        self.assertEqual(node["status"], "进行中")
        self.assertEqual(node["events"][-1]["author"], "观察者")
        self.assertEqual(node["runs"], self.original["projects"][0]["nodes"][1]["runs"])
        self.cli("update", "用电预测", "N001", "--content", "改用 C 对照", "--summary", "摘要二", "--author", "Agent B")
        edited = self.http.store.read()["projects"][0]["nodes"][1]
        revision = edited["events"][-1]
        self.assertEqual((revision["author"], revision["type"]), ("Agent B", "调整"))
        self.assertIn(first, revision["text"])
        self.assertIn("初步摘要", revision["text"])
        self.assertEqual(revision["time"], edited["updatedAt"])
        self.assertEqual(edited["events"][:-1], node["events"])
        for field in ("title", "goal", "conclusion", "next", "runs", "status"):
            self.assertEqual(edited[field], node[field])

    def test_body_history_and_review_existing_summary(self):
        target = ("campus", "N001")
        self.assertIn("正文 v1", self.cli("history", *target))
        self.cli("update", *target, "--author", "甲", "--reason", "首次比较", "--if-revision", "1",
                 "--summary", "对照差距小", "--content", "第一批数据", "--conclusion", "仍需复验")
        self.cli("update", *target, "--author", "乙", "--reason", "加入第二批", "--content", "两批数据")
        before = self.http.store.read()
        node = before["projects"][0]["nodes"][1]
        self.assertNotIn("_edit", node)
        self.assertTrue(node["summaryStale"])
        self.assertEqual([v["number"] for v in node["versions"]], [1, 2, 3])
        self.assertEqual(set(node["versions"][1]["changes"]), {"summary", "method", "conclusion"})
        for message in (self.cli("list"), self.cli("show", *target)):
            self.assertIn("正文 v3", message)
            self.assertIn("摘要待更新", message)
        log = self.cli("history", *target)
        for token in ("甲", "乙", "首次比较", "加入第二批", "实验内容", "实验总结", node["versions"][1]["time"]):
            self.assertIn(token, log)
        self.assertNotIn("第一批数据", log)
        older = self.cli("history", *target, "--version", "2")
        self.assertIn("第一批数据", older)
        self.assertNotIn("两批数据", older)
        self.cli("history", *target, "--version", "12", expected=1)
        self.assertEqual(self.http.store.read(), before)
        self.cli("update", *target, "--summary", "对照差距小", "--author", "丙", "--if-revision", "3")
        reviewed = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertFalse(reviewed.get("summaryStale"))
        self.assertEqual(reviewed["summary"], node["summary"])
        self.assertEqual(reviewed["events"][-1]["author"], "丙")
        self.assertEqual(reviewed["versions"][-1]["author"], "丙")
        self.assertEqual(reviewed["versions"][-1]["changes"], {})
        self.assertNotIn("摘要待更新", self.cli("show", *target))
        self.assertIn("没有变化", self.cli("update", *target, "--summary", "对照差距小"))

    def test_restore_checks_workspace_revision_and_keeps_evidence(self):
        target = ("campus", "N001")
        self.cli("update", *target, "--summary", "首次摘要", "--content", "第一批")
        self.cli("update", *target, "--summary", "第二份摘要", "--content", "追加实验")
        self.cli("run", *target, "追加试验", "--author", "试验员")
        self.cli("comment", *target, "请回看首批数据", "--author", "研究者")
        before = self.http.store.read()
        original = before["projects"][0]["nodes"][1]
        self.assertEqual(original["runs"][-1]["author"], "试验员")
        revision = str(before["revision"])
        for version, expected in (("2", "1"), ("99", revision)):
            self.cli("restore", *target, version, "--author", "甲", "--if-revision", expected, expected=1)
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            record.arguments(["restore", *target, "2", "--author", "甲"])
        self.assertEqual(self.http.store.read(), before)
        self.cli("restore", *target, "2", "--author", "甲", "--reason", "第二批口径有误", "--if-revision", revision)
        current = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertEqual((current["summary"], current["method"]), ("首次摘要", "第一批"))
        for key in ("runs", "comments", "status"):
            self.assertEqual(current[key], original[key])
        self.assertEqual(current["versions"][:-1], original["versions"])
        self.assertEqual(current["versions"][-1]["restoredFrom"], 2)
        self.assertTrue(current["summaryStale"])
        log = self.cli("history", *target)
        for token in ("恢复自 v2", "第二批口径有误", "甲"):
            self.assertIn(token, log)
        self.assertIn("追加实验", self.cli("history", *target, "--version", "3"))

    def test_history_reads_the_old_title_sections_and_references(self):
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][1]
        node.update(title="第一轮对比", sections=[{
            "id": "S1", "title": "误差复核", "text": "排除缺失值后计算",
            "refs": [{"kind": "run", "id": "R01"}],
        }])
        state = self.http.store.save(state)
        state["projects"][0]["nodes"][1].update(title="第二轮对比", sections=[])
        self.http.store.save(state)
        before = self.cli("history", "campus", "N001", "--version", "2")
        after = self.cli("history", "campus", "N001", "--version", "3")
        self.assertNotIn("第二轮对比", before)
        for token in ("第一轮对比", "误差复核", "排除缺失值后计算", "run R01"):
            self.assertIn(token, before)
            self.assertNotIn(token, after)

    def test_update_preserves_legacy_summary_and_node_materials(self):
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][0]
        node.update(conclusion="旧版摘要", title="对比样本", initiation={"purpose": "更早的目的"},
                    materials=[{"id": "M01", "title": "脚本", "type": "代码", "url": "src/compare.py"}])
        self.http.store.save(state)
        self.cli("update", "campus", "N000", "--conclusion", "新总结")
        edited = self.http.store.read()["projects"][0]["nodes"][0]
        self.assertEqual(edited["summary"], "旧版摘要")
        self.assertEqual(edited["conclusion"], "新总结")
        self.assertEqual(edited["goal"], "更早的目的")
        self.assertEqual(edited["initiation"], node["initiation"])
        self.assertEqual(edited["materials"], node["materials"])
        detail = self.cli("show", "campus", "N000")
        self.assertIn("工作区版本 3", detail)
        self.assertIn("对比样本", detail)
        self.assertIn("src/compare.py", detail)
        directory = self.http.store.root / "projects" / server.node_folder(state["projects"][0], node)
        self.assertIn(str(directory / "README.md"), detail)
        self.assertIn(str(directory / "SUMMARY.md"), detail)
        self.assertIn("新总结", (directory / "SUMMARY.md").read_text(encoding="utf-8"))

    def test_update_stdin_noop_and_invalid_input(self):
        content = "段落一\r\n\r\n  缩进文本。\r\n"
        stream = io.TextIOWrapper(io.BytesIO(content.encode("utf-8-sig")))
        with stream, patch.object(record.sys, "stdin", stream):
            self.cli("update", "campus", "N001", "--content", "-")
        before = self.http.store.read()
        normalized = "段落一\n\n  缩进文本。"
        self.assertEqual(before["projects"][0]["nodes"][1]["method"], normalized)
        self.assertIn("没有变化", self.cli("update", "campus", "N001", "--content", normalized))
        for flags in ([], ["--content", "x", "--next", " "], ["--content", "-", "--next", "-"],
                      ["--summary", "a", "--summary", "b"], ["--content", "旧文", "--if-revision", "1"]):
            self.cli("update", "campus", "N001", *flags, expected=1)
        self.assertEqual(self.http.store.read(), before)

    def test_errors_do_not_change_state(self):
        with patch.object(subprocess, "run", side_effect=FileNotFoundError()):
            self.assertIn("Git", self.cli("run", "campus", "N001", "测量", "--git", expected=1))
        self.cli("note", "campus", "N777", "不存在", expected=1)
        self.assertEqual(self.http.store.read(), self.original)
        state = self.http.store.read()
        state["projects"].append({**copy.deepcopy(state["projects"][0]), "id": "second"})
        self.http.store.save(state)
        self.assertIn("同名", self.cli("note", "用电预测", "N001", "歧义", expected=1))
        self.assertEqual(self.http.store.read(), state)

    def test_conflict_no_retry(self):
        newer = self.http.store.read()
        newer["projects"][0]["title"] = "新版本"
        self.http.store.save(newer)
        with self.assertRaisesRegex(ValueError, "版本已变化"):
            record.request(self.port, self.original)
        self.assertEqual(self.http.store.read(), newer)

    def test_branch_root_and_direct_child_creation(self):
        state = self.http.store.read()
        state["projects"].append({
            "id": "fresh", "title": "新研究", "question": "比较方案",
            "review": {"human": False, "agents": 0}, "mainId": None, "nodes": [], "proposals": [],
        })
        self.http.store.save(state)
        self.cli("branch", "fresh", "首个节点", "--parent", "N000", expected=1)
        out = self.cli("branch", "fresh", "数据核查", "--author", "Agent A", "--background", "核对样本口径")
        self.assertIn("N000", out)
        self.assertIn("README.md", out)
        saved = self.http.store.read()
        fresh = next(p for p in saved["projects"] if p["id"] == "fresh")
        self.assertEqual(fresh["mainId"], "N000")
        self.assertEqual(fresh["nodes"][0]["versions"][0]["author"], "Agent A")
        self.assertEqual(fresh["nodes"][0]["status"], "进行中")

        self.cli("branch", "fresh", "缺父节点", expected=1)
        stream = io.TextIOWrapper(io.BytesIO("用新特征测试。\r\n".encode("utf-8-sig")))
        with stream, patch.object(record.sys, "stdin", stream):
            child_out = self.cli("branch", "fresh", "特征实验", "--parent", "N000",
                                 "--author", "Agent B", "--kind", "实验", "--background", "-",
                                 "--reason", "验证增益")
        self.assertIn("N001", child_out)
        self.assertIn("README.md", child_out)
        saved = self.http.store.read()
        fresh = next(p for p in saved["projects"] if p["id"] == "fresh")
        self.assertEqual(fresh["mainId"], "N000")
        self.assertEqual(len(fresh["nodes"]), 2)
        child = fresh["nodes"][1]
        self.assertEqual((child["id"], child["parent"], child["kind"], child["status"]), ("N001", "N000", "实验", "待开始"))
        self.assertEqual((child["goal"], child["reason"]), ("用新特征测试。", "验证增益"))
        self.assertEqual(child["events"][0]["author"], "Agent B")
        self.assertEqual(child["versions"][0]["author"], "Agent B")

        self.cli("branch", "fresh", "推进主线", "--parent", "N001", "--author", "Agent C", "--main")
        fresh = next(p for p in self.http.store.read()["projects"] if p["id"] == "fresh")
        self.assertEqual(fresh["mainId"], "N002")

    def test_branch_proposal_and_agent_review_flow(self):
        state = self.http.store.read()
        state["projects"][0]["review"] = {"human": False, "agents": 2}
        self.http.store.save(state)
        out = self.cli("branch", "campus", "气象消融", "--parent", "N001", "--author", "Agent A",
                       "--background", "评估温度特征", "--reason", "夏季误差高")
        self.assertIn("分支提案", out)
        self.assertIn("P01", out)
        self.assertIn("P01", self.cli("list"))
        self.assertIn("气象消融", self.cli("proposals", "campus"))
        self.assertIn("待评审分支 P01", self.cli("show", "campus", "N001"))

        # Agent A approves twice -> still counts as 1 reviewer.
        self.cli("review", "campus", "P01", "同意", "--author", "Agent A", "--text", "有依据")
        self.cli("review", "campus", "P01", "同意", "--author", "Agent A", "--text", "补充理由")
        project = self.http.store.read()["projects"][0]
        self.assertEqual(len(project["proposals"]), 1)
        self.assertEqual(len(project["proposals"][0]["reviews"]), 1)
        self.assertEqual(len(project["proposals"][0]["history"]), 1)

        # Agent B rejects -> blocks creation.
        self.cli("review", "campus", "P01", "反对", "--author", "Agent B", "--text", "缺少数据")
        self.assertEqual(len(self.http.store.read()["projects"][0]["proposals"]), 1)

        # Agent B updates opinion to approve -> reaches 2/2 and materializes N002.
        done = self.cli("review", "campus", "P01", "同意", "--author", "Agent B", "--text", "数据已核实")
        self.assertIn("已创建节点", done)
        self.assertIn("N002", done)
        project = self.http.store.read()["projects"][0]
        self.assertEqual(project["proposals"], [])
        created = next(n for n in project["nodes"] if n["id"] == "N002")
        self.assertEqual(created["parent"], "N001")
        self.assertEqual(len(created["approvals"]), 2)

        # Human + Agent policy requires both.
        state = self.http.store.read()
        state["projects"][0]["review"] = {"human": True, "agents": 1}
        self.http.store.save(state)
        self.cli("branch", "campus", "跨年检验", "--parent", "N002", "--author", "Agent C")
        self.cli("review", "campus", "P02", "同意", "--author", "Agent C")
        self.assertEqual(len(self.http.store.read()["projects"][0]["proposals"]), 1)
        self.cli("review", "campus", "P02", "同意", "--role", "human", "--text", "可以推进")
        self.assertEqual(self.http.store.read()["projects"][0]["proposals"], [])
        self.assertTrue(any(n["id"] == "N003" for n in self.http.store.read()["projects"][0]["nodes"]))

    def test_run_lifecycle_and_frozen_protection(self):
        self.cli("branch", "campus", "待执行实验", "--parent", "N001", "--author", "Agent A")
        self.cli("run", "campus", "N002", "首轮训练", "--status", "运行中", "--author", "Agent A",
                 "--params", "lr=0.01", "--code", "train.py")
        node = next(n for n in self.http.store.read()["projects"][0]["nodes"] if n["id"] == "N002")
        self.assertEqual(node["status"], "进行中")
        self.assertEqual(node["runs"][0]["status"], "运行中")
        self.assertIn("运行中 R01 首轮训练", self.cli("list"))
        self.assertIn("Agent A", self.cli("list"))

        self.cli("run-update", "campus", "N002", "R01", "--status", "已完成",
                 "--metric", "MAE 92 kWh", "--output", "results/r01.csv", "--author", "Agent A")
        node = next(n for n in self.http.store.read()["projects"][0]["nodes"] if n["id"] == "N002")
        self.assertEqual((node["runs"][0]["status"], node["runs"][0]["metric"]), ("已完成", "MAE 92 kWh"))
        self.assertTrue(any("R01 · 首轮训练 更新为已完成，MAE 92 kWh" in e["text"] for e in node["events"]))
        self.assertTrue(node["summaryStale"])

        self.cli("verify", "campus", "N002", "R01", "复核一致", "--author", "Agent B", "--metric", "MAE 92.2 kWh")
        before = self.http.store.read()
        self.cli("run-update", "campus", "N002", "R01", "--metric", "篡改", expected=1)
        self.cli("run-update", "campus", "N002", "R02", "--metric", "篡改", expected=1)
        self.assertEqual(self.http.store.read(), before)

    def test_update_metadata_material_section_and_main(self):
        self.cli("update", "campus", "N001", "--title", "校历特征核验", "--status", "已完成",
                 "--kind", "验证", "--repeat", "允许复现", "--add-ref", "run:R01", "--author", "Agent A")
        node = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertEqual((node["title"], node["status"], node["kind"], node["repeat"]),
                         ("校历特征核验", "已完成", "验证", "允许复现"))
        self.assertEqual(node["refs"], [{"kind": "run", "id": "R01"}])
        self.assertTrue(any(e["type"] == "状态" and "已完成" in e["text"] for e in node["events"]))
        rev = self.http.store.read()["revision"]
        self.assertIn("没有变化", self.cli("update", "campus", "N001", "--status", "已完成"))
        self.assertEqual(self.http.store.read()["revision"], rev)

        sample_file = self.http.store.root / "metrics.csv"
        sample_file.write_bytes(b"day,mae\n1,94\n")
        self.cli("material", "campus", "N001", "训练脚本", "--type", "代码", "--path", "src/train.py",
                 "--note", "主入口", "--author", "Agent A")
        self.cli("material", "campus", "N001", "误差明细", "--type", "产出", "--upload", str(sample_file),
                 "--author", "Agent A")
        node = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertEqual([m["id"] for m in node["materials"]], ["M01", "M02"])
        self.assertTrue(node["materials"][1]["url"].startswith("/api/files/"))
        self.assertIn("[M01]", self.cli("show", "campus", "N001"))

        stream = io.TextIOWrapper(io.BytesIO("详细对比过程。\n".encode("utf-8")))
        with stream, patch.object(record.sys, "stdin", stream):
            self.cli("section", "campus", "N001", "对比分析", "--text", "-", "--ref", "run:R01",
                     "--ref", "material:M01", "--author", "Agent A", "--reason", "补充分析章节")
        self.cli("section", "campus", "N001", "对比分析（修订）", "--id", "S01",
                 "--text", "更新后的对比过程。", "--author", "Agent B")
        node = self.http.store.read()["projects"][0]["nodes"][1]
        self.assertEqual(len(node["sections"]), 1)
        self.assertEqual((node["sections"][0]["id"], node["sections"][0]["title"], node["sections"][0]["text"]),
                         ("S01", "对比分析（修订）", "更新后的对比过程。"))
        self.assertEqual(len(node["sections"][0]["refs"]), 2)

        self.cli("main", "campus", "N000", "--author", "Agent B", "--reason", "回退主线复查立项")
        project = self.http.store.read()["projects"][0]
        self.assertEqual(project["mainId"], "N000")
        self.assertTrue(any("主线终点从 N001 切换至 N000" in e["text"] for e in project["nodes"][0]["events"]))
        rev = self.http.store.read()["revision"]
        self.assertIn("主线未变化", self.cli("main", "campus", "N000"))
        self.assertEqual(self.http.store.read()["revision"], rev)

    def test_retryable_append_recovers_from_concurrent_revision_bump(self):
        real_request = record.request
        bumped = {"done": False}

        def racy_request(port, state=None, **kwargs):
            if state is not None and not bumped["done"]:
                bumped["done"] = True
                other = self.http.store.read()
                other["projects"][0]["nodes"][0].setdefault("events", []).append({
                    "id": "other-agent-event", "time": "2026-12-15T01:00:00Z",
                    "type": "记录", "author": "Agent Other", "text": "并行记录",
                })
                self.http.store.save(other)
            return real_request(port, state, **kwargs)

        with patch.object(record, "request", side_effect=racy_request):
            self.cli("note", "campus", "N001", "我的观察", "--author", "Agent Self")
        nodes = self.http.store.read()["projects"][0]["nodes"]
        self.assertTrue(any(e.get("text") == "并行记录" for e in nodes[0].get("events", [])))
        self.assertTrue(any(e.get("text") == "我的观察" for e in nodes[1].get("events", [])))

    def test_context_pack_surgical_show_and_outcome(self):
        self.cli("branch", "campus", "气象对照", "--parent", "N000", "--author", "Agent B", "--background", "检验温度")
        self.cli("branch", "campus", "跨年验证", "--parent", "N001", "--author", "Agent C", "--background", "2025年数据")
        self.cli("update", "campus", "N001", "--summary", "校历改善6%", "--outcome", "支持假设", "--author", "Agent A")
        self.cli("section", "campus", "N001", "误差拆解", "--text", "逐月拆解误差的完整正文段落，包含细节甲乙丙。", "--author", "Agent A")
        convo = self.http.store.root / "long_chat.md"
        convo.write_text("超长原始对话内容_NEVER_DUMP_IN_CONTEXT", encoding="utf-8")
        self.cli("conversation", "campus", "N001", "--file", str(convo), "--author", "我与 Agent")

        # Project-level context pack: compact tree + active stale run + no raw transcript.
        proj_ctx = self.cli("context", "campus")
        for token in ("NodeFlow 上下文", "全项目运行中", "请核实状态", "N000", "N001", "N002", "N003", "支持假设"):
            self.assertIn(token, proj_ctx)
        self.assertNotIn("NEVER_DUMP_IN_CONTEXT", proj_ctx)

        # Node-level context pack: lineage + sibling/child + section excerpt (not full body) + quick commands.
        node_ctx = self.cli("context", "campus", "N001")
        for token in ("沿途脉络", "N000", "相邻分支", "同级 N002", "子节点 N003", "当前节点 N001",
                      "结论: 支持假设", "误差拆解", "归档对话: 1 场", "快捷写回命令"):
            self.assertIn(token, node_ctx)
        self.assertNotIn("NEVER_DUMP_IN_CONTEXT", node_ctx)

        # JSON output works cleanly.
        import json
        parsed = json.loads(self.cli("context", "campus", "N001", "--json"))
        self.assertEqual(parsed["node"]["id"], "N001")
        self.assertEqual(parsed["node"]["outcome"], "支持假设")

        # Surgical show --section and --run return just that piece.
        sec_out = self.cli("show", "campus", "N001", "--section", "S01")
        self.assertIn("逐月拆解误差的完整正文段落", sec_out)
        self.assertNotIn("对话索引", sec_out)
        run_out = self.cli("show", "campus", "N001", "--run", "R01")
        self.assertIn("加入校历", run_out)
        self.assertIn("请核实状态", run_out)
        self.cli("show", "campus", "N001", "--section", "S99", expected=1)
        self.cli("show", "campus", "N001", "--run", "R99", expected=1)

        # Clearing outcome with --outcome 无 works.
        self.cli("update", "campus", "N001", "--outcome", "无", "--author", "Agent A")
        self.assertNotIn("outcome", self.http.store.read()["projects"][0]["nodes"][1])


if __name__ == "__main__":
    unittest.main()
