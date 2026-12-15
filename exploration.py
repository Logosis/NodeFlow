"""Consistency rules shared by the local API and experiment recorder."""

import re
from datetime import datetime


INITIATION_STEPS = {
    "question": "明确问题", "literature": "文献现状", "gap": "解决程度",
    "replication": "复现查证", "value": "研究价值",
}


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


def validate_node(n):
    """Validate one snapshot, including old nodes without summaries or comments."""
    if not isinstance(n.get("summary", ""), str):
        raise ValueError("摘要应为文本")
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
