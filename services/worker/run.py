from services.api.ai import *
import logging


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
    for m in primary[:1] + backup[:1]:
        try:
            reply = gateway.complete(m, content)
            break
        except httpx.HTTPStatusError as e:
            if e.response.status_code not in [429, 502, 503, 504]:
                raise
        except httpx.TimeoutException:
            pass
    else:
        fail("模型超时或限流，可稍后重试", 422)
    counts = reply.get("usage") or {}
    a, c = counts.get("prompt_tokens"), counts.get("completion_tokens")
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


def run_intake(j, channels, content):
    ctx = j["data"]["context"]
    with Session(engine) as db:
        user, _ = context(db, j)
        pin = ctx["binding"]
        _, skill, knowledge = admission.bundle(db, user, pin["skill"]["id"], pin)
    if ctx["mode"] == "read":
        payload = admission.prompt(
            skill,
            "read",
            dict(
                material={k: v for k, v in ctx.items() if k != "binding"},
                output=admission.READ,
            ),
        )
        content[0]["text"] = json.dumps(payload, ensure_ascii=False)
        return dict(
            admission.recognition(ctx, invoke(j, channels, content, "read")),
            files=j["data"]["request"]["files"],
        )
    completed = j["data"].get("completed", {})
    analysis = completed.get("analysis")
    if not analysis:
        entries = admission.library(knowledge)
        matches = {q["no"]: admission.candidates(q, entries) for q in ctx["items"]}
        payload = admission.prompt(
            skill,
            "analysis",
            dict(
                items=ctx["items"],
                book=ctx["book"],
                observations=ctx["prompt"],
                candidates=matches,
                output=admission.ANALYSIS,
            ),
        )
        raw = invoke(j, channels, json.dumps(payload, ensure_ascii=False), "analysis")
        analysis = admission.analyze(ctx, raw, matches, entries)
        with Session(engine) as db, db.begin():
            change(
                db,
                jobs,
                j["id"],
                j["version"] + 1,
                data=dict(j["data"], completed={"analysis": analysis}),
                lease=int(time.time()) + 600,
            )
        j["version"] += 1
    payload = admission.prompt(
        skill,
        "report",
        dict(
            analysis=analysis,
            totals=admission.totals(ctx["items"]),
            output=admission.REPORT,
        ),
    )
    raw = invoke(j, channels, json.dumps(payload, ensure_ascii=False), "report")
    return admission.assemble(ctx, analysis, raw)


def run_once():
    j = claim()
    if not j:
        return False
    jid = j["id"]
    error = "任务处理失败，请检查材料及模型配置"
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
                attachments = [(fid, "原卷" if i < ctx["paperFiles"] else "学生答卷")
                               for i, fid in enumerate(b["files"])]
                for q in ctx["items"]:
                    attachments.extend((fid, "原题图 · 第" + q["no"] + "题") for fid in q["figures"])
            for fid, label in attachments:
                if label:
                    content.append(dict(type="text", text=label))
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
                            content.append(
                                dict(
                                    type="image_url",
                                    image_url={
                                        "url": "data:image/jpeg;base64,"
                                        + base64.b64encode(buf.getvalue()).decode()
                                    },
                                )
                            )
                else:
                    content.append(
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
        if intake and not any(not m["data"]["backup"] for m in channels):
            route_name = "诊断（图片）" if intake == "read" else "诊断"
            fail(f"请在功能模型分配中为「{route_name}」设置并启用主模型", 422)
        if not channels:
            fail("管理员尚未分配具备所需能力的模型", 422)
        if intake:
            try:
                result = run_intake(j, channels, content)
            except (json.JSONDecodeError, KeyError, TypeError, IndexError, AttributeError):
                fail("模型返回的诊断结构不完整，请检查输出 Token 上限或拆分材料后重试", 422)
            with Session(engine) as db, db.begin():
                context(db, j)
                change(db, jobs, jid, j["version"] + 1, state="succeeded", result=result)
            return True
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
            "阅卷": "answers",
            "变式": "items",
            "诊断": "findings",
            "组卷": "counts",
            "识题": "stem",
            "生成答案": "answer",
            "助教": "text",
        }[j["feature"]]
        if not result.get(required):
            fail("模型结果缺少必要字段", 422)
        if j["feature"] in ("阅卷", "变式", "助教", "生成答案"):
            targets = result[required] if required in ("answers", "items") else [result]
            for entry in targets:
                if not isinstance(entry, dict):
                    fail("模型返回结构异常", 422)
                entry.pop("verification", None)
                if "speedCheck" in entry:
                    check = gateway.verify_calculation(entry)
                    entry["verification"] = check
                    key = {
                        "阅卷": "reason",
                        "变式": "analysis",
                        "助教": "text",
                        "生成答案": "analysis",
                    }[j["feature"]]
                    entry[key] = str(entry.get(key, "")) + " · " + check
                    if j["feature"] == "阅卷" and (
                        "差异" in check or check == "未核验"
                    ):
                        entry["score"] = None
        if j["feature"] == "阅卷":
            answers = result["answers"]
            if not isinstance(answers, list):
                fail("题号结构无效", 422)
            items = j["data"]["context"]["items"]
            for a in answers:
                pos = a.get("position")
                if type(pos) != int or not 1 <= pos <= len(items):
                    fail("存在无效题号，需人工核对", 422)
                if (
                    a.get("score") is not None
                    and points(a["score"]) > items[pos - 1]["points"]
                ):
                    fail("评分超过满分", 422)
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
    return True


if __name__ == "__main__":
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
