from .exams import *
from . import admission
from packages.ai_core import gateway
import httpx
from sqlalchemy.exc import IntegrityError

router = APIRouter()
PROMPTS = {
    "助教": '{"text":"回答"}',
    "诊断": '{"text":"学习情况、优势、薄弱点、建议与局限","findings":[{"observation":"观察","evidence":["输入材料编号"],"action":"建议"}]}',
    "组卷": '{"counts":{"单选题":10,"填空题":3,"实验题":1,"应用题":5},"chapters":["从目录精确选取章节名称"],"knowledgePoints":[],"difficultyMin":null,"difficultyMax":null}，另返回 points（按题型的每题分值对象，未指定用空对象）、scope（公共或私有）、level（简单、中等、困难）、unsupported（无法执行的要求）。未指定字符串用空串。从 books 中选取唯一的 book 教材全名并返回，未指定且无法推断时用默认教材，章节按该教材目录顺序判断。题型仅用单选题、多选题、填空题、实验题、应用题、判断题、计算题、作图题、简答题、综合题，选择题默认单选题。明确要求全册时返回全部章节。counts 仅包含实际要求的题型和数量，禁止照抄示例数量。章节名称不自动当作知识点。按用户要求提取数量、知识点原名和0至1的难度系数上下限。未指定知识点用空数组，未指定系数用null，不从难度名称推算。未指定章节用空数组，不得默认放宽范围。',
    "阅卷": '{"answers":[{"position":1,"score":0,"reason":"步骤与疑点","answer":"学生答案"}]} 按原题号匹配，无把握 score 为 null。',
    "变式": '{"items":[{"mistake":"原错题编号","kind":"单选题/多选题/填空题/实验题/应用题","stem":"题干","options":"选项换行","chapter":"章节","level":"简单/中等/困难","answer":"答案","analysis":"解析","points":5}]}',
    "识题": '{"stem":"题干","options":"选项换行","answer":"答案","analysis":"解析"}',
    "生成答案": '{"answer":"答案","analysis":"解析","rubric":"采分点"}',
}


# Explicit assignments override the channel defaults only for the selected route.
IMAGE_FEATURES = {"识题", "阅卷"}
MIXED_FEATURES = {"诊断", "生成答案"}
ROUTES = {feature: feature in IMAGE_FEATURES for feature in PROMPTS}
ROUTES.update({feature + "（图片）": True for feature in MIXED_FEATURES})


def assigned_channels(channels, route, images=False):
    explicit = any(route in m["data"].get("roles", {}) for m in channels)
    result = []
    for m in channels:
        data = m["data"]
        if not m["enabled"] or ((images or ROUTES[route]) and not data["vision"]):
            continue
        if explicit:
            role = data.get("roles", {}).get(route)
            if role not in ("primary", "backup"):
                continue
            result.append(dict(m, data=dict(data, backup=role == "backup")))
        elif data["features"] == "*" or route.split("（")[0] in data["features"]:
            result.append(m)
    return result


@router.get("/admin/model-assignments")
def assignments(ctx=Ctx):
    db, u = ctx
    admin(u)
    channels = rows(db, models, models.c.org == u["org"])
    routes = []
    for name, vision in ROUTES.items():
        matches = assigned_channels(channels, name)
        routes.append(dict(
            name=name, vision=vision,
            explicit=any(name in m["data"].get("roles", {}) for m in channels),
            primary=next((str(m["id"]) for m in matches if not m["data"]["backup"]), ""),
            backup=next((str(m["id"]) for m in matches if m["data"]["backup"]), ""),
        ))
    return dict(routes=routes,
        versions={str(m["id"]): m["version"] for m in channels},
        options=[dict(id=str(m["id"]), name=m["data"].get("displayName") or m["name"],
                      model=m["name"], vision=m["data"]["vision"])
                 for m in channels if m["enabled"]])


@router.post("/admin/model-assignments")
def save_assignments(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    channels = rows(db, models, models.c.org == u["org"])
    if b.get("versions") != {str(m["id"]): m["version"] for m in channels}:
        fail("模型配置已变化，请刷新后重试", 409)
    changes = b.get("changes")
    if not isinstance(changes, dict) or not changes or not channels:
        fail("请选择模型", 422)
    for name, pair in changes.items():
        if name not in ROUTES or not isinstance(pair, dict):
            fail("无效的功能分配", 422)
        if pair.get("auto") is True:
            continue
        primary, backup = pair.get("primary"), pair.get("backup")
        valid = {str(m["id"]) for m in channels if m["enabled"]
                 and (not ROUTES[name] or m["data"]["vision"])}
        if primary not in valid or (backup and (backup not in valid or backup == primary)):
            fail("请选择可用的主模型和不同的备用模型，图片任务需要视觉能力", 422)
    for m in channels:
        roles = dict(m["data"].get("roles", {}))
        for name, pair in changes.items():
            roles.pop(name, None)
            if pair.get("auto") is not True:
                for role in ("primary", "backup"):
                    if pair.get(role) == str(m["id"]):
                        roles[name] = role
        if roles != m["data"].get("roles", {}):
            change(db, models, m["id"], m["version"], data=dict(m["data"], roles=roles))
    log(db, u, "model_assignments", ",".join(changes))
    return assignments(ctx)


@router.get("/admin/models")
def get_models(ctx=Ctx):
    db, u = ctx
    admin(u)
    return [public(r) for r in rows(db, models, models.c.org == u["org"])]


@router.post("/admin/models")
def model(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    v = model_values(b)
    if b.get("id"):
        mid = int(b["id"])
        old = one(db, models, models.c.id == mid, models.c.org == u["org"])
        if old and old["data"]["url"] != v["data"]["url"] and "key" not in v:
            fail("更换接口地址后请重新输入 API Key", 422)
        if not old:
            fail()
        if old["data"].get("roles"):
            v["data"]["roles"] = old["data"]["roles"]
        change(db, models, mid, b["version"], **v)
    else:
        if "key" not in v:
            fail("需要 API Key", 422)
        mid = add(db, models, org=u["org"], **v)
    log(db, u, "model", mid)
    return {"id": str(mid)}


def model_values(b):
    data = fields(b, "url", "features")
    for key in ("displayName", "provider"):
        data[key] = str(b.get(key) or "").strip()
    for key, default, limit in (("maxTokens", 4096, 131072), ("timeout", 60, 300)):
        value = str(b.get(key, default))
        if not value.isdecimal() or len(value) > 6 or not 1 <= int(value) <= limit:
            fail(f"{key} 应为 1 到 {limit} 的整数", 422)
        data[key] = int(value)
    data["structured"] = bool(b.get("structured"))
    try:
        gateway.check_url(data["url"])
    except ValueError:
        fail("请使用 HTTPS 地址，并将渠道主机名加入 EDUAI_MODEL_HOSTS 后重启服务", 422)
    data.update(vision=bool(b.get("vision")), backup=bool(b.get("backup")))
    for k in ["inputPrice", "outputPrice"]:
        if str(b.get(k, "")).strip():
            v = Decimal(str(b[k]))
            if not v.is_finite() or v < 0 or v > 100000:
                fail("无效单价", 422)
            data[k] = str(v)
    v = dict(name=fields(b, "name")["name"], enabled=bool(b.get("enabled")), data=data)
    if b.get("secret"):
        v["key"] = gateway.cipher().encrypt(b["secret"].encode()).decode()
    return v


@router.post("/admin/models/test")
def probe_draft(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    m = model_values(b)
    if "key" not in m:
        if not b.get("id"):
            fail("需要 API Key", 422)
        old = one(db, models, models.c.id == int(b["id"]), models.c.org == u["org"])
        if not old or old["data"]["url"] != m["data"]["url"]:
            fail("更换接口地址后请重新输入 API Key", 422)
        m["key"] = old["key"]
    return test_channel(db, u, m, b.get("id") or "draft")


@router.get("/admin/usage")
def consumption(ctx=Ctx):
    db, u = ctx
    admin(u)
    return [public(x) for x in rows(db, usage, usage.c.org == u["org"])]


@router.get("/resources")
def resources_list(ctx=Ctx):
    db, u = ctx
    return [
        public(r)
        for r in rows(
            db,
            resources,
            resources.c.org == u["org"],
            or_(resources.c.owner == u["id"], resources.c.public == True),
        )
    ]


@router.post("/resources/package")
def unpack(file: UploadFile, diagnostic: bool = False, ctx=Ctx):
    try:
        docs = gateway.parse_package(raw(file), allow_wrapper=diagnostic)
        return admission.normalize_package(docs) if diagnostic else docs
    except ValueError as error:
        fail(str(error), 422)


@router.post("/resources")
def save_resource(b: dict, ctx=Ctx):
    db, u = ctx
    v = fields(b, "name", "kind", "stage")
    if b.get("public"):
        admin(u)
    d = dict(
        text=b.get("text", ""),
        docs=b.get("docs", {}),
        knowledge=b.get("knowledge"),
        model=b.get("model"),
    )
    diagnostic = (
        v["kind"] == "技能" and v["stage"] == "初中" and b.get("feature") == "诊断"
    )
    if not isinstance(d["text"], str) or not isinstance(d["docs"], dict):
        fail("资源正文或文件内容不正确", 422)
    if v["kind"] == "知识库" and b.get("mappingText"):
        if v["stage"] != "初中":
            fail("入学诊断知识库请选择初中", 422)
        d["mappingText"] = b["mappingText"]
        d["pointCount"] = len(admission.library(d))
    if diagnostic and d["docs"]:
        d["docs"] = {**d["docs"], "SKILL.md": d["text"]}
        d["docs"] = admission.normalize_package(d["docs"])
        if admission.is_intake(d["docs"]):
            d["admission"] = True
            if not d.get("knowledge"):
                fail("请绑定带有知识模块映射的初中知识库", 422)
    if not d["text"].strip() or len(json.dumps(d, ensure_ascii=False)) > 3000000:
        fail("正文为空或过长", 422)
    if v["kind"] == "技能" and not d.get("admission"):
        try:
            gateway.modules(d["text"], d["docs"])
            gateway.workflow(d["docs"])
        except ValueError as exc:
            fail(str(exc), 422)
    if d["knowledge"]:
        kb = one(
            db,
            resources,
            resources.c.id == int(d["knowledge"]),
            resources.c.org == u["org"],
            resources.c.stage == v["stage"],
            resources.c.kind == "知识库",
        )
        if not kb or (not kb["public"] and (kb["owner"] != u["id"] or b.get("public"))):
            fail("知识库范围或学段不匹配", 422)
        if (
            d.get("admission")
            and b.get("enabled")
            and (not kb["data"].get("mappingText") or not kb["enabled"])
        ):
            fail("请选择有映射 JSON 且已启用的初中知识库", 422)
    v.update(
        feature=b.get("feature", ""),
        public=bool(b.get("public")),
        enabled=bool(b.get("enabled")),
        data=d,
    )
    if v["enabled"] and v["kind"] == "技能" and not d.get("admission"):
        db.execute(
            resources.update()
            .where(
                resources.c.owner == u["id"],
                (
                    resources.c.data["admission"].as_boolean().is_not(True)
                    if diagnostic
                    else True
                ),
                resources.c.kind == "技能",
                resources.c.stage == v["stage"],
                resources.c.feature == v["feature"],
                resources.c.enabled == True,
                resources.c.id != int(b.get("id") or 0),
            )
            .values(enabled=False)
        )
    if b.get("id"):
        rid = int(b["id"])
        r = one(db, resources, resources.c.id == rid, resources.c.owner == u["id"])
        if not r:
            fail()
        change(db, resources, rid, b["version"], **v)
    else:
        rid = add(db, resources, org=u["org"], owner=u["id"], **v)
    add(db, versions, resource=rid, org=u["org"], data=v)
    return {"id": str(rid)}


@router.get("/resources/{rid}/versions")
def versions_list(rid: int, ctx=Ctx):
    db, u = ctx
    if not one(db, resources, resources.c.id == rid, resources.c.owner == u["id"]):
        fail()
    return [public(r) for r in rows(db, versions, versions.c.resource == rid)]


@router.post("/tools/speed")
def speed(b: dict, ctx=Ctx):
    return gateway.speed(b["distance"], b["time"])


def prepare(db, u, b, pinned=None):
    feature = b["feature"]
    if feature not in PROMPTS:
        fail("不支持的任务", 422)
    s = scope(db, u, b["student"]) if b.get("student") else None
    if feature == "诊断" and b.get("intake"):
        if not s:
            fail("请选择学生", 422)
        return admission.prepare_intake(db, u, s, b, exam, pinned)
    trial = b.get("trial") is True
    if trial and (
        s
        or not b.get("skill")
        or b.get("files")
        or feature not in ("诊断", "助教", "识题", "生成答案", "组卷")
    ):
        fail("试跑只接受独立的文本样例", 422)
    if not trial and feature in ["诊断", "阅卷", "变式"] and not s:
        fail("请选择学生", 422)
    stage = s["stage"] if s else b.get("stage", "初中")
    context = dict(
        task=feature,
        instructions=b.get("prompt", ""),
        output=PROMPTS[feature]
        + (
            " 若为平均速度问题且条件明确，在结果对象（阅卷逐题、变式逐题）附 speedCheck 对象，meters 为总米数、seconds 为总秒数、candidate 为待核对答案数值、unit 仅 m/s 或 km/h。缺失条件不要填写。"
            if feature in ["助教", "阅卷", "变式", "生成答案"]
            else ""
        ),
        stage=stage,
    )
    if s:
        context.update(grade=s["grade"], book=s["book"])
    if feature == "助教" and s:
        context["recentClasses"] = [
            n["data"]["content"]
            for n in rows(db, notes, notes.c.student == s["id"])[:5]
        ]
        context["weakPoints"] = [
            m["data"]["question"]["stem"]
            for m in rows(
                db,
                mistakes,
                allowed_mistakes(u),
                mistakes.c.student == s["id"],
                mistakes.c.active == True,
            )[:10]
        ]
    if feature == "组卷":
        context.update(directory=b["directory"], book=b["book"], books=b.get("books", {}))
    if feature == "阅卷":
        x = exam(db, u, int(b["paper"]))
        if x["student"] != s["id"]:
            fail()
        context["items"] = [
            dict(
                position=i,
                stem=q["stem"],
                points=q["points"],
                answer=q["data"]["answer"],
                rubric=q["data"].get("rubric"),
            )
            for i, q in enumerate(x["data"]["items"], 1)
        ]
        if not b.get("files") and not b.get("prompt"):
            fail("请上传作答", 422)
    if feature == "变式":
        context["mistakes"] = {}
        for mid in b["mistakes"]:
            m = one(
                db,
                mistakes,
                allowed_mistakes(u),
                mistakes.c.id == int(mid),
                mistakes.c.student == s["id"],
                mistakes.c.active == True,
            )
            if not m:
                fail()
            context["mistakes"][str(mid)] = m["data"]["question"]["stem"]
    if trial and feature == "诊断":
        context["evidence"] = {"teacher": fields(b, "prompt")["prompt"]}
    elif feature == "诊断":
        evidence = {"teacher": b["prompt"]} if b.get("prompt") else {}
        for note in rows(db, notes, notes.c.student == s["id"])[:8]:
            evidence["note-" + str(note["id"])] = note["data"]["content"]
        for p in rows(
            db,
            papers,
            papers.c.owner == u["id"],
            papers.c.student == s["id"],
            papers.c.status == "已归档",
        )[:4]:
            for i, a in enumerate(p["review"]["answers"]):
                q = p["data"]["items"][i]
                evidence[f'exam-{p["id"]}-{i+1}'] = dict(
                    stem=q["stem"], score=a["score"], total=q["points"]
                )
        for fid in b.get("files", []):
            evidence["image-" + str(fid)] = "上传材料"
        if not evidence:
            fail("请提供诊断材料", 422)
        context["evidence"] = evidence
    available = resources_list((db, u))

    def lookup(id, kind):
        r = next(
            (
                x
                for x in available
                if x["id"] == str(id)
                and (x["enabled"] or (trial and x["owner"] == str(u["id"])))
                and x["kind"] == kind
                and x["stage"] == stage
            ),
            None,
        )
        if not r:
            fail("技能或知识库已停用、学段不符或不可见", 422)
        return r

    if not b.get("skill"):
        preferred = next(
            (
                r
                for r in available
                if r["enabled"]
                and r["kind"] == "技能"
                and not r["data"].get("admission")
                and r["feature"] == feature
                and r["stage"] == stage
                and r["owner"] == str(u["id"])
            ),
            None,
        )
        if preferred:
            b["skill"] = preferred["id"]
    if b.get("skill"):
        skill = lookup(b["skill"], "技能")
        if skill["data"].get("admission"):
            fail("请从学生档案的新建入学诊断使用此技能",422)
        if skill["feature"] != feature:
            fail("技能不适用于当前任务", 422)
        context["skill"] = dict(
            id=skill["id"],
            version=skill["version"],
            text=skill["data"]["text"],
            steps=gateway.workflow(skill["data"]["docs"]),
            modules=gateway.modules(skill["data"]["text"], skill["data"]["docs"]),
        )
        if skill["data"]["knowledge"]:
            kb = lookup(skill["data"]["knowledge"], "知识库")
            context["knowledge"] = dict(
                id=kb["id"],
                version=kb["version"],
                hits=gateway.snippets(
                    json.dumps(
                        context.get("evidence", context["instructions"]),
                        ensure_ascii=False,
                    ),
                    kb["data"]["text"],
                ),
            )
    if feature == "诊断" and not context.get("knowledge", {}).get("hits"):
        fail("请选择已绑定同学段知识库的诊断技能，并确认材料命中知识库", 422)
    for fid in b.get("files", []):
        f, path = asset(db, u, fid, s and s["id"])
        if f["mime"] == "application/pdf" and not 1 <= int(b.get("page", 1)) <= 60:
            fail("页码超出范围", 422)
    return context


@router.post("/jobs")
def enqueue(b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    payload = prepare(db, u, b)

    def write():
        jid = add(
            db,
            jobs,
            org=u["org"],
            owner=u["id"],
            student=int(b["student"]) if b.get("student") else None,
            feature=b["feature"],
            state="queued",
            data={"request": b, "context": payload},
        )
        return {"id": str(jid)}

    return once(db, u, request, b, write)


@router.get("/jobs/{jid}")
def job_result(jid: int, ctx=Ctx):
    db, u = ctx
    j = one(db, jobs, jobs.c.owner == u["id"], jobs.c.id == jid, jobs.c.state != "purged")
    if not j:
        fail()
    if j["student"]:
        scope(db, u, j["student"])
    return dict(
        public(j, "data"),
        completed=list(j["data"].get("completed", {})),
        steps=j["data"]["context"].get("skill", {}).get("steps", []),
    )


@router.get("/students/{sid}/intake-jobs")
def intake_history(sid: int, ctx=Ctx):
    db, u = ctx
    scope(db, u, sid)
    history = []
    stmt = (
        select(jobs)
        .where(
            jobs.c.student == sid,
            jobs.c.org == u["org"],
            jobs.c.owner == u["id"],
            jobs.c.feature == "诊断",
            jobs.c.state != "cancelled",
        )
        .order_by(jobs.c.id.desc())
        .limit(30)
    )
    for j in db.execute(stmt).mappings():
        req = j["data"]["request"]
        if (
            not req.get("intake")
            or not j["data"]["context"].get("binding")
            or one(db, reports, reports.c.job == j["id"])
        ):
            continue
        history.append(
            dict(
                id=str(j["id"]),
                title=j["data"]["context"]["title"],
                date=str(j["created"])[:16],
                prompt=req.get("prompt", ""),
                mode=req["intake"],
            )
        )
    return history


@router.post("/jobs/{jid}/cancel")
def cancel(jid: int, ctx=Ctx):
    db, u = ctx
    j = job_result(jid, ctx)
    if j["state"] not in ("queued", "running"):
        fail("任务已结束", 409)
    change(db, jobs, jid, j["version"], state="cancelled", error="任务已取消")
    return {"id": str(jid)}


@router.post("/jobs/{jid}/retry")
def retry(jid: int, ctx=Ctx):
    db, u = ctx
    j = job_result(jid, ctx)
    if j["state"] != "failed":
        fail("只能重试失败任务", 409)
    change(db, jobs, jid, j["version"], state="queued", error=None)
    return {"id": str(jid)}


@router.post("/jobs/{jid}/archive")
def archive(jid: int, ctx=Ctx):
    db, u = ctx
    j = one(
        db,
        jobs,
        jobs.c.id == jid,
        jobs.c.owner == u["id"],
        jobs.c.state == "succeeded",
        jobs.c.feature == "诊断",
    )
    if not j:
        fail()
    if j["data"]["request"].get("intake") == "read":
        fail("请先完成诊断，识别结果不能直接归档", 422)
    if not j["student"]:
        fail("试跑结果不能归档", 422)
    sid = j["student"]
    scope(db, u, sid, True)
    old = one(db, reports, reports.c.job == jid)
    if old:
        return {"id": str(old["id"])}
    baseline = j["data"]["request"].get("type") == "入学" and not one(
        db, reports, reports.c.student == sid, reports.c.baseline == True
    )
    rid = add(
        db,
        reports,
        org=u["org"],
        student=sid,
        job=jid,
        baseline=baseline,
        data=dict(
            j["result"],
            type=j["data"]["request"].get("type"),
            evidence=j["data"]["context"]["evidence"],
        ),
    )
    return {"id": str(rid)}


@router.get("/jobs")
def mine(ctx=Ctx):
    from .db import assignments as teacher_assignments

    db, u = ctx
    ids = select(teacher_assignments.c.student).where(
        teacher_assignments.c.teacher == u["id"]
    )
    return [
        public(j, "data", "result")
        for j in rows(
            db,
            jobs,
            jobs.c.owner == u["id"],
            jobs.c.state != "purged",
            or_(jobs.c.student == None, jobs.c.student.in_(ids)),
        )[:80]
    ]


@router.post("/resources/{rid}/search")
def retrieve(rid: int, b: dict, ctx=Ctx):
    kb = next(
        (
            x
            for x in resources_list(ctx)
            if x["id"] == str(rid) and x["kind"] == "知识库"
        ),
        None,
    )
    if not kb:
        fail()
    return dict(
        version=kb["version"],
        hits=gateway.snippets(fields(b, "query")["query"], kb["data"]["text"]),
    )


@router.post("/admin/models/{mid}/test")
def probe(mid: int, ctx=Ctx):
    db, u = ctx
    admin(u)
    m = one(db, models, models.c.id == mid, models.c.org == u["org"])
    if not m:
        fail()
    return test_channel(db, u, m, mid)


def test_channel(db, u, m, mid):
    try:
        r = gateway.complete(m, "仅返回 JSON 对象，text 为 ok。")
        if not r["choices"][0]["message"]["content"].strip():
            fail("未返回有效响应", 422)
    except Exception:
        fail("连接测试失败，请检查渠道、密钥、能力及配额", 422)
    log(db, u, "model_test", mid)
    return {"ok": True}
