"""Append-only revisions of a node's editable research notes. Evidence stays live."""

from copy import deepcopy
from datetime import datetime, timezone

from exploration import reading_node


EMPTY = dict(title="", summary="", goal="", method="", conclusion="", next="", sections=[], refs=[])


def body(node):
    row = reading_node(node)
    return {key: deepcopy(row.get(key, default)) for key, default in EMPTY.items()}


def _diff(before, after):
    return {key: {"before": deepcopy(before[key]), "after": after[key]}
            for key in EMPTY if before[key] != after[key]}


def history(node):
    """Old nodes need no migration. Persist their baseline on the first actual edit."""
    return node.get("versions") or [{
        "number": 1, "time": node.get("updatedAt") or node.get("createdAt") or "",
        "author": "历史记录", "reason": "初始记录", "changes": _diff(EMPTY, body(node)),
    }]


def snapshot(node, number):
    versions = history(node)
    if type(number) is not int or not 1 <= number <= len(versions):
        raise ValueError("节点版本不存在")
    result = dict(EMPTY)
    for version in versions[:number]:
        for key, change in version["changes"].items():
            result[key] = change["after"]
    return deepcopy(result)


def _check_copy(node, validate_notes):
    """A project recovered as a new independent copy may already have history."""
    versions = node.get("versions", [])
    if not isinstance(versions, list):
        raise ValueError("节点版本应为列表")
    current = dict(EMPTY)
    for i, version in enumerate(versions, 1):
        if (not isinstance(version, dict) or type(version.get("number")) is not int or version["number"] != i or
                not all(isinstance(version.get(k), str) for k in ("author", "time", "reason")) or
                not isinstance(version.get("changes"), dict)):
            raise ValueError("节点版本格式错误")
        source = version.get("restoredFrom")
        if source is not None and (type(source) is not int or not 1 <= source < i):
            raise ValueError("恢复来源无效")
        for key, change in version["changes"].items():
            if (key not in EMPTY or not isinstance(change, dict) or change.get("before") != current[key]
                    or not isinstance(change.get("after"), type(EMPTY[key]))):
                raise ValueError("节点历史内容不连续")
            current[key] = change["after"]
        if "sections" in version["changes"] or "refs" in version["changes"]:
            validate_notes(current)
    if versions and current != body(node):
        raise ValueError("节点正文与最新版本不一致")


def _record(old, node, validate_notes):
    edit = node.pop("_edit", {})
    if (not isinstance(edit, dict) or not isinstance(edit.get("author", ""), str)
            or not isinstance(edit.get("reason", ""), str)
            or type(edit.get("summaryReviewed", False)) is not bool):
        raise ValueError("请检查节点修改说明与署名")
    source = edit.get("restore")
    if old is None:
        if source is not None:
            raise ValueError("新节点没有可恢复的版本")
        _check_copy(node, validate_notes)
        if node.get("versions") or not edit:
            return
    elif node.get("versions", []) != old.get("versions", []):
        raise ValueError("节点版本只能追加，请重新读取最新记录")

    before = body(old) if old is not None else EMPTY
    if source is not None:
        if body(node) != before:
            raise ValueError("请将恢复版本与编辑正文分开保存")
        node.update(snapshot(old, source))
    current = body(node)
    changes = _diff(before, current)
    reviewed = bool(current["summary"].strip()) and ("summary" in changes or edit.get("summaryReviewed"))
    stale = bool(old and old.get("summaryStale"))
    if old is not None:
        evidence = any(old.get(k, []) != node.get(k, []) for k in ("runs", "materials"))
        substantive = bool(changes.keys() & {"summary", "goal", "method", "conclusion", "sections"})
        # Restoring old text never rewinds the evidence it referred to.
        if source is not None or (not reviewed and (stale or substantive or evidence)):
            node["summaryStale"] = True
        else:
            node.pop("summaryStale", None)
        if not changes and source is None and not (stale and reviewed):
            return

    versions = history(old) if old is not None else []
    version = {
        "number": len(versions) + 1, "time": datetime.now(timezone.utc).isoformat(),
        "author": edit.get("author", "").strip() or "未署名",
        "reason": edit.get("reason", "").strip() or (
            f"恢复到 V{source}" if source is not None else
            "创建节点" if old is None else "更新研究记录" if changes else "核对摘要"),
        "changes": changes,
    }
    if source is not None:
        version["restoredFrom"] = source
    node["versions"] = [*versions, version]


def apply(previous, state, validate_notes):
    old = {(p["id"], n["id"]): n for p in previous["projects"] for n in p["nodes"]}
    for project in state["projects"]:
        for node in project["nodes"]:
            _record(old.get((project["id"], node["id"])), node, validate_notes)
