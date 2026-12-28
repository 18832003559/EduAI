"""Compile student-independent scoring guides and apply them to transcriptions."""

from decimal import Decimal
from fastapi import HTTPException
from hashlib import sha256
from tempfile import NamedTemporaryFile
from pathlib import Path
import json
import os
import re

from services.api import admission
from services.api.db import DATA
from services.api.science import SUBJECTS
from packages.ai_core import gateway
from . import marking, science_local as local
import logging

SUBJECT_CODES = {
    "math": "数学",
    "mathematics": "数学",
    "physics": "物理",
    "chemistry": "化学",
    "biology": "生物",
}
LOSS = (
    "概念不清",
    "审题错误",
    "公式运用错误",
    "计算错误",
    "单位错误",
    "步骤不完整",
    "推理错误",
    "表达不规范",
    "实验分析错误",
    "作图错误",
    "未作答",
    "其他",
)

PLAN = """只制定评分细则，不解读学生表现。每题返回一次，严格输出
{"items":[{"no":"1","criteria":[[{"label":"正确列式","max":2},{"label":"代入正确","max":1}],[{"label":"结论正确","max":1}]]}]}。
criteria 外层按题面作答项顺序，内层为该项独立得分点。slots>1 必须严格按 slots 项；单问计算步骤属于同一项。label 写具体判据，限80字。各点满分为正数，最多两位小数，合计等于 total。客观题可只设一个点。缺少评分条件或参考有疑问时用 {"no":"2","review":"具体疑点"}。"""
SCORE = """严格使用 criteria 已定评分点，不改动满分。每题按顺序逐项返回
{"items":[{"no":"1","parts":[{"evidence":"学生原文连续片段","marks":[2,0],"reason":"代入错误"},{"evidence":"","marks":[0],"reason":"未作答"}]}]}。
每个外层项对应一个 part，marks 是该项各得分点的实际得分，顺序与数量严格对应。单项题也返回 parts。缺答项必须保留位置，evidence 为空串，得零分。按题号和小题编号对齐，studentParts 缺项时只据 studentAnswer 定位，禁止补写或改写，不得重复利用同一段作答。每项 reason 简述失分原因。失分时另在题级 lossReason 选一个有明确证据的原因，不确定就留空。无法可靠判定时返回 {"no":"2","review":"具体疑点"}。平均速度题条件充分时附 speedCheck 对象，含 meters,seconds,candidate,unit（m/s 或 km/h）。"""


SCORE += """
equalBlanks 时按题干空位逐一比对给定 reference，空数与小问数可以不同。每个小问只给一个 part，marks 在该小问内按空排列。只有一处作答时，结合题意对齐相应空，没填的空给0。若 reference 已明确给出，按参考评分，不要求重新从原图解题。只有图像必需且无可靠文字依据时才 review。仅摘录 studentAnswer 原样出现的片段，不在 evidence 添加小问序号。"""
SCORE += "失分原因可选：" + "、".join(LOSS)


PLAN += """
分组先看 blanksByPart。若为 [1,2,1,1,1]，外层只有5问，内层分别为1、2、1、1、1个得分点，每空一个点。0表示无填空的整问，按步骤设点。没有小问编号时按每空一组。所有点的 max 相加必须等于本题 total，禁止把多个空合为一个点。"""
SCORE += """
每个 part 增加从1开始的整数 part 序号，严格按 markCounts 数组输出，例 [2,3] 仅返回2问，第一问2个数，第二问3个数。每问仅摘录足以核对的原文，不要复述全文，不转换单位、数学符号或小数。studentParts 中 null 表示位置未知，据原文定位。整题、小问或单空独立的××、大写XX及空串表示未答，缺答的问或空对应的 marks 填0，其他项照常评分。“不会”“不会的”、单叉和算式按实际答案评分，不得作为未答。若提供 correction，优先修正指出的格式问题。"""


def rules(docs, items):
    flow = json.loads(docs["workflow.json"].lstrip("\ufeff"))
    selected = set(flow["common"])
    subjects = set()
    for q in items:
        subjects.add(q["subject"])
        kinds = {
            n
            for pattern, n in flow["types"].items()
            if any(word.strip() in q["kind"] for word in pattern.split("|"))
        }
        selected.update(kinds or flow["types"].values())
    paths = [f"{i:02}/SKILL.md" for i in sorted(selected)]
    for name in sorted(subjects):
        paths.extend([f"学科规则/{name}/SKILL.md", f"评分案例/{name}.md"])
    return dict(skill=docs["SKILL.md"], rules=[docs[k] for k in paths])


def validate(q, row):
    if row.get("review"):
        return dict(review=admission.text(row["review"], 500))
    groups = row.get("criteria")
    admission.check(
        isinstance(groups, list) and 1 <= len(groups) <= 100, "评分细则缺少作答项"
    )
    widths = q.get("blanksByPart") or []
    if (
        not widths
        and q["slots"] > 1
        and len(groups) == 1
        and isinstance(groups[0], list)
        and len(groups[0]) == q["slots"]
    ):
        groups = [[point] for point in groups[0]]
    admission.check(
        len(groups) == q["slots"],
        f"需{q['slots']}组评分细则，收到{len(groups)}组",
    )
    total = Decimal(0)
    clean = []
    for group in groups:
        admission.check(
            isinstance(group, list) and 1 <= len(group) <= 30, "评分点数量异常"
        )
        if widths and widths[len(clean)]:
            admission.check(
                len(group) == widths[len(clean)],
                f"第{len(clean)+1}问应有{widths[len(clean)]}个空，实际{len(group)}点",
            )
        points = []
        for point in group:
            value = admission.amount(point["max"], q["total"])
            admission.check(value, "得分点满分必须为正数")
            total += Decimal(str(value))
            points.append(dict(label=admission.text(point["label"], 160), max=value))
        clean.append(points)
    admission.check(
        total == Decimal(str(q["total"])), f"评分点合计{total}，本题满分{q['total']}"
    )
    return dict(criteria=clean)


def compile_guides(job, docs, questions, source, call):
    pin = job["data"]["grading"]
    default = json.loads(docs["workflow.json"].lstrip("\ufeff"))["defaultSubject"]
    items = []
    for i, q in enumerate(questions):
        original = source[i] if source else q
        data = original.get("data") or {}
        subject = original.get("subject") or data.get("subject") or default
        subject = SUBJECT_CODES.get(str(subject).lower(), subject)
        items.append(
            dict(
                no=q["no"],
                stem=q["stem"],
                reference=q.get("reference") or "",
                rubric=q.get("rubric") or "",
                analysis=data.get("analysis") or "",
                subject=subject if subject in SUBJECTS else default,
                kind=original.get("kind") or data.get("kind") or "",
                slots=local.slots(q),
                blanksByPart=local.layout(q),
                total=q.get("total"),
            )
        )
    folder = DATA / "scoring-guides" / str(job["org"]) / str(job["owner"])
    folder.mkdir(parents=True, exist_ok=True)
    # No student identity, transcript, observations or student scores in the key or cache.
    identity = json.dumps([pin, docs, items], sort_keys=True, ensure_ascii=False)
    digest = sha256(identity.encode()).hexdigest()

    def compile_batch(start):
        group = items[start : start + 8]
        paths = {
            q["no"]: folder / f"{digest}-q{index}.json"
            for index, q in enumerate(group, start)
        }
        guides = {}
        valid = []
        for q in group:
            no = q["no"]
            fixed = local.fixed_guide(q)
            if fixed:
                guides[no] = fixed
                continue
            if paths[no].exists():
                guides[no] = validate(
                    q, json.loads(paths[no].read_text(encoding="utf8"))
                )
            elif q["total"] and q["reference"]:
                valid.append(q)
        pending = valid
        for attempt in range(2):
            if not pending:
                break
            payload = dict(
                stage="rubric", items=pending, output=PLAN, **rules(docs, pending)
            )
            try:
                raw = call(
                    "rubric", str(start) + ("-fix" if attempt else ""), payload, None
                )
                indexed = marking.indexed(raw, [q["no"] for q in pending])
            except HTTPException as exc:
                if "输出截断" not in str(exc.detail):
                    raise
                indexed = {}
            failed = []
            for q in pending:
                no = q["no"]
                try:
                    guides[no] = validate(q, indexed[no])
                except (
                    KeyError,
                    TypeError,
                    AttributeError,
                    ValueError,
                    HTTPException,
                ) as exc:
                    why = (
                        exc.detail
                        if isinstance(exc, HTTPException)
                        else "缺少题号或得分点字段"
                    )
                    logging.warning(
                        "评分细则 题号=%s 校验次数=%d 原因=%s", no, attempt + 1, why
                    )
                    guides[no] = dict(review=why + "，请核对评分细则")
                    failed.append(dict(q, correction=why))
            pending = failed
        # Publish each valid guide independently. An invalid sibling must not
        # change the scale for this question when the next student is graded.
        for q in valid:
            no = q["no"]
            if "criteria" not in guides[no]:
                continue
            path = paths[no]
            with NamedTemporaryFile(
                dir=folder, delete=False, mode="w", encoding="utf8"
            ) as tmp:
                json.dump(guides[no], tmp, ensure_ascii=False)
            try:
                os.link(tmp.name, path)
            except FileExistsError:
                guides[no] = validate(q, json.loads(path.read_text(encoding="utf8")))
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        return guides

    plans = {}
    for _, batch in marking.parallel_batches(
        list(range(0, len(items), 8)), compile_batch
    ):
        plans.update(batch)
    for q, item in zip(questions, items):
        q.pop("criteria", None)
        q.pop("review", None)
        q.update(item, scienceRule=True)
        q.update(
            plans.get(
                q["no"],
                dict(
                    review=(
                        "试卷缺少参考答案，请先核对原题"
                        if not q["reference"]
                        else "试卷缺少本题满分，请核对原题"
                    )
                ),
            )
        )


def score(q, row, parts, grade):
    """Use verified points only. An uncertain subtotal is not a final grade."""
    groups = q["criteria"]
    details = grade.get("parts") or []
    if grade.get("review"):
        return dict(row, reason=str(grade["review"])[:500])
    if not isinstance(details, list):
        details = []
    if len(details) != len(groups):
        if not all(isinstance(x, dict) and type(x.get("part")) is int for x in details):
            return dict(
                row, reason=f"应返回{len(groups)}项，实际{len(details)}项", retry=True
            )
        ids = [x["part"] for x in details]
        if len(set(ids)) != len(ids) or not all(1 <= n <= len(groups) for n in ids):
            return dict(row, reason="分项序号重复或越界", retry=True)
        details = [
            next((x for x in details if x["part"] == i), {})
            for i in range(1, len(groups) + 1)
        ]
    aligned = local.split_answer(
        dict(q, slots=len(groups)), dict(answer=row["answer"], parts=parts)
    )
    resolved = local.blank_scores(q, row["answer"])
    remaining = row["answer"]
    lines, errors, verified = [], [], {}
    earned = Decimal(0)
    for i, (group, detail, source) in enumerate(zip(groups, details, aligned), 1):
        prefix = f"第{i}问" if q.get("blanksByPart") else f"第{i}项"
        maximum = sum(Decimal(str(pt["max"])) for pt in group)
        known = [resolved.get((i - 1, j)) for j in range(len(group))]
        if all(v is not None for v in known):
            subtotal = sum(Decimal(str(v)) for v in known)
            earned += subtotal
            verified[str(i)] = float(subtotal)
            lines.append(prefix + "：" + "，".join(
                f"第{j}空 {v:g}/{pt['max']:g}" for j, (v, pt) in enumerate(zip(known, group), 1)
            ))
            continue
        if source is not None and local.empty(source):
            lines.append(f"{prefix}：未作答，0/{float(maximum):g} 分")
            verified[str(i)] = 0
            continue
        if not isinstance(detail, dict) or detail.get("part", i) != i:
            errors.append(prefix + "序号不符")
            continue
        evidence = detail.get("evidence")
        if source is None and (
            (not evidence and detail.get("marks") == [0] * len(group))
            or (
                isinstance(evidence, str)
                and evidence.strip()
                and local.empty(evidence)
                and evidence.strip() in remaining
            )
        ):
            lines.append(f"{prefix}：未作答，0/{float(maximum):g} 分")
            continue
        after = local.locate(remaining, evidence)
        if after is None or (
            source is not None
            and local.locate(source, evidence) is None
            and local.locate(
                source,
                (
                    re.sub(r"^\s*[（(]\d+[)）][.。]?\s*", "", evidence)
                    if isinstance(evidence, str)
                    else None
                ),
            )
            is None
        ):
            errors.append(prefix + "引用与原答不符，请逐字摘录")
            continue
        marks = detail.get("marks")
        if not isinstance(marks, list) or len(marks) != len(group):
            errors.append(
                f"{prefix}需{len(group)}个得分点，收到{len(marks) if isinstance(marks,list) else 0}个"
            )
            continue
        values = []
        for j, (mark, pt) in enumerate(zip(marks, group)):
            try:
                value = admission.amount(mark, pt["max"]) if known[j] is None else known[j]
            except (HTTPException, TypeError, ValueError):
                value = None
            values.append(value)
        marks = values
        if q.get("equalBlanks") and source and len(group) > 1:
            split = re.split(r"[、,，;；]", source)
            if len(split) != len(group):
                split = source.split()
            if len(split) == len(group):
                marks = [0 if local.empty(v) else mark for v, mark in zip(split, marks)]
            elif re.search(r"(?:^|\s)(?:××|XX)(?:\s|$)", source):
                errors.append(prefix + "未答空位置不清")
                continue
        remaining = after
        if None in marks:
            errors.append(prefix + "分值缺失或超出评分点满分")
            if q.get("equalBlanks"):
                for j, v in enumerate(marks):
                    if v is not None:
                        resolved[i - 1, j] = v
            continue
        subtotal = sum(Decimal(str(v)) for v in marks)
        earned += subtotal
        verified[str(i)] = float(subtotal)
        labels = "，".join(
            f'{pt["label"]} {v:g}/{pt["max"]:g}' for v, pt in zip(marks, group)
        )
        why = str(detail.get("reason") or "")[:160]
        lines.append(
            f"{prefix}（{float(subtotal):g}/{float(maximum):g}）：{labels}。{why}"
        )
    for i, group in enumerate(groups, 1):
        if str(i) in verified or not any((i - 1, j) in resolved for j in range(len(group))):
            continue
        for j in range(len(group)):
            v = resolved.get((i - 1, j))
            if v is not None:
                earned += Decimal(str(v))
                lines.append(f"第{i}问第{j+1}空已核实 {v:g} 分")
            else:
                lines.append(f"第{i}问第{j+1}空待核")
    if not verified and not errors:
        errors.append("未定位到实际作答，请检查题号及引用")
    if "speedCheck" in grade:
        check = gateway.verify_calculation(grade)
        if "差异" in check or check == "未核验":
            errors.append(check)
        else:
            lines.append(check)
    if errors:
        return dict(
            row,
            reason=(
                "；".join(errors)
                + "\n已核实小计 "
                + f"{float(earned):g} 分，余项待核。\n"
                + "\n".join(lines)
            )[:11500],
            retry=True,
            partialScore=float(earned),
            verified=verified,
        )
    result = dict(
        row, score=float(earned), reason="\n".join(lines)[:11500], needsReview=False
    )
    loss = grade.get("lossReason")
    if earned < Decimal(str(q["total"])) and loss in LOSS:
        result.update(
            lossReason=loss, reason=(result["reason"] + "\n失分原因：" + loss)[:11600]
        )
    return result
