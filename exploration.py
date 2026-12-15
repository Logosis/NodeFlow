"""Consistency rules shared by the local API and experiment recorder."""

import re
import uuid
from datetime import datetime, timezone


INITIATION_STEPS = {
    "question": "明确问题", "literature": "文献现状", "gap": "解决程度",
    "replication": "复现查证", "value": "研究价值",
}
NODE_KINDS = ("探索", "立项", "基线", "实验", "分析", "验证", "复现", "调研", "总结")
NODE_STATUSES = ("待开始", "进行中", "已完成", "已暂停", "已终止")
NODE_OUTCOMES = ("", "支持假设", "否定假设", "证据不足", "待定")
REPEAT_POLICIES = ("禁止重复", "允许并行", "允许复现", "重复前需批准")
MATERIAL_TYPES = ("代码", "文档", "数据", "文献", "产出", "链接", "附件")
REVIEW_DECISIONS = ("同意", "要求修改", "反对")
REVIEW_ROLES = ("human", "agent")
STALE_RUN_HOURS = 4


def review_policy(container):
    """Return normalized branch review policy. Unset means direct branching allowed."""
    raw = (container or {}).get("review")
    if not isinstance(raw, dict):
        return {"human": False, "agents": 0}
    agents = raw.get("agents", 0)
    if type(agents) is not int or agents < 0:
        raise ValueError("Agent 评审人数应为非负整数")
    human = raw.get("human", False)
    if not isinstance(human, bool):
        raise ValueError("人工评审开关应为布尔值")
    return {"human": human, "agents": agents}


def policy_summary(policy):
    policy = review_policy({"review": policy})
    rules = ["需人工批准"] if policy["human"] else []
    if policy["agents"]:
        rules.append(f"至少 {policy['agents']} 名 Agent 通过")
    return " · ".join(rules) or "允许直接新建子节点"


def reviewer_key(row):
    return "human" if row.get("role") == "human" else "agent:" + str(row.get("author", "")).strip().lower()


def proposal_approved(proposal):
    policy = review_policy(proposal)
    if not policy["human"] and policy["agents"] == 0:
        return True
    reviews = proposal.get("reviews", [])
    if not reviews or any(r.get("decision") != "同意" for r in reviews):
        return False
    if policy["human"] and not any(r.get("role") == "human" for r in reviews):
        return False
    return sum(1 for r in reviews if r.get("role") == "agent") >= policy["agents"]


def is_run_frozen(node, run):
    run_id = run.get("id")
    return "verifies" in run or any(other.get("verifies") == run_id for other in node.get("runs", []))


def next_node_id(project):
    nodes = project.get("nodes", [])
    if not nodes:
        return "N000", 0
    numbers = [int(n["id"][1:]) for n in nodes if re.fullmatch(r"N[0-9]+", str(n.get("id", "")))]
    number = max([int(project.get("nodeCounter", 0)), *numbers]) + 1
    return f"N{number:03d}", number


def next_proposal_id(project):
    proposals = project.get("proposals", [])
    numbers = [int(q["id"][1:]) for q in proposals if re.fullmatch(r"P[0-9]+", str(q.get("id", "")))]
    number = max([int(project.get("proposalCounter", 0)), *numbers]) + 1
    return f"P{number:02d}", number


def apply_proposal(project, proposal, now, author="我"):
    """Persist a proposal or materialize it into a formal child node once approved."""
    parent_id = proposal.get("parent")
    if not any(n["id"] == parent_id for n in project.get("nodes", [])):
        raise ValueError(f"找不到父节点 {parent_id}")
    proposals = [row for row in project.get("proposals", []) if row.get("id") != proposal.get("id")]
    project["proposals"] = proposals
    if not proposal_approved(proposal):
        proposals.append(proposal)
        return "proposal", proposal
    node_id, number = next_node_id(project)
    project["nodeCounter"] = number
    creator = proposal.get("author") or author or "我"
    conversations = proposal.get("conversations", [])
    stored_proposal = {k: v for k, v in proposal.items() if k != "conversations"}
    reason = proposal.get("reason", "")
    goal = proposal.get("goal", "")
    title = proposal["title"]
    text = f"从 {parent_id} 分叉。{reason or goal or title}"
    node = {
        "id": node_id, "parent": parent_id, "title": title,
        "kind": proposal.get("kind") or "探索",
        "goal": goal, "reason": reason,
        "status": proposal.get("status") or "待开始",
        "method": "", "summary": "", "conclusion": "", "next": "",
        "comments": [], "repeat": proposal.get("repeat") or "允许复现",
        "createdAt": now, "updatedAt": now,
        "_edit": {"author": creator, "reason": "创建节点"},
        "conversations": conversations,
        "approvals": list(proposal.get("reviews", [])),
        "proposal": stored_proposal,
        "events": [{"id": str(uuid.uuid4()), "time": now, "type": "分叉", "text": text, "author": creator}],
        "runs": [], "materials": [],
    }
    project["nodes"].append(node)
    if proposal.get("main"):
        project["mainId"] = node_id
    return "node", node


def initiation_progress(info):
    """Compact, plain-text status for the directory, CLI and project summary."""
    steps = info.get("steps", {})
    pending = [label for key, label in INITIATION_STEPS.items() if not (steps.get(key) or {}).get("confirmedAt")]
    total = len(INITIATION_STEPS)
    status = f"已确认 {total - len(pending)}/{total} 步"
    papers = info.get("papers", [])
    unchecked = sum(not p.get("verified") for p in papers)
    return f"旧版立项存档 · {status} · 文献 {len(papers)} 篇" + (f"（{unchecked} 篇待核对原文）" if unchecked else "")


def current_node(node):
    # Older builds put the wizard's next screen title in the research plan.
    # Leave the original intact in state and exports of the archive.
    init = node.get("initiation")
    legacy_steps = ("明确研究问题", "查阅文献", "评估解决程度", "复现查证", "判断研究价值")
    if "summary" not in node and init is not None and not init.get("decision") and node.get("next") in legacy_steps:
        return {**node, "next": ""}
    return node


def reading_node(node):
    """Normalize old summaries for display only. An explicitly blank summary stays blank."""
    row = current_node(node)
    if "summary" not in row:
        row = {**row, "summary": row.get("conclusion", ""), "conclusion": ""}
    if "summary" not in node and not row.get("goal") and row.get("initiation"):
        row = {**row, "goal": row["initiation"].get("purpose", "")}
    return row


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _records(node, field, label):
    rows = node.get(field, [])
    if not isinstance(rows, list):
        raise ValueError(f"{label}应为列表")
    seen = set()
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get("id")) or row["id"] in seen:
            raise ValueError(f"{label}编号缺失或重复")
        seen.add(row["id"])
    return rows


def _byline(row):
    if not _text(row.get("author")):
        raise ValueError("评论与复验都需要署名")
    _timestamp(row)


def _timestamp(row):
    stamp = row.get("time")
    if not _text(stamp):
        raise ValueError("请填写记录时间")
    try:
        datetime.fromisoformat(stamp.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("记录时间格式无效") from exc


def run_age_label(run, now=None):
    """Return a short elapsed-time label for an active run, flagging likely stale runs."""
    if run.get("status") != "运行中" or not _text(run.get("time")):
        return ""
    try:
        started = datetime.fromisoformat(run["time"].replace("Z", "+00:00"))
        if started.tzinfo is None:
            started = started.replace(tzinfo=timezone.utc)
        current = now or datetime.now(timezone.utc)
        minutes = max(0, int((current - started).total_seconds() // 60))
    except (ValueError, OverflowError):
        return ""
    if minutes < 60:
        return f"已运行 {minutes} 分钟"
    hours = minutes // 60
    if hours >= STALE_RUN_HOURS:
        return f"已运行 {hours} 小时（请核实状态）"
    return f"已运行 {hours} 小时"


def _one_line(text, limit=120):
    compact = " ".join(str(text or "").split())
    return compact[:limit] + ("…" if len(compact) > limit else "")


def build_context(state, project, node_id=None, *, full=False, max_runs=6, max_comments=5, now=None):
    """Build a token-efficient structured context payload for a project or single node."""
    nodes = project.get("nodes", [])
    by_id = {n["id"]: n for n in nodes}
    policy = review_policy(project)
    active_runs = []
    for n in nodes:
        for r in n.get("runs", []):
            if r.get("status") == "运行中":
                active_runs.append({
                    "nodeId": n["id"], "nodeTitle": n.get("title", ""),
                    "id": r.get("id", ""), "name": r.get("name", ""),
                    "author": r.get("author", ""), "time": r.get("time", ""),
                    "age": run_age_label(r, now),
                })

    def brief(n):
        row = reading_node(n)
        item = {
            "id": n["id"], "parent": n.get("parent"), "title": n.get("title", ""),
            "kind": n.get("kind", "探索"), "status": n.get("status", ""),
            "repeat": n.get("repeat", ""), "summary": _one_line(row.get("summary") or row.get("goal"), 140),
            "next": _one_line(row.get("next"), 100),
            "runs": len(n.get("runs", [])), "comments": len(n.get("comments", [])),
            "version": len(n["versions"]) if n.get("versions") else 1,
        }
        if n.get("outcome"):
            item["outcome"] = n["outcome"]
        if n.get("summaryStale"):
            item["summaryStale"] = True
        return item

    proposals = [
        {
            "id": q.get("id", ""), "parent": q.get("parent", ""), "title": q.get("title", ""),
            "author": q.get("author", ""), "goal": _one_line(q.get("goal"), 100),
            "reason": _one_line(q.get("reason"), 100),
            "policy": policy_summary(q.get("review")),
            "reviews": [
                {"author": r.get("author", ""), "role": r.get("role", ""),
                 "decision": r.get("decision", ""), "text": _one_line(r.get("text"), 80)}
                for r in q.get("reviews", [])
            ],
        }
        for q in project.get("proposals", [])
    ]

    payload = {
        "revision": state["revision"],
        "project": {
            "id": project["id"], "title": project.get("title", ""),
            "question": project.get("question", ""), "mainId": project.get("mainId"),
            "policy": policy_summary(policy), "review": policy,
            "nodeCount": len(nodes),
        },
        "activeRuns": active_runs,
        "proposals": proposals,
    }

    if node_id is None:
        # Project-level view: ordered tree of brief summaries only (no raw transcripts/logs).
        children_map = {}
        for n in nodes:
            children_map.setdefault(n.get("parent"), []).append(n)
        tree = []
        stack = [(root, 0) for root in reversed(children_map.get(None, []))]
        while stack:
            cur, depth = stack.pop()
            tree.append({**brief(cur), "depth": depth})
            for child in reversed(children_map.get(cur["id"], [])):
                stack.append((child, depth + 1))
        payload["tree"] = tree
        return payload

    target = by_id.get(node_id)
    if target is None:
        raise ValueError(f"该项目没有节点 {node_id}")

    # Ancestor chain from root -> parent (1-line summaries only).
    ancestors = []
    seen = {node_id}
    cur_parent = target.get("parent")
    while cur_parent and cur_parent not in seen and cur_parent in by_id:
        seen.add(cur_parent)
        anc = by_id[cur_parent]
        ancestors.append(brief(anc))
        cur_parent = anc.get("parent")
    ancestors.reverse()

    siblings = [brief(n) for n in nodes if n["id"] != node_id and n.get("parent") == target.get("parent")]
    children = [brief(n) for n in nodes if n.get("parent") == node_id]
    other_count = max(0, len(nodes) - 1 - len(ancestors) - len(siblings) - len(children))

    row = reading_node(target)
    sections = []
    for sec in target.get("sections", []):
        entry = {"id": sec.get("id", ""), "title": sec.get("title", "未命名"), "refs": sec.get("refs", [])}
        if full:
            entry["text"] = sec.get("text", "")
        else:
            entry["excerpt"] = _one_line(sec.get("text"), 140)
            entry["chars"] = len(sec.get("text", ""))
        sections.append(entry)

    all_runs = target.get("runs", [])
    shown_runs = all_runs if full or max_runs <= 0 else all_runs[-max_runs:]
    runs_out = []
    for r in shown_runs:
        entry = {
            "id": r.get("id", ""), "name": r.get("name", ""), "status": r.get("status", ""),
            "author": r.get("author", ""), "metric": r.get("metric", ""), "output": r.get("output", ""),
        }
        if r.get("verifies"):
            entry["verifies"] = r["verifies"]
        age = run_age_label(r, now)
        if age:
            entry["age"] = age
        if full or r.get("status") != "已完成":
            for k in ("params", "code", "data", "env", "note", "time"):
                if r.get(k):
                    entry[k] = r[k]
        runs_out.append(entry)

    all_comments = target.get("comments", [])
    shown_comments = all_comments if full or max_comments <= 0 else all_comments[-max_comments:]
    materials_out = [
        {k: m[k] for k in ("id", "type", "title", "url", "filename", "note") if m.get(k)}
        for m in target.get("materials", [])
    ]

    node_out = {
        "id": target["id"], "parent": target.get("parent"), "title": target.get("title", ""),
        "kind": target.get("kind", "探索"), "status": target.get("status", ""),
        "repeat": target.get("repeat", ""), "version": len(target["versions"]) if target.get("versions") else 1,
        "summaryStale": bool(target.get("summaryStale")),
        "summary": row.get("summary", ""), "background": row.get("goal", ""),
        "content": row.get("method", ""), "conclusion": row.get("conclusion", ""),
        "next": row.get("next", ""), "reason": row.get("reason", ""),
        "refs": target.get("refs", []),
        "sections": sections,
        "materials": materials_out,
        "runs": runs_out,
        "totalRuns": len(all_runs),
        "comments": shown_comments,
        "totalComments": len(all_comments),
        "conversations": len(target.get("conversations", [])),
    }
    if target.get("outcome"):
        node_out["outcome"] = target["outcome"]
    payload.update(
        ancestors=ancestors, siblings=siblings, children=children,
        otherNodes=other_count, node=node_out,
    )
    return payload


def validate_node(n):
    """Validate one snapshot, including old nodes without summaries or comments."""
    if not isinstance(n.get("summary", ""), str):
        raise ValueError("摘要应为文本")
    if n.get("outcome") is not None and n.get("outcome") not in NODE_OUTCOMES:
        raise ValueError("结论结果标签无效")
    for transcript in _records(n, "conversations", "对话"):
        if not _text(transcript.get("title")) or not _text(transcript.get("text")):
            raise ValueError("缺少对话标题或原文")
        if any(not isinstance(transcript.get(k, ""), str) for k in ("author", "summary", "filename")):
            raise ValueError("对话来源、摘要和文件名应为文本")
        _timestamp(transcript)
    runs = {}
    pending = {}
    for row in _records(n, "runs", "运行"):
        if "verifies" in row:
            target = row["verifies"]
            if not _text(target) or (target != "node" and target not in runs):
                raise ValueError("复验只能针对本节点或本节点中更早的运行")
            if target != "node" and runs[target].get("status") == "运行中":
                raise ValueError("请等待原运行结束后再登记复验")
            if not re.fullmatch(r"R[0-9]+", row["id"]) or not _text(row.get("name")):
                raise ValueError("请填写有效的复验编号与名称")
            if row.get("status") not in ("已完成", "失败"):
                raise ValueError("复验只能登记已完成或失败的结果")
            if any(not isinstance(row.get(k, ""), str) for k in ("params", "metric", "output", "code", "data", "env", "note")):
                raise ValueError("复验参数、结果与备注等信息应为文本")
            _byline(row)
            pending[row["id"]] = row["author"]
        runs[row["id"]] = row

    previous = set()
    for comment in _records(n, "comments", "评论"):
        _byline(comment)
        if not _text(comment.get("text")):
            raise ValueError("评论内容不能为空")
        parent = comment.get("replyTo")
        if parent not in (None, "") and (not _text(parent) or parent not in previous):
            raise ValueError("只能回复本节点中已有的评论")
        previous.add(comment["id"])
        run = comment.get("runId")
        if run not in (None, ""):
            if not _text(run) or pending.pop(run, None) != comment["author"]:
                raise ValueError("复验评论须唯一关联同一作者的复验结果")
    if pending:
        raise ValueError("每次复验都需要一条对应的评论")


def validate_append(previous, state):
    """Compare validated snapshots by project and node, never by their display order."""
    before = {(p["id"], n["id"]): n for p in previous["projects"] for n in p["nodes"]}
    for project in state["projects"]:
        for node in project["nodes"]:
            old = before.get((project["id"], node["id"]))
            if old is None:  # New nodes and projects restored as independent copies.
                continue
            conversations = old.get("conversations", [])
            if node.get("conversations", [])[:len(conversations)] != conversations:
                raise ValueError("对话原文存档只能追加，不能改写、删除或重排")
            comments = old.get("comments", [])
            if node.get("comments", [])[:len(comments)] != comments:
                raise ValueError("已发布的评论不能改写、删除或重排，请追加回复")

            original = {row["id"]: row for row in old.get("runs", [])}
            current = {row["id"]: row for row in node.get("runs", [])}
            old_checks = [key for key, row in original.items() if "verifies" in row]
            checks = [key for key, row in current.items() if "verifies" in row]
            if checks[:len(old_checks)] != old_checks:
                raise ValueError("复验只能追加，不能删除或重排已有复验")
            for row in original.values():
                if "verifies" in row and current.get(row["id"]) != row:
                    raise ValueError("已登记的复验不能改写或删除")
            for row in current.values():
                if "verifies" not in row:
                    continue
                if row["id"] in original and original[row["id"]] != row:
                    raise ValueError("复验需要新增运行，不能覆盖已有结果")
                target = row["verifies"]
                if target != "node" and (target not in original or original[target] != current.get(target)):
                    raise ValueError("复验引用的原运行须已保存，不能改写或删除")
