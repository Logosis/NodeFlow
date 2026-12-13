"""NodeFlow 本地工作台。JSON 为主记录，Markdown 是可重新生成的阅读副本。"""

import argparse
import hashlib
import html
import http.client
import json
import mimetypes
import os
import re
import shutil
import tempfile
import threading
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit


ROOT = Path(__file__).resolve().parent
WEB = (ROOT / "web").resolve()
MAX_FILE = 64 * 1024 * 1024
MAX_STATE = 32 * 1024 * 1024
KEEP_BACKUPS = 30
FILE_URL = re.compile(r"/api/files/([a-f0-9]{64})")


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def records(items):
    if not isinstance(items, list) or not all(isinstance(item, dict) for item in items):
        raise Problem(400, "数据格式错误，应为记录列表")
    return items


def unique_ids(items):
    ids = [item.get("id") for item in items]
    if not all(isinstance(i, str) and i.strip() for i in ids) or len(set(ids)) != len(ids):
        raise Problem(400, "编号缺失或重复")


def validate(state):
    if not isinstance(state, dict) or type(state.get("revision")) is not int:
        raise Problem(400, "缺少工作区版本号")
    projects = records(state.get("projects"))
    unique_ids(projects)
    for p in projects:
        nodes = records(p.get("nodes"))
        unique_ids(nodes)
        parents = {n["id"]: n.get("parent") for n in nodes}
        if not isinstance(p.get("mainId"), str) or p["mainId"] not in parents:
            raise Problem(400, "项目主线必须指向现有节点")
        if list(parents.values()).count(None) != 1:
            raise Problem(400, "每个项目必须有一个立项根节点")
        # A path may join a previously checked path, but never itself.
        checked = set()
        for node_id in parents:
            path = set()
            while node_id is not None:
                if not isinstance(node_id, str) or node_id not in parents:
                    raise Problem(400, "找不到父节点")
                if node_id in checked:
                    break
                if node_id in path:
                    raise Problem(400, "科研树存在循环关系")
                path.add(node_id)
                node_id = parents[node_id]
            checked.update(path)
        for n in nodes:
            for field in ("events", "runs", "materials"):
                records(n.get(field, []))
        for proposal in records(p.get("proposals", [])):
            records(proposal.get("reviews", []))


def md(text):
    """Keep user notes as visible text when rendered in a Markdown viewer."""
    escaped = html.escape(str(text if text is not None else ""), quote=False)
    return re.sub(r"([\\`*\[\]|])", r"\\\1", escaped).replace("\n", "  \n  ")


def when(value):
    if not value:
        return ""
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt.astimezone().strftime("%Y-%m-%d %H:%M")
    except (ValueError, OSError, OverflowError):
        return md(value)


def project_file(p):
    # Titles and identifiers may contain slashes or Windows device names.
    return hashlib.sha256(p["id"].encode()).hexdigest()[:16] + ".md"


def fields(record, labels):
    return [f"- **{label}**　{md(record[key])}" for key, label in labels if record.get(key)]


def project_markdown(p, revision, base=None):
    title = md(p.get("title")) + ("（示例项目）" if p.get("sample") else "")
    nodes = p["nodes"]
    prefix = "" if base else "[项目目录](../INDEX.md) · "
    lines = [f"# {title}", "", f"{prefix}工作区版本 {revision} · {when(p.get('updatedAt'))}", ""]
    lines.extend(fields(p, [("question", "研究问题"), ("mainId", "当前主线")]))
    if isinstance(p.get("review"), dict):
        policy = p["review"]
        rules = ["需人工批准"] if policy.get("human") else []
        if policy.get("agents"):
            rules.append(f"至少 {md(policy['agents'])} 名 Agent 通过")
        lines.append("- **分支评审**　" + (" · ".join(rules) or "无必需评审"))
    lines += ["", "## 科研树", ""]
    children = {}
    for n in nodes:
        children.setdefault(n.get("parent"), []).append(n)
    todo = [(children[None][0], 0)]
    ordered = []
    while todo:
        n, depth = todo.pop()
        ordered.append(n)
        node_id = n["id"]
        label = f"{md(node_id)} {md(n.get('title'))}"
        status = " · ".join(md(n.get(k)) for k in ("status", "repeat") if n.get(k))
        lines.append(f"{'  ' * min(depth, 30)}- {label}　{status}")
        todo.extend((child, depth + 1) for child in reversed(children.get(node_id, [])))

    if p.get("proposals"):
        lines += ["", "## 待评审提案", ""]
        for prop in p["proposals"]:
            lines += [f"### {md(prop.get('parent'))} → {md(prop.get('title'))}", ""]
            lines.extend(fields(prop, [("goal", "目标"), ("reason", "分支依据")]))
            for r in prop.get("reviews", []):
                lines.append(f"- {when(r.get('time'))} {md(r.get('author'))} · {md(r.get('decision'))}　{md(r.get('text'))}")
            lines.append("")
    for n in ordered:
        lines += ["", f"## {md(n['id'])}　{md(n.get('title'))}", ""]
        lines.extend(fields(n, [
            ("parent", "父节点"), ("kind", "类型"), ("status", "进展"), ("repeat", "重复研究"),
            ("reason", "分支依据"), ("goal", "目标"), ("method", "方法"),
            ("conclusion", "结论"), ("next", "下一步"),
        ]))
        if n.get("approvals"):
            lines += ["", "### 分支评审", ""]
            for r in n["approvals"]:
                lines.append(f"- {when(r.get('time'))} {md(r.get('author'))} · {md(r.get('decision'))}　{md(r.get('text'))}")
        if n.get("events"):
            lines += ["", "### 实验过程", ""]
            for e in sorted(n["events"], key=lambda item: when(item.get("time"))):
                lines.append(f"- {when(e.get('time'))} · {md(e.get('type'))} · {md(e.get('author'))}　{md(e.get('text'))}")
        if n.get("runs"):
            lines += ["", "### 运行记录"]
            for run in n["runs"]:
                lines += ["", f"#### {md(run.get('id'))}　{md(run.get('name'))} · {when(run.get('time'))}", ""]
                lines.extend(fields(run, [
                    ("status", "状态"), ("params", "参数"), ("metric", "结果"), ("code", "代码"),
                    ("data", "数据"), ("env", "环境"), ("note", "备注"),
                ]))
        if n.get("materials"):
            lines += ["", "### 实验材料", ""]
            for a in n["materials"]:
                match = FILE_URL.fullmatch(str(a.get("url")))
                file_prefix = base + "/api" if base else ".."
                url = f"[附件]({file_prefix}/files/{match[1]})" if match else md(a.get("url"))
                lines.append(f"- {when(a.get('time'))} · {md(a.get('type'))} · {md(a.get('title'))}　{url}　{md(a.get('note'))}")
    return "\n".join(lines).rstrip() + "\n"


def write_atomic(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    output = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(output.name)
    try:
        with output:
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")


class Store:
    def __init__(self, directory):
        self.root = Path(directory).resolve()
        self.path = self.root / "state.json"
        self.lock = threading.Lock()

    def read(self, revision=None):
        path = self.path if revision is None else self.root / "backups" / f"rev-{revision:012d}.json"
        if not path.exists():
            if revision is None:
                return {"revision": 0, "projects": []}
            raise Problem(404, "该历史版本不存在或已过期")
        try:
            state = json.loads(path.read_bytes())
            validate(state)
            return state
        except (ValueError, RecursionError, Problem) as exc:
            raise Problem(500, "本地工作区读取失败，原文件已保留。请检查 state.json 或 backups 目录。") from exc

    def backups(self):
        return sorted((self.root / "backups").glob("rev-" + "[0-9]" * 12 + ".json"), reverse=True)

    def history(self):
        return {"versions": [
            {"revision": int(path.stem[4:]),
             "time": datetime.fromtimestamp(path.stat().st_mtime).astimezone().isoformat()}
            for path in self.backups()
        ]}

    def export(self, state):
        rev = state["revision"]
        lines = ["# NodeFlow 研究目录", "", f"工作区版本 {rev} · 由 NodeFlow 自动生成，保存项目时更新。请在应用内修改记录。"]
        for p in state["projects"]:
            name = project_file(p)
            write_atomic(self.root / "projects" / name, project_markdown(p, rev).encode())
            main = next(n for n in p["nodes"] if n["id"] == p["mainId"])
            sample = "（示例项目）" if p.get("sample") else ""
            lines += ["", f"## [{md(p.get('title'))}](projects/{name}){sample}", "", md(p.get("question")), "",
                      f"- 主线　{md(p['mainId'])} {md(main.get('title'))}",
                      f"- 待评审　{len(p.get('proposals', []))}"]
            lines.extend(fields(main, [("conclusion", "当前结论"), ("next", "下一步")]))
            for n in p["nodes"]:
                if n.get("status") in ("进行中", "待开始", "已暂停"):
                    lines.append(f"- {md(n['status'])}　{md(n['id'])} {md(n.get('title'))} · {md(n.get('repeat'))}")
                for run in n.get("runs", []):
                    if run.get("status") == "运行中":
                        lines.append(f"- 运行中　{md(n['id'])} / {md(run.get('id'))} {md(run.get('name'))} · {when(run.get('time'))}")
        write_atomic(self.root / "INDEX.md", ("\n".join(lines) + "\n").encode())

    def save(self, state):
        validate(state)
        with self.lock:
            previous = self.read()
            if state["revision"] != previous["revision"]:
                raise Problem(409, "其他窗口已经更新了工作区，请刷新后重试")
            state["revision"] += 1
            payload = json_bytes(state)
            if len(payload) > MAX_STATE:
                raise Problem(413, "记录过大，请将大段内容保存为附件")
            if self.path.exists():
                backup = self.root / "backups" / f"rev-{previous['revision']:012d}.json"
                write_atomic(backup, json_bytes(previous))
                mtime = self.path.stat().st_mtime_ns
                os.utime(backup, ns=(mtime, mtime))
            write_atomic(self.path, payload)
            # The new revision is committed. A mirror failure must not trigger a second write.
            try:
                self.export(state)
                for old in self.backups()[KEEP_BACKUPS:]:
                    old.unlink()
            except OSError as exc:
                print(f"工作区已保存，导出或备份清理未完成：{exc}", flush=True)
                return {**state, "warning": "工作区已保存，但生成目录或清理旧备份失败。"}
            return state


def workspace_key(root):
    return hashlib.sha256(os.fsencode(root)).hexdigest()


class LocalServer(ThreadingHTTPServer):
    # On Windows SO_REUSEADDR can bind two live servers to the same address.
    allow_reuse_address = os.name != "nt"


class Handler(BaseHTTPRequestHandler):
    def headers_for(self, status, content_type, length, *, attachment=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(length))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        if attachment:
            self.send_header("Content-Disposition", "attachment")
            self.send_header("Content-Security-Policy", "sandbox")
        self.end_headers()

    def reply(self, data, status=200):
        body = json_bytes(data)
        self.headers_for(status, "application/json; charset=utf-8", len(body))
        if self.command != "HEAD":
            self.wfile.write(body)

    def send_file(self, path, *, attachment=False):
        if not path.is_file():
            raise Problem(404, "未找到文件")
        mime = "application/octet-stream"
        if not attachment:
            mime = {".js": "text/javascript", ".mjs": "text/javascript", ".css": "text/css",
                    ".svg": "image/svg+xml"}.get(path.suffix, mimetypes.guess_type(path.name)[0] or mime)
        with path.open("rb") as source:
            self.headers_for(200, mime, os.fstat(source.fileno()).st_size, attachment=attachment)
            if self.command != "HEAD":
                shutil.copyfileobj(source, self.wfile)

    def payload(self, limit):
        if "Transfer-Encoding" in self.headers or "Content-Length" not in self.headers:
            raise Problem(411, "缺少请求长度")
        size = int(self.headers["Content-Length"])
        if size < 0 or size > limit:
            raise Problem(413, f"内容过大，最大 {limit // 1024**2} MB")
        body = self.rfile.read(size)
        if len(body) != size:
            raise Problem(400, "上传中断，请重试")
        return body

    def dispatch(self):
        store = self.server.store
        port = self.server.server_port
        host = self.headers.get("Host", "").lower()
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}"):
            raise Problem(403, "仅允许从本机访问")
        parts = urlsplit(self.path)
        url = unquote(parts.path)
        if self.command in ("POST", "PUT"):
            if (self.headers.get("Origin") not in (None, "http://" + host)
                    or self.headers.get("Sec-Fetch-Site") not in (None, "same-origin", "none")):
                raise Problem(403, "拒绝外部网页写入")
            if self.command == "PUT" and url == "/api/state":
                return self.reply(store.save(json.loads(self.payload(MAX_STATE))))
            if self.command == "POST" and url == "/api/stop":
                if self.headers.get("Origin") != "http://" + host or self.headers.get("X-NodeFlow") != "stop":
                    raise Problem(403, "请从本机页面确认停止")
                self.reply({"stopping": True})
                self.server.shutdown()
                return
            if self.command == "POST" and url == "/api/files":
                body = self.payload(MAX_FILE)
                key = hashlib.sha256(body).hexdigest()
                path = store.root / "files" / key
                if not path.exists():
                    write_atomic(path, body)
                return self.reply({"url": f"/api/files/{key}"})
            raise Problem(404, "未找到操作")

        if url == "/api/history":
            with store.lock:
                history = store.history()
            return self.reply(history)
        snapshot = re.fullmatch(r"/api/history/(\d{1,12})", url)
        if url in ("/api/state", "/api/export") or snapshot:
            with store.lock:
                state = store.read(int(snapshot[1]) if snapshot else None)
            if url == "/api/export":
                key = parse_qs(parts.query).get("id", [None])[0]
                project = next((p for p in state["projects"] if p["id"] == key), None)
                if project is None:
                    raise Problem(404, "找不到指定项目")
                body = project_markdown(project, state["revision"], "http://" + host).encode()
                self.headers_for(200, "text/markdown; charset=utf-8", len(body), attachment=True)
                if self.command != "HEAD":
                    self.wfile.write(body)
                return
            return self.reply(state)
        if url == "/api/instance":
            return self.reply({"nodeflow": workspace_key(store.root)})
        match = FILE_URL.fullmatch(url)
        if match:
            return self.send_file(store.root / "files" / match[1], attachment=True)
        if "\\" in url or ":" in url or any(part.startswith(".") for part in url.split("/")):
            raise Problem(404, "未找到文件")
        path = (WEB / (url.lstrip("/") or "index.html")).resolve()
        if not path.is_relative_to(WEB):
            raise Problem(404, "未找到文件")
        return self.send_file(path)

    def handle_request(self):
        try:
            self.dispatch()
        except Problem as exc:
            self.reply({"error": str(exc)}, exc.status)
        except (ValueError, RecursionError, OverflowError):
            self.reply({"error": "请求数据格式不正确"}, 400)
        except ConnectionError:
            pass
        except OSError as exc:
            self.log_error("%s", exc)
            self.reply({"error": "无法读写本地文件，请检查磁盘空间与目录权限"}, 500)

    do_GET = do_HEAD = do_PUT = do_POST = handle_request


def running(port, root):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
    try:
        conn.request("GET", "/api/instance")
        resp = conn.getresponse()
        return resp.status == 200 and json.loads(resp.read(256)) == {"nodeflow": workspace_key(root)}
    except (OSError, ValueError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def main():
    parser = argparse.ArgumentParser(description="NodeFlow 本地科研记录")
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    store = Store(args.data)
    url = f"http://127.0.0.1:{args.port}/"
    try:
        server = LocalServer(("127.0.0.1", args.port), Handler)
    except OSError:
        if not running(args.port, store.root):
            parser.error(f"端口 {args.port} 不可用。可以用 --port 指定另一个本机端口。")
        if not args.no_browser:
            webbrowser.open(url)
        print(f"NodeFlow 已在运行 {url}")
        return
    with server:
        server.store = store
        url = f"http://127.0.0.1:{server.server_port}/"
        print(f"NodeFlow  {url}\n本地记录  {store.root}\n关闭此窗口或按 Ctrl+C 可停止服务。", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
