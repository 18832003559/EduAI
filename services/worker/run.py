from services.api.ai import *
from services.api import science
import logging
import sys


def task_tag(j):
    if j["feature"] == "阅卷":
        return "[AI阅卷]"
    if j["feature"] == "诊断":
        mode = j["data"].get("request", {}).get("intake")
        if mode == "read":
            return "[学情诊断识别]"
        if mode:
            return "[学情诊断报告]"
    return ""


def channel_names(channels):
    return (
        "、".join(
            m["name"] + ("(备用)" if m["data"].get("backup") else "")
            for m in channels
        )
        or "无"
    )


def claim():
    with Session(engine) as db, db.begin():
        q = (
            select(jobs)
            .where(
                or_(
                    jobs.c.state == "queued",
                    (jobs.c.state == "running") & (jobs.c.lease < int(time.time())),
                )
            )
            .order_by(jobs.c.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        row = db.execute(q).mappings().first()
        if not row:
            return None
        change(
            db,
            jobs,
            row["id"],
            row["version"],
            state="running",
            lease=int(time.time()) + 600,
        )
        return dict(row)


def context(db, j):
    u = one(
        db,
        users,
        users.c.id == j["owner"],
        users.c.org == j["org"],
        users.c.status == "active",
    )
    if not u:
        fail()
    b = j["data"]["request"]
    if j["data"].get("grading"):
        science.package(db, u, j["data"]["grading"])
    pin=j["data"]["context"].get("binding")
    if prepare(db, u, b, pinned=pin) != j["data"]["context"]:
        fail("材料或版本有变化，请重新提交", 409)
    return u, b


def invoke(j, channels, content, step):
    jid = j["id"]
    with Session(engine) as db:
        live = one(db, jobs, jobs.c.id == jid)
        if live["state"] != "running" or live["version"] != j["version"] + 1:
            fail("任务已取消", 409)
        u, b = context(db, j)
        channels = [
            m
            for m in channels
            if one(
                db,
                models,
                models.c.id == m["id"],
                models.c.version == m["version"],
                models.c.enabled == True,
            )
        ]
    primary = [m for m in channels if not m["data"]["backup"]]
    backup = [m for m in channels if m["data"]["backup"]]
    if not primary:
        fail("没有可用主模型", 422)
    tag = task_tag(j)
    started = time.time()
    for m in primary[:1] + backup[:1]:
        try:
            if tag and (m["name"].lower() in ("deepseek-v4-pro", "deepseek-v4-flash") or
                        (m["name"].lower()=="deepseek-flash" and step.startswith(("score-","rubric-")))):
                m = dict(m, assessmentFast=True)
            if tag and step.startswith("read-") and m["name"].lower() == "glm-4.6v":
                m = dict(m, assessmentFast=True)
            reply = gateway.complete(m, content)
            break
        except httpx.HTTPStatusError as e:
            if tag and e.response.status_code in [429, 502, 503, 504]:
                logging.warning(
                    "%s job=%s 模型失败 step=%s 模型=%s HTTP %s",
                    tag,
                    jid,
                    step,
                    m["name"],
                    e.response.status_code,
                )
            if e.response.status_code not in [429, 502, 503, 504]:
                raise
        except httpx.TimeoutException:
            if tag:
                logging.warning(
                    "%s job=%s 模型超时 step=%s 模型=%s",
                    tag,
                    jid,
                    step,
                    m["name"],
                )
    else:
        fail("模型超时或限流，可稍后重试", 422)
    counts = reply.get("usage") or {}
    a, c = counts.get("prompt_tokens"), counts.get("completion_tokens")
    if tag:
        finish = (reply.get("choices") or [{}])[0].get("finish_reason")
        content_text = (
            ((reply.get("choices") or [{}])[0].get("message") or {}).get("content")
            or ""
        )
        logging.info(
            "%s job=%s 模型返回 step=%s 模型=%s 用时=%.1fs tokens=%s/%s finish=%s 内容=%d字",
            tag,
            jid,
            step,
            m["name"],
            time.time() - started,
            a,
            c,
            finish,
            len(content_text),
        )
    prices = m["data"]
    cost = None
    if (
        a is not None
        and c is not None
        and "inputPrice" in prices
        and "outputPrice" in prices
    ):
        cost = (
            a * Decimal(prices["inputPrice"]) + c * Decimal(prices["outputPrice"])
        ) / 1000000
    with Session(engine) as db, db.begin():
        receipt = reply.get("id") or f'{jid}-{j["version"]}-{step}'
        if not one(db, usage, usage.c.model == m["id"], usage.c.receipt == receipt):
            add(
                db,
                usage,
                org=u["org"],
                owner=u["id"],
                job=jid,
                model=m["id"],
                receipt=receipt,
                input=a,
                output=c,
                cost=cost,
                feature=j["feature"],
            )
    if (j["feature"] == "阅卷" or (j["feature"]=="诊断" and j["data"]["request"].get("intake"))) and reply[
        "choices"
    ][0].get("finish_reason") == "length":
        raise ValueError("truncated")
    result = json.loads(
        re.sub(
            r"^```(?:json)?\s*|\s*```$",
            "",
            reply["choices"][0]["message"]["content"].strip(),
        )
    )
    if not isinstance(result, dict):
        fail("模型响应格式不正确", 422)
    return result


def checkpoint(j, key, value):
    completed = dict(j["data"].get("completed", {}))
    completed[key] = value
    data = dict(j["data"], completed=completed)
    with Session(engine) as db, db.begin():
        change(
            db, jobs, j["id"], j["version"] + 1, data=data, lease=int(time.time()) + 600
        )
    j["version"] += 1
    j["data"] = data
    return value


def checked_call(j, channels, payload, key, media=None, retry=True):
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    content = [dict(type="text", text=text), *media] if media else text
    attempts = 2 if retry else 1
    for attempt in range(attempts):
        try:
            return invoke(j, channels, content, key + "-" + str(attempt))
        except ValueError:
            if isinstance(content, str):
                content = json.dumps(dict(payload, retryHint="上次输出不完整，请只返回紧凑 JSON，保留所有必填字段，各项只写一句话。"), ensure_ascii=False)
            if attempt + 1 == attempts:
                fail(
                    f"{key} 输出截断或 JSON 不完整，已保留完成进度，请提高输出上限后重试",
                    422,
                )


def run_marking(j, visual, language, sheets, originals, skill=None):
    from . import marking

    ctx = j["data"]["context"]
    req = j["data"]["request"]
    jid = j["id"]
    tag = task_tag(j)

    def call(stage, start, payload, media):
        size = len(payload.get("layout", payload.get("items", [])))
        key = (
            f"{stage}-{start}-{size}"
            if stage in ("read", "score")
            else f"{stage}-{start}"
        )
        completed = j["data"].get("completed", {})
        saved = completed.get(key)
        if saved is None and stage == "read":
            saved = completed.get(f"{stage}-{start}")
        if saved is not None:
            count = len(saved.get("items", [])) if isinstance(saved, dict) else len(saved)
            logging.info(
                "%s job=%s 进度命中 key=%s（%d 项），跳过模型调用",
                tag,
                jid,
                key,
                count,
            )
            return saved
        label = {"read": "读图转录", "score": "评分", "rubric": "制定评分细则", "paper": "读取原卷"}.get(
            stage, stage
        )
        models_for = visual if stage in ("paper", "read") else language
        names = "、".join(m["name"] for m in models_for) or "无"
        allowed = [
            q["no"] for q in payload.get("layout", payload.get("items", []))
        ]
        scope = f"{allowed[0]}-{allowed[-1]}" if allowed else "-"
        logging.info(
            "%s job=%s %s开始 key=%s 题号=%s 共%d题 模型=%s 同参数重试=%s",
            tag,
            jid,
            label,
            key,
            scope,
            len(allowed),
            names,
            "是" if stage not in ("read", "score","rubric") else "否",
        )
        started = time.time()
        try:
            result = checked_call(
                j,
                visual if stage in ("paper", "read") else language,
                payload,
                key,
                media,
                retry=stage not in ("read", "score","rubric"),
            )
        except HTTPException as exc:
            logging.warning(
                "%s job=%s %s失败 key=%s 用时=%.1fs：%s",
                tag,
                jid,
                label,
                key,
                time.time() - started,
                exc.detail,
            )
            raise
        logging.info(
            "%s job=%s %s返回 key=%s 用时=%.1fs",
            tag,
            jid,
            label,
            key,
            time.time() - started,
        )
        allowed = [q["no"] for q in payload.get("layout", payload.get("items", []))]
        if stage in ("read", "score","rubric"):
            kept = marking.indexed(
                result,
                allowed or None,
                "unclear" if stage == "read" else "drop",
            )
            result = dict(result, items=list(kept.values()))
        else:
            marking.indexed(result, allowed or None, "raise")
        # Parallel page checkpoints are written by the coordinator after joining.
        if stage == "read" and not key.startswith("read-page"):
            checkpoint(j, key, result)
        return result

    grading = j["data"].get("grading")
    if skill:
        questions = [
            {k: v for k, v in q.items() if k != "figures"} for q in ctx["items"]
        ]
        if not questions:
            raw = call(
                "paper",
                0,
                dict(
                    stage="paper",
                    output='只读取原卷题目，返回 {"items":[{"no":"1","stem":"含选项和图中条件","reference":"参考答案","chapter":"章节","total":3}]}，缺失分值用 null。' + ("每题另附 kind（题型）及 subject（数学、物理、化学、生物），无法判断时留空。" if grading else ""),
                ),
                originals,
            )
            questions = [dict(q) for q in raw["items"]]
            admission.check(0 < len(questions) <= 150, "外部试卷题号异常")
            for q in questions:
                q["no"] = str(q["no"])
                q["total"] = admission.amount(q.get("total"))
            if "paper-0" not in j["data"].get("completed",{}):
                checkpoint(j,"paper-0",raw)
        instructions = {} if j["data"].get("grading") else admission.prompt(skill, "read", {})
    else:
        questions = [
            dict(
                no=str(q["position"]),
                stem=q["stem"],
                total=q["points"],
                reference=q["answer"],
                rubric=q["rubric"],
            )
            for q in ctx["items"]
        ]
        instructions = {k: ctx[k] for k in ("skill", "knowledge") if k in ctx}
    logging.info(
        "%s job=%s 批卷开始：共%d题，答卷材料=%d份，读图模型=%s，评分模型=%s，评分每8题一批",
        tag,
        jid,
        len(questions),
        len(sheets),
        channel_names(visual),
        channel_names(language),
    )
    scoring_docs = None
    if grading:
        from . import science_grading

        with Session(engine) as db:
            user, _ = context(db, j)
            scoring_docs = science.package(db, user, grading)
            source = exam(db, user, int(req["paper"]))["data"]["items"] if req.get("paper") else []
        science_grading.compile_guides(j, scoring_docs, questions, source, call)
        logging.info("%s job=%s 评分技能 id=%s v%s 细则就绪", tag, jid, grading["id"], grading["version"])
    rows_out = marking.mark(
        questions,
        sheets,
        call,
        instructions,
        ctx.get("prompt", ""),
        req.get("prompt", ""),
        scoring_docs=scoring_docs,
        saved=j["data"].get("completed", {}),
        save=lambda key, value: checkpoint(j, key, value),
        trace=lambda message: logging.info("%s job=%s %s", tag, jid, message),
    )
    logging.info("%s job=%s 批卷结束：返回%d题", tag, jid, len(rows_out))
    if grading:
        for row in rows_out:
            row["science"] = True
            if row.get("status") == "blank" and row.get("score") == 0:
                row["lossReason"] = "未作答"
            row["reason"] = f'{grading["name"]} v{grading["version"]} · ' + row["reason"][:11600]
    if not skill:
        return dict(
            answers=[
                dict(row, position=int(row["no"]), confirmed=False) for row in rows_out
            ]
        )
    raw = dict(
        items=[
            dict(q, **{k: v for k, v in a.items() if k != "no"})
            for q, a in zip(questions, rows_out)
        ]
    )
    result = admission.recognition(ctx, raw)
    for item, row in zip(result["items"], rows_out):
        item.update(status=row["status"], needsReview=row["needsReview"])
    return dict(result, files=req["files"])


def run_intake(j, channels, visual, sheets, originals):
    ctx = j["data"]["context"]
    with Session(engine) as db:
        user, _ = context(db, j)
        pin = ctx["binding"]
        _, skill, knowledge = admission.bundle(db, user, pin["skill"]["id"], pin)
    if ctx["mode"] == "read":
        return run_marking(j, visual, channels, sheets, originals, skill)
    saved = j["data"].get("completed", {})
    if "analysis" in saved and "analysis-0" not in saved and "analysis-0-split" not in saved:
        # A report retry may predate grouped analysis.
        previous = saved["analysis"]
        payload = admission.prompt(
            skill,
            "report",
            dict(
                analysis=previous,
                totals=admission.totals(ctx["items"]),
                output=admission.REPORT,
            ),
        )
        return admission.assemble(
            ctx, previous, checked_call(j, channels, payload, "report")
        )
    entries = admission.library(knowledge)
    groups = {}
    for item in ctx["items"]:
        groups.setdefault(item.get("chapter") or "其他", []).append(item)
    chunks = [g[i : i + 6] for g in groups.values() for i in range(0, len(g), 6)]
    from .marking import parallel_batches

    def analyze(key):
        items = pending[key]
        mid = len(items) // 2
        matches = {q["no"]: admission.candidates(q, entries) for q in items}
        subset = dict(ctx, evidence={q["no"]: q for q in items})

        def request(hint=""):
            return admission.prompt(
                skill,
                "analysis",
                dict(
                    items=items,
                    book=ctx["book"],
                    observations=ctx["prompt"],
                    candidates=matches,
                    output=admission.ANALYSIS
                    + "只分析本批题目，逐项精简，最多提炼三项问题。"
                    + hint,
                ),
            )

        try:
            raw = checked_call(j, channels, request(), key, retry=not mid)
        except HTTPException as exc:
            if not mid or "输出截断或 JSON 不完整" not in str(exc.detail):
                raise
            return None
        try:
            return admission.analyze(subset, raw, matches, entries)
        except HTTPException as exc:
            if not mid:
                raise
            reason = str(exc.detail)
        logging.warning(
            "分析校验未通过 job=%s key=%s：%s，附纠正说明重试一次",
            j["id"],
            key,
            reason,
        )
        hint = (
            f"\n上一次输出未通过校验（{reason}）。请核对 points："
            "id 必须是其 refs 中每个题号的 candidates 共有编号，每个编号只写一次；"
            "不满足的条目不要输出，未匹配的题目不保留编号。"
        )
        try:
            raw = checked_call(j, channels, request(hint), key + "-fix", retry=False)
        except HTTPException as exc:
            if "输出截断或 JSON 不完整" in str(exc.detail):
                return None
            raise
        try:
            return admission.analyze(subset, raw, matches, entries)
        except HTTPException as exc:
            logging.warning(
                "分析校验重试仍未通过 job=%s key=%s：%s，改为拆分重读",
                j["id"],
                key,
                exc.detail,
            )
            return None

    # Keep stable keys for retries and reconstruct the original order after splits.
    queue = [(f"analysis-{i}", items) for i, items in enumerate(chunks)]
    done = dict(saved)
    while True:
        pending = {key: items for key, items in queue
                   if key not in done and not done.get(key + "-split")}
        for key, part in parallel_batches(list(pending), analyze):
            field = key if part is not None else key + "-split"
            done[field] = part if part is not None else True
            checkpoint(j, field, done[field])
        expanded = []
        for key, items in queue:
            if done.get(key + "-split") and len(items) > 1:
                mid = len(items) // 2
                expanded.extend([(key + "a", items[:mid]), (key + "b", items[mid:])])
            else:
                expanded.append((key, items))
        if len(expanded) == len(queue):
            break
        queue = expanded
    analyses = [done[key] for key, items in queue]
    chunks = [items for key, items in queue]
    merged = dict(
        overview="\n".join(x["overview"] for x in analyses), issues=[], points=[]
    )
    by_code = {}
    for part in analyses:
        merged["issues"].extend(part["issues"])
        for point in part["points"]:
            if point["id"] not in by_code:
                by_code[point["id"]] = dict(point)
            else:
                prior = by_code[point["id"]]
                prior["refs"] = list(dict.fromkeys(prior["refs"] + point["refs"]))
                if (
                    prior["level"] != point["level"]
                    or prior["status"] != point["status"]
                ):
                    prior.update(level="L0", status="尚不明确")
                for k in ("performance", "limit", "probe"):
                    if point[k] != prior[k]:
                        prior[k] += "；" + point[k]
    merged["points"] = list(by_code.values())
    if "analysis" not in saved:
        checkpoint(j, "analysis", merged)
    def generate_report(i):
        key = f"report-{i}"
        part = analyses[i]
        payload = admission.prompt(
            skill,
            "report",
            dict(
                analysis=part,
                totals=admission.totals(chunks[i]),
                output=admission.REPORT
                + "仅概述本组知识点，不将局部得分当成全卷成绩。",
            ),
        )
        raw = checked_call(j, channels, payload, key)
        admission.assemble(ctx, part, raw)
        return raw

    reports = [saved.get(f"report-{i}") for i in range(len(analyses))]
    missing = [i for i, report in enumerate(reports) if not report]
    for i, report in parallel_batches(missing, generate_report):
        checkpoint(j, f"report-{i}", report)
        reports[i] = report
    combined = dict(
        family="\n".join(r["family"] for r in reports), concerns=[], plan=[]
    )
    for report in reports:
        offset = len(combined["concerns"])
        combined["concerns"].extend(report["concerns"])
        for step in report["plan"]:
            combined["plan"].append(
                dict(step, issues=[n + offset for n in step["issues"]])
            )
    if len(reports) > 1:
        # Summarize across chapters without resending answers or revealing teacher notes to families.
        summary = admission.prompt(
            skill,
            "report",
            dict(
                modules=[
                    dict(
                        chapter=group[0]["chapter"],
                        overview=part["overview"],
                        family=r["family"],
                    )
                    for group, part, r in zip(chunks, analyses, reports)
                ],
                totals=admission.totals(ctx["items"]),
                output='返回 {"overview":"教师全卷概述","family":"给家长的整体反馈"}。分别归纳全卷优势、优先问题和下一步，各限500字。家长版不引用内部编号与教师批注。',
            ),
        )
        overview = checked_call(j, channels, summary, "summary")
        merged["overview"] = admission.text(overview["overview"], 3500)
        combined["family"] = admission.text(overview["family"], 3500)
    return admission.assemble(ctx, merged, combined)


def run_once():
    j = claim()
    if not j:
        return False
    jid = j["id"]
    error = "任务处理失败，请检查材料及模型配置"
    tag = task_tag(j)
    started = time.time()
    if tag:
        logging.info("%s job=%s 任务开始 feature=%s", tag, jid, j["feature"])
    try:
        with Session(engine) as db:
            u, b = context(db, j)
            content = [
                dict(
                    type="text",
                    text=json.dumps(j["data"]["context"], ensure_ascii=False),
                )
            ]
            intake = j["feature"] == "诊断" and b.get("intake")
            attachments = [(fid, "") for fid in b.get("files", [])]
            if intake == "read":
                ctx = j["data"]["context"]
                attachments = [
                    (fid, "原卷" if i < ctx["paperFiles"] else "学生答卷")
                    for i, fid in enumerate(b["files"])
                ]
            originals = []
            for fid, label in attachments:
                destination = originals if label == "原卷" else content
                f, path = asset(db, u, fid, j["student"])
                if f["mime"] == "application/pdf":
                    import pypdfium2

                    with pypdfium2.PdfDocument(str(path)) as pdf:
                        indices = (
                            [int(b.get("page", 1)) - 1]
                            if j["feature"] == "识题"
                            else range(len(pdf))
                        )
                        if len(indices) > 10:
                            fail("请将 PDF 拆为每份不超过 10 页", 422)
                        for index in indices:
                            page = pdf[index]
                            scale = min(2, 2000 / max(page.get_size()))
                            image = page.render(scale=scale).to_pil()
                            buf = BytesIO()
                            image.convert("RGB").save(buf, format="JPEG")
                            destination.append(
                                dict(
                                    type="image_url",
                                    image_url={
                                        "url": "data:image/jpeg;base64,"
                                        + base64.b64encode(buf.getvalue()).decode()
                                    },
                                )
                            )
                else:
                    destination.append(
                        dict(
                            type="image_url",
                            image_url={
                                "url": "data:image/jpeg;base64,"
                                + base64.b64encode(path.read_bytes()).decode()
                            },
                        )
                    )
            images = len(content) > 1
            route = j["feature"]
            if images and route in MIXED_FEATURES:
                route += "（图片）"
            channels = assigned_channels(
                rows(db, models, models.c.org == u["org"]), route, images
            )
            if intake or j["feature"] == "阅卷":
                configured = rows(db, models, models.c.org == u["org"])
                language = assigned_channels(configured, "诊断")
                if not any("诊断" in m["data"].get("roles", {}) for m in configured):
                    language.sort(key=lambda m: bool(m["data"].get("vision")))
                if not any(not m["data"]["backup"] for m in language):
                    fail("请在功能模型分配中为「诊断」配置评分与分析主模型", 422)
                if (not intake or intake == "read") and not any(
                    not m["data"]["backup"] for m in channels
                ):
                    fail(f"请在功能模型分配中为「{route}」配置主模型（图片任务需视觉模型）", 422)
        if intake or j["feature"] == "阅卷":
            try:
                if intake:
                    result = run_intake(j, language, channels, content[1:], originals)
                else:
                    result = run_marking(j, channels, language, content[1:], [])
            except (
                json.JSONDecodeError,
                KeyError,
                TypeError,
                IndexError,
                AttributeError,
            ):
                fail(
                    "模型返回的题号或结构不完整，请核对材料并重试，已保留完成进度", 422
                )
            with Session(engine) as db, db.begin():
                context(db, j)
                change(
                    db, jobs, jid, j["version"] + 1, state="succeeded", result=result
                )
                if not intake:
                    grading_state(db, j, result["answers"])
            if tag:
                logging.info(
                    "%s job=%s 任务完成，用时=%.1fs", tag, jid, time.time() - started
                )
            return True
        if not channels:
            fail("管理员尚未分配具备所需能力的模型", 422)
        snapshot = j["data"]["context"]
        skill = snapshot.get("skill", {})
        completed = j["data"].get("completed", {}).copy()
        for index, name in enumerate(skill.get("steps", [])):
            if name in completed:
                continue
            prompt = dict(
                snapshot,
                skill={"path": name, "instruction": skill["modules"][name]},
                previous=completed,
                output="返回包含 text 字段的 JSON，给出本步骤结论和材料依据",
            )
            output = invoke(
                j,
                channels,
                [
                    dict(type="text", text=json.dumps(prompt, ensure_ascii=False)),
                    *content[1:],
                ],
                index,
            )
            if (
                not isinstance(output.get("text"), str)
                or not output["text"].strip()
                or len(output["text"]) > 12000
            ):
                fail("步骤结果无效：" + name, 422)
            completed[name] = output["text"]
            with Session(engine) as db, db.begin():
                change(
                    db,
                    jobs,
                    jid,
                    j["version"] + 1,
                    data=dict(j["data"], completed=completed),
                    lease=int(time.time()) + 600,
                )
            j["version"] += 1
        if completed:
            content[0]["text"] = json.dumps(
                dict(snapshot, previous=completed), ensure_ascii=False
            )
        result = invoke(j, channels, content, "final")
        required = {
            "变式": "items",
            "诊断": "findings",
            "组卷": "counts",
            "识题": "stem",
            "生成答案": "answer",
            "助教": "text",
        }[j["feature"]]
        if not result.get(required):
            fail("模型结果缺少必要字段", 422)
        if j["feature"] in ("变式", "助教", "生成答案"):
            targets = result[required] if required in ("answers", "items") else [result]
            for entry in targets:
                if not isinstance(entry, dict):
                    fail("模型返回结构异常", 422)
                entry.pop("verification", None)
                if "speedCheck" in entry:
                    check = gateway.verify_calculation(entry)
                    entry["verification"] = check
                    key = {
                        "变式": "analysis",
                        "助教": "text",
                        "生成答案": "analysis",
                    }[j["feature"]]
                    entry[key] = str(entry.get(key, "")) + " · " + check
        if j["feature"] == "变式":
            sources = j["data"]["context"]["mistakes"]
            stems = set(sources.values())
            for q in result["items"]:
                if str(q.get("mistake")) not in sources or q.get("stem") in stems:
                    fail("变式题重复或未关联原题", 422)
                fields(q, "stem", "answer", "analysis", "kind", "chapter", "level")
                stems.add(q["stem"])
        if j["feature"] == "诊断":
            for item in result["findings"]:
                if not item.get("evidence") or any(
                    k not in j["data"]["context"]["evidence"] for k in item["evidence"]
                ):
                    fail("诊断缺少有效证据", 422)
            for key in ("skill", "knowledge"):
                result[key] = {
                    k: j["data"]["context"][key][k] for k in ("id", "version")
                }
        with Session(engine) as db, db.begin():
            context(db, j)
            change(db, jobs, jid, j["version"] + 1, state="succeeded", result=result)
        if tag:
            logging.info(
                "%s job=%s 任务完成，用时=%.1fs", tag, jid, time.time() - started
            )
        return True
    except HTTPException as e:
        error = e.detail
    except Exception as e:
        logging.warning("task %s failed: %s", jid, type(e).__name__)
    with Session(engine) as db, db.begin():
        if one(
            db,
            jobs,
            jobs.c.id == jid,
            jobs.c.version == j["version"] + 1,
            jobs.c.state == "running",
            lock=True,
        ):
            change(db, jobs, jid, j["version"] + 1, state="failed", error=error)
            if j["feature"]=="阅卷":
                grading_state(db,j,error=error)
    if tag:
        logging.warning(
            "%s job=%s 任务失败，用时=%.1fs：%s",
            tag,
            jid,
            time.time() - started,
            error,
        )
    return True


if __name__ == "__main__":
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
    from threading import Thread
    from services.api.import_images import run_downloads

    Thread(target=run_downloads, daemon=True).start()
    while True:
        try:
            if not run_once():
                time.sleep(1)
        except Exception as e:
            logging.warning("worker: %s", type(e).__name__)
            time.sleep(3)
