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

from exploration import (
    MATERIAL_TYPES,
    NODE_KINDS,
    NODE_OUTCOMES,
    NODE_STATUSES,
    REPEAT_POLICIES,
    REVIEW_DECISIONS,
    REVIEW_ROLES,
    apply_proposal,
    initiation_progress,
    is_run_frozen,
    next_proposal_id,
    policy_summary,
    reading_node,
    review_policy,
    reviewer_key,
    run_age_label,
    validate_node,
)
from node_versions import history, snapshot


FIELDS = (
    ("summary", "summary", "摘要"),
    ("background", "goal", "实验背景与目的"),
    ("content", "method", "实验内容"),
    ("conclusion", "conclusion", "实验总结"),
    ("next", "next", "下一步"),
)
LABELS = {"title": "标题", **{key: label for _, key, label in FIELDS}, "sections": "章节", "refs": "引用"}
REFERENCE_KINDS = ("event", "run", "material", "message", "paper", "comment", "conversation")
MAX_UPLOAD = 64 * 1024 * 1024
RETRYABLE_ACTIONS = frozenset({"note", "comment", "run", "material", "conversation", "branch"})


class ConflictError(ValueError):
    """Raised when PUT /api/state returns HTTP 409 because the workspace revision moved."""


def nonempty(text):
    if not text.strip():
        raise argparse.ArgumentTypeError("内容不能为空")
    return text.strip()


def parse_ref(text):
    kind, sep, target = text.partition(":")
    kind, target = kind.strip(), target.strip()
    if not sep or kind not in REFERENCE_KINDS or not target:
        allowed = "/".join(REFERENCE_KINDS)
        raise argparse.ArgumentTypeError(f"引用格式应为 类型:编号，类型支持 {allowed}")
    return {"kind": kind, "id": target}


def read_stdin_text(prompt_hint):
    if sys.stdin.isatty():
        raise ValueError(prompt_hint)
    stream = getattr(sys.stdin, "buffer", sys.stdin)
    raw = stream.read()
    return raw.decode("utf-8-sig") if isinstance(raw, bytes) else raw


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765, help="NodeFlow 本机端口，默认 8765")
    commands = parser.add_subparsers(dest="action", required=True)
    listing = commands.add_parser("list", help="查看研究树、正文版本、待评审提案和运行中实验")
    context_cmd = commands.add_parser(
        "context", help="一次输出项目或节点的精简上下文包（省 token 首选）",
        allow_abbrev=False,
    )
    detail = commands.add_parser("show", help="查看节点目录、研究正文、材料、运行与评论编号")
    versions = commands.add_parser("history", help="查看节点历次修订，指定 --version 可读旧正文")
    restore = commands.add_parser("restore", help="将旧正文恢复为新版本，保留实验和评论", allow_abbrev=False)
    conversation = commands.add_parser(
        "conversation", help="归档已有对话（可选）",
        description="每个 UTF-8 文本文件保存为一场完整对话，按输入顺序一次写入。不会执行文件内容。",
        allow_abbrev=False,
    )
    update = commands.add_parser(
        "update", help="填写或修订节点正文、状态、重复策略与标题，保留此前内容",
        description="选择一项或多项填写。未指定的栏目保持原样。可将一项文本栏目写成 - 以读取 UTF-8 标准输入。",
        allow_abbrev=False,
    )
    note = commands.add_parser("note", help="向时间线追加笔记")
    run = commands.add_parser("run", help="登记实验运行（支持运行中、已完成、失败）")
    run_update = commands.add_parser("run-update", help="更新未锁定的已有运行（如从运行中改为已完成/失败）",
                                     allow_abbrev=False)
    comment = commands.add_parser("comment", help="追加评论或回复")
    verify = commands.add_parser("verify", help="登记独立复验及评论，不执行实验")
    branch = commands.add_parser(
        "branch", help="新建子节点（或为空项目创建首个节点）；若项目开启分支评审则提交提案",
        allow_abbrev=False,
    )
    proposals = commands.add_parser("proposals", help="查看项目的待评审分支提案与评审规则")
    review = commands.add_parser("review", help="为待评审分支提案登记评审意见，条件满足时自动创建子节点",
                                 allow_abbrev=False)
    material = commands.add_parser("material", help="为节点登记代码、数据、文档、链接或上传附件",
                                   allow_abbrev=False)
    section = commands.add_parser("section", help="新增或更新节点下的研究章节", allow_abbrev=False)
    main_cmd = commands.add_parser("main", help="切换项目当前主线终点", allow_abbrev=False)

    node_commands = (detail, versions, restore, conversation, update, note, run, run_update,
                     comment, verify, material, section, main_cmd)
    project_commands = (branch, proposals, review, context_cmd)
    for cmd in (listing, *node_commands, *project_commands):
        cmd.add_argument("--port", type=int, default=argparse.SUPPRESS, help="NodeFlow 本机端口")
    for cmd in node_commands:
        cmd.add_argument("project", help="项目名称或 ID")
        cmd.add_argument("node", help="节点编号，例如 N001")
    for cmd in project_commands:
        cmd.add_argument("project", help="项目名称或 ID")

    context_cmd.add_argument("node", nargs="?", help="节点编号（省略时输出整个项目的精简上下文）")
    context_cmd.add_argument("--full", action="store_true", help="展开全部章节正文、运行配置与评论")
    context_cmd.add_argument("--max-runs", type=int, default=6, help="默认展示最近 N 条运行（0 表示全部）")
    context_cmd.add_argument("--max-comments", type=int, default=5, help="默认展示最近 N 条评论（0 表示全部）")
    context_cmd.add_argument("--json", action="store_true", help="输出原始 JSON 便于程序解析")

    detail.add_argument("--section", type=nonempty, metavar="SECTION_ID", help="仅查看指定章节全文（如 S01）")
    detail.add_argument("--run", dest="run_id", type=nonempty, metavar="RUN_ID", help="仅查看指定运行详情（如 R01）")
    for cmd in (update, note, run, run_update, comment, verify, branch, material, section, main_cmd):
        cmd.add_argument("--author", type=nonempty, default="我", help="署名")

    conversation.add_argument("--file", required=True, action="append", metavar="FILE",
                              help="每场对话传一次 --file，用 - 读取标准输入")
    conversation.add_argument("--author", type=nonempty, help="这批对话的来源或参与者")
    conversation.add_argument("--title", type=nonempty, help="单场标题，默认使用文件名")
    conversation.add_argument("--summary", type=nonempty, help="单场简述，不更改节点摘要")

    for option, _, label in FIELDS:
        update.add_argument("--" + option, action="append", metavar="TEXT", help=label)
    update.add_argument("--title", type=nonempty, help="节点名称")
    update.add_argument("--status", choices=NODE_STATUSES, help="节点状态")
    update.add_argument("--outcome", choices=("无", *[o for o in NODE_OUTCOMES if o]), help="结论结果标签（无 表示清空）")
    update.add_argument("--kind", choices=NODE_KINDS, help="节点研究类型")
    update.add_argument("--repeat", choices=REPEAT_POLICIES, help="重复研究策略")
    update.add_argument("--add-ref", action="append", type=parse_ref, metavar="KIND:ID",
                        help="为摘要追加引用，如 run:R01 或 material:M01")

    versions.add_argument("--version", type=int, metavar="N", help="查看第 N 版研究正文")
    restore.add_argument("version", type=int, metavar="VERSION", help="要恢复的正文版本号")
    restore.add_argument("--author", type=nonempty, required=True, help="恢复操作署名")
    for cmd in (update, restore, section, main_cmd):
        cmd.add_argument("--reason", type=nonempty, help="本次修改或切换原因")
    for cmd in (update, restore, run, run_update, branch, review, material, section, main_cmd):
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
    run.add_argument("--status", choices=("运行中", "已完成", "失败"), default="已完成")
    verify.add_argument("--status", choices=("已完成", "失败"), default="已完成")
    for cmd in (run, verify):
        cmd.add_argument("--metric", default="", help="本次运行的结果")
        cmd.add_argument("--output", default="", help="本次产出数据或文件位置")
        cmd.add_argument("--note", default="", help="本次运行的备注")
        for key, label in (("params", "参数"), ("code", "代码"), ("data", "数据"), ("env", "环境")):
            cmd.add_argument("--" + key, help=label + ("，默认沿用原运行" if cmd is verify else ""))
    run.add_argument("--git", action="store_true", help="追加当前工作目录的 Git 路径、提交及未提交标记")

    run_update.add_argument("run_id", metavar="RUN_ID", type=nonempty, help="已有运行编号，例如 R04")
    run_update.add_argument("--name", type=nonempty, help="更新运行名称")
    run_update.add_argument("--status", choices=("运行中", "已完成", "失败"), help="更新运行状态")
    run_update.add_argument("--metric", help="更新结果与指标")
    run_update.add_argument("--output", help="更新产出位置")
    run_update.add_argument("--note", help="更新观察与备注")
    for key, label in (("params", "参数"), ("code", "代码"), ("data", "数据"), ("env", "环境")):
        run_update.add_argument("--" + key, help="更新" + label)
    run_update.add_argument("--git", action="store_true", help="追加当前工作目录的 Git 路径、提交及未提交标记")

    branch.add_argument("title", type=nonempty, help="新节点名称")
    branch.add_argument("--parent", type=nonempty, help="父节点编号（空项目建根节点 N000 时可省略）")
    branch.add_argument("--kind", choices=NODE_KINDS, default="探索", help="节点研究类型，默认「探索」")
    branch.add_argument("--status", choices=NODE_STATUSES, help="初始状态（根节点默认进行中，子节点默认待开始）")
    branch.add_argument("--repeat", choices=REPEAT_POLICIES, help="重复研究策略（根节点默认允许并行，子节点默认允许复现）")
    branch.add_argument("--background", help="实验背景与目的（可用 - 从标准输入读取）")
    branch.add_argument("--reason", help="分支依据（可用 - 从标准输入读取）")
    branch.add_argument("--main", action="store_true", help="将新建子节点设为当前主线终点")

    review.add_argument("proposal", metavar="PROPOSAL_ID", type=nonempty, help="提案编号，可用 proposals 查看")
    review.add_argument("decision", choices=REVIEW_DECISIONS, help="评审意见：同意 / 要求修改 / 反对")
    review.add_argument("--role", choices=REVIEW_ROLES, default="agent", help="评审角色，默认 agent")
    review.add_argument("--author", type=nonempty, help="评审署名（agent 角色必填，human 角色默认「我」）")
    review.add_argument("--text", default="", help="评审理由、证据或修改建议")

    material.add_argument("title", type=nonempty, help="材料名称")
    material.add_argument("--type", choices=MATERIAL_TYPES, default="文档", help="材料类型")
    material.add_argument("--url", "--path", dest="url", default="", help="网址或本地文件路径")
    material.add_argument("--upload", metavar="FILE", help="上传本机文件作为附件（上限 64 MiB）")
    material.add_argument("--note", default="", help="材料用途、来源或版本说明")

    section.add_argument("title", type=nonempty, help="章节标题")
    section.add_argument("--id", dest="section_id", type=nonempty, help="更新已有章节编号；省略则新增章节")
    section.add_argument("--text", help="章节正文（可用 - 从标准输入读取）")
    section.add_argument("--ref", action="append", type=parse_ref, metavar="KIND:ID",
                         help="关联原始记录，可重复指定，如 --ref run:R01")

    args = parser.parse_args(argv)
    if not 0 < args.port <= 65535:
        parser.error("端口应在 1 到 65535 之间")
    return args


def request(port, state=None, *, node_path=None, project_path=None, context_query=None, upload_bytes=None):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
    try:
        if upload_bytes is not None:
            conn.request("POST", "/api/files", upload_bytes, {"Content-Type": "application/octet-stream"})
        elif context_query is not None:
            conn.request("GET", "/api/context?" + urlencode(context_query))
        elif node_path is not None:
            conn.request("GET", "/api/node-path?" + urlencode(node_path))
        elif project_path is not None:
            conn.request("GET", "/api/project-path?" + urlencode(project_path))
        elif state is None:
            conn.request("GET", "/api/state")
        else:
            body = json.dumps(state, ensure_ascii=False, allow_nan=False).encode()
            conn.request("PUT", "/api/state", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        data = json.loads(response.read())
        if response.status == 409 and state is not None:
            raise ConflictError("工作区版本已变化，未写入。请重新查看后再试。")
        if response.status != 200:
            raise ValueError(data.get("error", f"服务返回 HTTP {response.status}"))
        if upload_bytes is not None:
            if not isinstance(data, dict) or not isinstance(data.get("url"), str):
                raise ValueError("本机服务未返回附件地址")
        elif context_query is not None:
            if not isinstance(data, dict) or "project" not in data or "revision" not in data:
                raise ValueError("本机服务未返回有效的上下文数据")
        elif node_path is not None or project_path is not None:
            if not isinstance(data, dict) or not isinstance(data.get("path"), str):
                raise ValueError("本机服务未返回目录地址")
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
        rule = policy_summary(project.get("review"))
        print(f"{project['title']}  [{project['id']}]  {progress} · {rule}")
        print(f"  {project.get('question') or '尚未填写研究问题'}")
        children = {}
        for node in project["nodes"]:
            children.setdefault(node.get("parent"), []).append(node)
        todo = [(row, "  ", "") for row in children.get(None, [])]
        while todo:
            node, prefix, label = todo.pop()
            details = (node.get("status"), node.get("outcome"), node.get("repeat"), version_label(node),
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
                    owner = f" · {run['author']}" if run.get("author") else ""
                    age = run_age_label(run)
                    age_tail = f" · {age}" if age else ""
                    print(f"{prefix}  运行中 {run['id']} {run.get('name', '')} · {run.get('time', '')}{owner}{age_tail}")
            for i, child in enumerate(reversed(children.get(node["id"], []))):
                todo.append((child, prefix, "├─ " if i else "└─ "))
        proposals = project.get("proposals", [])
        if proposals:
            print(f"  待评审提案（{len(proposals)}）")
            for q in proposals:
                owner = f" · {q['author']}" if q.get("author") else ""
                print(f"    [{q['id']}] {q.get('parent')} -> {q.get('title')}{owner} · {len(q.get('reviews', []))} 份意见")


def show_proposals(project):
    print(f"{project['title']}  [{project['id']}] · 分支规则：{policy_summary(project.get('review'))}")
    items = project.get("proposals", [])
    if not items:
        print("当前没有待评审的分支提案。")
        return
    for q in items:
        owner = f" · 提案人 {q['author']}" if q.get("author") else ""
        print(f"\n[{q['id']}] {q.get('parent')} -> {q.get('title')} · {q.get('kind', '探索')}{owner}")
        print(f"  通过条件　{policy_summary(q.get('review'))}")
        if q.get("goal"):
            print(f"  背景　{q['goal']}")
        if q.get("reason"):
            print(f"  依据　{q['reason']}")
        reviews = q.get("reviews", [])
        if reviews:
            print(f"  已收意见（{len(reviews)}）")
            for r in reviews:
                role = "本人" if r.get("role") == "human" else "Agent"
                note = f"　{r['text']}" if r.get("text") else ""
                print(f"    - {r.get('author')}（{role}）· {r.get('decision')} · {r.get('time', '')}{note}")
        else:
            print("  尚未收到评审意见。")


def show_body(node):
    for _, key, label in FIELDS:
        if node.get(key):
            print(f"\n{label}\n{node[key]}")
    for owner in (node, *node.get("sections", [])):
        if owner is not node:
            sid = f"[{owner['id']}] " if owner.get("id") else ""
            print(f"\n章节 · {sid}{owner.get('title') or '未命名'}\n{owner.get('text', '')}")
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


def show_context(ctx, *, as_json=False):
    if as_json:
        print(json.dumps(ctx, ensure_ascii=False, indent=2))
        return
    p = ctx["project"]
    rev = ctx["revision"]
    main_text = p["mainId"] or "尚无节点"
    print(f"=== NodeFlow 上下文（工作区版本 {rev}）===")
    print(f"项目: {p['title']} [{p['id']}] | 主线: {main_text} | 节点数: {p['nodeCount']} | 分支规则: {p['policy']}")
    if p.get("question"):
        print(f"研究问题: {p['question']}")

    active = ctx.get("activeRuns", [])
    if active:
        print(f"\n[全项目运行中 ({len(active)})]")
        for r in active:
            tail = " · ".join(filter(None, (r.get("author"), r.get("age"))))
            print(f"- {r['nodeId']} / {r['id']} {r['name']}" + (f" · {tail}" if tail else ""))

    proposals = ctx.get("proposals", [])
    if proposals:
        print(f"\n[待评审提案 ({len(proposals)})]")
        for q in proposals:
            owner = f" · {q['author']}" if q.get("author") else ""
            print(f"- [{q['id']}] {q['parent']} -> {q['title']}{owner} ({q['policy']} · {len(q['reviews'])} 份意见)")
            if q.get("goal"):
                print(f"  背景: {q['goal']}")

    if "tree" in ctx:
        print("\n[探索树概览]")
        if not ctx["tree"]:
            print("尚无节点。可用 branch 创建首个节点 N000。")
        for row in ctx["tree"]:
            indent = "  " * row["depth"]
            tags = " · ".join(filter(None, (
                row.get("status"), row.get("outcome"), row.get("repeat"),
                "摘要待更新" if row.get("summaryStale") else "",
                f"运行{row['runs']}" if row["runs"] else "",
                f"评论{row['comments']}" if row["comments"] else "",
            )))
            mark = " ★主线" if row["id"] == p.get("mainId") else ""
            print(f"{indent}- {row['id']} {row['title']}{mark} [{tags}]")
            if row.get("summary"):
                print(f"{indent}  摘要: {row['summary']}")
            if row.get("next"):
                print(f"{indent}  下一步: {row['next']}")
        pid = p["id"]
        print("\n[快捷命令]")
        print(f"- 看某节点精简上下文: python record.py context {pid} N000")
        print(f"- 新建或提议子节点: python record.py branch {pid} \"新节点名\" --parent 父节点ID --author \"署名\" --background \"...\"")
        if proposals:
            print(f"- 评审待审提案: python record.py review {pid} 提案ID 同意 --author \"署名\" --text \"...\"")
        return

    ancestors = ctx.get("ancestors", [])
    if ancestors:
        print("\n[沿途脉络（根 -> 父节点）]")
        for a in ancestors:
            tags = " · ".join(filter(None, (a.get("status"), a.get("outcome"))))
            line = f"- {a['id']} {a['title']} [{tags}]"
            if a.get("summary"):
                line += f": {a['summary']}"
            print(line)

    siblings = ctx.get("siblings", [])
    children = ctx.get("children", [])
    if siblings or children or ctx.get("otherNodes"):
        print("\n[相邻分支]")
        for s in siblings:
            tags = " · ".join(filter(None, (s.get("status"), s.get("outcome"))))
            print(f"- 同级 {s['id']} {s['title']} [{tags}]" + (f": {s['summary']}" if s.get("summary") else ""))
        for c in children:
            tags = " · ".join(filter(None, (c.get("status"), c.get("outcome"))))
            print(f"- 子节点 {c['id']} {c['title']} [{tags}]" + (f": {c['summary']}" if c.get("summary") else ""))
        if ctx.get("otherNodes"):
            print(f"（另有 {ctx['otherNodes']} 个其他分支节点未展开，按需用 context {p['id']} 查看全树）")

    n = ctx["node"]
    stale = " · 摘要待更新" if n.get("summaryStale") else ""
    meta = " | ".join(filter(None, (
        f"类型: {n['kind']}", f"状态: {n['status']}" if n.get("status") else "",
        f"结论: {n['outcome']}" if n.get("outcome") else "",
        f"重复: {n['repeat']}" if n.get("repeat") else "",
        f"正文: v{n['version']}{stale}",
    )))
    print(f"\n[当前节点 {n['id']} {n['title']}]")
    print(meta)
    for key, label in (("summary", "摘要"), ("background", "实验背景"), ("content", "实验内容"),
                       ("conclusion", "实验总结"), ("next", "下一步"), ("reason", "分支依据")):
        if n.get(key):
            print(f"\n{label}:\n{n[key]}")
    if n.get("refs"):
        print("引用: " + " · ".join(f"{r['kind']}:{r['id']}" for r in n["refs"]))

    sections = n.get("sections", [])
    if sections:
        print(f"\n章节 ({len(sections)}):")
        for sec in sections:
            if "text" in sec:
                print(f"- [{sec['id']}] {sec['title']}\n{sec['text']}")
            else:
                print(f"- [{sec['id']}] {sec['title']} ({sec['chars']}字): {sec['excerpt']}")
        if not any("text" in s for s in sections):
            print(f"（按需读单章: python record.py show {p['id']} {n['id']} --section 章节ID）")

    materials = n.get("materials", [])
    if materials:
        print(f"\n材料 ({len(materials)}):")
        for m in materials:
            mid = f"[{m['id']}] " if m.get("id") else ""
            loc = m.get("url") or m.get("filename") or ""
            note = f" ({m['note']})" if m.get("note") else ""
            print(f"- {mid}{m.get('type', '材料')} {m.get('title', '')}" + (f" -> {loc}" if loc else "") + note)

    runs = n.get("runs", [])
    if runs:
        print(f"\n运行 (显示 {len(runs)}/{n['totalRuns']}):")
        for r in runs:
            ver = f" 复验 {r['verifies']}" if r.get("verifies") else ""
            tail = " · ".join(filter(None, (r.get("author"), r.get("age"), r.get("metric"), r.get("output"))))
            print(f"- {r['id']} {r['name']} [{r['status']}{ver}]" + (f" · {tail}" if tail else ""))
            for k in ("params", "code", "data", "env", "note"):
                if r.get(k):
                    print(f"  {k}: {r[k]}")
        if n["totalRuns"] > len(runs) or not any(r.get("params") for r in runs):
            print(f"（按需查单次运行完整配置: python record.py show {p['id']} {n['id']} --run 运行ID）")

    comments = n.get("comments", [])
    if comments:
        print(f"\n评论 (显示 {len(comments)}/{n['totalComments']}):")
        for c in comments:
            extra = " · ".join(filter(None, (
                f"回复 {c['replyTo']}" if c.get("replyTo") else "",
                f"复验 {c['runId']}" if c.get("runId") else "",
            )))
            print(f"- [{c['id']}] {c['author']}" + (f" ({extra})" if extra else "") + f": {c['text']}")

    if n.get("conversations"):
        print(f"\n归档对话: {n['conversations']} 场（默认不展开原文，按需用 show 查看索引）")

    pid, nid = p["id"], n["id"]
    print("\n[快捷写回命令]")
    print(f"- 占坑/回填运行: python record.py run {pid} {nid} \"名\" --status 运行中 --author \"署名\" / run-update {pid} {nid} R01 --status 已完成 --metric \"...\" --author \"署名\"")
    print(f"- 更新正文与状态: python record.py update {pid} {nid} --if-revision {rev} --author \"署名\" --reason \"原因\" --summary \"...\" --content \"...\" --status 进行中")
    print(f"- 新建子节点: python record.py branch {pid} \"新节点名\" --parent {nid} --author \"署名\" --background \"...\"")


def show_node(node, project=None):
    heading = (f"{node['id']}  {node['title']}", node.get("kind"), node.get("status"),
               node.get("outcome"), node.get("repeat"), version_label(node))
    print(" · ".join(filter(None, heading)))
    if project is not None:
        nav = []
        if node.get("parent"):
            nav.append(f"父节点 {node['parent']}")
        children = [n["id"] for n in project.get("nodes", []) if n.get("parent") == node["id"]]
        if children:
            nav.append("子节点 " + "、".join(children))
        pending = [q["id"] for q in project.get("proposals", []) if q.get("parent") == node["id"]]
        if pending:
            nav.append("待评审分支 " + "、".join(pending))
        if nav:
            print(" · ".join(nav))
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
        mid = f"[{material['id']}] " if material.get("id") else ""
        print(f"\n{material.get('type') or '材料'} · {mid}{title}")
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


def locate_project(state, identifier):
    projects = state["projects"]
    matches = [p for p in projects if p["id"] == identifier] or [
        p for p in projects if p["title"] == identifier
    ]
    if not matches:
        raise ValueError("未找到项目。请运行 list 核对名称或 ID。")
    if len(matches) > 1:
        raise ValueError("存在同名项目，请使用项目 ID。")
    return matches[0]


def locate(state, args):
    project = locate_project(state, args.project)
    if not project["nodes"]:
        raise ValueError("项目尚无节点，请先在 NodeFlow 或用 branch 创建第一个节点。")
    node = next((n for n in project["nodes"] if n["id"] == args.node), None)
    if node is None:
        raise ValueError(f"该项目没有节点 {args.node}")
    return project, node


def next_prefixed_id(rows, prefix, width=2):
    numbers = [int(r["id"][len(prefix):]) for r in rows
               if re.fullmatch(re.escape(prefix) + r"[0-9]+", str(r.get("id", "")))]
    return f"{prefix}{max(numbers, default=0) + 1:0{width}d}"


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
    meta_requested = any(getattr(args, attr, None) for attr in ("title", "status", "outcome", "kind", "repeat", "add_ref"))
    if not requested and not meta_requested:
        raise ValueError("请至少填写一个栏目，可用 update --help 查看。")
    if any(len(values) != 1 for values, _, _ in requested):
        raise ValueError("同一栏目只能指定一次，请合并正文后再写入。")
    if sum(values[0] == "-" for values, _, _ in requested) > 1:
        raise ValueError("一次只能有一个栏目从标准输入读取。")

    changes = {}
    labels, prior = [], []
    for (text,), key, label in requested:
        if text == "-":
            text = read_stdin_text("请将正文通过管道传入，或直接指定文本。")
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

    meta_notes = []
    if getattr(args, "title", None) and args.title != node.get("title"):
        changes["title"] = args.title
        labels.append("标题")
    if getattr(args, "add_ref", None):
        existing = list(node.get("refs", []))
        added = []
        for ref in args.add_ref:
            if ref not in existing:
                existing.append(ref)
                added.append(f"{ref['kind']} {ref['id']}")
        if added:
            changes["refs"] = existing
            labels.append("引用")
    status_change = None
    if getattr(args, "status", None) and args.status != node.get("status"):
        old_status = node.get("status") or "未设置"
        node["status"] = args.status
        status_change = f"节点状态由「{old_status}」改为「{args.status}」"
    if getattr(args, "kind", None) and args.kind != node.get("kind"):
        old_kind = node.get("kind") or "探索"
        node["kind"] = args.kind
        meta_notes.append(f"类型由「{old_kind}」改为「{args.kind}」")
    if getattr(args, "outcome", None):
        target_outcome = "" if args.outcome == "无" else args.outcome
        if target_outcome != (node.get("outcome") or ""):
            if target_outcome:
                node["outcome"] = target_outcome
                meta_notes.append(f"结论结果标为「{target_outcome}」")
            else:
                node.pop("outcome", None)
                meta_notes.append("已清空结论结果标签")
    if getattr(args, "repeat", None) and args.repeat != node.get("repeat"):
        old_repeat = node.get("repeat") or "未设置"
        node["repeat"] = args.repeat
        meta_notes.append(f"重复研究由「{old_repeat}」改为「{args.repeat}」")

    reviewed = bool(args.summary) and "summary" not in changes
    if not changes and not status_change and not meta_notes and not (reviewed and node.get("summaryStale")):
        return None

    if changes:
        # Split the old summary and conclusion exactly once, on the first actual body edit.
        if changes.keys() & {"summary", "goal", "method", "conclusion", "next"}:
            node.update(current)
        node.update(changes)

    events = node.setdefault("events", [])
    event_id = None
    if status_change:
        event_id = str(uuid.uuid4())
        events.append({"id": event_id, "time": now, "type": "状态", "author": args.author, "text": status_change})
    description = "更新了" + "、".join(labels) if labels else ""
    if reviewed:
        description = "，".join(filter(None, (description, "已核对摘要，沿用原文")))
    if meta_notes:
        description = "，".join(filter(None, (description, *meta_notes)))
    if description:
        event_id = str(uuid.uuid4())
        events.append({
            "id": event_id, "time": now, "type": "调整" if prior else "记录", "author": args.author,
            "text": "\n\n".join([description, *prior]),
        })
    return event_id


def check_revision(state, args):
    expected = getattr(args, "if_revision", None)
    if expected is not None and expected != state["revision"]:
        raise ValueError(f"当前工作区版本为 {state['revision']}，与预期不符，请先用 show 核对内容。")


def stage_input(args, port):
    """Read stdin or upload binary attachments once so safe retries stay idempotent."""
    staged = {}
    if args.action == "conversation":
        now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")
        staged["conversations"] = read_conversations(args, now)
    elif args.action == "branch":
        if args.background == "-" and args.reason == "-":
            raise ValueError("一次只能有一个栏目从标准输入读取。")
        if args.background == "-":
            staged["background"] = read_stdin_text("请将实验背景通过管道传入，或直接指定文本。")
        if args.reason == "-":
            staged["reason"] = read_stdin_text("请将分支依据通过管道传入，或直接指定文本。")
    elif args.action == "section":
        if args.text == "-":
            staged["text"] = read_stdin_text("请将章节正文通过管道传入，或直接指定文本。")
    elif args.action == "material" and args.upload:
        path = Path(args.upload)
        if not path.is_file():
            raise ValueError(f"找不到要上传的文件「{args.upload}」。")
        raw = path.read_bytes()
        if len(raw) > MAX_UPLOAD:
            raise ValueError("单个附件不能超过 64 MiB，可改用 --path 登记本地路径。")
        uploaded = request(port, upload_bytes=raw)
        staged["upload"] = {"url": uploaded["url"], "filename": path.name, "size": len(raw)}
    return staged


def append(state, args, staged=None):
    staged = staged or {}
    now = datetime.now(timezone.utc).isoformat(timespec="milliseconds")

    if args.action == "branch":
        check_revision(state, args)
        project = locate_project(state, args.project)
        bg = staged.get("background", args.background) or ""
        reason = staged.get("reason", args.reason) or ""
        bg = bg.replace("\r\n", "\n").strip("\n")
        reason = reason.replace("\r\n", "\n").strip("\n")
        if not project["nodes"]:
            if args.parent:
                raise ValueError("项目尚无节点，创建首个根节点时请不要指定 --parent。")
            node = {
                "id": "N000", "kind": args.kind, "title": args.title, "goal": bg,
                "_edit": {"author": args.author, "reason": "创建节点"},
                "parent": None, "method": "", "summary": "", "conclusion": "", "next": "",
                "comments": [], "reason": reason,
                "status": args.status or "进行中", "repeat": args.repeat or "允许并行",
                "createdAt": now, "updatedAt": now, "events": [], "runs": [], "materials": [],
            }
            project["nodes"].append(node)
            project["mainId"] = "N000"
            project["updatedAt"] = now
            validate_node(node)
            return ("node", "N000")
        if not args.parent:
            raise ValueError("项目已有节点，请用 --parent 指定父节点编号。")
        if not any(n["id"] == args.parent for n in project["nodes"]):
            raise ValueError(f"该项目没有父节点 {args.parent}")
        pid, pnum = next_proposal_id(project)
        project["proposalCounter"] = pnum
        policy = review_policy(project)
        proposal = {
            "id": pid, "title": args.title, "kind": args.kind, "goal": bg, "reason": reason,
            "status": args.status or "待开始", "repeat": args.repeat or "允许复现",
            "parent": args.parent, "main": bool(args.main), "author": args.author,
            "review": policy, "createdAt": now, "reviews": [],
        }
        kind_created, obj = apply_proposal(project, proposal, now, author=args.author)
        project["updatedAt"] = now
        if kind_created == "node":
            validate_node(obj)
        return (kind_created, obj["id"])

    if args.action == "review":
        check_revision(state, args)
        project = locate_project(state, args.project)
        proposals = project.get("proposals", [])
        target = next((q for q in proposals if q.get("id") == args.proposal), None)
        if target is None:
            raise ValueError(f"找不到待评审提案 {args.proposal}，请用 proposals 查看。")
        author = "我" if args.role == "human" and not args.author else args.author
        if not author:
            raise ValueError("Agent 评审必须通过 --author 指定署名。")
        opinion = {"role": args.role, "author": author, "decision": args.decision,
                   "text": args.text.strip(), "time": now}
        existing = target.get("reviews", [])
        previous = next((r for r in existing if reviewer_key(r) == reviewer_key(opinion)), None)
        updated = {
            **target,
            "reviews": [*(r for r in existing if r is not previous), opinion],
            "history": [*(target.get("history", [])), *([previous] if previous else [])],
        }
        kind_created, obj = apply_proposal(project, updated, now, author=author)
        project["updatedAt"] = now
        if kind_created == "node":
            validate_node(obj)
        return (kind_created, obj["id"])

    project, node = locate(state, args)
    check_revision(state, args)

    if args.action == "main":
        if project.get("mainId") == node["id"]:
            return None
        old_main = project.get("mainId") or "无"
        project["mainId"] = node["id"]
        note_text = f"主线终点从 {old_main} 切换至 {node['id']}"
        if args.reason:
            note_text += f"。{args.reason}"
        node.setdefault("events", []).append({
            "id": str(uuid.uuid4()), "time": now, "type": "记录", "author": args.author, "text": note_text,
        })
        project["updatedAt"] = node["updatedAt"] = now
        return f"主线 -> {node['id']}"

    if args.action == "conversation":
        batch = staged["conversations"] if "conversations" in staged else read_conversations(args, now)
        node.setdefault("conversations", []).extend(batch)
        entry_id = batch[0]["id"] if len(batch) == 1 else f"{len(batch)} 场对话"
    elif args.action in ("update", "restore"):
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
    elif args.action == "material":
        upload = staged.get("upload")
        url = upload["url"] if upload else args.url.strip()
        note_text = args.note.strip()
        if not url and not note_text:
            raise ValueError("请提供 --url/--path、--upload 或 --note 中的至少一项。")
        materials = node.setdefault("materials", [])
        entry_id = next_prefixed_id(materials, "M", 2)
        row = {"id": entry_id, "time": now, "type": args.type, "title": args.title,
               "url": url, "note": note_text, "author": args.author}
        if upload:
            row.update(filename=upload["filename"], size=upload["size"])
        materials.append(row)
    elif args.action == "section":
        sections = node.setdefault("sections", [])
        text = staged.get("text", args.text)
        if text is not None:
            text = text.replace("\r\n", "\n").strip("\n")
        if args.section_id:
            target = next((s for s in sections if s.get("id") == args.section_id), None)
            if target is None:
                raise ValueError(f"找不到章节 {args.section_id}。")
            target["title"] = args.title
            if text is not None:
                target["text"] = text
            if args.ref is not None:
                target["refs"] = list(args.ref)
            target["updatedAt"] = now
            entry_id = target["id"]
        else:
            if text is None or not text.strip():
                raise ValueError("新增章节需要提供 --text 内容。")
            entry_id = next_prefixed_id(sections, "S", 2)
            row = {"id": entry_id, "title": args.title, "text": text,
                   "refs": list(args.ref or []), "createdAt": now, "updatedAt": now}
            sections.append(row)
        edit = {"author": args.author}
        if args.reason:
            edit["reason"] = args.reason
        node["_edit"] = edit
    elif args.action == "run-update":
        runs = node.get("runs", [])
        target = next((r for r in runs if r.get("id") == args.run_id), None)
        if target is None:
            raise ValueError(f"找不到运行 {args.run_id}，请用 show 查看编号。")
        if is_run_frozen(node, target):
            raise ValueError(f"运行 {args.run_id} 涉及复验记录，已锁定不可修改。")
        fields_to_set = {key: getattr(args, key) for key in
                         ("name", "status", "params", "code", "data", "env", "metric", "output", "note")
                         if getattr(args, key) is not None}
        if not fields_to_set and not args.git:
            raise ValueError("请至少指定一项要更新的运行字段。")
        old_status = target.get("status")
        if args.git:
            base_code = fields_to_set.get("code", target.get("code", ""))
            fields_to_set["code"] = " · ".join(filter(None, (base_code, git_info())))
        target.update(fields_to_set)
        if args.author and not target.get("author"):
            target["author"] = args.author
        if "status" in fields_to_set and fields_to_set["status"] != old_status:
            summary_tail = f"，{target['metric']}" if target.get("metric") else ""
            node.setdefault("events", []).append({
                "id": str(uuid.uuid4()), "time": now, "type": "记录", "author": args.author,
                "text": f"{target['id']} · {target.get('name', '')} 更新为{target['status']}{summary_tail}",
            })
        entry_id = target["id"]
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
        if args.action == "run" and node.get("status") == "待开始":
            node["status"] = "进行中"
            node.setdefault("events", []).append({
                "id": str(uuid.uuid4()), "time": now, "type": "状态", "author": args.author,
                "text": "节点状态由「待开始」改为「进行中」",
            })
    validate_node(node)
    project["updatedAt"] = node["updatedAt"] = now
    return entry_id


def print_node_location(port, project_id, node_id):
    try:
        location = request(port, node_path={"project": project_id, "node": node_id})
        print(f"节点目录 {location['path']}")
        readme = next((entry["path"] for entry in location.get("files", []) if entry.get("kind") == "readme"), None)
        if readme:
            print(f"节点指南 {readme}")
    except ValueError as exc:
        print(f"节点目录暂不可用。{exc}", file=sys.stderr)


def main(argv=None):
    args = arguments(argv)
    try:
        if args.action == "list":
            state = request(args.port)
            show(state["projects"])
            return 0
        if args.action == "context":
            query = {"project": args.project, "max_runs": args.max_runs, "max_comments": args.max_comments}
            if args.node:
                query["node"] = args.node
            if args.full:
                query["full"] = "1"
            ctx = request(args.port, context_query=query)
            show_context(ctx, as_json=args.json)
            return 0
        if args.action == "proposals":
            state = request(args.port)
            project = locate_project(state, args.project)
            print(f"工作区版本 {state['revision']}")
            show_proposals(project)
            return 0
        if args.action in ("show", "history"):
            state = request(args.port)
            project, node = locate(state, args)
            print(f"工作区版本 {state['revision']} · 项目 {project['id']}")
            if args.action == "history":
                show_history(node, args.version)
                return 0
            if getattr(args, "section", None):
                sec = next((s for s in node.get("sections", []) if s.get("id") == args.section), None)
                if sec is None:
                    raise ValueError(f"找不到章节 {args.section}，请用 context 或 show 查看编号。")
                print(f"章节 · [{sec['id']}] {sec.get('title') or '未命名'}\n\n{sec.get('text', '')}")
                if sec.get("refs"):
                    print("\n引用　" + " · ".join(f"{r['kind']} {r['id']}" for r in sec["refs"]))
                return 0
            if getattr(args, "run_id", None):
                run = next((r for r in node.get("runs", []) if r.get("id") == args.run_id), None)
                if run is None:
                    raise ValueError(f"找不到运行 {args.run_id}，请用 context 或 show 查看编号。")
                target = f" · 复验 {run['verifies']}" if run.get("verifies") else ""
                age = run_age_label(run)
                age_tail = f" · {age}" if age else ""
                print(f"{run['id']} {run.get('name', '')} · {run.get('status', '')}{target}{age_tail}  {run.get('author', '')}")
                for field in ("time", "params", "code", "data", "env", "metric", "output", "note"):
                    if run.get(field):
                        print(f"  {field}  {run[field]}")
                return 0
            try:
                location = request(args.port, node_path={"project": project["id"], "node": node["id"]})
                print(f"节点目录 {location['path']}")
                for entry in location.get("files", []):
                    print(f"  {entry['label']}  {entry['path']}")
            except ValueError as exc:
                print(f"节点目录暂不可用。{exc}", file=sys.stderr)
            show_node(node, project)
            return 0

        staged = stage_input(args, args.port)
        can_retry = args.action in RETRYABLE_ACTIONS and getattr(args, "if_revision", None) is None
        attempts = 3 if can_retry else 1
        saved = None
        entry_id = None
        for attempt in range(attempts):
            state = request(args.port)
            entry_id = append(state, args, staged)
            if entry_id is None:
                msg = "主线未变化" if args.action == "main" else "正文没有变化"
                print(f"{msg}，保留工作区版本 {state['revision']}。")
                return 0
            try:
                saved = request(args.port, state)
                break
            except ConflictError:
                if attempt + 1 == attempts:
                    raise

        if args.action in ("branch", "review"):
            kind_created, obj_id = entry_id
            project = locate_project(saved, args.project)
            if kind_created == "node":
                node = next(n for n in project["nodes"] if n["id"] == obj_id)
                print(f"已创建节点 {project['id']} / {obj_id} {node['title']} · {version_label(node)}"
                      f" · 工作区版本 {saved['revision']}")
                print_node_location(args.port, project["id"], obj_id)
            else:
                q = next(row for row in project.get("proposals", []) if row["id"] == obj_id)
                verb = "已登记评审" if args.action == "review" else "已提交分支提案"
                print(f"{verb} {project['id']} / {obj_id} {q['title']}（{policy_summary(q.get('review'))}）"
                      f" · 工作区版本 {saved['revision']}")
        else:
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
