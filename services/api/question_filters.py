import json
import re
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from .db import fail, knowledge_points as points, question_points as links, questions


def coefficient(raw):
    if raw is None or raw == "":
        return None
    try:
        n = Decimal(str(raw))
        if n.is_finite() and 0 <= n <= 1 and round(n, 5) == n:
            return float(n)
    except InvalidOperation:
        pass
    fail("难度系数须在 0 到 1 之间，最多五位小数", 422)


def point_names(value):
    # Older forms saved plain text or a serialized array.
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        value = parsed if isinstance(parsed, list) else re.split(r"[,，、;；\n]", value)
    if not value:
        return []
    if not isinstance(value, list) or any(not isinstance(x, str) for x in value):
        fail("知识点须为名称列表", 422)
    names = list(dict.fromkeys(x.strip() for x in value if x.strip()))
    if len(names) > 100 or any(len(name) > 200 for name in names):
        fail("每题最多 100 个知识点，单个名称最多 200 字", 422)
    return names


def snapshot_fields(row):
    data = row.get("data") or {}
    source = data.get("source") or {}
    difficulty = source.get("difficulty") or {}
    return dict(
        knowledgePoints=point_names(row.get("knowledgePoints", data.get("knowledge", source.get("knowledgePoints")))),
        difficulty_name=row.get("difficulty_name", difficulty.get("name")),
        difficulty_value=coefficient(row.get("difficulty_value", difficulty.get("value"))),
    )


def replace_points(db, org, qid, row, names):
    db.execute(links.delete().where(links.c.org == org, links.c.question == qid))
    if not names:
        return
    stage = "高中" if (row.get("grade") or "").startswith("高") else "初中"
    scope = dict(org=org, subject=row.get("subject") or "physics", stage=stage)
    insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else pg_insert
    db.execute(insert(points).values([dict(**scope, name=n) for n in sorted(names)])
               .on_conflict_do_nothing(index_elements=["org", "subject", "stage", "name"]))
    ids = dict(db.execute(select(points.c.name, points.c.id).filter_by(**scope)
                          .where(points.c.name.in_(names))).all())
    db.execute(links.insert(), [
        dict(org=org, question=qid, point=ids[name], sort_order=i)
        for i, name in enumerate(names)
    ])


def names_for(db, org, ids):
    result = {qid: [] for qid in ids}
    if result:
        query = (select(links.c.question, points.c.name)
                 .join(points, links.c.point == points.c.id)
                 .where(links.c.org == org, links.c.question.in_(result.keys()))
                 .order_by(links.c.sort_order))
        for qid, name in db.execute(query):
            result[qid].append(name)
    return result


def selected_ids(params):
    raw = params.get("knowledgePointIds", [])
    if isinstance(raw, str):
        raw = raw.split(",") if raw else []
    if not isinstance(raw, list) or len(raw) > 100:
        fail("知识点选择无效", 422)
    ids = set()
    for item in raw:
        if not re.fullmatch(r"[1-9][0-9]{0,18}", str(item)) or int(item) >= 2**63:
            fail("知识点编号无效", 422)
        ids.add(int(item))
    return ids


def extend_range(conditions, org, params):
    low = coefficient(params.get("difficultyMin"))
    high = coefficient(params.get("difficultyMax"))
    if low is not None and high is not None and low > high:
        fail("最低难度系数不能超过最高值", 422)
    if low is not None:
        conditions.append(questions.c.difficulty_value >= low)
    if high is not None:
        conditions.append(questions.c.difficulty_value <= high)
    ids = selected_ids(params)
    keyword = params.get("knowledge")
    if ids or keyword:
        matches = select(links.c.question).where(links.c.org == org)
        if ids:
            matches = matches.where(links.c.point.in_(ids))
        if keyword:
            matches = matches.join(points, links.c.point == points.c.id).where(
                points.c.name.contains(keyword, autoescape=True))
        conditions.append(questions.c.id.in_(matches))


def suggestions(db, org, conditions, term, exact=False):
    name = points.c.name
    count = func.count(links.c.question)
    query = (select(points.c.id, name, points.c.stage, count)
             .select_from(points)
             .join(links, links.c.point == points.c.id)
             .join(questions, questions.c.id == links.c.question)
             .where(points.c.org == org, links.c.org == org, *conditions,
                    name == term if exact else name.contains(term, autoescape=True))
             .group_by(points.c.id, name, points.c.stage)
             .order_by((name == term).desc(), count.desc(), name, points.c.id)
             .limit(15))
    return [dict(id=str(pid), name=n, stage=stage, count=total)
            for pid, n, stage, total in db.execute(query)]

