"""Dedicated, versioned intake assessment. No writes to grades or mistake records."""

from collections import defaultdict
from decimal import Decimal, InvalidOperation
from .resources import bundle, bound_knowledge, normalize_package, is_intake, parse_json
import json
import re

from ..db import fail, jobs, one
from ..bank import asset
from ..answer_markers import unanswered

VERSION = "EduAI 1.6"


def check(ok, message):
    if not ok:
        fail(message, 422)


def text(value, limit=1800, required=True):
    check(
        isinstance(value, str)
        and len(value) <= limit
        and not re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", value)
        and (not required or value.strip()),
        "诊断内容缺失或过长，请复核材料后重试",
    )
    return value.strip()


def amount(value, maximum=1000):
    if value is None or value == "":
        return None
    try:
        n = Decimal(str(value))
        check(
            n.is_finite()
            and 0 <= n <= Decimal(str(maximum))
            and n == n.quantize(Decimal(".01")),
            "请检查分值范围及小数位",
        )
        return float(n)
    except InvalidOperation:
        fail("无效的分值", 422)


def library(data):
    kb = data["text"].replace("\r\n", "\n")
    mapping = parse_json(data["mappingText"], "知识模块映射")
    check(isinstance(mapping, dict) and mapping, "映射须为非空 JSON 对象")
    entries = {}
    for block in re.split(r"(?m)^\*\*", kb)[1:]:
        title = block.partition("**")[0].split(maxsplit=1)
        if len(title) != 2:
            continue
        code, heading = title
        check(code not in entries, f"知识库正文编号重复：{code}")
        info = mapping.get(code)
        check(
            isinstance(info, list)
            and len(info) == 3
            and all(isinstance(x, str) and x.strip() for x in info),
            f"编号 {code} 缺少映射或格式不正确，需提供名称、板块、章节",
        )
        name, subject, group = info
        block_lines = block.split("\n\n", 1)[0].splitlines()
        check(heading.strip() == name, f"编号 {code} 的正文名称与映射不一致")
        entries[code] = dict(
            task=next((x for x in block_lines if x.startswith("观察任务")), "")[:160],
            relations=[
                x
                for x in re.findall(
                    r"(?:P[0-9]+-[0-9]+|E[0-9]{2})", " ".join(block_lines[1:])
                )
                if x in mapping
            ][:8],
            name=name,
            subject=subject,
            chapter=group.split(" · ")[-1],
            definition=block.splitlines()[0].split("**")[-1].strip(" ·"),
        )
    missing = mapping.keys() - entries.keys()
    if missing:
        fail("正文中未找到映射编号：" + ", ".join(sorted(missing)[:5]), 422)
    return entries


def candidates(item, entries):
    query = " ".join(
        item.get(k) or "" for k in ("stem", "reference", "tags", "rubric", "answer")
    )
    grams = set(re.findall(r"(?=([\u4e00-\u9fff]{2}))", query))

    def rank(code):
        x = entries[code]
        return (
            40 * (code in query)
            + 30 * (x["name"] in query)
            + 10 * (x["chapter"] == item["chapter"])
            + sum(
                3 * (g in x["name"]) + (g in x["definition"]) + (g in x["task"])
                for g in grams
            )
        )

    return {
        code: entries[code]
        for code in sorted(entries, key=rank, reverse=True)[:6]
        if rank(code)
    }


def prepare_intake(db, user, student, b, exam, pinned=None):
    check(
        student["stage"] == "初中" and b.get("type") == "入学" and not b.get("trial"),
        "入学测评仅用于初中学生",
    )
    ctx = dict(
        version=VERSION,
        book=student["book"],
        grade=student["grade"],
        mode=b["intake"],
        prompt=text(b.get("prompt", ""), 1500, False),
    )
    if b["intake"] == "read":
        ctx["binding"], _, _ = bundle(
            db, user, b.get("skill"), pinned, stage=student["stage"]
        )
        if (
            not pinned
            and b.get("expected")
            and b["expected"]
            != [ctx["binding"][k]["version"] for k in ("skill", "knowledge")]
        ):
            fail("资源已经更新，请重新打开诊断后选择", 409)
        paper_files = b.get("paperFiles", [])
        files = b.get("files", [])
        check(
            isinstance(paper_files, list)
            and isinstance(files, list)
            and len(paper_files) < len(files) <= 24
            and files[: len(paper_files)] == paper_files
            and bool(paper_files) != bool(b.get("paper")),
            "请选择一种试卷来源并上传学生作答",
        )
        seen = set()
        for fid in files:
            f, path = asset(db, user, fid, student["id"])
            check(
                f["student"] == student["id"]
                and f["owner"] == user["id"]
                and path.is_file(),
                "请上传当前学生的材料",
            )
            check(f["sha"] not in seen, "材料重复，请移除重复页")
            seen.add(f["sha"])
        ctx.update(title="外部测评卷", paperFiles=len(paper_files), items=[])
        if b.get("paper"):
            p = exam(db, user, int(b["paper"]))
            check(p["student"] == student["id"], "试卷与学生不匹配")
            ctx.update(title=p["data"].get("title") or "入学测评卷", paper=str(p["id"]))
            for i, q in enumerate(p["data"]["items"], 1):
                d = q["data"]
                ctx["items"].append(
                    dict(
                        no=str(i),
                        stem=q["stem"]
                        + ("\n" + d["options"] if d.get("options") else ""),
                        reference=d["answer"],
                        rubric=d.get("rubric") or "",
                        total=q["points"],
                        chapter=q.get("chapter") or "待归类",
                        tags="、".join(q.get("knowledgePoints") or []),
                        figures=list((d.get("images") or {}).values())
                        + ([d["file"]] if d.get("file") else []),
                    )
                )
        return ctx
    check(
        b["intake"] == "report" and not b.get("files") and b.get("confirmed") is True,
        "请先核对试题、原答与评分",
    )
    prev = one(
        db,
        jobs,
        jobs.c.org == user["org"],
        jobs.c.owner == user["id"],
        jobs.c.student == student["id"],
        jobs.c.id == int(b["source"]),
        jobs.c.state == "succeeded",
        jobs.c.feature == "诊断",
    )
    check(prev and prev["data"]["request"].get("intake") == "read", "无效的识别任务")
    prior = prev["result"]
    binding = prev["data"]["context"].get("binding")
    check(binding, "此识别任务没有绑定上传资源，请重新识别")
    ctx["binding"], _, _ = bundle(
        db, user, binding["skill"]["id"], binding, stage=student["stage"]
    )
    items = review(b["items"], prior["items"], bool(prior.get("paper")))
    check(
        any(q["score"] is not None or q["answer"] for q in items), "没有可用的作答证据"
    )
    return dict(
        ctx,
        source=str(prev["id"]),
        title=prior["title"],
        materials=prior["files"],
        items=items,
        paper=prior.get("paper"),
        evidence={q["no"]: q for q in items},
    )


def review(rows, originals, fixed):
    check(isinstance(rows, list) and 0 < len(rows) <= 150, "请检查题目数量")
    if fixed:
        check(len(rows) == len(originals), "系统试卷题号不完整")
    result, used = [], set()
    for i, row in enumerate(rows):
        no = text(str(row.get("no") or ""), 24)
        check(no not in used, "存在重复题号，请核对")
        used.add(no)
        if fixed:
            check(no == originals[i]["no"], "题号与原卷不一致")
            item = {k:v for k,v in originals[i].items() if k not in ("status","needsReview")}
        else:
            item = dict(
                no=no,
                stem=text(row["stem"], 5000),
                chapter=text(row["chapter"], 100),
                reference=text(row.get("reference", ""), 2400, False),
                total=amount(row["total"]),
            )
        check(item["total"], "请为每题补充满分")
        item.update(
            answer=text(row.get("answer", ""), 12000, False),
            reason=text(row.get("reason", ""), 12000, required=False),
            score=amount(row.get("score"), item["total"]),
        )
        if not item["answer"] and (item["score"] == 0 or row.get("reviewed") is True):
            item["answer"] = "空白"
            if item["score"] is None:
                item["score"] = 0
        check(item["score"] is None or item["answer"], "空白题不能得分")
        check(not item["score"] or not unanswered(item["answer"]), "空白题不能得分")
        result.append(item)
    return result


def recognition(ctx, raw):
    data = raw.get("items")
    check(
        isinstance(data, list) and 0 < len(data) <= 150, "未识别到有效题号，请核对照片"
    )
    answers = {}
    for q in data:
        no = text(str(q.get("no") or ""), 24)
        check(no not in answers, "识别题号重复，请核对照片后重试")
        answers[no] = q
    result = []
    for q in ctx["items"] or [dict(no=no) for no in answers]:
        row = answers.get(q["no"], {})
        item = {k: v for k, v in q.items() if k != "figures"}
        if not ctx["items"]:
            item.update(
                stem=text(row.get("stem") or "", 5000, False),
                reference=text(row.get("reference") or "", 2400, False),
                total=amount(row.get("total")),
                chapter=text(row.get("chapter") or "待归类", 100),
            )
        answer = text(row.get("answer") or "", 12000, False)
        item.update(
            answer=answer,
            reason=text(row.get("reason") or "待教师核对",12000),
            score=(
                amount(row.get("score"), item["total"])
                if answer and item["total"]
                else None
            ),
        )
        result.append(item)
    check(
        not ctx["items"] or set(answers).issubset({q["no"] for q in result}),
        "答卷题号超出原卷，请检查试卷是否匹配",
    )
    return dict(
        version=VERSION,
        binding=ctx["binding"],
        items=result,
        title=ctx["title"],
        paper=ctx.get("paper"),
    )


def totals(items):
    def total(key, rows):
        return float(sum(Decimal(str(q[key])) for q in rows))

    known = [q for q in items if q["score"] is not None]
    return dict(
        score=total("score", known),
        checked=total("total", known),
        total=total("total", items),
    )


def prompt(skill, phase, payload):
    docs = skill["docs"]
    steps = parse_json(docs["workflow.json"], "workflow.json")[phase]
    return dict(
        stage=phase,
        skill=skill["text"],
        rules=[docs[f"{n:02}/SKILL.md"] for n in steps],
        **payload,
    )


READ = """返回 {"items":[{"no":"1","answer":"学生原答","reason":"关键步骤、建议分与疑点","score":null}]}。
系统试卷按给定题号逐题返回；外部卷每题另填 stem（含选项）、reference、chapter、total（数字）。数值不带单位分，未识别的作答用空串，分数为 null。"""
ANALYSIS = """返回 {"overview":"整体基础、优势和首课方向","points":[{"id":"候选编号","refs":["题号"],"level":"L0","status":"本次较好或暴露困难或尚不明确","performance":"结合原答","limit":"证据限制","probe":"复核方法"}],"issues":[{"refs":["题号"],"observation":"现象和正确部分","cause":"可能原因与其他解释","action":"如何核实"}]}。
每个知识编号只写一次，id 必须是 refs 的每一个题号所对应的 candidates 内共有的键，禁止使用 relations 中的其他编号。refs 只用本卷真实题号。status 枚举仅限本次较好、暴露困难、尚不明确。证据不足必须 L0。覆盖所有有可靠对应的题目，未匹配不造编号；至少一项问题或迁移核实建议。"""
REPORT = """返回 {"family":"家长版概览，具体优势和下一步","concerns":["按 issues 的原顺序逐项写给家长，每项一句，数量一致"],"plan":[{"title":"阶段名","teach":"教师做法及可跳过内容","goal":"复测标准与回退方案","home":"家庭行动","issues":[1]}]}。每个问题的序号从1开始，所有问题都必须被计划覆盖。至少包括首次课和独立复测两个阶段。"""


def references(row, ctx):
    refs = row.get("refs")
    check(isinstance(refs, list) and refs, "诊断条目缺少题号")
    result = list(dict.fromkeys(str(n) for n in refs))
    check(all(n in ctx["evidence"] for n in result), "诊断引用了不存在的题号")
    return result


def analyze(ctx, raw, matches, entries):
    issues, points, seen = [], [], set()
    check(
        isinstance(raw.get("issues"), list)
        and raw["issues"]
        and isinstance(raw.get("points"), list),
        "诊断缺少问题与知识点分析",
    )
    for x in raw["issues"]:
        issues.append(
            dict(
                refs=references(x, ctx),
                **{k: text(x[k]) for k in ("observation", "cause", "action")},
            )
        )
    for x in raw["points"]:
        refs = references(x, ctx)
        code = x["id"]
        check(code not in seen, f"知识编号重复，每个编号只能写一次：{code}")
        check(code in entries, f"知识编号不在知识库：{code}")
        outside = [n for n in refs if code not in matches[n]]
        check(
            not outside,
            f"知识编号 {code} 不在题号 {'、'.join(outside)} 的候选内",
        )
        seen.add(code)
        check(
            x["level"] in ("L0", "L2", "L3", "L4", "L5")
            and x["status"] in ("本次较好", "暴露困难", "尚不明确"),
            "无效的掌握等级或表现",
        )
        stable = (
            sum(
                not unanswered(ctx["evidence"][n]["answer"]) and ctx["evidence"][n]["answer"] != "未辨认"
                and ctx["evidence"][n]["score"] is not None
                for n in refs
            )
            >= 2
        )
        points.append(
            dict(
                id=code,
                name=entries[code]["name"],
                refs=refs,
                level=x["level"] if stable else "L0",
                status=x["status"],
                **{k: text(x[k]) for k in ("performance", "limit", "probe")},
            )
        )
    return dict(overview=text(raw["overview"], 3500), points=points, issues=issues)


def loss_summary(chapters):
    losses = [
        (round(c["checked"] - c["score"], 2), c["name"])
        for c in chapters
        if c["checked"] > c["score"]
    ]
    return (
        "已核部分主要失分："
        + "，".join(
            f"{name} {loss:g} 分" for loss, name in sorted(losses, reverse=True)[:2]
        )
        + "。"
        if losses
        else ""
    )


def assemble(ctx, analysis, raw):
    issues = analysis["issues"]
    check(
        isinstance(raw.get("concerns"), list) and len(raw["concerns"]) == len(issues),
        "家长版问题与教师版未对齐",
    )
    plan, covered = [], set()
    for step in raw.get("plan", []):
        refs = step["issues"]
        check(
            isinstance(refs, list)
            and refs
            and all(type(i) == int and 1 <= i <= len(issues) for i in refs),
            "教学阶段的问题编号不正确",
        )
        covered.update(refs)
        plan.append(
            dict(
                issues=refs,
                **{k: text(step[k]) for k in ("title", "teach", "goal", "home")},
            )
        )
    check(
        len(plan) >= 2 and len(covered) == len(issues),
        "教学路径未覆盖全部问题或缺少复测",
    )
    chapters = defaultdict(list)
    for q in ctx["items"]:
        chapters[q["chapter"]].append(q)
    breakdown = [dict(name=c, **totals(rows)) for c, rows in chapters.items()]
    return dict(
        intake=VERSION,
        binding=ctx["binding"],
        knowledgeVersion=ctx["binding"]["knowledge"]["version"],
        materials=ctx["materials"],
        title=ctx["title"],
        source=ctx["source"],
        paper=ctx["paper"],
        totals=totals(ctx["items"]),
        chapters=breakdown,
        lossSummary=loss_summary(breakdown),
        family=text(raw["family"], 3500),
        concerns=[text(x) for x in raw["concerns"]],
        plan=plan,
        **analysis,
        evidence=ctx["evidence"],
    )


LEVELS = {
    "L5": "熟练掌握",
    "L4": "基本掌握",
    "L3": "部分掌握",
    "L2": "尚未掌握",
    "L0": "证据不足",
}


def document(doc, r, family):
    from docx.shared import Pt, RGBColor
    from docx.oxml.ns import qn

    for key in ["Normal", "Heading 1", "Heading 2"]:
        style = doc.styles[key]
        style.font.name = "Microsoft YaHei"
        style.element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
        style.font.size = Pt({"Normal": 11, "Heading 1": 16, "Heading 2": 13}[key])
        style.font.color.rgb = RGBColor.from_string(
            "08766D" if key != "Normal" else "20354B"
        )
    p = doc.add_paragraph
    h = doc.add_heading
    p(
        ("家长阅读版" if family else "教师专业版")
        + " · "
        + r["title"]
        + " · 仅依据本次测评"
    )
    h("一、孩子目前的学习情况" if family else "一、学情诊断概览", 1)
    p(r["family"] if family else r["overview"])
    if not family:
        h("二、考试成绩与表现", 1)
    table = doc.add_table(rows=0, cols=5)
    table.style = "Table Grid"

    def row(values):
        for cell, value in zip(table.add_row().cells, values):
            cell.text = str(value)

    row(["章节", "已得分", "已核满分", "待核分值", "已核得分率"])
    for c in r["chapters"] + [dict(name="合计", **r["totals"])]:
        row(
            [
                c["name"],
                f'{c["score"]:g}',
                f'{c["checked"]:g}',
                f'{c["total"]-c["checked"]:g}',
                f'{c["score"]/c["checked"]:.0%}' if c["checked"] else "待核",
            ]
        )
    p("仅统计已核实的作答，待核分不计作零分。")
    if r["totals"]["checked"] > r["totals"]["score"]:
        p(loss_summary(r["chapters"]))
    h(("二" if family else "三") + "、知识点掌握情况", 1)
    p(
        "　".join(
            f'{label} {sum(q["level"]==code for q in r["points"])}'
            for code, label in LEVELS.items()
        )
    )
    p(
        "证据不足中，"
        + "，".join(
            f'{status} {sum(x["level"]=="L0" and x["status"]==status for x in r["points"])} 项'
            for status in ("本次较好", "暴露困难", "尚不明确")
        )
    )
    p("证据不足只说明还需复核。未考到的知识点不作评价。")
    for q in r["points"]:
        h(q["name"] + " · " + LEVELS[q["level"]] + " · " + q["status"], 2)
        p("第" + "、".join(q["refs"]) + "题　" + q["performance"])
        p(q["limit"] + "　复查：" + q["probe"])
    unmatched = [
        n for n in r["evidence"] if not any(n in x["refs"] for x in r["points"])
    ]
    if unmatched:
        p("第" + "、".join(unmatched) + "题未建立可靠知识点对应，保留待核。")
    h(("三" if family else "四") + "、主要问题与可能原因", 1)
    for i, x in enumerate(r["issues"]):
        p(
            "第"
            + "、".join(x["refs"])
            + "题　"
            + (
                r["concerns"][i]
                if family
                else " ".join([x["observation"], x["cause"], x["action"]])
            )
        )
    if not family:
        h("五、典型错题与待核作答", 1)
        for q in r["evidence"].values():
            if q["score"] == q["total"]:
                continue
            h("第" + q["no"] + "题 · " + q["chapter"], 2)
            p(q["stem"])
            p(
                "原答："
                + (q["answer"] or "未辨认")
                + "　参考："
                + (q["reference"] or "待核实")
            )
            p(q["reason"])
        if all(q["score"] == q["total"] for q in r["evidence"].values()):
            p("本次无失分题，建议换题复核。")
    h("四、后续教学与家庭配合" if family else "六、个性化教学建议", 1)
    for x in r["plan"]:
        h(x["title"], 2)
        p(x["teach"])
        p("复查标准：" + x["goal"])
        if family:
            p("家长可以这样做：" + x["home"])
