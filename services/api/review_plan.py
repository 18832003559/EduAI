"""Review scheduling. Each archived paper contributes one event per original mistake."""
from datetime import date, timedelta

from sqlalchemy import select

from .db import papers

INTERVALS = (1, 2, 4, 7, 15)
PREFIX = "错题复查"


def origins(data):
    return {int(q["data"]["mistake"]) for q in data.get("items", [])
            if q.get("data", {}).get("mistake")}


def open_reviews(db, org, student_ids, owner):
    """Exclude issued originals even after submission, until archiving releases them."""
    result = {}
    query = select(papers.c.id, papers.c.owner, papers.c.status, papers.c.data).where(
        papers.c.org == org, papers.c.student.in_(student_ids), papers.c.status.not_in(["已归档", "已撤销"])
    )
    for pid, teacher, status, data in db.execute(query):
        for mid in origins(data):
            # Do not expose another teacher's paper or its details on shared manual mistakes.
            result[mid] = dict(reviewState="waiting" if status == "待批改" else "grading",
                               reviewPaper=str(pid)) if teacher == owner else dict(reviewState="busy")
    return result


def after(day, days):
    return (date.fromisoformat(day) + timedelta(days=days)).isoformat()


def step(stage, due, event, promoted):
    day = event["date"]
    total = len(event["items"])
    hits = sum(not a["wrong"] for a in event["items"])
    cap = 15
    if hits == total:
        if day in promoted or not due or day < due:
            return stage, due
        promoted.add(day)
        stage = min(5, stage + 1)
    elif hits * 5 >= total * 4:
        stage, cap = max(0, stage - 1), 3
    elif hits * 5 >= total * 3:
        stage, cap = max(0, stage - 2), 2
    else:
        stage, cap = 0, 1
    if stage == 5:
        return stage, None
    scheduled = after(day, min(INTERVALS[stage], cap))
    return stage, min(due, scheduled) if due and due > day and hits < total else scheduled


def schedule(m, events):
    data = dict(m["data"])
    old = data.get("history", [])
    start = data["date"]
    stage, due, streak = 0, after(start, 1), 0
    promoted, counted = set(), set()
    # Reuse the unchanged prefix, including schedules created before staged reviews.
    same = data.get("scheduleStart", start) == start
    for i, e in enumerate(events):
        prev = old[i] if i < len(old) else {}
        same = same and all(prev.get(k) == e[k] for k in ("paper", "date", "items", "correct"))
        day = e["date"]
        adjustment = data.get("adjustments", {}).get(str(i))
        if adjustment:
            due = adjustment["due"]
            if adjustment.get("restart"):
                stage = streak = 0
        if e["correct"]:
            if day not in counted:
                streak += 1
            counted.add(day)
        else:
            streak = 0
        if same and "afterStage" not in prev:
            stage = min(5, streak)
            # Legacy events have no per-round schedule. Keep the stored final date.
            due = None if stage == 5 else after(day, INTERVALS[stage])
            if e["correct"]:
                promoted.add(day)
            if i == len(old)-1:
                stage, due = min(5, m["streak"] or 0), m["due"]
            continue
        if same:
            if prev.get("promoted"):
                promoted.add(day)
            e.update(prev)
            stage, due = prev["afterStage"], prev["nextDue"]
            continue
        before = stage
        stage, due = step(stage, due, e, promoted)
        e.update(beforeStage=before, afterStage=stage, nextDue=due, promoted=stage > before)
    adjustment = data.get("adjustments", {}).get(str(len(events)))
    if adjustment:
        due = adjustment["due"]
        if adjustment.get("restart"):
            stage = streak = 0
    elif same and len(old) == len(events) and m["status"]:
        stage, due, streak = data.get("stage", min(5, m["streak"] or 0)), m["due"], m["streak"]
    data.update(stage=stage, history=events, scheduleStart=start)
    status = ("复测正确" if events[-1]["correct"] else "复测错误") if events else "待复测"
    return dict(data=data, status=status, due=due, streak=streak)

