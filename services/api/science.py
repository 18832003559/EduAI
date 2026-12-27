"""Versioned scoring packages, separate from admission and generic skills."""

from .admission.resources import parse_json, require, load_resource
from .db import resources, select

FEATURE = "阅卷评分"
SUBJECTS = ("数学", "物理", "化学", "生物")


def validate(docs):
    roots = [p[:-8] for p in docs if p.endswith("/SKILL.md") and p.count("/") == 1]
    if "SKILL.md" not in docs and len(roots) == 1:
        root = roots[0]
        docs = {k[len(root) :]: v for k, v in docs.items() if k.startswith(root)}
    paths = ["SKILL.md", "workflow.json"] + [f"{i:02}/SKILL.md" for i in range(1, 11)]
    for subject in SUBJECTS:
        paths.extend([f"学科规则/{subject}/SKILL.md", f"评分案例/{subject}.md"])
    for path in paths:
        require(
            isinstance(docs.get(path), str) and docs[path].strip(),
            "评分包缺失或为空：" + path,
        )
    require(sum(len(docs[k]) for k in paths) <= 60000, "评分包超过 60000 字符")
    flow = parse_json(docs["workflow.json"], "workflow.json")
    require(
        isinstance(flow, dict)
        and flow.get("type") == "science-grading-v1"
        and flow.get("defaultSubject") in SUBJECTS,
        "请上传理科阅卷评分包并检查默认学科",
    )
    types = flow.get("types")
    require(
        flow.get("common") == [1, 2, 9, 10]
        and all(type(i) is int for i in flow["common"])
        and isinstance(types, dict)
        and all(
            k and all(t.strip() for t in k.split("|")) and type(v) is int
            for k, v in types.items()
        )
        and set(types.values()) == set(range(3, 9)),
        "请核对评分流程的公共模块和题型映射",
    )
    return {k: docs[k] for k in paths}


def active(db, user, stage):
    r = resources.c
    rid = db.execute(
        select(r.id)
        .where(
            r.org == user["org"],
            r.kind == "技能",
            r.feature == FEATURE,
            r.enabled == True,
            (r.owner == user["id"]) | (r.public == True),
        )
        .order_by((r.owner == user["id"]).desc(), r.id.desc())
        .limit(1)
    ).scalar()
    if rid:
        pin, _ = load_resource(db, user, rid, "技能")
        return dict(pin, stage=stage)


def package(db, user, pin):
    _, data = load_resource(db, user, pin["id"], "技能", pin, stage=pin["stage"])
    require(data.get("science"), "评分技能版本不可用")
    return data["docs"]
