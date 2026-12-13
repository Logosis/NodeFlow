"""从实验目录给本机 NodeFlow 追加记录。此入口不会启动实验。"""

import argparse
import http.client
import json
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone


def nonempty(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("内容不能为空")
    return text.strip()


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="NodeFlow 本机端口，默认 8765")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser("list", help="查看项目、节点和运行中实验")
    note = commands.add_parser("note", help="向时间线追加笔记")
    run = commands.add_parser("run", help="登记已有实验结果")
    for cmd in (listing, note, run):
        cmd.add_argument("--port", type=int, default=argparse.SUPPRESS, help="NodeFlow 本机端口")
    for cmd in (note, run):
        cmd.add_argument("project", help="项目名称或 ID")
        cmd.add_argument("node", help="节点编号，例如 N001")
    note.add_argument("text", type=nonempty, help="笔记内容")
    note.add_argument("--author", type=nonempty, default="我")
    note.add_argument("--type", choices=("记录", "想法", "观察", "调整", "结论", "讨论"), default="记录")
    run.add_argument("name", type=nonempty, help="实验运行名称")
    run.add_argument("--status", choices=("已完成", "失败"), default="已完成")
    for key, label in (("metric", "结果"), ("params", "参数"), ("note", "备注"),
                       ("code", "代码"), ("data", "数据"), ("env", "环境")):
        run.add_argument("--" + key, default="", help=label)
    run.add_argument("--git", action="store_true", help="追加当前工作目录的 Git 路径、提交及未提交标记")
    args = parser.parse_args(argv)
    if not 0 < args.port <= 65535:
        parser.error("端口应在 1 到 65535 之间")
    return args


def request(port, state=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        if state is None:
            conn.request("GET", "/api/state")
        else:
            body = json.dumps(state, ensure_ascii=False, allow_nan=False).encode()
            conn.request("PUT", "/api/state", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read())
        if response.status == 409:
            raise ValueError("工作区版本已变化，未写入。请重新查看后再试。")
        if response.status != 200:
            raise ValueError(data.get("error", f"服务返回 HTTP {response.status}"))
        if not isinstance(data, dict) or "projects" not in data or "revision" not in data:
            raise ValueError("本机服务未返回有效的 NodeFlow 数据")
        return data
    except (OSError, http.client.HTTPException) as exc:
        raise ValueError(f"无法确认本机端口 {port} 的响应，请检查 NodeFlow 和已有记录。") from exc
    finally:
        conn.close()


def git_info():
    def git(*args):
        return subprocess.run(
            ["git", "--no-optional-locks", "-c", "core.fsmonitor=false", *args],
            check=True, capture_output=True, timeout=15,
        ).stdout.decode("utf-8", "replace").strip()

    try:
        root = git("rev-parse", "--show-toplevel")
        commit = git("rev-parse", "--verify", "HEAD")
        dirty = git("status", "--porcelain", "--untracked-files=normal")
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError("无法读取 Git 信息，请确认已安装 Git 且当前目录属于已有提交的仓库。") from exc
    return f"{root} @ {commit}" + ("（有未提交改动）" if dirty else "")


def show(projects):
    if not projects:
        print("暂无项目，请先在 NodeFlow 中创建项目。")
    for project in projects:
        print(f"{project['title']}  [{project['id']}]  主线 {project['mainId']}")
        print(f"  {project.get('question') or '尚未填写研究问题'}")
        for node in project["nodes"]:
            print(f"  {node['id']} {node['title']} · {node.get('status', '')} · {node.get('repeat', '')}")
            if node.get("goal"):
                print(f"    {node['goal']}")
            for run in node.get("runs", []):
                if run.get("status") == "运行中":
                    print(f"    运行中 {run['id']} {run['name']} · {run['time']}")


def append(state, args):
    projects = state["projects"]
    matches = [p for p in projects if p["id"] == args.project] or [
        p for p in projects if p["title"] == args.project
    ]
    if not matches:
        raise ValueError("未找到项目。请运行 list 核对名称或 ID。")
    if len(matches) > 1:
        raise ValueError("存在同名项目，请使用项目 ID。")
    project = matches[0]
    node = next((n for n in project["nodes"] if n["id"] == args.node), None)
    if node is None:
        raise ValueError(f"该项目没有节点 {args.node}")
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    if args.action == "note":
        entry_id = str(uuid.uuid4())
        node.setdefault("events", []).append({
            "id": entry_id, "time": now, "type": args.type, "author": args.author, "text": args.text,
        })
    else:
        runs = node.setdefault("runs", [])
        numbers = [int(r["id"][1:]) for r in runs if re.fullmatch(r"R[0-9]+", r["id"])]
        number = max([int(node.get("runCounter", 0)), *numbers]) + 1
        entry_id = f"R{number:02}"
        code = args.code
        if args.git:
            code = " · ".join(filter(None, (code, git_info())))
        runs.append({
            "id": entry_id, "time": now, "name": args.name, "status": args.status,
            "metric": args.metric, "params": args.params, "note": args.note,
            "code": code, "data": args.data, "env": args.env,
        })
        node["runCounter"] = number
    project["updatedAt"] = node["updatedAt"] = now
    return entry_id


def main(argv=None):
    args = arguments(argv)
    try:
        state = request(args.port)
        if args.action == "list":
            show(state["projects"])
        else:
            entry_id = append(state, args)
            saved = request(args.port, state)
            print(f"已记录 {args.project} / {args.node} / {entry_id} · V{saved['revision']}")
            if saved.get("warning"):
                print(saved["warning"], file=sys.stderr)
    except ValueError as exc:
        print(f"NodeFlow · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
