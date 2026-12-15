"""Exercise the real HTTP handlers against disposable records on a loopback port."""

import http.client
import json
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

import server


def workspace():
    root = {"id": "N000", "title": "立项", "parent": None}
    experiment = {
        "id": "N001", "title": "校历特征", "parent": "N000", "status": "进行中",
        "events": [{"author": "我", "type": "观察", "text": "检查代码", "time": "2026-12-09T09:00:00Z"}],
        "runs": [{"id": "R01", "name": "加入校历", "metric": "94 kWh", "code": "train.py"}],
    }
    return {"revision": 0, "projects": [
        {"id": "campus", "title": "用电预测", "mainId": "N001", "nodes": [root, experiment]}
    ]}


class LocalAppTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.http = server.LocalServer(("127.0.0.1", 0), server.Handler)
        self.http.store = server.Store(self.root)
        self.port = self.http.server_port
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        threading.Thread(target=self.http.serve_forever, args=(0.02,), daemon=True).start()

    def call(self, method, url, data=None, headers=None):
        if isinstance(data, dict):
            data = server.json_bytes(data)
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            conn.request(method, url, data, headers or {})
            resp = conn.getresponse()
            raw = resp.read()
            if resp.getheader("Content-Type").startswith("application/json"):
                raw = json.loads(raw)
            return resp.status, raw, resp.headers
        finally:
            conn.close()

    def test_save_export_and_history(self):
        self.assertEqual(self.call("GET", "/api/state")[1], {"revision": 0, "projects": []})
        self.assertTrue(server.running(self.port, self.root.resolve()))
        status, first, _ = self.call("PUT", "/api/state", workspace())
        self.assertEqual((status, first["revision"]), (200, 1))
        self.assertEqual(server.Store(self.root).read(), first)
        index = (self.root / "INDEX.md").read_text(encoding="utf-8")
        self.assertIn("用电预测", index)
        self.assertIn("校历特征", index)
        md = self.call("GET", "/api/export?id=campus")[1].decode()
        for text in ("检查代码", "94 kWh", "train.py"):
            self.assertIn(text, md)
        with patch.object(server, "KEEP_BACKUPS", 2):
            for rev in (1, 2, 3):
                updated = workspace()
                updated["revision"] = rev
                updated["projects"][0]["title"] = str(rev + 1)
                self.assertEqual(self.call("PUT", "/api/state", updated)[0], 200)
        versions = self.call("GET", "/api/history")[1]["versions"]
        self.assertEqual([v["revision"] for v in versions], [3, 2])
        self.assertEqual(self.call("GET", "/api/history/2")[1]["projects"][0]["title"], "2")
        self.assertEqual(self.call("GET", "/api/history/1")[0], 404)

    def test_reader_checks_for_new_writes_without_reloading_full_workspace(self):
        self.call("PUT", "/api/state", workspace())
        with patch.object(self.http.store, "read", side_effect=AssertionError("should skip full state")):
            self.assertEqual(self.call("GET", "/api/state?since=1")[1], {"revision": 1})
        revised = self.call("GET", "/api/state")[1]
        revised["projects"][0]["nodes"][1]["method"] = "补充实验"
        self.call("PUT", "/api/state", revised)
        self.call("GET", "/api/history/1")
        latest = self.call("GET", "/api/state?since=1")[1]
        self.assertEqual(latest["projects"][0]["nodes"][1]["method"], "补充实验")
        self.assertEqual(self.call("GET", "/api/state?since=2")[1], {"revision": 2})

    def test_remove_one_project_keeps_other_project_and_recoverable_snapshot(self):
        state = workspace()
        blank = {"id": "blank", "title": "用电预测", "mainId": None, "nodes": []}
        state["projects"].append(blank)
        before = self.call("PUT", "/api/state", state)[1]
        removed = self.call("PUT", "/api/state", {"revision": before["revision"], "projects": [blank]})
        self.assertEqual(removed[0], 200)
        self.assertEqual(self.call("GET", "/api/state")[1]["projects"], [blank])
        self.assertEqual(self.call("GET", "/api/history/1")[1], before)
        self.assertEqual(self.call("GET", "/api/node-path?project=campus&node=N001")[0], 404)
        self.assertEqual(self.call("PUT", "/api/state", {"revision": 1, "projects": []})[0], 409)
        self.assertEqual(self.call("GET", "/api/state")[1]["projects"], [blank])

    def test_concurrent_writers(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.call, "PUT", "/api/state", workspace()) for _ in range(2)]
        self.assertEqual(sorted(f.result()[0] for f in futures), [200, 409])

    def test_unstarted_project_export_history_and_first_node(self):
        state = workspace()
        blank = {"id": "blank", "title": "另一个研究", "question": "比较方法",
                 "mainId": None, "nodes": [], "proposals": []}
        state["projects"].insert(0, blank)
        status, first, _ = self.call("PUT", "/api/state", state)
        self.assertEqual(status, 200)
        self.assertEqual(self.call("GET", "/api/state")[1]["projects"][0], blank)
        index = (self.root / "INDEX.md").read_text(encoding="utf-8")
        local = (self.root / "projects" / server.project_file(blank)).read_text(encoding="utf-8")
        export = self.call("GET", "/api/export?id=blank")[1].decode()
        for text in (index, local, export):
            self.assertIn("暂无节点", text)
            self.assertIn("比较方法", text)
            self.assertNotIn("None", text)
        self.assertIn("校历特征", index)
        self.assertNotIn("N000", export)

        first["projects"][0].update(mainId="N000", nodes=[{"id": "N000", "parent": None, "title": "复查旧结果", "kind": "复现"}])
        self.assertEqual(self.call("PUT", "/api/state", first)[0], 200)
        self.assertEqual(self.call("GET", "/api/history/1")[1]["projects"][0], blank)
        self.assertIn("复查旧结果", self.call("GET", "/api/export?id=blank")[1].decode())

    def test_record_only_server_has_no_dispatch_or_polling(self):
        task = "/api/agent/" + "a" * 32
        headers = {"Origin": f"http://127.0.0.1:{self.port}", "X-NodeFlow": "codex"}
        self.assertFalse(hasattr(self.http, "agent"))
        for method, path in (("GET", "/api/agent"), ("POST", "/api/agent"),
                             ("GET", task), ("POST", task + "/cancel")):
            body = {"prompt": "test"} if method == "POST" else None
            self.assertEqual(self.call(method, path, body, headers)[0], 404)
        self.assertEqual(self.call("GET", "/api/state")[1]["revision"], 0)

    def test_invalid_main_or_proposal_rejected(self):
        for changes in ({"nodes": [], "mainId": "N000"},
                        {"nodes": [], "mainId": None, "proposals": [{"parent": "N000"}]},
                        {"mainId": None}, {"proposals": [{"parent": "N999"}]},
                        {"review": {"human": False, "agents": -1}},
                        {"review": {"human": "yes", "agents": 0}}):
            state = workspace()
            state["projects"][0].update(changes)
            self.assertEqual(self.call("PUT", "/api/state", state)[0], 400)
        self.assertEqual(self.call("GET", "/api/state")[1]["revision"], 0)

    def test_second_launch_opens_running_app(self):
        args = ["server.py", "--port", str(self.port), "--data", str(self.root)]
        with patch.object(sys, "argv", args), patch.object(server.webbrowser, "open") as launch:
            server.main()
        launch.assert_called_once_with(f"http://127.0.0.1:{self.port}/")

    def test_skip_invalid_tree_and_keep_old_record(self):
        status, valid, _ = self.call("PUT", "/api/state", workspace())
        self.assertEqual(status, 200)
        for parent in (None, "N001", "N002"):
            bad = workspace()
            bad["revision"] = 1
            bad["projects"][0]["nodes"][1]["parent"] = parent
            self.assertEqual(self.call("PUT", "/api/state", bad)[0], 400)
        self.assertEqual(self.call("GET", "/api/state")[1], valid)

    def test_keep_corrupt_file(self):
        path = self.root / "state.json"
        path.write_bytes(b"broken")
        self.assertEqual(self.call("PUT", "/api/state", workspace())[0], 500)
        self.assertEqual(path.read_bytes(), b"broken")

    def test_attachments(self):
        data = b"sample-data"
        url = self.call("POST", "/api/files", data)[1]["url"]
        self.assertEqual(self.call("POST", "/api/files", data)[1]["url"], url)
        status, file, headers = self.call("GET", url)
        self.assertEqual((status, file), (200, data))
        self.assertEqual(headers["Content-Disposition"], "attachment")
        with patch.object(server, "MAX_FILE", 1):
            self.assertEqual(self.call("POST", "/api/files", data)[0], 413)
        state = workspace()
        state["projects"][0]["nodes"][1]["materials"] = [{"title": "样本", "url": url}]
        self.call("PUT", "/api/state", state)
        local = next((self.root / "projects").glob("*.md")).read_text(encoding="utf-8")
        self.assertIn(url.replace("/api/", "../"), local)
        exported = self.call("GET", "/api/export?id=campus")[1].decode()
        self.assertIn(f"http://127.0.0.1:{self.port}{url}", exported)

    def test_local_access(self):
        self.assertEqual(self.call("GET", "/", headers={"Host": "example.org"})[0], 403)
        external = {"Origin": "http://example.org"}
        self.assertEqual(self.call("PUT", "/api/state", workspace(), external)[0], 403)
        self.assertEqual(self.call("POST", "/api/stop", b"", external)[0], 403)
        self.assertEqual(self.call("POST", "/api/stop", b"")[0], 403)
        for url in ("/server.py", "/../server.py", "/data/state.json", "/.git/config"):
            self.assertEqual(self.call("GET", url)[0], 404)
        with patch.object(server, "WEB", self.root):
            (self.root / "index.html").write_bytes(b"home")
            self.assertEqual(self.call("GET", "/")[1], b"home")

    def test_inline_image_magic_bytes_context_and_backup_zip(self):
        import io
        import zipfile

        png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16
        svg = b"<svg xmlns='http://www.w3.org/2000/svg' onload='alert(1)'></svg>"
        png_url = self.call("POST", "/api/files", png)[1]["url"]
        svg_url = self.call("POST", "/api/files", svg)[1]["url"]

        status, body, headers = self.call("GET", png_url + "?inline=1")
        self.assertEqual((status, body), (200, png))
        self.assertEqual(headers["Content-Type"], "image/png")
        self.assertEqual(headers["Content-Disposition"], "inline")
        self.assertEqual(headers["Content-Security-Policy"], "sandbox")

        # SVG must never be served inline even with ?inline=1.
        status, _, svg_headers = self.call("GET", svg_url + "?inline=1")
        self.assertEqual(status, 200)
        self.assertEqual(svg_headers["Content-Type"], "application/octet-stream")
        self.assertEqual(svg_headers["Content-Disposition"], "attachment")

        state = workspace()
        state["projects"][0]["nodes"][1]["materials"] = [{"id": "M01", "title": "loss.png", "url": png_url}]
        self.call("PUT", "/api/state", state)

        # Context API returns compact structured payload and rejects missing targets.
        c_status, ctx, _ = self.call("GET", "/api/context?project=campus&node=N001")
        self.assertEqual(c_status, 200)
        self.assertEqual(ctx["node"]["id"], "N001")
        self.assertEqual(self.call("GET", "/api/context?project=missing")[0], 404)
        self.assertEqual(self.call("GET", "/api/context?project=campus&node=N999")[0], 404)

        # Backup ZIP contains state.json, workspace docs, and referenced attachment.
        b_status, zbytes, b_headers = self.call("GET", "/api/backup")
        self.assertEqual(b_status, 200)
        self.assertEqual(b_headers["Content-Type"], "application/zip")
        self.assertIn("attachment", b_headers["Content-Disposition"])
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            names = set(zf.namelist())
            self.assertIn("state.json", names)
            self.assertIn("WORKSPACE.md", names)
            self.assertIn("INDEX.md", names)
            key = png_url.rsplit("/", 1)[-1]
            self.assertIn(f"files/{key}", names)
            self.assertEqual(zf.read(f"files/{key}"), png)


if __name__ == "__main__":
    unittest.main()
