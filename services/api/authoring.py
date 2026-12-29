"""Shared physics authoring contract. No database writes or model access."""

from collections import Counter
import json
import re

from packages.ai_core import gateway
from .auth import fail

MODES = {
    "基础巩固": "拆掉次要步骤，用基础概念或单一关系定位错误，降低认知负担。",
    "同类变式": "保留物理模型和关键解法，改变条件组合或信息表达。",
    "逆向变式": "把可逆的已知量和目标量对调，补齐约束，检查解的唯一性。",
    "情景迁移": "换到另一真实生活场景，用人物互动引出同一物理关系。",
    "综合提升": "保留原考点，串联至少一个已学关联点，设计递进设问。",
}
MARKER = "name: eduai-physics-author-v04"
KINDS = (
    "单选题",
    "多选题",
    "填空题",
    "实验题",
    "应用题",
    "判断题",
    "计算题",
    "简答题",
    "作图题",
    "综合题",
)
LEVELS = ("简单", "中等", "困难")


def variant_settings(b, ctx):
    mode = b.get("variantMode", "同类变式")
    n = b.get("perMistake", 5)
    if (
        not isinstance(mode, str)
        or mode not in MODES
        or type(n) is not int
        or not 1 <= n <= 5
    ):
        fail("请选择有效的变式模式和每题数量（1至5）", 422)
    ctx.update(variantMode=mode, modeRule=MODES[mode], perMistake=n)
    ctx["output"] += f" 每道原题生成{n}题，{mode}。{MODES[mode]}"


def evidence(record):
    q = record["question"]
    data = q.get("data") or {}
    ans = record.get("answer") or {}

    # Only approved pedagogical fields, never the entire snapshot or attachment.
    def text(value):
        return value[:4000] if isinstance(value, str) else ""

    return dict(
        stem=text(q["stem"]),
        chapter=text(q.get("chapter") or data.get("chapter")),
        kind=text(q.get("kind")),
        options=text(data.get("options")),
        tags=[text(x) for x in (q.get("knowledgePoints") or []) if isinstance(x, str)],
        reference=text(data.get("answer")),
        analysis=text(data.get("analysis")),
        studentAnswer=text(ans.get("answer")),
        reason=text(ans.get("reason") or data.get("reason")),
        retestReasons=[
            text(a["reason"])
            for h in (record.get("history") or [])[-1:]
            for a in h.get("items", [])
            if a.get("reason")
        ],
    )


def bank_plan(b, ctx):
    plan = b["bankPlan"]
    if (not isinstance(plan, dict) or ctx["task"] != "助教" or b.get("student")
            or b.get("trial") or b.get("files") or not isinstance(ctx["instructions"], str)):
        fail("题库命题仅接受独立命题配置", 422)
    codes = plan.get("codes")
    specs = plan.get("specs")
    if (not isinstance(codes, list) or not 1 <= len(codes) <= 60
            or any(not isinstance(c, str) for c in codes)
            or not isinstance(specs, list) or not 1 <= len(specs) <= 10
            or plan.get("drawing") not in ("自动判断", "必须配图", "无需配图")):
        fail("请选择知识点（最多60个）、题型和配图要求", 422)
    slots = []
    for spec in specs:
        if (not isinstance(spec, dict) or spec.get("kind") not in KINDS
                or spec.get("level") not in LEVELS
                or type(spec.get("points")) is not int or not 1 <= spec["points"] <= 100
                or type(spec.get("count")) is not int or not 1 <= spec["count"] <= 10):
            fail("请检查题型、难度、数量与分值", 422)
        slots.extend([{k: spec[k] for k in ("kind", "level", "points")}] * spec["count"])
    if len(slots) > 10:
        fail("每次最多生成10道题", 422)
    ctx.update(slots=slots, drawing=plan["drawing"], codes=list(dict.fromkeys(codes)))


def configure(ctx, kb, records):
    stage = ctx["stage"]
    if (
        not kb
        or not kb["data"]["text"].startswith(f"# EduAI {stage}物理 V2.0")
        or not kb["data"].get("mappingText")
    ):
        fail("命题 V0.4 需绑定当前学段的物理 V2.0 正文和映射", 422)
    data = kb["data"]
    mapping = json.loads(data["mappingText"].lstrip("\ufeff"))
    ctx.pop("recentClasses", None)
    ctx.pop("weakPoints", None)
    variant = ctx["task"] == "变式"
    sources = (
        {k: evidence(v) for k, v in records.items()}
        if variant
        else {"original": {"stem": ctx["instructions"]}}
    )
    for src in sources.values():
        query = " ".join(
            [
                src["stem"],
                src.get("chapter", ""),
                *src.get("tags", []),
                src.get("options", ""),
                src.get("reference", ""),
                src.get("analysis", ""),
            ]
        )
        candidates = {}
        if ctx.get("codes"):
            sections = {}
            for part in re.split(r"(?m)^##\s+", data["text"]):
                match = re.search(r"(?m)^\*\*(\S+) ", part)
                if match:
                    sections[match[1]] = part
            for code in ctx["codes"]:
                if code not in mapping or code not in sections:
                    fail("知识点与所选技能绑定的知识库不一致", 422)
                name, _, location = mapping[code][:3]
                book, _, chapter = location.partition("·")
                book = re.sub(r"^选修", "选择性必修", re.sub(r"[\s-]", "", book))
                grade = book[:3] if stage == "初中" else ("高二" if "选" in book else "高一")
                if not chapter.strip() or (ctx.get("book") and ctx["book"] != "人教版" + book):
                    fail("请选择同一册的知识点", 422)
                ctx.update(grade=grade, book="人教版" + book)
                candidates[code] = dict(name=name, chapter=chapter.strip(), detail=sections[code])
        for hit in ([] if candidates else gateway.snippets(query, data["text"])):
            match = re.search(r"(?m)^\*\*(\S+) ", hit["text"])
            if not match:
                continue
            code = match[1]
            if code in mapping:
                candidates[code] = dict(name=mapping[code][0], detail=hit["text"])
        if not candidates:
            fail("题面未命中对应学段知识库，请补充题干、章节或知识点", 422)
        src["candidates"] = candidates
    ctx["knowledge"] = dict(id=kb["id"], version=kb["version"])
    ctx["authoring"] = dict(version="0.4", sources=sources)
    ctx["output"] = (
        '仅返回 {"items":[{"mistake":"来源键","pointIds":["候选编号"],'
        '"kind":"单选题/多选题/填空题/实验题/应用题","stem":"纯文字题干","options":"选择题ABCD分行，否则空串",'
        '"chapter":"章名","level":"简单/中等/困难","answer":"最终答案，选择题按顺序连写字母",'
        '"analysis":"完整解析","points":5,"method":"解题方法","ability":"关键能力","design":"设计及变化依据"}]}。'
        "points 为正整数。初中平均速度计算另附 speedCheck 对象，含 meters、seconds、candidate 数值和 unit（m/s 或 km/h）。"
        + (
            "每个来源必须按 perMistake 足量生成，执行 variantMode 和 modeRule。"
            if variant
            else "mistake 填 original，按请求数量出题，默认1题。"
        )
    )


def normalized(s):
    return re.sub(r"[\W\d_]+", "", s)


def validate(ctx, result):
    sources = ctx["authoring"]["sources"]
    rows = result.get("items")
    if not isinstance(rows, list) or not rows:
        fail("命题未返回可用题目，请核对教学范围或补充条件", 422)
    seen = {normalized(x["stem"]) for x in sources.values() if ctx["task"] == "变式"}
    clean = []
    for row in rows:
        keys = (
            "stem",
            "kind",
            "level",
            "answer",
            "analysis",
            "chapter",
            "method",
            "ability",
            "design",
        )
        if not isinstance(row, dict) or any(
            not isinstance(row.get(k), str) or not row[k].strip() for k in keys
        ):
            fail("命题字段缺失", 422)
        key = str(row.get("mistake"))
        if key not in sources:
            fail("命题来源不符", 422)
        ids = row.get("pointIds")
        pool = sources[key]["candidates"]
        if (
            not isinstance(ids, list)
            or not ids
            or any(not isinstance(k, str) or k not in pool for k in ids)
            or len(set(ids)) != len(ids)
            or (ctx.get("variantMode") == "综合提升" and len(ids) < 2)
        ):
            fail("考点越界、重复或缺少综合关联点", 422)
        if (
            row["kind"] not in KINDS
            or row["level"] not in LEVELS
            or type(row.get("points")) is not int
            or not 1 <= row["points"] <= 1000
        ):
            fail("题型、难度或分值无效", 422)
        q = {k: row[k].strip() for k in keys}
        options = row.get("options") or ""
        if not isinstance(options, str) or re.search(
            r"【题图|<img", q["stem"] + options, re.I
        ):
            fail("请补齐题图或改为独立文字题", 422)
        if q["kind"] in KINDS[:2]:
            labels = re.findall(r"(?m)^\s*([A-D])[.、．:：\s]", options)
            a = q["answer"]
            texts = [
                line.strip()[1:].lstrip(".、．:： ")
                for line in options.splitlines()
                if line.strip()
            ]
            if (
                len(texts) != 4
                or len(set(texts)) != 4
                or not all(texts)
                or labels != list("ABCD")
                or not re.fullmatch("[A-D]+", a)
                or a != "".join(sorted(set(a)))
                or (len(a) == 1) != (q["kind"] == "单选题")
            ):
                fail("选项或答案标签无效", 422)
        stem = normalized(q["stem"])
        if not stem or stem in seen:
            fail("题干重复或仅替换数值", 422)
        seen.add(stem)
        q.update(
            mistake=key,
            options=options,
            points=row["points"],
            pointIds=ids,
            knowledgePoints=[pool[k]["name"] for k in ids],
            mode=ctx.get("variantMode", "原创"),
        )
        if ctx["stage"] == "初中" and "speedCheck" in row:
            q["verification"] = gateway.verify_calculation(row)
            if "有差异" in q["verification"]:
                fail("平均速度验算不一致", 422)
        if ctx["authoring"].get("full"):
            enrich(q, row, ctx)
            if any(
                other["structure"] == q["structure"] and other["mistake"] == key
                for other in clean
            ):
                fail("同一来源的命题结构重复，请调整条件或推理任务", 422)
        clean.append(q)
    if ctx["task"] == "变式" and Counter(x["mistake"] for x in clean) != {
        k: ctx["perMistake"] for k in sources
    }:
        fail("各原错题生成数量不符合要求", 422)
    return clean


# A common model is expected for some variants. Flag it for comparison, never
# reject solely because the physics is shared.
CHAINS = {
    "含停留的全程平均速度": ("平均速度|全程.*速度", "停留|停了|休息|等候|停靠"),
    "回声往返折半": ("声速|声音|声波", "返回|反射|回声|回音"),
    "密度差量": ("密度", "倒出|剩余|排开|溢出|空杯|空瓶"),
    "车长加桥长": ("车长|列车全长|火车长", "桥|隧道"),
    "追及": ("追及|追上|追赶", "速度|每秒|每小时"),
    "平面镜对称": ("平面镜|平静.*水面", "距离|相距|多远|靠近"),
    "焦距区间": ("凸透镜", "范围|可能", "实像|虚像"),
    "碰撞动量守恒": ("碰撞|相碰", "速度|动量"),
}


def check_bank(rows, stems):
    def chains(stem):
        return {
            name
            for name, patterns in CHAINS.items()
            if all(re.search(p, stem) for p in patterns)
        }

    from difflib import SequenceMatcher

    targets = {normalized(q["stem"]) for q in rows}
    nearby = Counter()
    models = Counter()
    for stem in stems:
        current = normalized(stem)
        if current in targets:
            fail("题干与可用题库重复或仅替换数值，请调整生成要求", 422)
        for target in targets:
            if not current or min(len(target), len(current)) < 6:
                continue
            match = SequenceMatcher(None, current[:512], target[:512], autojunk=False)
            if (
                match.real_quick_ratio() >= 0.72
                and match.quick_ratio() >= 0.72
                and match.ratio() >= 0.72
            ):
                nearby[target] += 1
        models.update(chains(stem))
    for q in rows:
        hits = chains(q["stem"])
        q["similarity"] = [f"{k}（{models[k]} 道）" for k in sorted(hits) if models[k]]
        count = nearby[normalized(q["stem"])]
        if count:
            q["similarity"].append(f"去数值文本相似（{count} 道）")
        models.update(hits)


MODULES = [f"{i:02}/SKILL.md" for i in range(1, 11)] + [
    "subjects/physics.md",
    "subjects/junior.md",
    "subjects/senior.md",
    "variants/SKILL.md",
    "solver/SKILL.md",
    "analysis/SKILL.md",
    "registry.md",
    "patterns.md",
    "scene.md",
    "contract.md",
]


def check_package(docs):
    if (
        not isinstance(docs, dict)
        or any(not isinstance(s, str) for s in docs.values())
        or any(not docs.get(k, "").strip() for k in MODULES)
        or "patterns.json" not in docs
    ):
        fail("请上传完整命题 V0.4 ZIP，保留十个模块、学科规则、统计和盲解技能", 422)
    try:
        patterns = json.loads(docs["patterns.json"])
        if (
            not isinstance(patterns["知识点"], dict)
            or not patterns["知识点"]
            or gateway.workflow(docs) != ["01/SKILL.md", "03/SKILL.md"]
        ):
            raise ValueError
    except (TypeError, ValueError, KeyError):
        fail("命题统计或工作流不完整", 422)


SCENE_RULE = "无图省略。生活情景必须两人互动、至少两点、figure={kind:'插画',prompt:'匿名原创教材插画描述'}。"


def needs_art(ctx):
    prompt = re.sub(r"(?:不需要|不要求|不要|无需|不用|禁止|无)(?:生成|添加|使用)?(?:教材)?插画", "", ctx["instructions"] or "")
    return "插画" in prompt or (ctx["drawing"] == "必须配图" and ctx["authoring"].get("scene"))


def bank_graphics(ctx, enabled):
    """Runtime copy only. Keep existing job snapshots valid on retry."""
    if not ctx.get("slots"):
        return ctx
    required = needs_art(ctx)
    if required and not enabled:
        fail("本次明确要求插画，请先在功能模型分配中指定命题插画渠道，需支持 /images/generations 和 b64_json", 422)
    if required and ctx["drawing"] == "无需配图":
        fail("插画要求与无需配图冲突，请调整命题要求", 422)
    if required and len(ctx["codes"]) < 2:
        fail("情景插画请至少选择两个知识点", 422)
    if required or (enabled and ctx["authoring"].get("scene") and
                    ctx["drawing"] != "无需配图" and len(ctx["codes"]) >= 2):
        return dict(ctx, authoring=dict(ctx["authoring"], scene=True))
    policy = {
        "无需配图": "只生成纯文字题，省略 figure。",
        "必须配图": "每题必须配套本地可绘制的尺、镜或路程图，并严格匹配给定图形参数。",
        "自动判断": "优先生成独立文字题。确有需要时只可用本地尺、镜或路程图。",
    }[ctx["drawing"]]
    policy += " 生活情景用文字叙述，不调用插画，不得依赖未提供的图片。"
    skill = ctx["skill"]
    modules = {k:v for k,v in skill["modules"].items() if k != "scene.md"}
    output = ctx["output"].replace(SCENE_RULE, "") + policy
    return dict(ctx, skill=dict(skill, modules=modules), authoring=dict(ctx["authoring"], scene=False),
                output=output, figurePolicy=policy)


def attach_modules(ctx, docs, org):
    check_package(docs)
    skill = ctx["skill"]
    mods = skill["modules"]
    junior = ctx["stage"] == "初中"
    sources = ctx["authoring"]["sources"]
    # Keep only the current subject and stage. The statistical sample is scoped
    # to the same organisation and book as the V0.3 public corpus.
    eighth = junior and any(
        "八年级上册" in c["detail"] or "八上" in c["detail"]
        for src in sources.values()
        for c in src["candidates"].values()
    )
    rules = [f"{i:02}/SKILL.md" for i in (1, 2, 3, 4, 5, 6, 8, 9, 10)]
    rules += [
        "registry.md",
        "scene.md",
        "contract.md",
        "subjects/junior.md" if junior else "subjects/senior.md",
    ]
    if ctx["task"] == "变式":
        rules.append("variants/SKILL.md")
    if eighth:
        rules.append("subjects/physics.md")
        if str(org) == "1":
            rules.append("patterns.md")
            points = json.loads(docs["patterns.json"])["知识点"]
            for src in sources.values():
                src["patterns"] = {
                    c["name"]: points[c["name"]]
                    for c in src["candidates"].values()
                    if c["name"] in points
                }
    ctx["solverInstructions"] = mods["07/SKILL.md"] + "\n" + mods["solver/SKILL.md"]
    skill["modules"] = {k: mods[k] for k in rules}
    ctx["authoring"]["full"] = True
    ctx["authoring"]["scene"] = ctx.get("variantMode") == "情景迁移" or bool(
        re.search("生活情[景境]|教材插画|情景题|生活场景", ctx["instructions"] or "")
    )
    if ctx.get("slots"):
        if ctx["drawing"] == "无需配图" and any(x["kind"] == "作图题" for x in ctx["slots"]):
            fail("作图题需要配图，请修改配图要求", 422)
    ctx["output"] = ctx["output"].replace(
        "实验题/应用题", "实验题/应用题/判断题/计算题/简答题/作图题/综合题"
    ) + (
        " 每题必须另附 structure 三个字符串[对象关系,条件到目标,关键解法]、vector 六个0至4整数、"
        "difficultyReason 分级依据、rubric 非空字符串数组逐问评分依据。"
        "计算可附 calculation={model,inputs,value,unit}，SI 正数，路程[速度,时间]、全程平均速度[总路程,各段时间...]、回声测距[声速,往返时间]、密度[质量,体积]。"
        "图形用 figure={kind,n}，kind 为尺/镜/图，n是2至6整数，分别表示从1cm起长度n厘米、镜上点S、前2秒速度n米每秒后停2秒的路程图。"
        + SCENE_RULE
        + "插画不得含个人信息、数值和答案。只在任务明确需要时生成。以当前 JSON 为准，review 和 questions 文件由平台转换。"
    )


def enrich(q, row, ctx):
    from decimal import Decimal, DecimalException
    from .physics_checks import calculate

    for field in ("structure", "rubric"):
        parts = row.get(field)
        if (
            not isinstance(parts, list)
            or not parts
            or any(not isinstance(s, str) or not s.strip() for s in parts)
            or (field == "structure" and len(parts) != 3)
        ):
            fail("缺少结构三元组或评分依据", 422)
        q[field] = parts
    v = row.get("vector")
    reason = row.get("difficultyReason")
    if (
        not isinstance(v, list)
        or len(v) != 6
        or any(type(n) != int or not 0 <= n <= 4 for n in v)
        or not isinstance(reason, str)
        or not reason.strip()
    ):
        fail("难度向量或依据无效", 422)
    score = sum(a * b for a, b in zip(v, [25, 25, 15, 15, 10, 10])) / 4
    i = sum(score > x for x in (15, 30, 65, 85))
    q.update(
        vector=v,
        difficultyReason=reason,
        difficultyScore=score,
        difficulty=dict(
            name=["容易", "较易", "适中", "较难", "困难"][i],
            value=[0.92, 0.85, 0.7, 0.4, 0.25][i],
        ),
        level=["简单", "简单", "中等", "困难", "困难"][i],
    )
    if "calculation" in row:
        c = row["calculation"]
        try:
            if (
                not isinstance(c["inputs"], list)
                or not 1 <= len(c["inputs"]) <= 32
                or any(type(x) not in (int, float) for x in c["inputs"])
            ):
                raise ValueError
            if c["model"] == "全程平均速度" and ctx["stage"] != "初中":
                raise ValueError
            value, unit = calculate(c["model"], *c["inputs"])
            if (
                not value.is_finite()
                or unit != c["unit"]
                or value != Decimal(str(c["value"]))
            ):
                raise ValueError
        except (TypeError, KeyError, DecimalException, ValueError, OverflowError):
            fail("专项复算参数、数值或单位不一致", 422)
        q["verification"] = f"{c['model']} 给定参数复算一致：{value} {unit}"
    fig = row.get("figure")
    scene = ctx["authoring"]["scene"]
    if scene and (
        not isinstance(fig, dict) or fig.get("kind") != "插画" or len(q["pointIds"]) < 2
    ):
        fail("情景题需两项知识点及原创插画", 422)
    if not fig and q["kind"] == "作图题":
        fail("作图题缺少图形参数", 422)
    if fig:
        if not isinstance(fig, dict):
            fail("题图参数不正确", 422)
        kind = fig.get("kind")
        if kind == "插画":
            prompt = fig.get("prompt")
            if (
                not scene
                or not isinstance(prompt, str)
                or not 1 <= len(prompt.strip()) <= 1000
            ):
                fail("仅明确要求生活情景时可调用插画模型，请核对插画描述", 422)
            q["figure"] = dict(kind=kind, prompt=prompt)
        elif (
            kind in ("尺", "镜", "图")
            and type(fig.get("n")) is int
            and 2 <= fig["n"] <= 6
        ):
            q["figure"] = dict(kind=kind, n=fig["n"])
        else:
            fail("不支持的题图参数", 422)
