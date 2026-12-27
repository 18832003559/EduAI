"""Validation and access control for the three-phase admission package."""

import json

from ..db import fail, one, resources, versions, select


def require(ok, msg):
    if not ok:
        fail(msg, 422)


def parse_json(source, label):
    def unique(pairs):
        obj = dict(pairs)
        require(len(obj) == len(pairs), label + " 存在重复键")
        return obj

    try:
        return json.loads(source.lstrip("\ufeff"), object_pairs_hook=unique)
    except (ValueError, TypeError, AttributeError):
        fail(label + " 的 JSON 格式不正确", 422)


def normalize_package(docs):
    """Accept the original ZIP and a single wrapper directory, retaining only intake files."""
    if not isinstance(docs, dict):
        fail("技能文件格式不正确", 422)
    if "SKILL.md" not in docs:
        roots = [p[:-8] for p in docs if p.count("/") == 1 and p.endswith("/SKILL.md")]
        if len(roots) == 1 and roots[0] + "workflow.json" in docs:
            docs = {
                k[len(roots[0]) :]: v for k, v in docs.items() if k.startswith(roots[0])
            }
    if "SKILL.md" not in docs:
        fail("压缩包缺少主 SKILL.md", 422)
    if "workflow.json" not in docs:
        return docs
    flow = parse_json(docs["workflow.json"], "workflow.json")
    if (
        isinstance(flow, dict)
        and "steps" in flow
        and not set(flow).intersection(("read", "analysis", "report"))
    ):
        return docs
    require(
        isinstance(flow, dict) and set(flow) == {"read", "analysis", "report"},
        "入学诊断流程须包含 read、analysis、report 三个阶段",
    )
    numbers = []
    for key in ("read", "analysis", "report"):
        group = flow[key]
        require(
            isinstance(group, list) and group and all(type(n) is int for n in group),
            "诊断阶段必须是非空的模块编号数组",
        )
        numbers.extend(group)
    require(
        sorted(numbers) == list(range(1, 11)), "请在三个阶段中各使用一次 01–10 子技能"
    )
    paths = ["SKILL.md", "workflow.json"] + [f"{i:02}/SKILL.md" for i in range(1, 11)]
    for path in paths:
        require(
            isinstance(docs.get(path), str) and docs[path].strip(),
            f"文件缺失或为空：{path}",
        )
    require(sum(len(docs[p]) for p in paths) <= 90000, "入学技能包正文超过 90000 字符")
    return {p: docs[p] for p in paths}


def is_intake(docs):
    return "workflow.json" in docs and "read" in parse_json(
        docs["workflow.json"], "workflow.json"
    )


def bound_knowledge(data, stage):
    """Return the knowledge base id bound for a stage; legacy single binding applies as-is."""
    value = (data or {}).get("knowledge")
    if isinstance(value, dict):
        return value.get(stage) or None
    return value or None


def load_resource(db, user, rid, kind, pin=None, *, stage="初中"):
    clauses = [
        resources.c.id == int(rid),
        resources.c.org == user["org"],
        resources.c.kind == kind,
        resources.c.enabled == True,
    ]
    if kind != "技能":
        clauses.append(resources.c.stage == stage)
    r = one(db, resources, *clauses)
    require(
        r and (r["public"] or r["owner"] == user["id"]),
        kind + "已停用、已移除或无权访问，请重新选择",
    )
    stmt = select(versions).where(
        versions.c.org == user["org"], versions.c.resource == r["id"]
    )
    if pin:
        require(pin["id"] == str(r["id"]), "绑定的资源与识别任务不一致")
        stmt = stmt.where(versions.c.id == int(pin["record"]))
    saved = db.execute(stmt.order_by(versions.c.id.desc()).limit(1)).mappings().first()
    require(
        saved and (r["owner"] == user["id"] or saved["data"].get("public")),
        "资源版本不可用，请重新选择",
    )
    info = pin or dict(
        id=str(r["id"]),
        record=str(saved["id"]),
        version=r["version"],
        name=saved["data"]["name"],
    )
    return info, saved["data"]["data"]


def bundle(db, user, skill_id, pinned=None, *, stage="初中"):
    require(skill_id, "请先上传并选择已启用的入学诊断技能")
    skill, d = load_resource(db, user, skill_id, "技能", pinned and pinned["skill"])
    require(
        d.get("admission") and d.get("knowledge"), "请使用已绑定知识库的入学诊断技能包"
    )
    kb_id = (
        pinned["knowledge"]["id"]
        if pinned and pinned.get("knowledge")
        else bound_knowledge(d, stage)
    )
    require(kb_id, "请为当前学段绑定已启用的诊断知识库")
    kb, k = load_resource(
        db, user, kb_id, "知识库", pinned and pinned["knowledge"], stage=stage
    )
    require(k.get("mappingText"), "绑定的知识库缺少知识模块映射 JSON")
    return dict(skill=skill, knowledge=kb), d, k
