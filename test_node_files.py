"""Node reading copies, using disposable directories and no listening server."""

import json
import re
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

import server


def read(path):
    return path.read_text(encoding="utf-8")


class NodeFilesTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = server.Store(tmp.name)
        self.node = {"id": "N000", "title": "立项", "goal": "验证预测精度", "status": "进行中",
                     "conclusion": "首轮基线", "next": "核对数据", "repeat": "允许复现",
                     "updatedAt": "2026-12-12T08:00:00Z"}
        self.project = {"id": "校园/用电", "title": "用电预测", "nodes": [self.node], "mainId": "N000"}
        self.state = {"revision": 0, "projects": [self.project]}
        self.projects = self.store.root / "projects"
        self.folder = self.projects / Path(server.project_file(self.project)).stem / "nodes" / "N000"

    def save(self):
        result = self.store.save(self.state)
        self.assertNotIn("warning", result)
        self.assertEqual(self.store.read(), self.state)
        self.assertNotIn("nodePaths", result)

    def node_info(self, node):
        query = urlencode({"project": self.project["id"], "node": node})
        request = SimpleNamespace(server=SimpleNamespace(store=self.store, server_port=1234),
                                  headers={"Host": "localhost:1234"}, command="GET",
                                  path="/api/node-path?" + query, reply=lambda data: data)
        return server.Handler.dispatch(request)

    def get_path(self, node):
        return Path(self.node_info(node)["path"])

    def test_conversation_batch_originals_and_references(self):
        stamp = self.node["updatedAt"]
        first = {"id": "3754dcb8-a370-4c84-8082-81dc32ee60e1", "time": stamp,
                 "title": "澄清范围", "text": "  原文开头\r\n\r\n保留\t空格和换行 🌱  \r\n",
                 "author": "研究者与同伴", "summary": "仅考虑工作日", "filename": "记录.txt"}
        second = {"id": "5733bb79-19da-4893-b70f-0444bafbb885", "time": stamp,
                  "title": "讨论对照", "text": "不截取这行作为摘要\n</pre></details><script>bad()</script>",
                  "filename": "记录.txt"}
        self.node.update(
            conversations=[first, second],
            discussion={"messages": [{"id": first["id"], "role": "user", "text": "旧版单条消息"}]},
            refs=[{"kind": "conversation", "id": first["id"]}, {"kind": "message", "id": first["id"]}],
            sections=[{"id": "S1", "text": "对照依据", "refs": [{"kind": "conversation", "id": second["id"]}]}],
        )
        self.save()
        info = self.node_info("N000")
        summary = read(self.folder / "SUMMARY.md")
        self.assertLess(info["readme"].index("对话记录（2 次）"), info["readme"].index("## 代码、材料与产出"))
        meta = json.loads(read(self.folder / "node.json"))
        self.assertEqual(len(meta["conversations"]), 2)
        for item, record in zip(self.node["conversations"], meta["conversations"]):
            path = f"conversations/{item['id']}.txt"
            self.assertEqual(record["path"], path)
            self.assertNotIn("text", record)
            self.assertEqual((self.folder / path).read_bytes(), item["text"].encode("utf-8"))
            self.assertIn(path, meta["files"])
            self.assertIn({"kind": "record", "label": "对话 · " + item["title"],
                           "path": str(self.folder / path)}, info["files"])
            for page in (info["readme"], summary):
                self.assertIn("对话记录（2 次）", page)
                self.assertIn(f"[{item['title']}]({path})", page)
                self.assertIn(first["summary"], page)
                self.assertNotIn(item["text"].splitlines()[0], page)
        self.assertIn("[对话 · 澄清范围](conversations/", summary)
        self.assertIn("](conversations/discussion.json)", summary)
        self.assertIn("[对话 · 讨论对照](../conversations/", read(self.folder / "research/S1.md"))
        self.assertNotIn("2 次对话", read(self.store.root / "INDEX.md"))
        self.assertNotIn("2 次对话", read(self.folder.parent.parent / "README.md"))
        export = server.project_markdown(self.project, self.state["revision"], "http://127.0.0.1")
        visible = re.sub(r"<details>.*?</details>", "", export, flags=re.S)
        self.assertIn("澄清范围", visible)
        self.assertIn("仅考虑工作日", visible)
        self.assertNotIn("不截取这行作为摘要", visible)
        self.assertIn("不截取这行作为摘要", export)
        self.assertIn("&lt;/pre&gt;&lt;/details&gt;&lt;script&gt;", export)
        self.assertNotIn("<script>", export)

    def test_child_conversations_and_appending_to_existing_node(self):
        first = {"id": "59184964-f305-4c5b-a45d-b4c33e308276", "title": "初次讨论",
                 "time": self.node["updatedAt"], "text": "根节点原文"}
        later = {**first, "id": "30c26ef6-239b-4927-8e76-670775f9e6ae", "title": "补充讨论", "text": "第二次"}
        self.node["conversations"] = [first]
        self.save()
        original = self.folder / "conversations" / (first["id"] + ".txt")
        original_time = original.stat().st_mtime_ns
        self.node["conversations"].append(later)
        self.project["nodes"].append({"id": "N001", "parent": "N000", "title": "新方向",
                                      "conversations": [{**first, "text": "子节点原文"}]})
        self.save()
        self.assertEqual(read(original), first["text"])
        self.assertEqual(original.stat().st_mtime_ns, original_time)
        child = self.get_path("N001")
        self.assertEqual(read(child / "conversations" / original.name), "子节点原文")
        self.assertIn("对话记录（1 次）", read(child / "README.md"))
        self.assertIn("对话记录（2 次）", read(self.folder / "SUMMARY.md"))
        self.assertEqual(self.store.read(1)["projects"][0]["nodes"][0]["conversations"], [first])
        original.write_text("本机改动", encoding="utf-8")
        self.assertTrue(self.store.refresh_documents())
        self.assertEqual(read(original), "本机改动")
        self.assertEqual(self.store.read(), self.state)

    def test_empty_conversations_preserve_all_older_file_bytes(self):
        self.node.update(discussion={"messages": [{"role": "agent", "text": "旧对话"}]},
                         initiation={"messages": [{"stage": "question", "text": "旧立项记录"}]})
        old_node = server.node_files(self.project, self.node)
        old_workspace = server.workspace_files(self.state)
        self.node["conversations"] = []
        self.assertEqual(server.node_files(self.project, self.node), old_node)
        self.assertEqual(server.workspace_files(self.state), old_workspace)

    def test_conversation_filenames_are_never_paths(self):
        self.node["conversations"] = [
            {"id": key, "time": self.node["updatedAt"], "title": "重复标题", "filename": "../../node.json",
             "text": "原文"} for key in ("../node", "CON", r"C:\folder\bad", "discussion")
        ]
        files = server.node_files(self.project, self.node)
        paths = [name for name in files if name.endswith(".txt")]
        self.assertEqual(len(paths), 4)
        for name in paths:
            self.assertRegex(name, r"^conversations/C-[0-9a-f]{20}\.txt$")

    def test_node_readme_and_file_inventory(self):
        attachment = self.store.root / "files" / ("f" * 64)
        server.write_atomic(attachment, b"private attachment")
        external = self.store.root / "private.txt"
        external.write_text("private document", encoding="utf-8")
        self.project["question"] = "哪个模型更合适"
        self.node.update(
            title="对比两个模型", method="固定相同种子", repeat="禁止重复",
            materials=[
                {"type": "代码", "title": "基线", "url": "src/train.py"},
                {"type": "文档", "title": "说明", "url": str(external)},
                {"type": "文献", "title": "出处", "url": "https://example.org/paper"},
                {"type": "附件", "title": "原始文件", "url": "/api/files/" + attachment.name},
            ],
            runs=[{"id": "R01", "name": "首次运行", "status": "运行中", "author": "研究者",
                   "code": "src/train.py", "data": "tab/data.csv", "output": "results/out.csv"}],
            sections=[{"id": "S1", "title": "测量条件", "text": "具体设置"}])
        self.save()
        info = self.node_info("N000")
        self.assertEqual(Path(info["path"]), self.folder)
        self.assertEqual(info["readme"], read(self.folder / "README.md"))
        self.assertIn(f"`{external}`", info["readme"])
        for term in ("对比两个模型", "校园/用电", "哪个模型更合适", "验证预测精度", "固定相同种子", "核对数据",
                     "运行中", "禁止重复", "研究者", "src/train.py", "tab/data.csv", "results/out.csv",
                     "SUMMARY.md", "record.py show", "record.py update", "--content", "--if-revision",
                     "--conclusion", "--author", "--background", "record.py run", "R01"):
            self.assertIn(term, info["readme"])
        self.assertNotIn("private document", info["readme"])
        self.assertNotIn("private attachment", info["readme"])
        self.assertIn("record.py update", read(self.store.root / "WORKSPACE.md"))
        entries = info["files"]
        self.assertEqual([r["kind"] for r in entries[:2]], ["readme", "summary"])
        self.assertTrue(all(set(r) == {"label", "kind", "path"} for r in entries))
        self.assertEqual(sum(r["path"] == "src/train.py" for r in entries), 1)
        pairs = {(r["kind"], r["path"]) for r in entries}
        for expected in [
            ("readme", str(self.folder / "README.md")), ("summary", str(self.folder / "SUMMARY.md")),
            ("file", str(attachment)), ("code", "src/train.py"), ("document", str(external)),
            ("document", "https://example.org/paper"), ("data", "tab/data.csv"),
            ("output", "results/out.csv"), ("record", str(self.folder / "runs" / "R01.json")),
            ("document", str(self.folder / "research" / "S1.md")),
            ("guide", str(self.store.root / "WORKSPACE.md")), ("guide", str(self.folder.parent.parent / "README.md")),
        ]:
            self.assertIn(expected, pairs)
        for link in re.findall(r"\]\(([^)]+)\)", info["readme"]):
            self.assertTrue((self.folder / link).is_file(), link)

    def test_missing_attachment_and_untrusted_paths_stay_literal(self):
        missing = "/api/files/" + "a" * 64
        self.node["materials"] = [
            {"title": "<img>", "url": missing},
            {"type": "代码", "url": "../other/tree/train.py"},
            {"type": "文档", "url": "/api/files/../../secret"},
        ]
        self.save()
        info = self.node_info("N000")
        self.assertNotIn("<img>", info["readme"])
        self.assertIn({"label": "<img>（附件未找到）", "kind": "file", "path": missing}, info["files"])
        paths = {row["path"] for row in info["files"]}
        self.assertIn("../other/tree/train.py", paths)
        self.assertIn("/api/files/../../secret", paths)

    def test_readme_exposes_context_but_only_safe_ids_in_commands(self):
        self.project["id"] = "test-study.1"
        child = {"id": "N001", "parent": "N000", "title": "实验", "summary": "摘要", "conclusion": "证据有限"}
        self.project["nodes"].append(child)
        self.save()
        guide = self.node_info("N001")["readme"]
        self.assertIn("[N000](../N000/README.md)", guide)
        self.assertIn("实验总结**　证据有限", guide)
        self.assertIn("../../../../../record.py", guide)
        self.assertIn("python record.py show test-study.1 N001", guide)
        for key in ("a;echo", "a b", "--help", "sample|next"):
            project = {**self.project, "id": key}
            guide = server.node_files(project, child)["README.md"].decode()
            self.assertNotIn("python record.py show " + key, guide)

    def test_revision_files_are_deltas_with_a_readable_index(self):
        self.node.update(summary="基线摘要", method="测量首次结果", conclusion="首轮结论",
                         _edit={"author": "研究者甲", "reason": "创建研究"})
        self.save()
        self.node.update(method="测量首次结果，再用新样本复核",
                         _edit={"author": "研究者乙", "reason": "补充样本<script>"})
        self.save()
        folder = self.folder / "versions"
        links = [self.store.root / "INDEX.md", self.folder.parent.parent / "README.md",
                 self.projects / server.project_file(self.project), self.folder / "SUMMARY.md",
                 self.folder / "README.md"]
        for path in links:
            self.assertIn("**摘要待更新**", read(path))
            self.assertIn("versions/README.md", read(path))
        meta = json.loads(read(self.folder / "node.json"))
        self.assertTrue(meta["summaryStale"])
        self.assertEqual(meta["currentVersion"], 2)
        self.assertEqual(meta["versionIndex"], "versions/README.md")
        self.assertNotIn("versions", meta)
        self.assertNotIn("versions/v0002.json", meta["files"])
        info = self.node_info("N000")
        self.assertIn(str(folder / "README.md"), [f["path"] for f in info["files"]])
        index = read(folder / "README.md")
        for text in ("研究者甲", "研究者乙", "补充样本&lt;script&gt;", "实验内容", "v0001.json", "v0002.json"):
            self.assertIn(text, index)
        self.assertNotIn("<script>", index)
        first = folder / "v0001.json"
        first_bytes = first.read_bytes()
        delta = json.loads(read(folder / "v0002.json"))
        self.assertEqual(delta["changes"], {"method": {"before": "测量首次结果", "after": self.node["method"]}})
        self.assertNotIn("基线摘要", read(folder / "v0002.json"))
        self.node.update(summary="新增样本支持原结论", _edit={"author": "研究者乙", "reason": "合并新数据"})
        self.save()
        for path in links:
            self.assertNotIn("**摘要待更新**", read(path))
        self.node["_edit"] = {"author": "研究者甲", "reason": "回看初版", "restore": 1}
        self.save()
        self.assertEqual(json.loads(read(folder / "v0004.json"))["restoredFrom"], 1)
        self.assertIn("恢复自 [V1](v0001.json)", read(folder / "README.md"))
        self.assertEqual(first.read_bytes(), first_bytes)
        for path in self.store.root.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", read(path)):
                self.assertTrue((path.parent / link).is_file(), link)

    def test_no_virtual_baseline_written_on_refresh_or_evidence_only(self):
        self.save()
        self.assertFalse(self.store.refresh_documents())
        self.node["runs"] = [{"id": "R01", "name": "新测量", "status": "已完成"}]
        self.save()
        self.assertNotIn("versions", self.node)
        self.assertFalse((self.folder / "versions").exists())
        self.assertIn("**摘要待更新**", read(self.folder / "SUMMARY.md"))
        self.node["_edit"] = {"author": "乙", "summaryReviewed": True}
        self.save()
        self.assertNotIn("**摘要待更新**", read(self.folder / "SUMMARY.md"))
        self.assertIn("正文未变", read(self.folder / "versions/README.md"))

    def test_handoff_uses_the_actual_node_and_port_without_pasting_research(self):
        self.node.update(title="不应复制的标题", goal="", conclusion="", next="")
        self.save()
        info = self.node_info("N000")
        first = info["handoff"]
        self.assertIn(str(self.folder / "README.md"), first)
        self.assertIn(str(server.ROOT / "record.py"), first)
        self.assertIn("--port 1234", first)
        self.assertIn("研究意图", first)
        self.assertNotIn(self.node["title"], first)
        for phrase in ("Agent 协作约定", "空节点", "已有研究", "父节点摘要", "先重读", "署名", "未保存"):
            self.assertIn(phrase, info["readme"])
        self.node.update(method="私有研究内容", summary="私有摘要", conclusion="")
        self.save()
        next_message = self.node_info("N000")["handoff"]
        self.assertIn("已有判断", next_message)
        self.assertNotIn("私有", next_message)
        self.node["method"] += "补充"
        self.save()
        before = self.store.path.read_bytes()
        stale = self.node_info("N000")["handoff"]
        self.assertIn("新增证据", stale)
        self.assertNotIn("私有", stale)
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_research_guidance_upgrades_only_unedited_copies(self):
        self.node["conversations"] = [{"id": "C1", "time": self.node["updatedAt"], "title": "讨论", "text": "原文"}]
        self.save()
        guide = self.folder / "README.md"
        workspace = self.store.root / "WORKSPACE.md"
        before = self.store.path.read_bytes()
        for name, content in server.workspace_files(self.state, transcript_era=True).items():
            server.write_atomic(self.store.root / name, content)
        self.assertIn("1 次对话", read(self.store.root / "INDEX.md"))
        for template in (server.RESEARCH_GUIDE, server.TRANSCRIPT_GUIDE, server.PRE_TRANSCRIPT_GUIDE):
            for path in (guide, workspace):
                prior = path.read_bytes().replace(server.RECORD_GUIDE.encode(), template.encode())
                path.write_bytes(prior)
            self.assertFalse(self.store.refresh_documents())
            for path in (guide, workspace):
                for text in ("Agent 协作约定", "一次独立研究", "record.py show", "record.py history", "--version", "--reason",
                             "record.py conversation", "--if-revision", "record.py update", "--summary", "--content"):
                    self.assertIn(text, read(path))
                self.assertNotIn("一个节点收纳一次或一批相关对话", read(path))
        self.assertNotIn("1 次对话", read(self.store.root / "INDEX.md"))
        self.assertNotIn("1 次对话", read(self.folder.parent.parent / "README.md"))
        self.assertEqual(read(self.folder / "conversations/C1.txt"), "原文")
        local = guide.read_bytes().replace(server.RECORD_GUIDE.encode(), server.TRANSCRIPT_GUIDE.encode()) + b"local"
        guide.write_bytes(local)
        self.assertTrue(self.store.refresh_documents())
        self.assertEqual(local, guide.read_bytes())
        self.assertEqual(before, self.store.path.read_bytes())

    def test_previous_guides_migrate_but_manual_edits_do_not(self):
        self.project["nodes"][0]["title"] = "先收集数据"
        server.write_atomic(self.store.path, server.json_bytes(self.state))
        for path, data in server.workspace_files(self.state, previous=True).items():
            server.write_atomic(self.store.root / path, data)
        for path, data in server.node_files(self.project, self.node).items():
            if path != "README.md":
                server.write_atomic(self.folder / path, data)
        self.assertFalse(self.store.refresh_documents())
        self.assertIn("record.py update", read(self.store.root / "WORKSPACE.md"))
        self.assertIn("nodes/N000/README.md", read(self.folder.parent.parent / "README.md"))
        self.assertIn("nodes/N000/README.md", read(self.store.root / "INDEX.md"))
        self.assertEqual(self.store.read(), self.state)
        self.assertFalse(self.store.backups())
        edited = self.folder / "README.md"
        edited.write_text("手动备注", encoding="utf-8")
        self.assertTrue(self.store.refresh_documents())
        self.assertEqual(read(edited), "手动备注")
        with self.assertRaises(server.Problem) as error:
            self.node_info("N000")
        self.assertEqual(error.exception.status, 409)

    def test_workspace_tree_summary_and_verification_links(self):
        stamp = self.node["updatedAt"]
        self.project.update(question="预测次日负荷", mainId="N001")
        self.node.update(summary="简短摘要", method="按日期切分", conclusion="增加数据没有改进",
                         reason="前次结果不稳定",
                         runs=[{"id": "R01", "name": "基线", "status": "已完成"},
                               {"id": "R02", "name": "独立复验", "author": "研究者", "time": stamp,
                                "verifies": "R01", "status": "失败", "code": "train.py @ abc",
                                "output": "results/log.txt"},
                               {"id": "R03", "name": "直接验证", "author": "研究者", "time": stamp,
                                "verifies": "node", "status": "已完成"}],
                         comments=[{"id": "C1", "author": "同行", "time": stamp, "text": "需复验"},
                                   {"id": "C2", "author": "研究者", "time": stamp, "text": "失败原因",
                                    "replyTo": "C1", "runId": "R02"},
                                   {"id": "C3", "author": "研究者", "time": stamp, "text": "已查证<script>",
                                    "runId": "R03"}],
                         refs=[{"kind": "comment", "id": "C2"}],
                         sections=[{"id": "S1", "title": "依据", "refs": [{"kind": "comment", "id": "C1"}]}])
        self.project["nodes"].insert(0, {"id": "N001", "title": "分支", "parent": "N000",
                                         "summary": "", "conclusion": "不应冒充摘要"})
        self.save()
        project_dir = self.folder.parent.parent
        readme = read(project_dir / "README.md")
        self.assertLess(readme.index("- [N000"), readme.index("  - [N001"))
        for text in ("校园/用电", "预测次日负荷", "简短摘要", "核对数据", "进行中", "3 条评论"):
            self.assertIn(text, readme)
        self.assertNotIn("不应冒充摘要", readme)
        guide = read(self.store.root / "WORKSPACE.md")
        for term in ("INDEX.md", "record.py show", "record.py comment", "record.py verify", "--reply-to"):
            self.assertIn(term, guide)
        summary = read(self.folder / "SUMMARY.md")
        full = read(self.projects / server.project_file(self.project))
        for view in (summary, full):
            for term in ("实验背景", "前次结果不稳定", "按日期切分", "实验总结", "增加数据没有改进",
                         "简短摘要", "R02", "R03", "研究者", "train.py @ abc", "results/log.txt", "复验本节点"):
                self.assertIn(term, view)
            self.assertNotIn("<script>", view)
        comments = read(self.folder / "comments.md")
        for term in ("回复 [C1]", "runs/R02.json", "复验 [R01]", "失败原因", "复验本节点"):
            self.assertIn(term, comments)
        self.assertIn("comments.md#", summary)
        self.assertIn("../comments.md#", read(self.folder / "research/S1.md"))
        for path in self.store.root.rglob("*.md"):
            for link in re.findall(r"\]\(([^)]+)\)", read(path)):
                file, _, anchor = link.partition("#")
                target = path.parent / file if file else path
                self.assertTrue(target.is_file(), link)
                if anchor:
                    self.assertIn(f'id="{anchor}"', read(target))

    def test_refresh_untouched_legacy_exports_without_writing_state(self):
        self.state["revision"] = 17
        server.write_atomic(self.store.path, server.json_bytes(self.state))
        before = self.store.path.read_bytes()
        for path, data in server.workspace_files(self.state, legacy=True).items():
            server.write_atomic(self.store.root / path, data)
        for path, data in server.node_files(self.project, self.node, legacy=True).items():
            server.write_atomic(self.folder / path, data)
        summary = self.folder / "SUMMARY.md"
        self.assertIn("**当前摘要**　首轮基线", read(summary))
        self.assertFalse(self.store.refresh_documents())
        self.assertIn("### 摘要\n\n首轮基线", read(summary))
        self.assertNotIn("实验总结", read(summary))
        self.assertTrue((self.folder.parent.parent / "README.md").exists())
        self.assertFalse(self.store.refresh_documents())
        self.assertEqual(self.store.path.read_bytes(), before)
        self.assertEqual(self.store.backups(), [])

    def test_migration_protects_even_same_size_local_edits(self):
        server.write_atomic(self.store.path, server.json_bytes(self.state))
        legacy = server.node_files(self.project, self.node, legacy=True)
        local = legacy["SUMMARY.md"].replace("首轮".encode(), "手改".encode())
        server.write_atomic(self.folder / "SUMMARY.md", local)
        server.write_atomic(self.store.root / "WORKSPACE.md", b"private")
        self.assertTrue(self.store.refresh_documents())
        self.assertEqual((self.folder / "SUMMARY.md").read_bytes(), local)
        self.assertEqual(read(self.store.root / "WORKSPACE.md"), "private")
        self.assertTrue((self.store.root / "INDEX.md").exists())

    def test_first_edit_can_upgrade_old_mirror_with_runs(self):
        self.node["runs"] = [{"id": "R01", "name": "原始运行", "params": "seed=1", "metric": "0.89"}]
        server.write_atomic(self.store.path, server.json_bytes(self.state))
        for name, body in server.workspace_files(self.state, legacy=True).items():
            server.write_atomic(self.store.root / name, body)
        for name, body in server.node_files(self.project, self.node, legacy=True).items():
            server.write_atomic(self.folder / name, body)
        self.node.update(summary="再次分析", conclusion="新增总结")
        self.save()
        self.assertIn("再次分析", read(self.folder / "SUMMARY.md"))
        self.assertIn("新增总结", read(self.projects / server.project_file(self.project)))
        self.assertIn("再次分析", read(self.store.root / "INDEX.md"))
        self.assertNotIn("summary", self.store.read(0)["projects"][0]["nodes"][0])

    def test_new_empty_project_also_has_a_readable_directory(self):
        self.project.update(nodes=[], mainId=None)
        self.save()
        readme = self.folder.parent.parent / "README.md"
        self.assertIn("暂无节点", read(readme))
        for path in (readme, self.projects / server.project_file(self.project), self.store.root / "INDEX.md"):
            self.assertNotIn("尚未立项", read(path))
        self.assertIn(readme.relative_to(self.store.root).as_posix(), read(self.store.root / "INDEX.md"))
        self.assertFalse(self.folder.exists())

    def test_old_project_lazy_path_without_state_change(self):
        server.write_atomic(self.store.path, server.json_bytes(self.state))
        self.assertEqual(self.get_path("N000"), self.folder)
        self.assertEqual(self.store.read(), self.state)
        self.assertEqual({p.name for p in self.folder.iterdir()}, {"README.md", "SUMMARY.md", "node.json"})
        with self.assertRaises(server.Problem) as err:
            self.get_path("../N999")
        self.assertEqual(err.exception.status, 404)

    def test_old_wizard_title_is_not_a_research_plan(self):
        self.node.update(initiation={"purpose": "研究目的"}, next="明确研究问题")
        self.save()
        self.assertEqual(self.store.read()["projects"][0]["nodes"][0]["next"], "明确研究问题")
        for path in (self.folder / "SUMMARY.md", self.store.root / "INDEX.md"):
            self.assertNotIn("明确研究问题", read(path))
        self.node["next"] = "复核一轮基线"
        self.save()
        self.assertIn("复核一轮基线", read(self.folder / "SUMMARY.md"))

    def test_summary_navigation_and_verbatim_records(self):
        self.node.update(
            events=[{"id": "E1", "text": "核对数据集"}],
            runs=[{"id": "R01", "params": "seed=1", "code": "train.py @ abc", "metric": "12"}],
            materials=[{"id": "A1", "url": "/api/files/" + "1" * 64}],
            initiation={"papers": [{"id": "P1", "title": "已有论文"}], "steps": {"gap": {"summary": "草稿"}},
                        "messages": [{"id": "M1", "text": "立项对话"}]},
            discussion={"messages": [{"id": "M2", "role": "agent", "text": "原始对话</details>"}],
                        "draft": "未采用草稿", "unread": "node"},
            sections=[{"id": "S01", "title": "基线", "text": "详细推导", "refs": [{"kind": "run", "id": "R01"}]}],
            refs=[{"kind": "event", "id": "E1"}, {"kind": "paper", "id": "P1"},
                  {"kind": "message", "id": "M2"}, {"kind": "material", "id": "missing"}],
        )
        self.save()
        self.assertIn(server.node_folder(self.project, self.node) + "/SUMMARY.md", read(self.store.root / "INDEX.md"))
        summary = read(self.folder / "SUMMARY.md")
        for field in ("title", "goal", "conclusion", "next", "status", "repeat"):
            self.assertIn(self.node[field], summary)
        for text in ("未采用草稿", "原始对话", "详细推导", "已有论文"):
            self.assertNotIn(text, summary)
        self.assertIn("未找到原记录", summary)
        for link in re.findall(r"\]\(([^)]+)\)", summary):
            self.assertTrue((self.folder / link).is_file(), link)
        meta = json.loads(read(self.folder / "node.json"))
        self.assertEqual(meta["refs"], self.node["refs"])
        section = read(self.folder / meta["sections"][0]["path"])
        self.assertIn("详细推导", section)
        self.assertIn("../runs/R01.json", section)
        for file, body in {
            "conversations/discussion.json": self.node["discussion"],
            "conversations/initiation.json": self.node["initiation"]["messages"],
            "records/initiation.json": {"steps": self.node["initiation"]["steps"]},
            "records/papers.json": self.node["initiation"]["papers"],
            "records/materials.json": self.node["materials"],
            "records/events.json": self.node["events"],
            "runs/R01.json": self.node["runs"][0],
        }.items():
            self.assertEqual(json.loads(read(self.folder / file)), body)
        full = read(self.projects / server.project_file(self.project))
        visible = re.sub(r"<details>.*?</details>", "", full, flags=re.S)
        for text in ("原始对话&lt;/details&gt;", "详细推导"):
            self.assertIn(text, full)
            self.assertNotIn(text, visible)
        self.assertFalse(list(self.projects.rglob("train.py")))

    def test_retire_only_unmodified_generated_files(self):
        self.node["sections"] = [{"id": "S1", "title": "旧题"}, {"id": "S2", "text": "初稿"}]
        self.save()
        research = self.folder / "research"
        personal = research / "notes.md"
        personal.write_text("个人文件", encoding="utf-8")
        edited = research / "S2.md"
        edited.write_text("本地修改", encoding="utf-8")
        self.node["sections"] = [{"id": "S1", "title": "新题"}]
        self.save()
        self.assertIn("新题", read(research / "S1.md"))
        self.assertNotIn("旧题", read(self.folder / "SUMMARY.md"))
        self.node["sections"] = []
        self.save()
        self.assertFalse((research / "S1.md").exists())
        self.assertEqual(read(personal), "个人文件")
        self.assertEqual(read(edited), "本地修改")
        self.assertNotIn("research/", read(self.folder / "SUMMARY.md"))

    def test_unsafe_ids_cannot_escape(self):
        self.node["id"] = self.project["mainId"] = r"..\..\..\CON"
        self.node["runs"] = [{"id": "../../state"}, {"id": "C:evil"}, {"id": "aux"}]
        self.node["sections"] = [{"id": "../../../../state", "title": "NUL"}]
        self.save()
        path = self.get_path(self.node["id"])
        self.assertEqual(path.parent, self.folder.parent)
        self.assertRegex(path.name, r"^N-[0-9a-f]+$")
        self.assertEqual(len(list((path / "runs").glob("*.json"))), 3)
        self.assertEqual(len(list((path / "research").glob("*.md"))), 1)
        self.assertEqual(self.store.read(), self.state)

    def test_conflicting_local_copy_survives_save(self):
        self.save()
        local = self.folder / "SUMMARY.md"
        local.write_text("本地批注", encoding="utf-8")
        self.node["conclusion"] = "新摘要"
        self.assertIn("warning", self.store.save(self.state))
        self.assertEqual(read(local), "本地批注")
        self.assertEqual(self.store.read(), self.state)
        with self.assertRaises(server.Problem) as err:
            self.get_path("N000")
        self.assertEqual(err.exception.status, 409)

    def test_invalid_notes_cannot_replace_state(self):
        self.save()
        original = self.store.read()
        for invalid in ({"sections": [{"id": "A"}, {"id": "A"}]},
                        {"sections": [{"id": "S1", "refs": [{"kind": "file", "id": "X"}]}]},
                        {"refs": [{"kind": "event", "id": 1}]}, {"discussion": {"pending": {"id": "../"}}},
                        {"discussion": {"messages": [{"role": "user", "text": []}]}}):
            with self.subTest(invalid=invalid), self.assertRaises(server.Problem):
                self.project["nodes"] = [{**self.node, **invalid}]
                self.store.save(self.state)
            self.assertEqual(self.store.read(), original)

    def test_project_path_handoff_and_proposals_in_project_readme(self):
        def project_info(pid):
            query = urlencode({"project": pid})
            request = SimpleNamespace(server=SimpleNamespace(store=self.store, server_port=8766),
                                      headers={"Host": "localhost:8766"}, command="GET",
                                      path="/api/project-path?" + query, reply=lambda data: data)
            return server.Handler.dispatch(request)

        self.project.update(
            id="study-1", title="绝密项目标题", question="绝密问题内容",
            review={"human": False, "agents": 0},
            proposals=[{"id": "P01", "parent": "N000", "title": "补充消融", "author": "Agent A",
                        "goal": "检查特征贡献", "reason": "定位收益来源",
                        "review": {"human": True, "agents": 0},
                        "reviews": [{"role": "agent", "author": "Agent B", "decision": "同意", "text": "赞成"}]}],
        )
        self.node["runs"] = [{"id": "R01", "name": "基线训练", "status": "运行中", "author": "Agent A"}]
        self.save()
        info = project_info("study-1")
        self.assertTrue(info["readmePath"].endswith("README.md"))
        self.assertIn(info["readmePath"], info["handoff"])
        self.assertIn("--port 8766", info["handoff"])
        self.assertIn("直接新建子节点", info["handoff"])
        self.assertNotIn("绝密项目标题", info["handoff"])
        self.assertNotIn("绝密问题内容", info["handoff"])
        for token in ("允许直接新建子节点", "待评审提案（1）", "P01", "补充消融", "Agent A", "Agent B",
                      "record.py branch study-1", "record.py proposals study-1"):
            self.assertIn(token, info["readme"])

        # Project with review policy reflects proposal wording in both node and project handoff.
        self.project["review"] = {"human": True, "agents": 1}
        self.save()
        reviewed_info = project_info("study-1")
        self.assertIn("提交分支提案", reviewed_info["handoff"])
        self.assertIn("需人工批准 · 至少 1 名 Agent 通过", reviewed_info["readme"])
        self.assertIn("提交分支提案", self.node_info("N000")["handoff"])

        # Empty project handoff guides Agent to create N000 via branch.
        self.project.update(nodes=[], mainId=None, proposals=[])
        self.save()
        empty_info = project_info("study-1")
        self.assertIn("尚无节点", empty_info["handoff"])
        self.assertIn("record.py branch", empty_info["handoff"])

        # Manual edits to project README are never overwritten and surface 409.
        readme_file = Path(empty_info["readmePath"])
        readme_file.write_text("本地手写备注", encoding="utf-8")
        self.assertTrue(self.store.refresh_documents())
        self.assertEqual(read(readme_file), "本地手写备注")
        with self.assertRaises(server.Problem) as err:
            project_info("study-1")
        self.assertEqual(err.exception.status, 409)

    def test_pre_branch_guides_upgrade_without_conflict(self):
        self.save()
        before = self.store.path.read_bytes()
        for name, content in server.workspace_files(self.state, pre_branch=True).items():
            server.write_atomic(self.store.root / name, content)
        node_readme = self.folder / "README.md"
        old_node = node_readme.read_bytes().replace(server.RECORD_GUIDE.encode(), server.PREVIOUS_RECORD_GUIDE.encode())
        node_readme.write_bytes(old_node)
        self.assertFalse(self.store.refresh_documents())
        self.assertIn("record.py branch", read(node_readme))
        self.assertIn("record.py run-update", read(self.store.root / "WORKSPACE.md"))
        self.assertIn("分支规则", read(self.folder.parent.parent / "README.md"))
        self.assertEqual(self.store.path.read_bytes(), before)

    def test_handoff_includes_one_shot_context_command_only_for_safe_ids(self):
        self.project["id"] = "study-1"
        self.save()
        node_handoff = self.node_info("N000")["handoff"]
        self.assertIn("context study-1 N000", node_handoff)
        self.assertIn("--port 1234", node_handoff)
        # Unsafe project ID must not be spliced into a shell command.
        self.project["id"] = "校园/用电"
        self.save()
        unsafe_handoff = self.node_info("N000")["handoff"]
        self.assertNotIn("context 校园/用电", unsafe_handoff)
        self.assertIn("README.md", unsafe_handoff)


if __name__ == "__main__":
    unittest.main()
