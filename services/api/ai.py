from .exams import *
from . import admission, science, authoring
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
ROUTES["命题插画"] = False
ROUTES.update({feature + "（图片）": True for feature in MIXED_FEATURES})


def assigned_channels(channels, route, images=False):
    explicit = any(route in m["data"].get("roles", {}) for m in channels)
    if route=="命题插画" and not explicit:
        return []
    result = []
    for m in channels:
        data = m["data"]
        if not m["enabled"]:
            continue
        if explicit:
            role = data.get("roles", {}).get(route)
            if role not in ("primary", "backup"):
                continue
            result.append(dict(m, data=dict(data, backup=role == "backup")))
        else:
            if (images or ROUTES[route]) and not data["vision"]:
                continue
            if data["features"] == "*" or route.split("（")[0] in data["features"]:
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
        valid = {str(m["id"]) for m in channels if m["enabled"]}
        if primary not in valid or (backup and (backup not in valid or backup == primary)):
            fail("请选择已启用的主模型和不同的备用模型", 422)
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


def live_resource():
    return resources.c.data["deleted"].as_boolean().is_not(True)


@router.get("/resources")
def resources_list(ctx=Ctx):
    db, u = ctx
    return [
        public(r)
        for r in rows(
            db,
            resources,
            resources.c.org == u["org"],
            live_resource(),
            or_(resources.c.owner == u["id"], resources.c.public == True),
        )
    ]


@router.post("/resources/package")
def unpack(file: UploadFile, diagnostic: bool = False, scoring: bool = False, ctx=Ctx):
    try:
        docs = gateway.parse_package(raw(file), allow_wrapper=diagnostic or scoring)
        if scoring:
            return science.validate(docs)
        return admission.normalize_package(docs) if diagnostic else docs
    except ValueError as error:
        fail(str(error), 422)


def skill_knowledge(db, u, raw, public):
    """Normalize a skill's knowledge binding to {学段: 知识库 id}."""
    if not raw:
        return {}
    pairs = raw.items() if isinstance(raw, dict) else [(None, raw)]
    out = {}
    for stage, kid in pairs:
        if not kid:
            continue
        kb = one(
            db,
            resources,
            resources.c.id == int(kid),
            resources.c.org == u["org"],
            resources.c.kind == "知识库",
            live_resource(),
            lock=True,
        )
        if not kb or (not kb["public"] and (kb["owner"] != u["id"] or public)):
            fail("知识库范围或学段不匹配", 422)
        bound = kb["stage"] if stage is None else str(stage)
        if kb["stage"] != bound:
            fail("知识库学段与绑定学段不匹配", 422)
        out[bound] = str(kb["id"])
    return out


@router.post("/resources")
def save_resource(b: dict, ctx=Ctx):
    db, u = ctx
    v = fields(b, "name", "kind")
    v["stage"] = "" if v["kind"] == "技能" else fields(b, "stage")["stage"]
    if b.get("public"):
        admin(u)
    knowledge = (
        skill_knowledge(db, u, b.get("knowledge"), bool(b.get("public")))
        if v["kind"] == "技能"
        else None
    )
    d = dict(
        text=b.get("text", ""),
        docs=b.get("docs", {}),
        knowledge=knowledge or None,
        model=b.get("model"),
    )
    if (v["kind"] == "技能" and isinstance(d["text"], str)
            and authoring.MARKER in d["text"].splitlines()[:4]):
        if b.get("feature") not in ("助教", "变式"):
            fail("命题 V0.4 请选择变式或助教功能", 422)
        if "EduAI 物理命题 V0.4" in d["text"] or d["docs"] and isinstance(d["docs"],dict) and "workflow.json" in d["docs"]:
            authoring.check_package(d["docs"])
            d["fullAuthor"] = True
        d["physicsAuthor"] = True
    diagnostic = v["kind"] == "技能" and b.get("feature") == "诊断"
    if not isinstance(d["text"], str) or not isinstance(d["docs"], dict):
        fail("资源正文或文件内容不正确", 422)
    if v["kind"] == "知识库" and b.get("mappingText"):
        if v["stage"] not in ("初中", "高中"):
            fail("知识库学段不正确", 422)
        for stage in ("初中", "高中"):
            if d["text"].startswith(f"# EduAI {stage}物理 V2.0") and v["stage"] != stage:
                fail("物理知识库正文与学段不匹配", 422)
        d["mappingText"] = b["mappingText"]
        d["pointCount"] = len(admission.library(d))
    if v["kind"] == "技能" and b.get("feature") == science.FEATURE:
        d["docs"] = science.validate({**d["docs"], "SKILL.md": d["text"]})
        d.update(science=True, knowledge=None, model=None)
        if isinstance(b.get("scoringFile"), str):
            d["scoringFile"] = b["scoringFile"].replace(chr(92), "/").split("/")[-1][:255]
    if diagnostic and d["docs"]:
        d["docs"] = {**d["docs"], "SKILL.md": d["text"]}
        d["docs"] = admission.normalize_package(d["docs"])
        if admission.is_intake(d["docs"]):
            d["admission"] = True
            if not d.get("knowledge"):
                fail("请绑定带有知识模块映射的知识库", 422)
    if not d["text"].strip() or len(json.dumps(d, ensure_ascii=False)) > 3000000:
        fail("正文为空或过长", 422)
    if v["kind"] == "技能" and not (d.get("admission") or d.get("science")):
        try:
            gateway.modules(d["text"], d["docs"])
            gateway.workflow(d["docs"])
        except ValueError as exc:
            fail(str(exc), 422)
    if d.get("admission") and b.get("enabled"):
        for kid in d["knowledge"].values():
            kb = one(
                db,
                resources,
                resources.c.id == int(kid),
                resources.c.org == u["org"],
            )
            if not kb or not kb["data"].get("mappingText") or not kb["enabled"]:
                fail("请选择有映射 JSON 且已启用的知识库", 422)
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
                resources.c.feature == v["feature"],
                resources.c.enabled == True,
                resources.c.id != int(b.get("id") or 0),
            )
            .values(enabled=False)
        )
    if b.get("id"):
        rid = int(b["id"])
        r = one(db, resources, resources.c.id == rid, resources.c.owner == u["id"], live_resource(), lock=True)
        if not r:
            fail()
        change(db, resources, rid, b["version"], **v)
    else:
        rid = add(db, resources, org=u["org"], owner=u["id"], **v)
    add(db, versions, resource=rid, org=u["org"], data=v)
    return {"id": str(rid)}


@router.post("/resources/{rid}/delete")
def delete_resource(rid: int, b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    r = one(db, resources, resources.c.id == rid, resources.c.org == u["org"],
            or_(resources.c.owner == u["id"], resources.c.public == True),
            resources.c.kind.in_(["技能", "知识库"]), live_resource(), lock=True)
    if not r:
        fail()
    if type(b.get("version")) is not int or b["version"] != r["version"]:
        fail("资源已更新，请刷新后再删除", 409)
    if r["kind"] == "知识库":
        linked = []
        for skill in rows(db, resources, resources.c.org == u["org"],
                          resources.c.kind == "技能", live_resource()):
            binding = skill["data"].get("knowledge")
            ids = binding.values() if isinstance(binding, dict) else [binding]
            if any(str(k) == str(rid) for k in ids):
                linked.append(skill["name"] if skill["public"] or skill["owner"] == u["id"]
                              else "其他教师的私有技能")
        if linked:
            fail("知识库仍绑定以下技能，请先解除或迁移绑定：" + "、".join(linked), 409)
    for data in db.execute(select(jobs.c.data).where(
            jobs.c.org == u["org"], jobs.c.state.in_(["queued", "running"]))).scalars():
        payload = data.get("context") or {}
        pins = payload.get("binding") or {}
        refs = [data.get("grading"), payload.get("skill"), payload.get("knowledge"),
                pins.get("skill"), pins.get("knowledge")]
        if any(isinstance(ref, dict) and str(ref.get("id")) == str(rid) for ref in refs):
            fail("有排队中或运行中的任务正在使用该资源，请等待任务完成后再删除", 409)
    change(db, resources, rid, r["version"], enabled=False, data=dict(r["data"], deleted=True))
    log(db, u, "删除" + r["kind"], rid)
    return {"id": str(rid)}


@router.get("/resources/{rid}/versions")
def versions_list(rid: int, ctx=Ctx):
    db, u = ctx
    if not one(db, resources, resources.c.id == rid, resources.c.owner == u["id"], live_resource()):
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
    stage = s["stage"] if s else b.get("stage") or "初中"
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
                stem=q["stem"] + ("\n" + q["data"]["options"] if q["data"].get("options") else ""),
                points=q["points"],
                answer=q["data"]["answer"],
                rubric=q["data"].get("rubric"),
            )
            for i, q in enumerate(x["data"]["items"], 1)
        ]
        if not b.get("files") and not b.get("prompt"):
            fail("请上传作答", 422)
    records = {}
    if feature == "变式":
        context["mistakes"] = {}
        selected = b.get("mistakes")
        if not isinstance(selected, list) or not selected:
            fail("请先选择错题", 422)
        if "variantMode" in b or "perMistake" in b:
            authoring.variant_settings(b, context)
        for mid in selected:
            if not str(mid).isascii() or not str(mid).isdigit() or len(str(mid)) > 18:
                fail("错题编号无效", 422)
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
            key = str(m["id"])
            if key in records:
                fail("请勿重复选择错题", 422)
            records[key] = m["data"]
            context["mistakes"][key] = m["data"]["question"]["stem"]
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
    if "bankPlan" in b:
        authoring.bank_plan(b, context)
    available = resources_list((db, u))

    def lookup(id, kind):
        r = next(
            (
                x
                for x in available
                if x["id"] == str(id)
                and (x["enabled"] or (trial and x["owner"] == str(u["id"])))
                and x["kind"] == kind
                and (kind == "技能" or x["stage"] == stage)
            ),
            None,
        )
        if not r:
            fail("技能或知识库已停用、学段不符或不可见", 422)
        return r

    if not b.get("skill") and feature != "阅卷":
        preferred = next(
            (
                r
                for r in available
                if r["enabled"]
                and r["kind"] == "技能"
                and not r["data"].get("admission")
                and r["feature"] == feature
                and (not r["data"].get("physicsAuthor") or
                     (feature == "变式" and admission.bound_knowledge(r["data"], stage)))
                and r["owner"] == str(u["id"])
            ),
            None,
        )
        if feature == "变式" or "bankPlan" in b:
            candidates = [r for r in available if r["enabled"] and r["kind"] == "技能"
                          and r["data"].get("physicsAuthor")
                          and admission.bound_knowledge(r["data"], stage)]
            if candidates:
                preferred = min(candidates, key=lambda r: (
                    r["name"].replace(" ", "").lower() != "ai出题", not r["data"].get("fullAuthor")))
        if preferred:
            b["skill"] = preferred["id"]
    if b.get("skill"):
        skill = lookup(b["skill"], "技能")
        if skill["data"].get("admission"):
            fail("请从学生档案的新建入学诊断使用此技能",422)
        shared = skill["data"].get("physicsAuthor") and feature in ("助教", "变式")
        if skill["feature"] != feature and not shared:
            fail("技能不适用于当前任务", 422)
        context["skill"] = dict(
            id=skill["id"],
            version=skill["version"],
            text=skill["data"]["text"],
            steps=gateway.workflow(skill["data"]["docs"]),
            modules=gateway.modules(skill["data"]["text"], skill["data"]["docs"]),
        )
        kb_id = admission.bound_knowledge(skill["data"], stage)
        if shared:
            if feature == "变式":
                authoring.variant_settings(b, context)
            authoring.configure(context, lookup(kb_id, "知识库") if kb_id else None, records)
            if skill["data"].get("fullAuthor"):
                authoring.attach_modules(context,skill["data"]["docs"],u["org"])
        elif kb_id:
            kb = lookup(kb_id, "知识库")
            context["knowledge"] = dict(
                id=kb["id"],
                version=kb["version"],
                hits=gateway.snippets(
                    json.dumps(
                        context.get("evidence", context.get("mistakes", context["instructions"])),
                        ensure_ascii=False,
                    ),
                    kb["data"]["text"],
                ),
            )
    if "bankPlan" in b and not context.get("authoring"):
        fail("请先启用 AI 出题 V0.4 并绑定本学段知识库", 422)
    if feature == "诊断" and not context.get("knowledge", {}).get("hits"):
        fail("请选择已绑定同学段知识库的诊断技能，并确认材料命中知识库", 422)
    for fid in b.get("files", []):
        f, path = asset(db, u, fid, s and s["id"])
        if f["mime"] == "application/pdf" and not 1 <= int(b.get("page", 1)) <= 60:
            fail("页码超出范围", 422)
    return context


def grading_state(db, j, answers=None, error=None, retry=False):
    from datetime import date

    b = j["data"]["request"]
    p = one(
        db,
        papers,
        papers.c.id == int(b["paper"]),
        papers.c.org == j["org"],
        papers.c.owner == j["owner"],
        papers.c.student == j["student"],
        lock=True,
    )
    if not p:
        fail()
    review = dict(p["review"] or {})
    same = review.get("gradingJob") == str(j["id"])
    if error or answers is not None:
        if not same or p["status"] != "批改中":
            if error:
                return
            fail("试卷已更新，未覆盖教师批改", 409)
        state = "批改失败" if error else "已批改·待复核"
        if answers is not None:
            for a, old in zip(answers, review.get("answers", [])):
                a["focusSelected"] = bool(old.get("focusSelected"))
                a["includeMistake"] = old.get("includeMistake", not p["data"].get("reviewPaper")) is True
            review.update(
                answers=answers,
                date=review.get("date") or date.today().isoformat(),
                files=b.get("files", []),
                prompt=b.get("prompt"),
                skill=b.get("skill"),
            )
    else:
        if p["status"] == "已撤销":
            fail("复查卷已撤销", 409)
        if p["status"] in ("批改中", "已归档"):
            fail("试卷正在批改或已归档", 409)
        if retry and (not same or p["status"] != "批改失败"):
            fail("请从考试记录重新批改", 409)
        if not retry and str(b.get("paperVersion", p["version"])) != str(p["version"]):
            fail("试卷已更新，请刷新后重试", 409)
        state = "批改中"
        if not review.get("answers"):
            review.update(
                files=b.get("files", []), prompt=b.get("prompt"), skill=b.get("skill")
            )
    review.update(gradingJob=str(j["id"]), gradingError=error)
    change(db, papers, p["id"], p["version"], review=review, status=state)


@router.post("/jobs")
def enqueue(b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    payload = prepare(db, u, b)
    if payload.get("slots"):
        authoring.bank_graphics(payload, bool(assigned_channels(rows(db, models, models.c.org == u["org"]), "命题插画")))
    data = {"request": b, "context": payload}
    if (b["feature"] == "阅卷" and not b.get("skill")) or (
        b["feature"] == "诊断" and b.get("intake") == "read"
    ):
        student = scope(db, u, b["student"])
        grading = science.active(db, u, student["stage"])
        if grading:
            data["grading"] = grading

    def write():
        jid = add(
            db,
            jobs,
            org=u["org"],
            owner=u["id"],
            student=int(b["student"]) if b.get("student") else None,
            feature=b["feature"],
            state="queued",
            data=data,
        )
        if b["feature"] == "阅卷":
            grading_state(db, one(db, jobs, jobs.c.id == jid))
        return {"id": str(jid)}

    return once(db, u, request, b, write)


def author_progress(j):
    ctx = j["data"]["context"]
    if not ctx.get("authoring") or not (ctx.get("slots") or ctx.get("perMistake")):
        return {}
    done = j["data"].get("completed", {})
    total = len(ctx.get("slots", [])) or len(ctx["mistakes"]) * ctx["perMistake"]
    if j["state"] == "succeeded":
        return dict(total=total)
    return dict(total=total, partial=[done[f"item-{i}"] for i in range(total) if f"item-{i}" in done])


@router.get("/author-jobs")
def author_history(ctx=Ctx):
    db, u = ctx
    recent = db.execute(select(jobs.c.id, jobs.c.created, jobs.c.state, jobs.c.error,
                               jobs.c.data["request"].label("config")).where(
        jobs.c.owner == u["id"], jobs.c.org == u["org"], jobs.c.feature == "助教",
        jobs.c.state != "purged", jobs.c.data["request"]["bankPlan"].as_string().is_not(None)
    ).order_by(jobs.c.id.desc()).limit(50)).mappings()
    return [public(j) for j in recent]


@router.post("/author-questions")
def author_save(b: dict, request: Request, ctx=Ctx):
    db, u = ctx
    def write():
        selected = b.get("items")
        if not isinstance(selected, list) or not 1 <= len(selected) <= 10:
            fail("请选择1至10道候选题", 422)
        added = []
        seen = set()
        shared = u["role"] == "admin"
        for row in selected:
            if not isinstance(row, dict) or not re.fullmatch(r"[0-9]{1,18}", str(row.get("job"))):
                fail("候选题来源无效", 422)
            j = one(db, jobs, jobs.c.id == int(row["job"]), jobs.c.owner == u["id"],
                    jobs.c.org == u["org"], jobs.c.feature == "助教", jobs.c.state == "succeeded", lock=True)
            if not j or not j["data"]["context"].get("slots"):
                fail()
            index = row.get("index")
            if type(index) is not int or not 0 <= index < len(j["result"]["items"]):
                fail("候选题编号无效", 422)
            if (j["id"], index) in seen:
                fail("请勿重复选择候选题", 422)
            seen.add((j["id"], index))
            item = j["result"]["items"][index]
            saved = dict(j["data"].get("published", {}))
            key = str(index)
            if key not in saved:
                edits = {k: row[k].strip() for k in ("stem", "options", "answer", "analysis")
                         if isinstance(row.get(k), str)}
                q = dict(item, **edits)
                if not q["answer"] or not q["analysis"]:
                    fail("请补齐答案与解析", 422)
                if item.get("images") and "【题图1】" not in q["stem"] + q.get("options", ""):
                    fail("请保留生成的题图位置", 422)
                q.update(verified=True, rubric="\n".join(q.get("rubric", [])),
                         difficulty_value=q.get("difficulty", {}).get("value"))
                v = clean_question(db, u, q, shared)
                saved[key] = saveq(db, u, v, public_author=shared)
                updated = list(j["result"]["items"])
                updated[index] = dict(item, **edits, saved=True,
                                      edited=any(item.get(k) != val for k,val in edits.items()))
                change(db, jobs, j["id"], j["version"], data=dict(j["data"], published=saved),
                       result=dict(j["result"], items=updated))
            else:
                existing = getq(db, u, saved[key], True)
                if any(k in row and row[k] != (existing["stem"] if k == "stem" else existing["data"][k])
                       for k in ("stem", "answer", "analysis", "options")):
                    fail("该题已入库，请在题库中编辑", 409)
            added.append(dict(id=saved[key], points=item["points"]))
        result = dict(items=added, public=shared)
        if "draft" in b:
            target = b["draft"]
            if not isinstance(target, dict) or (target.get("id") and (
                    not re.fullmatch(r"[0-9]{1,18}", str(target["id"])) or type(target.get("version")) is not int)):
                fail("请刷新当前草稿", 409)
            data = dict(items=[])
            if target.get("id"):
                old = one(db, drafts, drafts.c.id == int(target["id"]), drafts.c.owner == u["id"],
                          drafts.c.state == "open", lock=True)
                if not old:
                    fail()
                data = dict(old["data"], id=old["id"], version=target.get("version"))
                if any(x["data"].get("mistake") for x in data["items"]):
                    fail("请先切换到普通组卷草稿", 409)
            present = {str(x["id"]) for x in data["items"]}
            data["items"] = data["items"] + [x for x in added if x["id"] not in present]
            result["draft"] = draft(data, ctx)
            result["draft"].pop("created", None)
        return result
    return once(db, u, request, b, write)


@router.get("/jobs/{jid}/author-package")
def author_package(jid: int,ctx=Ctx):
    from zipfile import ZipFile, ZIP_DEFLATED
    from io import BytesIO
    job=job_result(jid,ctx)
    if job["state"]!="succeeded" or job["feature"]!="助教" or job["result"].get("authorVersion")!="0.4":
        fail()
    doc=json.loads(job["result"]["text"])
    output=BytesIO()
    review=[]
    blind=[]
    with ZipFile(output,"w",ZIP_DEFLATED) as package:
        for q in doc["questions"]:
            for index,url in enumerate(q["images"]):
                match=re.fullmatch(r"/api/v1/files/([0-9]+)/download",url)
                if not match:
                    fail("题图来源异常",422)
                _,path=asset(*ctx,match[1])
                local=f"images/{match[1]}.jpg"
                package.writestr(local,path.read_bytes())
                q["images"][index]=local
                for k in ("stemHtml","contentHtml"):
                    q[k]=q[k].replace(f'src="{url}"',f'src="{local}"')
            review.append(dict(questionId=q["questionId"],pointIds=q["pointIds"],**q.pop("review")))
            blind.append({k:q[k] for k in ("questionId","type","stemText","images","options")})
        for file,data in [("questions.json",doc),("review.json",dict(items=review)),("blind.json",blind)]:
            package.writestr(file,json.dumps(data,ensure_ascii=False,indent=2))
    return Response(output.getvalue(),media_type="application/zip",
        headers={"Cache-Control":"private, no-store","Content-Disposition":f'attachment; filename="EduAI-{jid}.zip"'})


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
        **author_progress(j),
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
            jobs.c.state != "purged",
        )
        .order_by(jobs.c.id.desc())
    )
    for j in db.execute(stmt).mappings():
        if len(history) >= 30:
            break
        data = j["data"] or {}
        if data.get("dismissed"):
            continue
        req = data.get("request") or {}
        if (
            not req.get("intake")
            or not (data.get("context") or {}).get("binding")
            or one(db, reports, reports.c.job == j["id"])
        ):
            continue
        history.append(
            dict(
                id=str(j["id"]),
                title=data["context"]["title"],
                date=str(j["created"])[:16],
                prompt=req.get("prompt", ""),
                mode=req["intake"],
                state=j["state"],
            )
        )
    return history


@router.post("/jobs/{jid}/dismiss")
def dismiss(jid: int, ctx=Ctx):
    db, u = ctx
    j = one(
        db,
        jobs,
        jobs.c.owner == u["id"],
        jobs.c.id == jid,
        jobs.c.state != "purged",
    )
    if not j:
        fail()
    if j["student"]:
        scope(db, u, j["student"])
    data = j["data"] or {}
    if j["feature"] != "诊断" or not (data.get("request") or {}).get("intake"):
        fail()
    if j["state"] in ("queued", "running"):
        change(db, jobs, jid, j["version"], state="cancelled", error="任务已取消")
    elif not data.get("dismissed"):
        change(db, jobs, jid, j["version"], data=dict(data, dismissed=True))
    return {"id": str(jid)}


@router.post("/jobs/{jid}/cancel")
def cancel(jid: int, ctx=Ctx):
    db, u = ctx
    j = job_result(jid, ctx)
    if j["state"] not in ("queued", "running"):
        fail("任务已结束", 409)
    change(db, jobs, jid, j["version"], state="cancelled", error="任务已取消")
    if j["feature"]=="阅卷":
        grading_state(db,one(db,jobs,jobs.c.id==jid),error="任务已取消")
    return {"id": str(jid)}


@router.post("/jobs/{jid}/retry")
def retry(jid: int, ctx=Ctx):
    db, u = ctx
    j = job_result(jid, ctx)
    if j["state"] != "failed":
        fail("只能重试失败任务", 409)
    change(db, jobs, jid, j["version"], state="queued", error=None)
    if j["feature"]=="阅卷":
        grading_state(db,one(db,jobs,jobs.c.id==jid),retry=True)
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
