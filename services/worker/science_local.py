"""Local rules for science papers. Never infer an answer from the key."""

import re
import unicodedata
from decimal import Decimal, ROUND_HALF_UP

from services.api.answer_markers import unanswered as empty

LABEL = re.compile(r"[（(]\s*(\d{1,2})\s*[）)]")


def layout(q):
    stem = q["stem"]
    matches = []
    for m in LABEL.finditer(stem):
        # References like 由（2）可知 inside (3) are not another question.
        if int(m[1]) == len(matches) + 1:
            matches.append(m)
    if len(matches) > 1 or (matches and not stem[: matches[0].start()].strip()):
        starts = [m.start() for m in matches] + [len(stem)]
        return [
            len(re.findall(r"_{2,}", stem[a:b])) for a, b in zip(starts, starts[1:])
        ]
    return []


def slots(q):
    return len(layout(q)) or len(re.findall(r"_{2,}", q["stem"])) or 1


def split_answer(q, raw):
    """Return only unambiguous positions. None means unknown, not blank."""
    text = str(raw.get("answer") or "").strip()
    count = q["slots"]
    result = [None] * count
    labels = [
        m
        for m in LABEL.finditer(text)
        if not re.search(
            r"(?:由|代入|代人|根据|见|将|据|问|用|把|从|第)\s*$", text[: m.start()]
        )
    ]
    if labels and q.get("blanksByPart"):
        ids = [int(m[1]) for m in labels]
        if len(set(ids)) == len(ids) and all(1 <= n <= count for n in ids):
            for i, m in enumerate(labels):
                end = labels[i + 1].start() if i + 1 < len(labels) else len(text)
                result[ids[i] - 1] = re.sub(
                    r"^(?:[。：:、]|\.(?!\d))\s*", "", text[m.end() : end].strip()
                ).rstrip("。 、")
            return result
    if count == 1:
        return [text]
    aligned = simple_fills(q, text)
    if aligned is not None:
        return aligned
    tokens = re.split(r"[、,，;；\n]", text)
    if len(tokens) == count and not labels and q.get("kind") in ("填空题", "实验题"):
        return [t.strip() for t in tokens]
    parts = raw.get("parts")
    if (
        isinstance(parts, list)
        and len(parts) == count
        and all(isinstance(v, str) for v in parts)
    ):
        # Keep explicitly aligned gaps unless the entire transcription is empty.
        if any(v.strip() for v in parts):
            return [v.strip() for v in parts]
    return result


def choices(text, kind):
    text = unicodedata.normalize("NFKC", text).strip().upper()
    if kind == "判断题":
        for index, values in enumerate(
            (
                ("√", "✓", "对", "正确", "是", "T", "TRUE"),
                ("×", "✗", "错", "错误", "否", "F", "FALSE"),
            )
        ):
            if text.strip(".。") in values:
                return {index}
        return None
    text = re.sub(r"[\s.,、，。;；()]+", "", text)
    if not re.fullmatch("[A-H]+", text):
        return None
    return set(text)


def fixed_guide(q):
    """Only infer equal weights where the paper has no explicit allocation."""
    ref = str(q.get("reference") or "").strip()
    if (
        not q.get("total")
        or not ref
        or q.get("rubric")
        or re.search(
            r"(?:漏选|错选|少选|部分选对|每空|每选)[^。；\n]{0,20}分|\d+(?:\.\d+)?\s*分(?!钟)",
            q["stem"],
        )
    ):
        return None
    if q["kind"] in ("单选题", "多选题", "判断题", "选择题"):
        return dict(localObjective=True)
    if q["kind"] not in ("填空题", "实验题"):
        return None
    widths = q["blanksByPart"] or [1] * q["slots"]
    if not all(widths) or "__" not in q["stem"]:
        return None
    count = sum(widths)
    unit = (Decimal(str(q["total"])) / count).quantize(
        Decimal("0.01"), rounding=ROUND_HALF_UP
    )
    last = Decimal(str(q["total"])) - unit * (count - 1)
    if min(unit, last) <= 0:
        return None
    groups = []
    n = 0
    for width in widths:
        group = []
        for _ in range(width):
            n += 1
            group.append(
                dict(label=f"第{n}空", max=float(last if n == count else unit))
            )
        groups.append(group)
    return dict(criteria=groups, equalBlanks=True)


def simple_fills(q, text):
    """Align a short unnumbered answer only when each expected type is unique."""
    if q.get("blanksByPart") or q.get("kind") != "填空题" or not q.get("equalBlanks"):
        return None

    def category(token):
        for i, pattern in enumerate(
            (r"[A-H]", r"[+-]?\d+(?:\.\d+)?", r"[①-⑳]+", r"[\u4e00-\u9fff]{1,6}")
        ):
            if re.fullmatch(pattern, token):
                return i

    keys = q["reference"].split()
    types = [category(k) for k in keys]
    if (
        len(keys) != q["slots"]
        or None in types
        or len(set(types)) != len(keys)
        or len(keys) < 2
    ):
        return None
    if re.search(r"[、,，;；]\s*[、,，;；]|××|XX|空白|未作答", text):
        return None
    tokens = re.split(r"[、,，;；。\s]+", text.strip(".。 "))
    tokens = [v.rstrip(".") for v in tokens]
    if not tokens or len(tokens) >= len(keys):
        return None
    result = [""] * len(keys)
    last = -1
    for token in tokens:
        t = category(token)
        if t not in types or types.index(t) <= last:
            return None
        last = types.index(t)
        result[last] = token
    return result


def blank_scores(q, text):
    """Resolve only unambiguous, equally weighted blanks in the original transcript."""
    if not q.get("equalBlanks") or q.get("kind") not in ("填空题", "实验题"):
        return {}
    groups = q["criteria"]
    widths = [len(g) for g in groups]

    def tokens(value, count):
        if not value:
            return []
        if count == 1:
            return [value.strip()]
        fields = re.split(r"[、,，;；]", value)
        if len(fields) != count:
            fields = value.split()
        return [v.strip() for v in fields] if len(fields) == count else []

    def align(value):
        if q.get("blanksByPart") and LABEL.search(value):
            parts = split_answer(dict(q, slots=len(groups)), {"answer": value})
            return [tokens(v, n) for v, n in zip(parts, widths)]
        flat = tokens(value, sum(widths))
        rows = []
        for n in widths:
            rows.append(flat[:n])
            flat = flat[n:]
        return rows

    refs, answers = align(q["reference"]), align(text)
    # Only use the alternatives printed immediately after this particular blank.
    stems = re.split(r"_{2,}", q["stem"])[1:]
    if len(stems) != sum(widths):
        stems = []
    offset = 0
    result = {}
    for i, (group, keys, values) in enumerate(zip(groups, refs, answers)):
        prompts = stems[offset : offset + len(group)]
        offset += len(group)
        if len(values) != len(group):
            continue
        for j, (point, value) in enumerate(zip(group, values)):
            if empty(value):
                result[i, j] = 0
                continue
            if len(keys) != len(group) or empty(keys[j]):
                continue
            key = normalize(keys[j])
            value = normalize(value)
            option = re.fullmatch(r"([A-H])[.、](.+)", key)
            if value == key or (option and value in option.groups()):
                result[i, j] = point["max"]
            elif option:
                suffix = prompts[j] if prompts else ""
                prompt = re.match(r"\s*[（(]\s*选填([^）)]+)[）)]", suffix)
                if prompt:
                    choices = re.findall(r'["“]([A-H])[.．、]([^"”]+)["”]', prompt[1])
                    options = {letter: normalize(label) for letter, label in choices}
                    if options.get(option[1]) == option[2] and any(
                        letter != option[1] and value in (letter, label, letter + "." + label)
                        for letter, label in options.items()
                    ):
                        result[i, j] = 0
                elif re.fullmatch(r"[A-H](?:[.、].+)?", value) and value[0] != option[1]:
                    result[i, j] = 0
    return result


def direct(q, raw):
    if not (q.get("localObjective") or q.get("equalBlanks")):
        return None
    ref = q["reference"].strip()
    total = q["total"]
    kind = q["kind"]
    text = str(raw.get("answer") or "").strip()
    if not text or raw.get("status", "written") != "written":
        return None

    def result(value, reason):
        return dict(
            no=q["no"],
            answer=text,
            status="written",
            score=value,
            reason=reason,
            needsReview=value is None,
        )

    if kind in ("单选题", "多选题", "判断题", "选择题"):
        key = choices(ref, kind)
        if not key or (kind == "单选题" and len(key) != 1):
            return result(None, "参考选项格式异常，请核对")
        answer = choices(text, kind)
        if not answer:
            return result(None, "未能确定所选选项，请核对原答")
        if answer == key:
            return result(
                total, "选择正确，得满分" if kind != "判断题" else "判断正确，得满分"
            )
        if kind == "多选题" and answer < key:
            half = (Decimal(str(total)) / 2).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )
            return result(float(half), "漏选且无错选，得一半分")
        return result(
            0, "判断错误" if kind == "判断题" else "含错误选项或选项不符，得 0 分"
        )
    if q.get("blanksByPart"):
        resolved = blank_scores(q, text)
        if len(resolved) == sum(map(len, q["criteria"])):
            return result(float(sum(Decimal(str(v)) for v in resolved.values())), "\n".join(
                f"第{i+1}问第{j+1}空：{v:g}/{q['criteria'][i][j]['max']:g} 分"
                for (i, j), v in resolved.items()
            ))

    if (
        kind != "填空题"
        or q.get("blanksByPart")
        or re.search("精确|保留|近似|有效数字|估读|误差|约为|允许", q["stem"])
    ):
        return None

    def numbers(s):
        return re.split(r"[\s、,，;；]+", unicodedata.normalize("NFKC", s).strip())

    aligned = simple_fills(q, text)
    if aligned and all(not v or v == k for v, k in zip(aligned, ref.split())):
        obtained = sum(
            Decimal(str(g[0]["max"])) for g, v in zip(q["criteria"], aligned) if v
        )
        return result(
            float(obtained),
            "按不同作答类型对齐，请核对空位。\n"
            + "\n".join(
                f"第{i}空：{v or '未作答'}，{g[0]['max'] if v else 0:g}/{g[0]['max']:g} 分"
                for i, (g, v) in enumerate(zip(q["criteria"], aligned), 1)
            ),
        )
    keys = numbers(ref)
    values = numbers(text)
    values = [
        v.rstrip(".。") if re.fullmatch(r"[+-]?\d+[.。]", v) else v for v in values
    ]
    if len(keys) != q["slots"] or len(values) != len(keys):
        return None
    if not all(
        re.fullmatch(r"[+-]?\d+(?:\.\d+)?", v) for v in keys + values if not empty(v)
    ):
        return None
    if any(empty(k) for k in keys):
        return None

    amount = Decimal(0)
    lines = []
    for i, (key, v) in enumerate(zip(keys, values), 1):
        maxval = Decimal(str(q["criteria"][i - 1][0]["max"]))
        if maxval <= 0:
            return None
        correct = not empty(v) and Decimal(v) == Decimal(key)
        if correct:
            amount += maxval
        lines.append(
            f"第{i}空：{'未作答' if empty(v) else '正确' if correct else '数值不符'}，{float(maxval) if correct else 0:g}/{float(maxval):g} 分"
        )
    return result(float(amount), "\n".join(lines))


def normalize(s):
    s = unicodedata.normalize("NFC", s).translate(
        str.maketrans("（）＝，：；＋－／．−", "()=,:;+-/.-")
    )
    return re.sub(r"\s+", "", s)


def locate(source, evidence):
    """Consume ordered excerpts, never normalize digits, signs or decimal points away."""
    if isinstance(evidence, str):
        evidence = [evidence]
    if not isinstance(evidence, list) or not all(isinstance(s, str) for s in evidence):
        return None
    fragments = [
        normalize(v) for s in evidence for v in re.split(r"\.{3,}|…+", s) if v.strip()
    ]
    if not fragments:
        return None
    rest = normalize(source)
    for token in fragments:
        before, found, rest = rest.partition(token)
        if not found:
            return None
        if (
            token[0].isdigit()
            and before
            and (
                before[-1].isdigit() or before[-1] == "-" or re.search(r"\d\.$", before)
            )
        ):
            return None
        if (
            token[-1].isdigit()
            and rest
            and (rest[0].isdigit() or re.match(r"\.\d", rest))
        ):
            return None
    return rest
