import hashlib, secrets, time, hmac, json, re
from fastapi import Depends, Request, Response, APIRouter
from .db import *
from .review_plan import open_reviews
from sqlalchemy import or_, cast, func
from datetime import date

router = APIRouter()


PASSWORD_RULE = "密码需 6 至 128 个字符，且包含英文字母和数字"


def valid_new_password(password):
    return (
        isinstance(password, str)
        and 6 <= len(password) <= 128
        and re.search("[A-Za-z]", password) is not None
        and re.search("[0-9]", password) is not None
    )


def hashpw(password, salt=None):
    # Existing passwords are verified with their stored salt under the old policy.
    if salt is None and not valid_new_password(password):
        fail(PASSWORD_RULE, 422)
    if not isinstance(password, str) or not 6 <= len(password) <= 128:
        fail("密码长度不符合要求", 422)
    salt = salt or secrets.token_hex(16)
    return (
        salt
        + ":"
        + hashlib.scrypt(password.encode(), salt=salt.encode(), n=16384, r=8, p=1).hex()
    )


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def transaction():
    with Session(engine) as db, db.begin():
        yield db


def current(request: Request, db=Depends(transaction)):
    s = one(
        db,
        sessions,
        sessions.c.digest == digest(request.cookies.get("eduai", "")),
        sessions.c.expires > time.time(),
    )
    if s:
        user = one(
            db,
            users,
            users.c.id == s["user"],
            users.c.org == s["org"],
            users.c.status == "active",
        )
        if user:
            return db, user
    fail("请重新登录", 401)


Ctx = Depends(current)


def once(db, u, r, body, fn):
    key = r.headers.get("Idempotency-Key")
    if not key or len(key) > 128:
        fail("需要请求标识", 422)
    sig = digest(r.url.path + json.dumps(body, sort_keys=True))
    old = one(db, requests, requests.c.owner == u["id"], requests.c.key == key)
    if old:
        if old["digest"] != sig:
            fail("请求标识冲突", 409)
        return old["data"]
    result = fn()
    add(db, requests, org=u["org"], owner=u["id"], key=key, digest=sig, data=result)
    return result


def log(db, u, action, target):
    add(db, audit, org=u["org"], owner=u["id"], action=action, target=str(target))


def shared_papers(u):
    return select(papers.c.id).where(
        papers.c.owner == u["id"], papers.c.org == u["org"]
    )


def allowed_mistakes(u):
    return or_(
        mistakes.c.origin.not_like("%:%"),
        mistakes.c.origin.in_(
            select(mistakes.c.origin)
            .select_from(
                mistakes.join(
                    papers, mistakes.c.origin.like(cast(papers.c.id, String) + ":%")
                )
            )
            .where(papers.c.owner == u["id"])
        ),
    )


def rows(db, t, *clauses):
    return [
        dict(x)
        for x in db.execute(
            select(t).where(*clauses).order_by(t.c.id.desc())
        ).mappings()
    ]


def fields(b, *keys):
    out = {k: str(b.get(k) or "").strip() for k in keys}
    if not all(out.values()):
        fail("请填写必填项", 422)
    return out


@router.post("/auth/login")
def login(body: dict, response: Response, db=Depends(transaction)):
    spaces = db.execute(select(orgs.c.id).limit(2)).scalars().all()
    if len(spaces) != 1:
        fail("请检查系统初始化状态，多个数据空间需先迁移", 409)
    u = one(
        db,
        users,
        users.c.org == spaces[0],
        users.c.login == str(body.get("login", "")).strip(),
        users.c.status == "active",
    )
    password = body.get("password", "")
    if not u or not isinstance(password, str) or not 6 <= len(password) <= 128 or not hmac.compare_digest(
        hashpw(password, u["password"].split(":")[0]), u["password"]
    ):
        fail("账号或密码错误", 401)
    token = secrets.token_urlsafe(32)
    add(
        db,
        sessions,
        org=u["org"],
        user=u["id"],
        digest=digest(token),
        expires=int(time.time()) + 43200,
    )
    response.set_cookie(
        "eduai",
        token,
        httponly=True,
        samesite="strict",
        secure=os.getenv("COOKIE_SECURE") == "1",
        max_age=43200,
    )
    return public(u)


@router.post("/auth/logout")
def logout(request: Request, response: Response, ctx=Ctx):
    ctx[0].execute(
        sessions.delete().where(sessions.c.digest == digest(request.cookies["eduai"]))
    )
    response.delete_cookie("eduai")
    return {}


@router.get("/me")
def me(ctx=Ctx):
    return public(ctx[1])


@router.get("/admin/users")
def list_users(ctx=Ctx):
    db, u = ctx
    admin(u)
    return [
        public(x)
        for x in rows(db, users, users.c.org == u["org"], users.c.status != "deleted")
    ]


@router.post("/admin/users")
def save_user(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    org = u["org"]
    one(db, orgs, orgs.c.id == org, lock=True)
    v = fields(b, "name", "login", "status")
    v["role"] = b.get("role", "teacher")
    if not b.get("id") and v["role"] != "teacher":
        fail("只能新增教师账号", 409)
    if v["role"] not in ["admin", "teacher"] or v["status"] not in [
        "active",
        "disabled",
        "deleted",
    ]:
        fail("无效角色或状态", 422)
    if b.get("password"):
        v["password"] = hashpw(b["password"])
    if b.get("id"):
        uid = int(b["id"])
        old = one(
            db,
            users,
            users.c.org == org,
            users.c.id == uid,
            users.c.status != "deleted",
        )
        if not old:
            fail()
        if old["role"] != v["role"]:
            fail("账号角色不可更改", 409)
        if old["role"] == "admin" and v["status"] != "active":
            fail("唯一管理员不能停用或删除", 409)
        if b.get("transfer"):
            target = int(b["transfer"])
            if uid == target or not one(
                db,
                users,
                users.c.org == org,
                users.c.id == target,
                users.c.status == "active",
            ):
                fail("移交对象无效", 422)
            db.execute(
                assignments.update()
                .where(assignments.c.teacher == uid)
                .values(teacher=target)
            )
            log(db, u, "transfer", f"{uid}->{target}")
        if v["status"] == "deleted" and one(
            db, assignments, assignments.c.teacher == uid
        ):
            fail("请先移交学生", 409)
        change(db, users, uid, b["version"], **v)
        if "password" in v or v["role"] != old["role"] or v["status"] != "active":
            db.execute(sessions.delete().where(sessions.c.user == uid))
    else:
        if "password" not in v:
            fail("请设置密码", 422)
        uid = add(db, users, org=org, **v)
    log(db, u, "user", uid)
    return {"id": str(uid)}


@router.get("/students")
def list_students(ctx=Ctx):
    db, u = ctx
    ids = select(assignments.c.student).where(assignments.c.teacher == u["id"])
    visible = rows(db, students, students.c.org == u["org"], students.c.id.in_(ids))
    result = {
        s["id"]: dict(public(s), mistakeCount=0, dueCount=0, reportCount=0,
                      lastReport=None, lastScore=None, lastTotal=None)
        for s in visible
    }
    if not result:
        return []
    occupied = open_reviews(db, u["org"], result.keys(), u["id"])
    counts = select(
        mistakes.c.student, func.count(), func.count().filter(
            mistakes.c.due <= date.today().isoformat(),
            mistakes.c.id.not_in(occupied.keys()),
            mistakes.c.data["paused"].as_boolean().is_not(True)
        )
    ).where(
        mistakes.c.org == u["org"], mistakes.c.student.in_(result.keys()),
        mistakes.c.active == True, allowed_mistakes(u)
    ).group_by(mistakes.c.student)
    for sid, count, due in db.execute(counts):
        result[sid]["mistakeCount"] = count
        if result[sid]["status"] == "在读":
            result[sid]["dueCount"] = due
    diagnoses = select(
        reports.c.student, func.count(), func.max(reports.c.created)
    ).where(
        reports.c.org == u["org"], reports.c.student.in_(result.keys()),
        reports.c.job.in_(select(jobs.c.id).where(jobs.c.owner == u["id"]))
    ).group_by(reports.c.student)
    for sid, count, latest in db.execute(diagnoses):
        result[sid].update(reportCount=count, lastReport=latest.date().isoformat())
    latest_papers = select(func.max(papers.c.id)).where(
        papers.c.org == u["org"], papers.c.owner == u["id"],
        papers.c.student.in_(result.keys()), papers.c.status == "已归档",
        papers.c.score.is_not(None)
    ).group_by(papers.c.student)
    scores = select(papers.c.student, papers.c.score, papers.c.data["items"]).where(papers.c.id.in_(latest_papers))
    for sid, score, items in db.execute(scores):
        result[sid]["lastTotal"] = round(sum(float(q["points"]) for q in items), 2)
        result[sid]["lastScore"] = score
    return list(result.values())


@router.post("/students")
def save_student(b: dict, ctx=Ctx):
    db, u = ctx
    v = fields(b, "name", "number", "grade", "book", "stage", "status")
    info = b.get("info", {})
    if not isinstance(info, dict):
        fail("学生信息格式错误", 422)
    renewals = info.get("renewals", 0)
    if type(renewals) is not int or not 0 <= renewals <= 9007199254740991:
        fail("续费次数须为非负整数", 422)
    v["info"] = dict(info, renewals=renewals)
    if b.get("id"):
        sid = scope(db, u, b["id"], True)["id"]
        change(db, students, sid, b["version"], **v)
    else:
        sid = add(db, students, org=u["org"], **v)
        add(db, assignments, org=u["org"], teacher=u["id"], student=sid)
    log(db, u, "student", sid)
    return {"id": str(sid)}


def remove_unused_student_files(hashes):
    # Content hashes can be shared by other students, questions and organizations.
    import logging
    import re

    with Session(engine) as db:
        for sha in hashes:
            if not re.fullmatch("[a-f0-9]{64}", sha):
                continue
            if not one(db, files, files.c.sha == sha):
                try:
                    (DATA / sha).unlink(missing_ok=True)
                except OSError:
                    logging.warning("学生附件清理失败，请检查存储目录权限")


@router.delete("/students/{sid}")
def remove_student(sid: int, ctx=Ctx):
    db, u = ctx
    scope(db, u, sid, True)
    org = u["org"]

    def linked(table):
        return (table.c.org == org) & (table.c.student == sid)

    if one(db, assignments, linked(assignments), assignments.c.teacher != u["id"]):
        fail("学生仍关联其他老师，无法永久删除", 409)
    job_rows = db.execute(
        select(jobs.c.id, jobs.c.state).where(linked(jobs)).with_for_update()
    ).all()
    if any(state == "running" for _, state in job_rows):
        fail("该学生有正在执行的 AI 任务，请在任务结束后再删除", 409)

    # Explicit student drafts include unfinished retests. Finalized papers also
    # reference drafts that were created before the student was selected.
    paper_ids = select(papers.c.id).where(linked(papers))
    draft_ids = list(db.scalars(select(papers.c.draft).where(linked(papers))))
    db.execute(edits.delete().where(edits.c.org == org, edits.c.paper.in_(paper_ids)))
    db.execute(focus.delete().where(linked(focus)))
    db.execute(papers.delete().where(linked(papers)))
    db.execute(
        drafts.delete().where(
            drafts.c.org == org,
            or_(
                drafts.c.id.in_(draft_ids),
                (drafts.c.state == "open")
                & (cast(drafts.c.data["student"].as_string(), String) == str(sid)),
            ),
        )
    )

    # Only generated retest questions belong to this student. Originals stay put.
    origins = select(cast(mistakes.c.id, String)).where(linked(mistakes))
    variants = select(questions.c.id).where(
        questions.c.org == org,
        questions.c.public.is_(False),
        cast(questions.c.data["mistake"].as_string(), String).in_(origins),
    )
    for table in (question_points, history):
        db.execute(
            table.delete().where(table.c.org == org, table.c.question.in_(variants))
        )
    db.execute(questions.delete().where(questions.c.id.in_(variants)))
    for table in (mistakes, notes, reports):
        db.execute(table.delete().where(linked(table)))

    # Billing receipts require a job FK. Strip all student content and keep
    # only an inaccessible accounting record for billed jobs.
    billed = select(usage.c.job).where(usage.c.org == org)
    db.execute(jobs.delete().where(linked(jobs), jobs.c.id.not_in(billed)))
    db.execute(
        jobs.update()
        .where(linked(jobs))
        .values(
            student=None,
            data={},
            result=None,
            error=None,
            lease=None,
            state="purged",
            version=jobs.c.version + 1,
        )
    )
    hashes = set(db.scalars(select(files.c.sha).where(linked(files))))
    db.execute(files.delete().where(linked(files)))
    db.execute(assignments.delete().where(linked(assignments)))
    db.execute(students.delete().where(students.c.org == org, students.c.id == sid))
    log(db, u, "delete_student", sid)
    if hashes:
        event.listen(
            db, "after_commit", lambda _: remove_unused_student_files(hashes), once=True
        )
    return {}


@router.get("/students/{sid}")
def profile(sid: int, ctx=Ctx):
    db, u = ctx
    s = scope(db, u, sid)
    out = {"student": public(s)}
    for name, t in [
        ("notes", notes),
        ("reports", reports),
        ("focus", focus),
        ("exams", papers),
        ("mistakes", mistakes),
    ]:
        where = [t.c.student == sid, t.c.org == u["org"]]
        if t is papers:
            where.append(t.c.owner == u["id"])
        if t is focus:
            where.append(t.c.paper.in_(shared_papers(u)))
        if t is mistakes:
            where.append(allowed_mistakes(u))
        if t is reports:
            where.append(t.c.job.in_(select(jobs.c.id).where(jobs.c.owner == u["id"])))
        out[name] = [public(x) for x in rows(db, t, *where) if x.get("active", True)]
    occupied = open_reviews(db, u["org"], [sid], u["id"])
    out["reviewDate"] = date.today().isoformat()
    for m in out["mistakes"]:
        m.update(occupied.get(int(m["id"]), {}))
    return out


@router.post("/students/{sid}/notes")
def save_note(sid: int, b: dict, ctx=Ctx):
    db, u = ctx
    scope(db, u, sid)
    fields(b, "date", "content")
    if b.get("id"):
        if not one(db, notes, notes.c.id == int(b["id"]), notes.c.student == sid):
            fail()
        change(db, notes, int(b["id"]), b["version"], data=b)
    else:
        add(db, notes, org=u["org"], owner=u["id"], student=sid, data=b)
    return {}


@router.get("/catalog")
def directory(ctx=Ctx):
    db, u = ctx
    return [public(x) for x in rows(db, catalog, catalog.c.org == u["org"])]


@router.post("/catalog")
def create_entry(b: dict, ctx=Ctx):
    db, u = ctx
    admin(u)
    parent = int(b["parent"]) if b.get("parent") else None
    if parent and not one(
        db, catalog, catalog.c.org == u["org"], catalog.c.id == parent
    ):
        fail()
    return {
        "id": str(
            add(
                db,
                catalog,
                org=u["org"],
                parent=parent,
                subject="physics",
                **fields(b, "kind", "stage", "grade", "name"),
            )
        )
    }


@router.post("/me/password")
def password_change(b: dict, ctx=Ctx):
    db, u = ctx
    old = b.get("old")
    if not isinstance(old, str) or not 6 <= len(old) <= 128 or not hmac.compare_digest(
        hashpw(old, u["password"].split(":")[0]), u["password"]
    ):
        fail("当前密码不正确", 403)
    change(db, users, u["id"], u["version"], password=hashpw(b.get("password")))
    db.execute(sessions.delete().where(sessions.c.user == u["id"]))
    log(db, u, "password", u["id"])
    return {}
