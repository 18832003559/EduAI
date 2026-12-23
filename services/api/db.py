import os
from pathlib import Path
from datetime import datetime, timezone
from sqlalchemy import (
    BigInteger,
    Integer,
    String,
    Boolean,
    Text,
    JSON,
    DateTime,
    Numeric,
    Column,
    Identity,
    Table,
    MetaData,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    create_engine,
    event,
    select,
)
from sqlalchemy.orm import Session
from fastapi import HTTPException

ROOT = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("EDUAI_DATA", ROOT / ".local"))
DATA.mkdir(parents=True, exist_ok=True)
url = os.getenv("DATABASE_URL", "sqlite:///" + str(DATA / "eduai.db"))
engine = create_engine(url, pool_pre_ping=True)
if engine.dialect.name == "sqlite":

    @event.listens_for(engine, "connect")
    def configure(conn, _):
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=10000")
        conn.execute("PRAGMA journal_mode=WAL")


meta = MetaData()
ID = BigInteger().with_variant(Integer, "sqlite")


def now():
    return datetime.now(timezone.utc)


def col(name, kind=String, **kw):
    return Column(name, kind, **kw)


def ref(name, target, required=True):
    return Column(
        name, ID, ForeignKey(target + ".id"), nullable=not required, index=True
    )


def table(name, *cols, org=True):
    return Table(
        name,
        meta,
        Column("id", ID, Identity(always=True), primary_key=True),
        *([ref("org", "organizations")] if org else []),
        col("created", DateTime(timezone=True), default=now, nullable=False),
        col("version", Integer, default=1, nullable=False),
        *cols
    )


orgs = table("organizations", col("name", unique=True), org=False)
users = table(
    "users",
    col("login"),
    col("name"),
    col("password"),
    col("role"),
    col("status", default="active"),
    UniqueConstraint("org", "login"),
)
sessions = table(
    "sessions",
    ref("user", "users"),
    col("digest", unique=True),
    col("expires", BigInteger),
)
students = table(
    "students",
    col("name"),
    col("number"),
    col("grade"),
    col("book"),
    col("stage"),
    col("subject", default="physics"),
    col("status", default="在读"),
    col("info", JSON),
    UniqueConstraint("org", "number"),
)
assignments = table(
    "teacher_assignments",
    ref("teacher", "users"),
    ref("student", "students"),
    UniqueConstraint("student", "teacher"),
)


def student():
    return ref("student", "students")


def owner():
    return ref("owner", "users")


def payload():
    return col("data", JSON)


notes = table("class_records", student(), owner(), payload())
catalog = table(
    "catalog",
    col("kind"),
    col("name"),
    col("parent", ID),
    col("stage"),
    col("subject"),
    col("grade"),
)
files = table(
    "files",
    owner(),
    ref("student", "students", False),
    col("mime"),
    col("sha"),
    col("name"),
    col("public", Boolean, default=False),
)
imports = table("import_batches", owner(), col("state"), payload())
questions = table(
    "questions",
    owner(),
    col("public", Boolean, index=True),
    col("external"),
    col("state", index=True),
    col("stem", Text),
    col("kind", index=True),
    col("level"),
    col("difficulty_name"),
    col("difficulty_value", Numeric(6, 5, asdecimal=False)),
    CheckConstraint("difficulty_value BETWEEN 0 AND 1"),
    col("grade"),
    col("book"),
    col("chapter"),
    col("subject"),
    payload(),
    UniqueConstraint("org", "external"),
)
knowledge_points = table(
    "knowledge_points",
    col("subject", nullable=False),
    col("stage", nullable=False),
    col("name", nullable=False),
    UniqueConstraint("org", "subject", "stage", "name"),
)
question_points = table(
    "question_points",
    ref("question", "questions"),
    ref("point", "knowledge_points"),
    col("sort_order", Integer, nullable=False),
    UniqueConstraint("org", "question", "point"),
)
history = table(
    "question_versions",
    ref("question", "questions"),
    ref("batch", "import_batches", False),
    payload(),
)
drafts = table("drafts", owner(), payload(), col("state", default="open"))
papers = table(
    "paper_versions",
    owner(),
    student(),
    ref("draft", "drafts"),
    payload(),
    col("status"),
    col("review", JSON),
    col("score", Numeric(9, 2)),
    UniqueConstraint("draft"),
)
edits = table("grading_revisions", owner(), ref("paper", "paper_versions"), payload())
mistakes = table(
    "mistakes",
    student(),
    col("origin"),
    payload(),
    col("status"),
    col("due", index=True),
    col("streak", Integer),
    col("active", Boolean),
    UniqueConstraint("student", "origin"),
)
focus = table(
    "focus_items",
    student(),
    ref("paper", "paper_versions"),
    col("position", Integer),
    payload(),
    UniqueConstraint("paper", "position"),
)
resources = table(
    "resources",
    owner(),
    col("kind"),
    col("name"),
    col("stage"),
    col("feature"),
    col("public", Boolean),
    col("enabled", Boolean),
    payload(),
)
versions = table("resource_versions", ref("resource", "resources"), payload())
models = table(
    "model_configs", col("name"), col("key"), col("enabled", Boolean), payload()
)
jobs = table(
    "jobs",
    owner(),
    ref("student", "students", False),
    col("feature"),
    col("state"),
    col("error"),
    payload(),
    col("result", JSON),
    col("lease", BigInteger),
)
usage = table(
    "model_calls",
    owner(),
    ref("job", "jobs"),
    ref("model", "model_configs"),
    col("receipt"),
    col("feature"),
    col("input", Integer),
    col("output", Integer),
    col("cost", Numeric(20, 8)),
    UniqueConstraint("model", "receipt"),
)
reports = table(
    "diagnoses",
    student(),
    ref("job", "jobs"),
    col("baseline", Boolean),
    payload(),
    UniqueConstraint("job"),
)
audit = table("audit_logs", owner(), col("action"), col("target"))
requests = table(
    "idempotency",
    owner(),
    col("key"),
    col("digest"),
    payload(),
    UniqueConstraint("owner", "key"),
)

from sqlalchemy import Index, ForeignKeyConstraint

# Enforce tenant boundaries even for inserts made outside request handlers.
for t in meta.sorted_tables:
    if t is orgs:
        continue
    t.append_constraint(UniqueConstraint(t.c.org, t.c.id))
    for fk in list(t.foreign_keys):
        target = fk.column.table
        if target is not orgs:
            t.append_constraint(
                ForeignKeyConstraint([t.c.org, fk.parent], [target.c.org, target.c.id])
            )

Index(
    "ix_bank_filters",
    questions.c.org,
    questions.c.state,
    questions.c.grade,
    questions.c.book,
    questions.c.chapter,
    questions.c.kind,
    questions.c.level,
)
Index("ix_review_due", mistakes.c.student, mistakes.c.active, mistakes.c.due)
Index("ix_queue", jobs.c.state, jobs.c.lease)
Index("ix_attempt", papers.c.student, papers.c.status)
Index("ix_question_difficulty", questions.c.org, questions.c.state, questions.c.difficulty_value)
Index("ix_point_questions", question_points.c.org, question_points.c.point, question_points.c.question)


def fail(message="资源不存在", status=404):
    raise HTTPException(status, message)


def one(db, t, *where, lock=False):
    q = select(t).where(*where)
    r = db.execute(q.with_for_update() if lock else q).mappings().first()
    return dict(r) if r else None


def add(db, t, **values):
    return db.execute(t.insert().values(**values).returning(t.c.id)).scalar_one()


def change(db, t, id, version=None, **values):
    q = t.update().where(t.c.id == id)
    if version is not None:
        q = q.where(t.c.version == int(version))
    if db.execute(q.values(**values, version=t.c.version + 1)).rowcount != 1:
        fail("数据已更新，请刷新后重试", 409)


def public(row, *exclude):
    return {
        k: (
            str(v)
            if v is not None
            and k
            in {
                "id",
                "org",
                "owner",
                "student",
                "teacher",
                "parent",
                "job",
                "draft",
                "model",
                "paper",
                "resource",
                "question",
                "batch",
            }
            else v
        )
        for k, v in row.items()
        if k not in {"password", "key", "digest", *exclude}
    }


def scope(db, user, id, lock=False):
    sid = int(id)
    r = one(
        db, students, students.c.id == sid, students.c.org == user["org"], lock=lock
    )
    if not r or not one(
        db,
        assignments,
        assignments.c.teacher == user["id"],
        assignments.c.student == sid,
    ):
        fail()
    return r


def visible(user):
    return (questions.c.org == user["org"]) & (
        (questions.c.owner == user["id"]) | (questions.c.public == True)
    )


def admin(u):
    if u["role"] != "admin":
        fail("需要管理员权限", 403)
