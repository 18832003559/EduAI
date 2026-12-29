from io import BytesIO
import json, re, hashlib, base64
import random
from fastapi import UploadFile
from PIL import Image, ImageOps
from pypdf import PdfReader
from sqlalchemy import func, or_
from validation.zujuan import question
from .auth import *
from . import question_filters as filters

router = APIRouter()
TYPES = {
    "single_choice": "单选题",
    "multiple_choice": "多选题",
    "blank": "填空题",
    "judgment": "判断题",
    "experiment": "实验题",
    "calculation": "计算题",
    "drawing": "作图题",
    "short_answer": "简答题",
    "solution": "综合题",
}
LEVELS = {"basic": "简单", "medium": "中等", "hard": "困难"}
ORDER = [*TYPES.values(), "应用题"]
BOOK_ALIASES = {
    "人教版八年级上册": ("人教版八年级上册", "八年级上册", "八上", "人教版八上"),
    "人教版八年级下册": ("人教版八年级下册", "八年级下册", "八下", "人教版八下"),
    "人教版九年级全一册": ("人教版九年级全一册", "九年级全一册", "九全", "人教版九全"),
}


def asset(db, u, id, sid=None):
    f = one(db, files, files.c.org == u["org"], files.c.id == int(id))
    if not f:
        fail()
    if f["student"]:
        scope(db, u, f["student"])
        if sid != f["student"]:
            fail()
    elif f["owner"] != u["id"] and not f["public"]:
        fail()
    return f, DATA / f["sha"]


def raw(file):
    data = file.file.read(16 * 1024 * 1024 + 1)
    if not data or len(data) > 16 * 1024 * 1024:
        fail("文件为空或超过 16 MB", 422)
    return data


@router.post("/files")
def upload(file: UploadFile, student: int | None = None, ctx=Ctx):
    db, u = ctx
    if student:
        scope(db, u, student)
    data = raw(file)
    text = []
    try:
        if data.startswith(b"%PDF-"):
            reader = PdfReader(BytesIO(data))
            if len(reader.pages) > 60:
                fail("最多支持 60 页", 422)
            text = [(page.extract_text() or "")[:20000] for page in reader.pages]
            mime = "application/pdf"
        else:
            img = Image.open(BytesIO(data))
            if img.width * img.height > 20000000:
                fail("图片过大", 422)
            img = ImageOps.exif_transpose(img).convert("RGB")
            out = BytesIO()
            img.save(out, "JPEG", quality=92)
            data = out.getvalue()
            mime = "image/jpeg"
    except HTTPException:
        raise
    except Exception:
        fail("仅接受有效图片或 PDF", 422)
    sha = hashlib.sha256(data).hexdigest()
    (DATA / sha).write_bytes(data)
    fid = add(
        db,
        files,
        org=u["org"],
        owner=u["id"],
        student=student,
        mime=mime,
        sha=sha,
        name=file.filename,
    )
    return {
        "id": str(fid),
        "mime": mime,
        "pages": text,
        "pending": not any(x.strip() for x in text),
    }


@router.get("/files/{fid}/download")
def download(fid: int, student: int | None = None, ctx=Ctx):
    f, p = asset(*ctx, fid, student)
    return Response(
        p.read_bytes(),
        media_type=f["mime"],
        headers={"Cache-Control": "private, no-store"},
    )


def clean_question(db, u, b, public_scope=False):
    v = fields(b, "stem", "kind", "level", "grade", "book", "chapter")
    if v["kind"] not in ORDER or v["level"] not in LEVELS.values():
        fail("请确认难度和题型", 422)
    d = {
        k: b.get(k, "")
        for k in [
            "options",
            "answer",
            "analysis",
            "method",
            "rubric",
            "file",
            "points",
            "verified",
        ]
    }
    slots = set(re.findall(r"【题图([0-9]+)】", v["stem"] + str(d["options"])))
    d["imageUrls"] = b.get("imageUrls", [])
    d["images"] = {}
    for slot in slots:
        fid = (b.get("images") or {}).get(slot)
        if not fid:
            if b.get("verified"):
                fail("题图 " + slot + " 尚未补齐", 422)
            continue
        f, _ = asset(db, u, fid)
        if f["mime"] != "image/jpeg":
            fail("题图须为图片", 422)
        if public_scope and not f["public"]:
            change(db, files, f["id"], public=True)
        d["images"][slot] = str(f["id"])
    if d["file"]:
        f, _ = asset(db, u, d["file"])
        if public_scope and not f["public"]:
            if f["owner"] != u["id"]:
                fail()
            change(db, files, f["id"], public=True)
    if v["kind"] in ORDER[:2] and not d["options"]:
        fail("请补齐选项", 422)
    if (
        b.get("verified")
        and "【题图】" in v["stem"] + str(d["options"])
        and not d["file"]
    ):
        fail("请补齐题图或替换占位符", 422)
    d["verified"] = bool(d["answer"] and d["verified"] is True)
    return dict(
        **v, subject="physics", data=d, state="published" if d["verified"] else "draft",
        knowledgePoints=filters.point_names(b.get("knowledgePoints", b.get("knowledge"))),
        difficulty_value=filters.coefficient(b.get("difficulty_value")),
        difficulty_name=None,
    )


def saveq(db, u, v, q=None, batch=None, external=None, expected=None, *, public_author=False):
    v = dict(v)
    if public_author:
        admin(u)
    names = v.pop("knowledgePoints")
    if q:
        qid = q["id"]
        change(db, questions, qid, expected, **v)
    else:
        qid = add(
            db,
            questions,
            org=u["org"],
            owner=u["id"],
            public=bool(batch) or public_author,
            external=external,
            **v,
        )
    filters.replace_points(db, u["org"], qid, v, names)
    add(db, history, org=u["org"], question=qid, batch=batch, data=dict(v, knowledgePoints=names))
    return str(qid)


def getq(db, u, qid, ready=False):
    q = one(
        db,
        questions,
        visible(u),
        questions.c.id == int(qid),
        questions.c.state != "deleted",
    )
    if not q or (q["public"] and q["state"] != "published" and u["role"] != "admin"):
        fail()
    if ready and q["state"] != "published":
        fail("题目尚未核验", 422)
    return q


def bank_conditions(u, params):
    conditions = [visible(u), questions.c.state != "deleted"]
    if u["role"] != "admin":
        conditions.append(
            or_(questions.c.public == False, questions.c.state == "published")
        )
    for k in ["grade", "level", "kind", "book", "chapter", "state"]:
        if k == "kind" and params.get(k) == "综合题":
            conditions.append(questions.c.kind.in_(["综合题", "应用题"]))
            continue
        if k == "book" and params.get(k) in BOOK_ALIASES:
            conditions.append(questions.c.book.in_(BOOK_ALIASES[params[k]]))
            continue
        if params.get(k):
            conditions.append(questions.c[k] == params[k])
    if params.get("scope"):
        conditions.append(questions.c.public == (params["scope"] == "公共"))
    filters.extend_range(conditions, u["org"], params)
    if params.get("q"):
        conditions.append(questions.c.stem.contains(params["q"], autoescape=True))
    return conditions


@router.get("/questions/points")
def point_lookup(request: Request, term: str, exact: bool = False, ctx=Ctx):
    db, u = ctx
    term = term.strip()
    if not term or len(term) > 200:
        return []
    params = request.query_params
    conditions = bank_conditions(u, params)
    if params.get("compose"):
        conditions.extend([questions.c.state == "published",
                           questions.c.data["mistake"].as_string().is_(None)])
        chapters = params.getlist("chapters")
        if chapters:
            conditions.append(questions.c.chapter.in_(chapters))
    return filters.suggestions(db, u["org"], conditions, term, exact)


@router.get("/questions")
def search(request: Request, ctx=Ctx):
    db, u = ctx
    params = request.query_params
    query = select(questions).where(*bank_conditions(u, params))
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    page = max(1, int(params.get("page", 1)))
    items = [public(r) for r in db.execute(
        query.order_by(questions.c.id.desc()).limit(20).offset(20 * (page - 1))
    ).mappings()]
    names = filters.names_for(db, u["org"], [int(x["id"]) for x in items])
    for item in items:
        item["knowledgePoints"] = names[int(item["id"])]
    return dict(total=total, items=items)


@router.post("/questions")
def save(b: dict, ctx=Ctx):
    db, u = ctx
    if (
        b.get("public")
        or str(b.get("visibility", "")).upper() == "PUBLIC"
        or str(b.get("scope", "")).upper() == "PUBLIC"
    ):
        fail("禁止指定公共范围", 403)
    q = getq(db, u, b["id"]) if b.get("id") else None
    if q and q["public"]:
        admin(u)
    v = clean_question(db, u, b, bool(q and q["public"]))
    if q:
        v["difficulty_name"] = q["difficulty_name"]
        if "difficulty_value" not in b:
            v["difficulty_value"] = q["difficulty_value"]
        if "knowledgePoints" not in b and "knowledge" not in b:
            v["knowledgePoints"] = filters.names_for(db, u["org"], [q["id"]])[q["id"]]
    if (
        q
        and q["public"]
        and q["data"].get("needsImage")
        and not v["data"]["file"]
        and "【题图】" in v["stem"]
    ):
        fail("请上传缺失题图", 422)
    if q and q["public"] and q["data"].get("unplaced"):
        if not set(q["data"]["unplaced"]).issubset(v["data"]["images"]):
            fail("请将未定位的题图标记放入题干或选项，并补齐图片", 422)
    if q and q["data"].get("mistake"):
        v["data"]["mistake"] = q["data"]["mistake"]
    if q and q["public"]:
        v["data"]["source"] = q["data"].get("source")
    return {"id": saveq(db, u, v, q, expected=b["version"] if q else None)}


@router.post("/questions/{qid}/copy")
def copy(qid: int, request: Request, ctx=Ctx):
    db, u = ctx
    q = getq(db, u, qid, True)
    v = {
        k: q[k]
        for k in [
            "subject",
            "difficulty_value",
            "difficulty_name",
            "stem",
            "kind",
            "level",
            "grade",
            "book",
            "chapter",
            "state",
            "data",
        ]
    }
    v["knowledgePoints"] = filters.names_for(db, u["org"], [qid])[qid]
    return once(db, u, request, {}, lambda: {"id": saveq(db, u, v)})


@router.delete("/questions/{qid}")
def delete(qid: int, ctx=Ctx):
    db, u = ctx
    q = getq(db, u, qid)
    if q["public"]:
        admin(u)
    change(db, questions, qid, state="deleted")
    return {}


def preview(row):
    q = question(row)

    urls = []

    def slot(n):
        url = n.get("src", "")
        if url not in urls:
            urls.append(url)
        return f"【题图{urls.index(url)+1}】"

    def render(nodes):
        return "".join(
            {
                "text": n.get("value") or "",
                "blank": "____",
                "image": slot(n) if n["kind"] == "image" else "",
                "break": "\n",
            }.get(n["kind"], render(n.get("children", [])))
            for n in nodes
        )

    try:
        attrs = filters.snapshot_fields({"data": {"source": row}})
    except HTTPException as error:
        raise ValueError(error.detail) from error
    result = dict(
        **attrs,
        stem=render(q["stem"]),
        kind=TYPES.get(q["kind"]),
        level=LEVELS.get(q["level"]),
        options="\n".join(
            label + ". " + render(content) for label, content in q["options"].items()
        ),
        answer=q["answer"]["text"],
        analysis=q["analysis"]["text"],
        external=q["id"],
        issues=q["issues"],
        imageUrls=urls,
    )
    # Resource lists alone do not establish where a figure belongs.
    resources = row.get("images")
    if isinstance(resources, list):
        excluded = q["answer"]["images"] + q["analysis"]["images"]
        for url in resources:
            if isinstance(url, str) and url and url not in urls and url not in excluded:
                urls.append(url)
                result.setdefault("unplaced", []).append(str(len(urls)))
    result["needsImage"] = bool(urls)
    return result


@router.post("/admin/imports")
def parse(file: UploadFile, ctx=Ctx):
    db, u = ctx
    admin(u)
    data = json.loads(raw(file).decode("utf-8-sig"))
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("questions"), list)
        or not 1 <= len(data["questions"]) <= 2000
    ):
        fail("需要 1–2000 条 questions", 422)
    result = []
    for i, row in enumerate(data["questions"]):
        try:
            v = preview(row)
            old = one(
                db,
                questions,
                questions.c.org == u["org"],
                questions.c.external == v["external"],
            )
            state = (
                "新增"
                if not old
                else "重复" if old["data"].get("source") == row else "变化"
            )
            result.append(
                dict(
                    **v,
                    index=i,
                    state=state,
                    previous=public(old) if old and state == "变化" else None,
                )
            )
        except (AttributeError, TypeError, KeyError, ValueError):
            result.append(dict(index=i, state="异常"))
    bid = add(db, imports, org=u["org"], owner=u["id"], state="preview", data=data)
    metadata = dict(data.get("meta") or {})
    metadata["pageTitle"] = metadata.get("pageTitle") or data.get("pageTitle", "")
    return dict(id=str(bid), items=result, meta=metadata)


@router.post("/admin/imports/{bid}/{action}")
def commit(bid: int, action: str, b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    batch = one(
        db,
        imports,
        imports.c.org == u["org"],
        imports.c.owner == u["id"],
        imports.c.id == bid,
        lock=True,
    )
    if not batch:
        fail()
    if action == "undo" and batch["state"] == "committed":
        for h in rows(db, history, history.c.batch == bid):
            versions = rows(db, history, history.c.question == h["question"])
            if versions[0]["id"] != h["id"]:
                fail("已有后续版本，请人工核对", 409)
            prior = dict(versions[1]["data"]) if len(versions) > 1 else {"state": "deleted", "external": None}
            prior.update(filters.snapshot_fields(prior))
            names = prior.pop("knowledgePoints")
            change(db, questions, h["question"], **prior)
            filters.replace_points(db, u["org"], h["question"], prior, names)
        change(db, imports, bid, state="undone")
        return {}
    if action != "commit" or batch["state"] != "preview":
        fail("批次状态已变化", 409)
    return import_selected(db, u, [(batch, b)])[str(bid)]


@router.post("/admin/imports/commit")
def commit_files(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    selected = b.get("batches")
    if not isinstance(selected, list) or not selected:
        fail("请选择导入文件", 422)
    batches = []
    seen = set()
    for entry in selected:
        if not isinstance(entry, dict) or not str(entry.get("id", "")).isdecimal():
            fail("导入批次无效", 422)
        bid = int(entry["id"])
        batch = one(
            db,
            imports,
            imports.c.org == u["org"],
            imports.c.owner == u["id"],
            imports.c.id == bid,
            lock=True,
        )
        if not batch:
            fail()
        if bid in seen or batch["state"] != "preview":
            fail("批次重复或状态已变化", 409)
        seen.add(bid)
        batches.append((batch, entry))
    return import_selected(db, u, batches)


def import_selected(db, u, batches):
    results = {}
    groups = {}
    for batch, b in batches:
        bid = batch["id"]
        catalog_fields = fields(b, "book", "grade", "chapter")
        results[str(bid)] = dict(count=0, errors=[], pending=0)
        indices = b.get("indices")
        questions_in_file = batch["data"]["questions"]
        if not isinstance(indices, list) or any(
            type(i) is not int or not 0 <= i < len(questions_in_file) for i in indices
        ):
            fail("行号无效", 422)
        for index in sorted(set(indices)):
            row = questions_in_file[index]
            external = str(row.get("questionId") or "") if isinstance(row, dict) else ""
            groups.setdefault(external, []).append((bid, b, catalog_fields, index, row))

    # Shuffle across files, keeping conflicting versions of each ID in source order.
    order = list(groups)
    random.shuffle(order)
    for external in order:
        for bid, b, catalog_fields, index, row in groups[external]:
            result = results[str(bid)]
            try:
                v = preview(row)
            except (AttributeError, TypeError, KeyError, ValueError):
                result["errors"].append(index + 1)
                continue
            if not v["external"] or not v["kind"] or not v["stem"].strip():
                result["errors"].append(index + 1)
                continue
            old = one(
                db,
                questions,
                questions.c.org == u["org"],
                questions.c.external == v["external"],
                lock=True,
            )
            if old and old["data"].get("source") == row:
                continue
            if old and (old["state"] == "importing" or not b.get("overwrite")):
                result["errors"].append(index + 1)
                continue
            attrs = {k: v.pop(k) or "" for k in ["kind", "level", "stem"]}
            for key in ("knowledgePoints", "difficulty_name", "difficulty_value"):
                attrs[key] = v.pop(key)
            if v["imageUrls"]:
                result["pending"] += 1
                v["imageBatch"] = bid
            saveq(
                db,
                u,
                dict(
                    **attrs,
                    **catalog_fields,
                    data=dict(**v, source=row),
                    subject="physics",
                    state="importing" if v["imageUrls"] else "published",
                ),
                old,
                bid,
                v["external"],
            )
            result["count"] += 1
    for batch, _ in batches:
        bid = batch["id"]
        results[str(bid)]["errors"].sort()
        change(db, imports, bid, state="committed")
        log(db, u, "import", bid)
    return results


@router.post("/admin/questions/{qid}/images")
def fetch_images(qid: int, ctx=Ctx):
    from .import_images import download, store_image

    db, u = ctx
    admin(u)
    q = getq(db, u, qid)
    if not q["public"] or q["state"] == "importing":
        fail()
    urls = preview(q["data"]["source"])["imageUrls"]
    if len(urls) > 40:
        fail("请分批手工上传题图", 422)
    result = {}
    for i, url in enumerate(urls, 1):
        if str(i) not in q["data"].get("images", {}) and (data := download(url)):
            result[str(i)] = store_image(db, u, data, False)
    return result
