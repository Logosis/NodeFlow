"""从实验目录给本机 NodeFlow 追加记录。此入口不会启动实验。"""

import argparse
import http.client
import json
import re
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from exploration import initiation_progress, reading_node, validate_node
from node_versions import history, snapshot


FIELDS = (
    ("summary", "summary", "摘要"),
    ("background", "goal", "实验背景与目的"),
    ("content", "method", "实验内容"),
    ("conclusion", "conclusion", "实验总结"),
    ("next", "next", "下一步"),
)
LABELS = {"title": "标题", **{key: label for _, key, label in FIELDS}, "sections": "章节", "refs": "引用"}


def nonempty(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("内容不能为空")
    return text.strip()


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="NodeFlow 本机端口，默认 8765")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser("list", help="查看研究树、正文版本和运行中实验")
    detail = commands.add_parser("show", help="查看节点目录、研究正文、材料、运行与评论编号")
    versions = commands.add_parser("history", help="查看节点历次修订，指定 --version 可读旧正文")
    restore = commands.add_parser("restore", help="将旧正文恢复为新版本，保留实验和评论", allow_abbrev=False)
    conversation = commands.add_parser(
        "conversation", help="归档已有对话（可选）",
        description="每个 UTF-8 文本文件保存为一场完整对话，按输入顺序一次写入。不会执行文件内容。",
        allow_abbrev=False,
    )
    update = commands.add_parser(
        "update", help="填写或修订节点正文，保留此前内容",
        description="选择一项或多项填写。未指定的栏目保持原样。可将一项写成 - 以读取 UTF-8 标准输入。",
        allow_abbrev=False,
    )
    note = commands.add_parser("note", help="向时间线追加笔记")
    run = commands.add_parser("run", help="登记已有实验结果")
    comment = commands.add_parser("comment", help="追加评论或回复")
    verify = commands.add_parser("verify", help="登记独立复验及评论，不执行实验")
    node_commands = (detail, versions, restore, conversation, update, note, run, comment, verify)
    for cmd in (listing, *node_commands):
        cmd.add_argument("--port", type=int, default=argparse.SUPPRESS, help="NodeFlow 本机端口")
    for cmd in node_commands:
        cmd.add_argument("project", help="项目名称或 ID")
        cmd.add_argument("node", help="节点编号，例如 N001")
    for cmd in (update, note, run, comment, verify):
        cmd.add_argument("--author", type=nonempty, default="我", help="署名")
    conversation.add_argument("--file", required=True, action="append", metavar="FILE",
                              help="每场对话传一次 --file，用 - 读取标准输入")
    conversation.add_argument("--author", type=nonempty, help="这批对话的来源或参与者")
    conversation.add_argument("--title", type=nonempty, help="单场标题，默认使用文件名")
    conversation.add_argument("--summary", type=nonempty, help="单场简述，不更改节点摘要")
    for option, _, label in FIELDS:
        update.add_argument("--" + option, action="append", metavar="TEXT", help=label)
    versions.add_argument("--version", type=int, metavar="N", help="查看第 N 版研究正文")
    restore.add_argument("version", type=int, metavar="VERSION", help="要恢复的正文版本号")
    restore.add_argument("--author", type=nonempty, required=True, help="恢复操作署名")
    for cmd in (update, restore):
        cmd.add_argument("--reason", type=nonempty, help="本次修订原因")
        cmd.add_argument("--if-revision", type=int, required=cmd is restore,
                         help="仅当工作区版本与 show 显示的版本号一致时写入")
    note.add_argument("text", type=nonempty, help="笔记内容")
    note.add_argument("--type", choices=("记录", "想法", "观察", "调整", "结论", "讨论"), default="记录")
    comment.add_argument("text", type=nonempty, help="评论内容")
    comment.add_argument("--reply-to", type=nonempty, help="要回复的评论编号，使用 show 查看")
    verify.add_argument("target", type=nonempty, help="已有运行编号，例如 R01，或填 node 复验整个探索")
    verify.add_argument("text", type=nonempty, help="对复验结果的看法，将同时写入评论")
    verify.add_argument("--name", type=nonempty, help="复验名称")
    run.add_argument("name", type=nonempty, help="实验运行名称")
    for cmd in (run, verify):
        cmd.add_argument("--status", choices=("已完成", "失败"), default="已完成")
        cmd.add_argument("--metric", default="", help="本次运行的结果")
        cmd.add_argument("--output", default="", help="本次产出数据或文件位置")
        cmd.add_argument("--note", default="", help="本次运行的备注")
        for key, label in (("params", "参数"), ("code", "代码"), ("data", "数据"), ("env", "环境")):
            cmd.add_argument("--" + key, help=label + ("，默认沿用原运行" if cmd is verify else ""))
    run.add_argument("--git", action="store_true", help="追加当前工作目录的 Git 路径、提交及未提交标记")
    args = parser.parse_args(argv)
    if not 0 < args.port <= 65535:
        parser.error("端口应在 1 到 65535 之间")
    return args


def request(port, state=None, *, node_path=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        if node_path is not None:
            conn.request("GET", "/api/node-path?" + urlencode(node_path))
        elif state is None:
            conn.request("GET", "/api/state")
        else:
            body = json.dumps(state, ensure_ascii=False, allow_nan=False).encode()
            conn.request("PUT", "/api/state", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read())
        if response.status == 409 and state is not None:
            raise ValueError("工作区版本已变化，未写入。请重新查看后再试。")
        if response.status != 200:
            raise ValueError(data.get("error", f"服务返回 HTTP {response.status}"))
        if node_path is not None:
            if not isinstance(data, dict) or not isinstance(data.get("path"), str):
                raise ValueError("本机服务未返回节点目录")
        elif not isinstance(data, dict) or "projects" not in data or "revision" not in data:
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


def version_label(node):
    current = node["versions"][-1]["number"] if node.get("versions") else 1
    return f"正文 v{current}" + (" · 摘要待更新" if node.get("summaryStale") else "")


def show(projects):
    if not projects:
        print("暂无项目，请先在 NodeFlow 中创建项目。")
    for project in projects:
        progress = f"主线 {project['mainId']}" if project["nodes"] else "尚无节点"
        print(f"{project['title']}  [{project['id']}]  {progress}")
        print(f"  {project.get('question') or '尚未填写研究问题'}")
        children = {}
        for node in project["nodes"]:
            children.setdefault(node.get("parent"), []).append(node)
        todo = [(row, "  ", "") for row in children.get(None, [])]
        while todo:
            node, prefix, label = todo.pop()
            details = (node.get("status"), node.get("repeat"), version_label(node),
                       f"{len(node.get('comments', []))} 条评论")
            print(f"{prefix}{label}{node['id']} {node['title']} · " + " · ".join(filter(None, details)))
            if label:
                prefix += "│  " if label == "├─ " else "   "
            if node.get("initiation") is not None:
                print(f"{prefix}  {initiation_progress(node['initiation'])}")
            readable = reading_node(node)
            summary = " ".join((readable.get("summary") or readable.get("goal") or "").split())
            if summary:
                print(f"{prefix}  {summary[:100]}{'…' if len(summary) > 100 else ''}")
            for run in node.get("runs", []):
                if run.get("status") == "运行中":
                    print(f"{prefix}  运行中 {run['id']} {run.get('name', '')} · {run.get('time', '')}")
            for i, child in enumerate(reversed(children.get(node["id"], []))):
                todo.append((child, prefix, "├─ " if i else "└─ "))


def show_body(node):
    for _, key, label in FIELDS:
        if node.get(key):
            print(f"\n{label}\n{node[key]}")
    for owner in (node, *node.get("sections", [])):
        if owner is not node:
            print(f"\n章节 · {owner.get('title') or '未命名'}\n{owner.get('text', '')}")
        if owner.get("refs"):
            print("引用　" + " · ".join(f"{ref['kind']} {ref['id']}" for ref in owner["refs"]))


def show_history(node, number):
    heading = node["id"] if number is not None else f"{node['id']}  {node['title']}"
    print(f"{heading} · 当前{version_label(node)}")
    for row in reversed(history(node)):
        if number is not None and number != row["number"]:
            continue
        changed = "、".join(LABELS.get(key, key) for key in row["changes"])
        if not changed:
            changed = "初始正文" if row["number"] == 1 else "正文未变"
        origin = f" · 恢复自 v{row['restoredFrom']}" if row.get("restoredFrom") else ""
        print(f"v{row['number']} · {row.get('author') or '未署名'} · {row.get('time') or '时间未知'}"
              f" · {changed}{origin}")
        if row.get("reason"):
            print(f"  原因　{row['reason']}")
        if number is not None:
            body = snapshot(node, number)
            print(f"\n标题\n{body['title']}")
            show_body(body)
            return
    if number is not None:
        raise ValueError(f"找不到正文版本 v{number}，请用 history 查看可用版本。")


def show_node(node):
    heading = (f"{node['id']}  {node['title']}", node.get("status"), version_label(node))
    print(" · ".join(filter(None, heading)))
    node = reading_node(node)
    if node.get("initiation") is not None:
        print(initiation_progress(node["initiation"]))
    show_body(node)
    conversations = node.get("conversations", [])
    if conversations:
        print(f"\n对话索引 · {len(conversations)} 场对话")
    for row in conversations:
        byline = f" · {row['author']}" if row.get("author") else ""
        print(f"  [{row['id']}] {row['title']} · {row['time']}{byline}")
        if row.get("summary"):
            print(f"    {row['summary']}")
    for material in node.get("materials", []):
        title = material.get("title") or material.get("filename") or "未命名"
        print(f"\n{material.get('type') or '材料'} · {title}")
        for key in ("url", "note"):
            if material.get(key):
                print(f"  {material[key]}")
    for run in node.get("runs", []):
        target = f" · 复验 {run['verifies']}" if run.get("verifies") else ""
        print(f"\n{run['id']} {run.get('name', '')} · {run.get('status', '')}{target}  {run.get('author', '')}")
        for field in ("time", "params", "code", "data", "env", "metric", "output", "note"):
            if run.get(field):
                print(f"  {field}  {run[field]}")
    for row in node.get("comments", []):
        reply = f" · 回复 {row['replyTo']}" if row.get("replyTo") else ""
        run = f" · 复验 {row['runId']}" if row.get("runId") else ""
        print(f"\n[{row['id']}] {row['author']} · {row['time']}{reply}{run}\n{row['text']}")


def locate(state, args):
    projects = state["projects"]
    matches = [p for p in projects if p["id"] == args.project] or [
        p for p in projects if p["title"] == args.project
    ]
    if not matches:
        raise ValueError("未找到项目。请运行 list 核对名称或 ID。")
    if len(matches) > 1:
        raise ValueError("存在同名项目，请使用项目 ID。")
    project = matches[0]
    if not project["nodes"]:
        raise ValueError("项目尚无节点，请先在 NodeFlow 中创建第一个节点。")
    node = next((n for n in project["nodes"] if n["id"] == args.node), None)
    if node is None:
        raise ValueError(f"该项目没有节点 {args.node}")
    return project, node


def read_conversations(args, now):
    """Stage every transcript before changing the node. Never split by speaker."""
    if len(args.file) > 1 and (args.title or args.summary):
        raise ValueError("--title 和 --summary 只适用于单场对话。")
    if args.file.count("-") > 1:
        raise ValueError("标准输入只能读取一次。")
    batch = []
    remaining = 32 * 1024 * 1024  # Upper bound imposed by the workspace state API.
    for source in args.file:
        path = None if source == "-" else Path(source)
        label = path.name if path else "标准输入"
        try:
            if path is None:
                if sys.stdin.isatty():
                    raise ValueError("使用 --file - 时请通过管道传入 UTF-8 对话原文。")
                raw = getattr(sys.stdin, "buffer", sys.stdin).read(remaining + 1)
                if isinstance(raw, str):
                    raw = raw.encode("utf-8")
            else:
                if not path.is_file():
                    raise ValueError(f"找不到对话文件「{label}」或指定路径不是普通文件。")
                with path.open("rb") as stream:
                    raw = stream.read(remaining + 1)
            remaining -= len(raw)
            if remaining < 0:
                raise ValueError("这批对话已超过工作区容量上限 32 MiB，未写入。")
            # Decode bytes directly so CRLF and blank lines survive unchanged.
            text = raw.decode("utf-8-sig")
        except UnicodeError as exc:
            raise ValueError(f"「{label}」不是有效的 UTF-8 文本，整批未写入。") from exc
        except OSError as exc:
            raise ValueError(f"无法读取「{label}」，整批未写入。") from exc
        if not text.strip() or "\0" in text:
            raise ValueError(f"「{label}」为空或包含空字符，整批未写入。")
        row = {
            "id": str(uuid.uuid4()), "time": now, "text": text,
            "title": args.title or (path.name if path else "导入的对话"),
        }
        if path:
            row["filename"] = path.name
        if args.author:
            row["author"] = args.author
        if args.summary:
            row["summary"] = args.summary
        batch.append(row)
    return batch


def update_fields(node, args, now):
    current = reading_node(node)
    requested = [(getattr(args, opt), key, label) for opt, key, label in FIELDS if getattr(args, opt)]
    if not requested:
        raise ValueError("请至少填写一个栏目，可用 update --help 查看。")
    if any(len(values) != 1 for values, _, _ in requested):
        raise ValueError("同一栏目只能指定一次，请合并正文后再写入。")
    if sum(values[0] == "-" for values, _, _ in requested) > 1:
        raise ValueError("一次只能有一个栏目从标准输入读取。")

    changes = {}
    labels, prior = [], []
    for (text,), key, label in requested:
        if text == "-":
            if sys.stdin.isatty():
                raise ValueError("请将正文通过管道传入，或直接指定文本。")
            stream = getattr(sys.stdin, "buffer", sys.stdin)
            text = stream.read()
            if isinstance(text, bytes):
                text = text.decode("utf-8-sig")
        old = current.get(key, "")
        if text != old:
            text = text.replace("\r\n", "\n").strip("\n")
        if not text.strip():
            raise ValueError(f"{label}不能为空，未写入。")
        if old != text:
            changes[key] = text
            labels.append(label)
            if old:
                prior.append(f"此前的{label}\n{old}")
    reviewed = bool(args.summary) and "summary" not in changes
    if not changes and not (reviewed and node.get("summaryStale")):
        return None

    if changes:
        # Split the old summary and conclusion exactly once, on the first actual edit.
        node.update(current)
        node.update(changes)
    description = "更新了" + "、".join(labels) if labels else ""
    if reviewed:
        description = "，".join(filter(None, (description, "已核对摘要，沿用原文")))
    event_id = str(uuid.uuid4())
    node.setdefault("events", []).append({
        "id": event_id, "time": now, "type": "调整" if prior else "记录", "author": args.author,
        "text": "\n\n".join([description, *prior]),
    })
    return event_id


def append(state, args):
    project, node = locate(state, args)
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
    if args.action == "conversation":
        batch = read_conversations(args, now)
        node.setdefault("conversations", []).extend(batch)
        entry_id = batch[0]["id"] if len(batch) == 1 else f"{len(batch)} 场对话"
    elif args.action in ("update", "restore"):
        if args.if_revision is not None and args.if_revision != state["revision"]:
            raise ValueError(f"当前工作区版本为 {state['revision']}，与预期不符，请先用 show 核对内容。")
        edit = {"author": args.author}
        if args.reason:
            edit["reason"] = args.reason
        if args.action == "restore":
            if not any(row["number"] == args.version for row in history(node)):
                raise ValueError(f"找不到正文版本 v{args.version}，请用 history 查看可用版本。")
            edit["restore"] = args.version
            entry_id = f"恢复自正文 v{args.version}"
        else:
            entry_id = update_fields(node, args, now)
            if entry_id is None:
                return None
            if args.summary:
                edit["summaryReviewed"] = True
        node["_edit"] = edit
    elif args.action == "note":
        entry_id = str(uuid.uuid4())
        node.setdefault("events", []).append({
            "id": entry_id, "time": now, "type": args.type, "author": args.author, "text": args.text,
        })
    elif args.action == "comment":
        entry_id = str(uuid.uuid4())
        row = {"id": entry_id, "time": now, "author": args.author, "text": args.text}
        if args.reply_to:
            row["replyTo"] = args.reply_to
        node.setdefault("comments", []).append(row)
    else:
        runs = node.setdefault("runs", [])
        numbers = [int(r["id"][1:]) for r in runs if re.fullmatch(r"R[0-9]+", r["id"])]
        number = max([int(node.get("runCounter", 0)), *numbers]) + 1
        entry_id = f"R{number:02}"
        row = {"id": entry_id, "time": now, "name": args.name, "status": args.status, "author": args.author,
               "metric": args.metric, "output": args.output, "note": args.note}
        source = {}
        if args.action == "verify":
            if args.target != "node":
                source = next((r for r in runs if r["id"] == args.target), None)
                if source is None:
                    raise ValueError("找不到原运行，请用 show 查看编号，或使用 node 复验整个探索。")
            name = args.name or ("探索复验" if args.target == "node" else f"复验 {args.target}")
            row.update(verifies=args.target, name=name)
            node.setdefault("comments", []).append({
                "id": str(uuid.uuid4()), "time": now, "author": args.author, "text": args.text, "runId": entry_id,
            })
        for key in ("params", "code", "data", "env"):
            value = getattr(args, key)
            row[key] = source.get(key, "") if value is None else value
        if args.action == "run" and args.git:
            row["code"] = " · ".join(filter(None, (row["code"], git_info())))
        runs.append(row)
        node["runCounter"] = number
    validate_node(node)
    project["updatedAt"] = node["updatedAt"] = now
    return entry_id


def main(argv=None):
    args = arguments(argv)
    try:
        state = request(args.port)
        if args.action == "list":
            show(state["projects"])
        elif args.action in ("show", "history"):
            project, node = locate(state, args)
            print(f"工作区版本 {state['revision']} · 项目 {project['id']}")
            if args.action == "history":
                show_history(node, args.version)
                return 0
            try:
                location = request(args.port, node_path={"project": project["id"], "node": node["id"]})
                print(f"节点目录 {location['path']}")
                for entry in location.get("files", []):
                    print(f"  {entry['label']}  {entry['path']}")
            except ValueError as exc:
                print(f"节点目录暂不可用。{exc}", file=sys.stderr)
            show_node(node)
        else:
            entry_id = append(state, args)
            if entry_id is None:
                print(f"正文没有变化，保留工作区版本 {state['revision']}。")
                return 0
            saved = request(args.port, state)
            _, node = locate(saved, args)
            print(f"已记录 {args.project} / {args.node} / {entry_id} · {version_label(node)}"
                  f" · 工作区版本 {saved['revision']}")
            if saved.get("warning"):
                print(saved["warning"], file=sys.stderr)
    except ValueError as exc:
        print(f"NodeFlow · {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        if not stream.isatty():
            stream.reconfigure(encoding="utf-8")
    sys.exit(main())
