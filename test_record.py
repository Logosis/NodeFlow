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

    def test_run_keeps_node_and_history(self):
        with patch.object(record, "git_info", side_effect=AssertionError("Git not requested")):
            self.cli("run", "campus", "N001", "重跑", "--status", "失败", "--note", "内存不足")
        state = self.http.store.read()
        node = state["projects"][0]["nodes"][1]
        self.assertEqual(node["status"], "进行中")
        self.assertEqual(node["runCounter"], 8)
        self.assertEqual(node["runs"][0], self.original["projects"][0]["nodes"][1]["runs"][0])
        self.assertEqual(node["runs"][1]["id"], "R08")
        self.assertEqual(node["runs"][1]["note"], "内存不足")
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


if __name__ == "__main__":
    unittest.main()
