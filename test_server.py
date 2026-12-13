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

    def test_concurrent_writers(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(self.call, "PUT", "/api/state", workspace()) for _ in range(2)]
        self.assertEqual(sorted(f.result()[0] for f in futures), [200, 409])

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


if __name__ == "__main__":
    unittest.main()
