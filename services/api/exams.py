from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from docx import Document
from docx.shared import Mm, Pt
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from .bank import *
from .review_plan import PREFIX, origins, open_reviews, schedule
from .answer_markers import unanswered

from .documents import write_formula, download as doc_download

router = APIRouter()


def points(value):
    d = Decimal(str(value))
    if not d.is_finite() or d < 0 or d > 1000 or d != d.quantize(Decimal(".01")):
        fail("分数范围或精度错误", 422)
    return float(d)


def resolve(db, u, b):
    items = []
    seen = set()
    for entry in b["items"]:
        q = getq(db, u, entry["id"], True)
        score = points(entry["points"])
        if not score or q["id"] in seen:
            fail("试题重复或分值为零", 422)
        seen.add(q["id"])
        origin = q["data"].get("mistake")
        if origin:
            m = one(
                db, mistakes, allowed_mistakes(u), mistakes.c.id == int(origin), mistakes.c.active == True
            )
            if not m:
                fail()
            scope(db, u, m["student"])
            if str(m["student"]) != b.get("student"):
                fail("变式题只能给原学生使用", 422)
        items.append(
            dict(public(q, "created"), points=score, locked=bool(entry.get("locked")))
        )
    names = filters.names_for(db, u["org"], list(seen))
    for item in items:
        item["knowledgePoints"] = names[int(item["id"])]
    return sorted(items, key=lambda x: ORDER.index(x["kind"]))


@router.get("/drafts")
def drafts_list(ctx=Ctx):
    db, u = ctx
    return [
        public(x)
        for x in rows(db, drafts, drafts.c.owner == u["id"], drafts.c.state == "open")
    ]


@router.post("/drafts")
def draft(b: dict, ctx=Ctx):
    db, u = ctx
    if b.get("student"):
        scope(db, u, b["student"])
    data = dict(
        items=resolve(db, u, b),
        student=b.get("student"),
        title=b.get("title") or "物理练习卷",
        minutes=b.get("minutes", 60),
    )
    if b.get("id"):
        did = int(b["id"])
        if not one(
            db,
            drafts,
            drafts.c.id == did,
            drafts.c.owner == u["id"],
            drafts.c.state == "open",
        ):
            fail()
        change(db, drafts, did, b["version"], data=data)
    else:
        did = add(db, drafts, org=u["org"], owner=u["id"], data=data)
    return public(one(db, drafts, drafts.c.id == did))


@router.post("/drafts/{did}/finalize")
def finalize(did: int, b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    s = scope(db, u, b["studentSubjectId"], True)

    def write():
        d = one(db, drafts, drafts.c.id == did, drafts.c.owner == u["id"], lock=True)
        if not d:
            fail()
        if d["state"] != "open":
            fail("已出卷", 409)
        data = d["data"]
        if data.get("student") and data["student"] != str(s["id"]):
            fail("学生不匹配", 422)
        if not data["items"]:
            fail("请先选题", 422)
        resolved = resolve(db, u, data)
        # Drafts saved before v002 lack the new snapshot fields.
        for item, saved in zip(resolved, data["items"]):
            for key in ("difficulty_name", "difficulty_value", "knowledgePoints"):
                if key not in saved:
                    item.pop(key, None)
        if resolved != data["items"]:
            fail("题库有更新，请刷新草稿", 409)
        mids = origins(data)
        if mids:
            occupied = open_reviews(db, u["org"], [s["id"]], u["id"])
            if mids.intersection(occupied):
                fail("原错题已出卷，尚未归档，请勿重复出卷", 409)
            for m in rows(db, mistakes, mistakes.c.id.in_(mids)):
                if m["data"].get("paused") or not m["due"]:
                    fail("请先恢复已暂停或已掌握的复查计划", 409)
        change(db, drafts, did, b["expectedVersion"], state="final")
        data = dict(
            data, name=s["name"], number=s["number"], date=date.today().isoformat()
        )
        paper_name = b.get("paperName", "")
        if not isinstance(paper_name, str) or any(ord(c) < 32 for c in paper_name):
            fail("请检查试卷名称", 422)
        paper_name = paper_name.strip()
        if mids:
            title = f'{s["name"]} · {paper_name}' if paper_name else data["title"]
            if not title.startswith(PREFIX):
                title = f"{PREFIX} · {title}"
            data.update(reviewPaper=True, title=title)
            if paper_name:
                data["paperName"] = paper_name
        elif paper_name:
            data.update(paperName=paper_name, title=f'{s["name"]} · {paper_name}')
        pid = add(
            db,
            papers,
            org=u["org"],
            owner=u["id"],
            student=s["id"],
            draft=did,
            data=data,
            status="待批改",
        )
        log(db, u, "finalize", pid)
        return dict(
            assignmentId=str(pid), paperVersionId=str(pid), status="pending_grading"
        )

    return once(db, u, request, b, write)


@router.get("/papers")
def my_papers(ctx=Ctx):
    db, u = ctx
    ids = select(assignments.c.student).where(assignments.c.teacher == u["id"])
    return [
        public(x)
        for x in rows(
            db,
            papers,
            papers.c.student.in_(ids),
            papers.c.owner == u["id"],
            papers.c.org == u["org"],
        )
    ]


def exam(db, u, pid, lock=False):
    x = one(
        db,
        papers,
        papers.c.id == pid,
        papers.c.owner == u["id"],
        papers.c.org == u["org"],
        lock=lock,
    )
    if not x:
        fail()
    scope(db, u, x["student"], lock)
    return x


@router.get("/paper-versions/{pid}/exports")
def export(pid: int, teacher: bool = False, pdf: bool = False, ctx=Ctx):
    db, u = ctx
    x = exam(db, u, pid)
    d = x["data"]
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = section.top_margin = (
        section.bottom_margin
    ) = Mm(20)
    style = doc.styles["Normal"]
    style.font.name = "Times New Roman"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer = section.footer.paragraphs[0]
    footer.alignment = 1
    footer._p.append(field)
    doc.add_heading(d["title"] + (" · 教师卷" if teacher else ""), 0).alignment = 1
    total = sum(Decimal(str(q["points"])) for q in d["items"])
    doc.add_paragraph(
        f'姓名 {d["name"]}　日期 {d["date"]}　{d["minutes"]} 分钟　满分 {total:g} 分　№ {pid}'
    ).alignment = 1
    last = ""
    for i, q in enumerate(d["items"], 1):
        if last != q["kind"]:
            last = q["kind"]
            doc.add_heading(last, 2)
        info = q["data"]
        p = doc.add_paragraph(f'{i}. （{q["points"]:g} 分）')

        def rich(paragraph, text):
            for part in re.split(r"(【题图[0-9]+】)", text):
                key = part[3:-1]
                if part.startswith("【题图") and key in info.get("images", {}):
                    _, path = asset(db, u, info["images"][key])
                    with Image.open(path) as img:
                        width = min(134, img.width * 0.22, 135 * img.width / img.height)
                    paragraph.add_run().add_picture(str(path), width=Mm(width))
                else:
                    write_formula(paragraph, part)

        rich(p, q["stem"])
        if info.get("file"):
            f, path = asset(db, u, info["file"])
            if f["mime"].startswith("image"):
                doc.add_picture(str(path), width=Mm(85))
        if info.get("options"):
            rich(doc.add_paragraph(), info["options"])
        if teacher:
            if not info.get("verified"):
                fail("未核验答案", 422)
            write_formula(
                doc.add_paragraph(),
                "答案："
                + str(info["answer"])
                + "\n解析："
                + str(info.get("analysis", ""))
                + "\n采分点："
                + str(info.get("rubric", "")),
            )
        elif last in ("实验题", "应用题", "计算题", "作图题", "简答题", "综合题"):
            doc.add_paragraph("\n\n\n")
    log(db, u, "export", pid)
    return doc_download(
        doc, f"paper-{pid}-" + ("teacher" if teacher else "student"), pdf
    )


@router.get("/reports/{rid}/exports")
def report_export(rid: int, pdf: bool = False, family: bool = False, ctx=Ctx):
    db, u = ctx
    r = one(
        db,
        reports,
        reports.c.id == rid,
        reports.c.org == u["org"],
        reports.c.job.in_(select(jobs.c.id).where(jobs.c.owner == u["id"])),
    )
    if not r:
        fail()
    s = scope(db, u, r["student"])
    doc = Document()
    doc.add_heading(s["name"] + " · 学情诊断", 0)
    if r["data"].get("intake"):
        from .admission import document
        document(doc, r["data"], family)
        log(db, u, "export_report", rid)
        return doc_download(doc, ("family-" if family else "teacher-") + str(rid), pdf)
    doc.add_paragraph(str(r["data"].get("text", "")))
    for x in r["data"]["findings"]:
        doc.add_heading(str(x.get("observation", "待观察")), 2)
        doc.add_paragraph(str(x.get("action", "")))
        doc.add_paragraph("依据：" + "、".join(x["evidence"]))
    log(db, u, "export_report", rid)
    return doc_download(doc, "report-" + str(rid), pdf)


def sync_reviews(db, sid):
    # Replay the latest revision of each attempt chronologically, including corrections.
    all_papers = rows(db, papers, papers.c.student == sid, papers.c.status == "已归档")
    events = {}
    for p in sorted(all_papers, key=lambda x: (x["review"]["date"], x["id"])):
        groups = {}
        when = p["review"]["date"]
        for i, (q, a) in enumerate(zip(p["data"]["items"], p["review"]["answers"])):
            origin = q["data"].get("mistake")
            wrong = a["score"] < q["points"]
            if origin:
                groups.setdefault(int(origin), []).append(
                    dict(
                        position=i + 1,
                        wrong=wrong,
                        reason=a.get("retestErrorReason", ""),
                        score=a["score"],
                    )
                )
            else:
                default_include = not p["data"].get("reviewPaper")
                wrong = wrong and a.get("includeMistake", default_include) is True
                key = f'{p["id"]}:{i}'
                old = one(
                    db, mistakes, mistakes.c.student == sid, mistakes.c.origin == key
                )
                data = dict(question=q, date=when, answer=a)
                if old:
                    change(
                        db,
                        mistakes,
                        old["id"],
                        active=wrong,
                        data=dict(old["data"], **data),
                    )
                elif wrong:
                    add(
                        db,
                        mistakes,
                        org=p["org"],
                        student=sid,
                        origin=key,
                        active=True,
                        data=data,
                    )
        for mid, group in groups.items():
            events.setdefault(mid, []).append(
                dict(
                    date=when,
                    paper=str(p["id"]),
                    items=group,
                    correct=all(not a["wrong"] for a in group),
                )
            )
    for m in rows(db, mistakes, mistakes.c.student == sid, mistakes.c.active == True):
        history = events.get(m["id"], [])
        plan = schedule(m, history)
        if any(m[k] != v for k, v in plan.items()):
            change(db, mistakes, m["id"], **plan)


@router.post("/reviews/papers/{pid}/withdraw")
def withdraw_review(pid: int, b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    paper = exam(db, u, pid, True)

    def write():
        if paper["status"] != "待批改" or not origins(paper["data"]) or paper["review"]:
            fail("只能撤销尚未批改的复查卷", 409)
        change(db, papers, pid, b["version"], status="已撤销")
        log(db, u, "withdraw-review", pid)
        return {"status": "已撤销"}

    return once(db, u, request, b, write)


@router.post("/attempts/{pid}/{action}")
def grade(pid: int, action: str, b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    x = exam(db, u, pid, True)
    sid = x["student"]

    def write():
        if x["status"] == "已撤销":
            fail("复查卷已撤销", 409)
        if x["status"] == "批改中":
            fail("自动批改中，请等待完成或取消任务", 409)
        if action not in ["confirm", "correct", "save"]:
            fail()
        if (x["status"] == "已归档") != (action == "correct"):
            fail("请刷新考试记录", 409)
        items = x["data"]["items"]
        if len(items) != len(b["answers"]):
            fail("题号不完整", 422)
        when = date.fromisoformat(b["date"])
        if when > date.today():
            fail("作答日期不能在未来", 422)
        if action == "correct":
            fields(b, "reason")
        for fid in b.get("files", []):
            asset(db, u, fid, sid)
        review = dict(b)
        review.pop("gradingError",None)
        review.pop("gradingJob",None)
        if action == "save":
            change(db, papers, pid, b["version"], review=review, status="待复核")
            return {"saved": True}
        total = Decimal(0)
        db.execute(focus.delete().where(focus.c.paper == pid))
        for i, (a, q) in enumerate(zip(b["answers"], items)):
            if a.get("score") in [None, ""] or not a.get("confirmed"):
                fail(f"请复核第 {i+1} 题", 422)
            value = points(a["score"])
            if value and ((str(a.get("answer") or "").strip() and unanswered(a["answer"])) or
                          (a.get("status") and not str(a.get("answer") or "").strip())):
                fail(f"第 {i+1} 题未作答不能得分，请核对", 422)
            if value > q["points"]:
                fail("超过满分", 422)
            a["score"] = value
            total += Decimal(str(value))
            if a.get("focusSelected"):
                add(
                    db,
                    focus,
                    org=u["org"],
                    student=sid,
                    paper=pid,
                    position=i,
                    data=dict(q, earned=value),
                )
        change(
            db, papers, pid, b["version"], status="已归档", score=total, review=review
        )
        add(db, edits, org=u["org"], owner=u["id"], paper=pid, data=review)
        sync_reviews(db, sid)
        log(db, u, action, pid)
        return {"score": str(total)}

    return once(db, u, request, b, write)


@router.post("/profiles/{sid}/mistakes")
def manual(sid: int, b: dict, ctx=Ctx):
    db, u = ctx
    scope(db, u, sid, True)
    if b.get("file"):
        asset(db, u, b["file"], sid)
    fields(b, "stem", "date")
    when = date.fromisoformat(b["date"])
    q = dict(stem=b["stem"], kind=b.get("kind", "应用题"), data=b,
             grade=b.get("grade"), book=b.get("book"), chapter=b.get("chapter"),
             knowledgePoints=filters.point_names(b.get("knowledgePoints")))
    mid = add(
        db,
        mistakes,
        org=u["org"],
        student=sid,
        origin=secrets.token_hex(16),
        data=dict(question=q, date=when.isoformat(), history=[], stage=0, scheduleStart=when.isoformat()),
        active=True,
        status="待复测",
        due=(when + timedelta(days=1)).isoformat(),
        streak=0,
    )
    return {"id": str(mid)}


@router.get("/reviews/due")
def due(ctx=Ctx):
    db, u = ctx
    ids = (
        select(assignments.c.student)
        .join(students, students.c.id == assignments.c.student)
        .where(assignments.c.teacher == u["id"], students.c.status == "在读")
    )
    occupied = open_reviews(db, u["org"], ids, u["id"])
    return [
        public(m)
        for m in rows(
            db,
            mistakes,
            mistakes.c.student.in_(ids),
            allowed_mistakes(u),
            mistakes.c.active == True,
            mistakes.c.due <= date.today().isoformat(),
            mistakes.c.id.not_in(occupied.keys()),
            mistakes.c.data["paused"].as_boolean().is_not(True),
        )
    ]


@router.post("/reviews/{mid}/snooze")
def snooze(mid: int, b: dict, request: Request, ctx=Ctx):
    return adjust_reviews(dict(ids=[str(mid)], action="delay", due=b.get("due")), request, ctx)


@router.post("/reviews/adjust")
def adjust_reviews(b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    if not isinstance(b.get("ids"), list) or any(not str(x).isdecimal() for x in b["ids"]):
        fail("请检查原题编号", 422)
    ids = {int(x) for x in b["ids"]}
    if not ids:
        fail("请选择原题", 422)
    selected = rows(db, mistakes, mistakes.c.id.in_(ids), allowed_mistakes(u),
                    mistakes.c.active == True, mistakes.c.org == u["org"])
    if len(selected) != len(ids) or len({m["student"] for m in selected}) != 1:
        fail()
    sid = selected[0]["student"]
    scope(db, u, sid, True)
    return once(db, u, request, b, lambda: apply_adjustment(db, u, sid, b, selected))


def apply_adjustment(db, u, sid, b, selected):
    ids = {m["id"] for m in selected}
    versions = b.get("versions", {})
    if not isinstance(versions, dict):
        fail("请检查复查记录版本", 422)
    if ids.intersection(open_reviews(db, u["org"], [sid], u["id"])):
        fail("试卷尚未归档，不能调整复查计划", 409)
    today = date.today()
    for m in selected:
        data = dict(m["data"])
        due, streak = m["due"], m["streak"]
        action = b.get("action")
        if action == "pause" and due and not data.get("paused"):
            data["paused"] = True
        elif action == "resume" and (data.get("paused") or not due):
            data.pop("paused", None)
            if due:
                due = max(due, today.isoformat())
            else:
                data["stage"] = streak = 0
                due = (today + timedelta(days=1)).isoformat()
        elif action == "delay" and due and not data.get("paused"):
            try:
                new_day = date.fromisoformat(b["due"])
            except (ValueError, TypeError, KeyError):
                fail("请选择复查日期", 422)
            if new_day <= today or new_day.isoformat() <= due:
                fail("延后日期须晚于今天和原复查日期", 422)
            due = new_day.isoformat()
        else:
            fail("复查状态已改变，请刷新后重试", 409)
        if action != "pause":
            adjustments = dict(data.get("adjustments", {}))
            at = str(len(data.get("history", [])))
            adjustments[at] = dict(due=due, restart=not m["due"] or adjustments.get(at, {}).get("restart", False))
            data["adjustments"] = adjustments
        version = versions.get(str(m["id"]), m["version"])
        if not str(version).isdecimal():
            fail("请检查复查记录版本", 422)
        change(db, mistakes, m["id"], version, due=due, streak=streak, data=data)
        log(db, u, "review-" + action, m["id"])
    return {}


@router.post("/compose")
def compose(b: dict, ctx=Ctx):
    db, u = ctx
    conditions = [visible(u), questions.c.state == "published"]
    filters.extend_range(conditions, u["org"], b)
    point_ids = filters.selected_ids(b)
    point_coverage = Counter()
    if b.get("book"):
        conditions.append(questions.c.book.in_(BOOK_ALIASES.get(b["book"], (b["book"],))))
    for name in ["grade", "level"]:
        if b.get(name):
            conditions.append(questions.c[name] == b[name])
    if b.get("chapters"):
        conditions.append(questions.c.chapter.in_(b["chapters"]))

    if b.get("scope"):
        conditions.append(questions.c.public == (b["scope"] == "公共"))
    excluded = set()
    if b.get("avoid"):
        sid = scope(db, u, b["avoid"])["id"]
        for paper in rows(
            db, papers, papers.c.student == sid, papers.c.owner == u["id"]
        )[:5]:
            excluded.update(str(q["id"]) for q in paper["data"]["items"])
    requested = sum(int(b["counts"].get(k, 0)) for k in ORDER)
    targets = {"简单": round(requested * 0.3), "困难": round(requested * 0.2)}
    targets["中等"] = requested - sum(targets.values())
    selected_levels = Counter()
    coverage = Counter()
    stems = set()
    items = []
    missing = {}
    locked = b.get("locked", [])
    if point_ids and locked:
        point_coverage.update(db.scalars(
            select(question_points.c.point).where(
                question_points.c.org == u["org"],
                question_points.c.question.in_([int(x["id"]) for x in locked]),
                question_points.c.point.in_(point_ids),
            )
        ))
    for x in locked:
        q = getq(db, u, x["id"], True)
        if not int(b["counts"].get(q["kind"], 0)) or str(q["id"]) in excluded:
            fail("锁题条件冲突，请检查范围", 422)
        selected_levels[q["level"]] += 1
        coverage[q["chapter"]] += 1
        stems.add(q["stem"].strip())
    for kind in ORDER:
        count = int(b["counts"].get(kind, 0))
        if not 0 <= count <= 100:
            fail("题数超限", 422)
        if not count:
            continue
        selected = [
            dict(x)
            for x in b.get("locked", [])
            if getq(db, u, x["id"], True)["kind"] == kind
        ]
        if len(selected) > count:
            fail("锁定题超过指定数量", 422)
        for x in selected:
            if not one(db, questions, *conditions, questions.c.id == int(x["id"])):
                fail("锁定题超出范围", 422)
        query = (
            select(questions)
            .where(
                *conditions,
                questions.c.kind == kind,
                questions.c.id.not_in([int(x["id"]) for x in selected]),
            )
            .order_by(questions.c.id.desc())
        )
        candidates = {}
        slim = query.with_only_columns(
            questions.c.id,
            questions.c.chapter,
            questions.c.level,
            questions.c.stem,
            questions.c.data["mistake"].as_string().label("origin"),
        )
        if point_ids:
            slim = slim.join(
                question_points, question_points.c.question == questions.c.id
            ).where(question_points.c.point.in_(point_ids)).add_columns(question_points.c.point)
        for q in db.execute(slim).mappings():
            stem = q["stem"].strip()
            if q["origin"] or str(q["id"]) in excluded or stem in stems:
                continue
            bucket = candidates.setdefault((q["chapter"], q["level"], q.get("point")), {})
            if len(bucket) < count:
                bucket.setdefault(stem, q["id"])
        while len(selected) < count:
            keys = [k for k, group in candidates.items() if group]
            if not keys:
                break
            chapter, level, point = min(
                keys,
                key=lambda k: (
                    point_coverage[k[2]],
                    coverage[k[0]],
                    selected_levels[k[1]] - targets.get(k[1], 0),
                ),
            )
            stem, qid = candidates[(chapter, level, point)].popitem()
            if stem in stems:
                continue
            stems.add(stem)
            point_coverage[point] += 1
            selected_levels[level] += 1
            coverage[chapter] += 1
            selected.append(dict(id=str(qid), points=b["points"][kind]))
        if len(selected) < count:
            missing[kind] = count - len(selected)
        items += selected
    return dict(
        items=resolve(db, u, dict(items=items)),
        missing=missing,
        distribution=selected_levels,
    )


@router.post("/profiles/{sid}/variant-drafts")
def variants(sid: int, b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    s = scope(db, u, sid)

    def write():
        items = []
        generated = None
        used = set()
        if b.get("job"):
            if not re.fullmatch("[0-9]{1,18}", str(b["job"])):
                fail("生成任务编号无效", 422)
            j = one(
                db,
                jobs,
                jobs.c.id == int(b["job"]),
                jobs.c.org == u["org"],
                jobs.c.owner == u["id"],
                jobs.c.student == sid,
                jobs.c.feature == "变式",
                jobs.c.state == "succeeded",
            )
            if not j or not j["data"]["context"].get("authoring"):
                fail()
            generated = j["result"]["items"]
        for row in b["items"]:
            if generated is not None:
                index = row.get("candidate")
                if (
                    type(index) is not int
                    or not 0 <= index < len(generated)
                    or index in used
                    or generated[index]["mistake"] != str(row["mistake"])
                ):
                    fail("请核对变式题来源", 422)
                used.add(index)
                original = generated[index]
                if original.get("images"):
                    if "【题图1】" not in row.get("stem",""):
                        fail("请保留生成的题图位置",422)
                    row=dict(row,images=original["images"])
                row = dict(
                    row,
                    knowledgePoints=original["knowledgePoints"],
                    method=original["method"],
                )
            m = one(
                db,
                mistakes,
                allowed_mistakes(u),
                mistakes.c.student == sid,
                mistakes.c.id == int(row["mistake"]),
                mistakes.c.active == True,
            )
            if not m:
                fail()
            v = clean_question(
                db, u, dict(row, grade=s["grade"], book=s["book"], verified=True)
            )
            v["data"]["mistake"] = str(m["id"])
            if generated is not None:
                v["data"]["authoring"] = dict(
                    job=str(j["id"]),
                    candidate=index,
                    knowledge=j["result"]["knowledge"],
                    mode=original["mode"],
                    pointIds=original["pointIds"],
                    ability=original["ability"],
                    design=original["design"],
                    **{k:original[k] for k in ("structure","rubric","vector","difficultyReason","figure") if k in original},
                )
            items.append(dict(id=saveq(db, u, v), points=row["points"]))
        result = draft(dict(items=items, student=str(sid), title="错题复查 · 变式复测卷"), ctx)
        return {"id": result["id"]}

    return once(db, u, request, b, write)


@router.post("/profiles/{sid}/attempts")
def external(sid: int, b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    s = scope(db, u, sid, True)

    def write():
        fields(b, "title", "paperFile")
        for fid in (b["paperFile"], b.get("keyFile")):
            if fid:
                asset(db, u, fid, sid)
        if not b.get("items") or not b.get("verified"):
            fail("请逐题确认评分标准", 422)
        items = []
        for i, row in enumerate(b["items"]):
            q = fields(row, "stem", "answer", "kind")
            score = points(row["points"])
            if not score:
                fail("分值不能为零", 422)
            items.append(
                dict(
                    id="external-" + str(i),
                    stem=q["stem"],
                    kind=q["kind"],
                    points=score,
                    data=dict(
                        verified=True,
                        answer=q["answer"],
                        rubric=row.get("rubric", ""),
                        analysis=row.get("analysis", ""),
                    ),
                )
            )
        data = dict(
            items=items,
            external=True,
            paperFile=b["paperFile"],
            keyFile=b.get("keyFile"),
            name=s["name"],
            number=s["number"],
            minutes=b.get("minutes", 60),
            date=date.today().isoformat(),
            title=b["title"],
        )
        did = add(db, drafts, org=u["org"], owner=u["id"], state="final", data=data)
        pid = add(
            db,
            papers,
            org=u["org"],
            owner=u["id"],
            student=sid,
            draft=did,
            data=data,
            status="待批改",
        )
        return {"id": str(pid)}

    return once(db, u, request, b, write)


@router.get("/attempts/{pid}/revisions")
def revisions(pid: int, ctx=Ctx):
    db, u = ctx
    exam(db, u, pid)
    return [public(e) for e in rows(db, edits, edits.c.paper == pid)]


@router.post("/profiles/{sid}/baseline/{rid}")
def baseline(sid: int, rid: int, ctx=Ctx):
    db, u = ctx
    scope(db, u, sid, True)
    r = one(
        db,
        reports,
        reports.c.student == sid,
        reports.c.id == rid,
        reports.c.job.in_(select(jobs.c.id).where(jobs.c.owner == u["id"])),
    )
    if not r:
        fail()
    if one(db, jobs, jobs.c.id == r["job"])["data"]["request"].get("type") != "入学":
        fail("仅入学诊断可设为基线", 422)
    db.execute(reports.update().where(reports.c.student == sid).values(baseline=False))
    change(db, reports, rid, baseline=True)
    log(db, u, "set_baseline", rid)
    return {}
