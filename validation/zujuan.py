"""Offline zujuan-v1 contract. No URL fetching or database writes."""
import hashlib
import json
import re
from bs4 import BeautifulSoup, Comment, NavigableString

KINDS = {"多选": "multiple_choice", "单选": "single_choice", "填空": "blank",
         "判断": "judgment", "实验": "experiment", "计算": "calculation",
         "作图": "drawing", "简答": "short_answer", "综合": "solution",
         "解答": "solution", "应用": "solution"}
LEVELS = {"容易": "basic", "较易": "basic", "适中": "medium", "较难": "hard", "困难": "hard"}


def array(value):
    return value if isinstance(value, list) else []


def parse_html(value):
    soup = BeautifulSoup(value or "", "html.parser")
    for bad in soup.select("script,style,iframe,object,svg"):
        bad.decompose()
    return soup


def nodes(root):
    for tag in root.children:
        if isinstance(tag, Comment):
            continue
        if isinstance(tag, NavigableString):
            yield {"kind": "text", "value": str(tag)}
        elif tag.name == "img":
            yield {"kind": "image", "src": tag.get("src", ""), "latex": tag.get("latex", "")}
        elif tag.name == "bk":
            yield {"kind": "blank", "index": tag.get("index")}
        elif tag.name == "br":
            yield {"kind": "break"}
        elif tag.name in ("table", "tr", "td", "th", "sup", "sub", "p"):
            yield {"kind": tag.name, "children": list(nodes(tag))}
        else:
            yield from nodes(tag)


def question(row):
    kind = next((v for k, v in KINDS.items() if k in (row.get("type") or "")), None)
    level = LEVELS.get((row.get("difficulty") or {}).get("name"))
    body = parse_html(row.get("stemHtml") or row.get("contentHtml"))
    for table in body.select('table[name="optionsTable"]'):
        table.decompose()
    options = {o["label"]: [{"kind": "text", "value": o.get("text", "")}]
               for o in array(row.get("options")) if o.get("label")}
    for cell in parse_html(row.get("contentHtml")).select('table[name="optionsTable"] td'):
        match = re.match(r"^\s*([A-Z])[．.、]", cell.get_text())
        if match and (cell.img or match[1] not in options):
            options[match[1]] = list(nodes(cell))
    issues = []
    if not kind or not level or not row.get("questionId"):
        issues.append("missing_metadata")
    fields = {}
    for field in ["answer", "analysis"]:
        html = parse_html(row.get(field + "Html"))
        text = (row.get(field + "Text") or "").strip() or html.get_text("\n", strip=True)
        fields[field] = {"text": text, "images": [img.get("src") for img in html.select("img[src]")]}
    answer = fields["answer"]["text"]
    available = bool(answer or fields["answer"]["images"])
    if row.get("answerAvailable", available) != available:
        issues.append("answer_flag_mismatch")
    choices = []
    if kind in ("single_choice", "multiple_choice") and available:
        compact = re.sub(r"[\s、,，]+", "", answer.upper())
        if (not compact or not set(compact) <= options.keys() or len(set(compact)) != len(compact)
                or (kind == "single_choice") != (len(compact) == 1)):
            issues.append("check_options")
        else:
            choices = list(compact)
    return dict(id=str(row.get("questionId") or ""), kind=kind, level=level,
                stem=list(nodes(body)) or [{"kind": "text", "value": row.get("stemText")}],
                options=options, choices=choices, knowledge=array(row.get("knowledgePoints")),
                methods=array(row.get("methods")), issues=issues, source=row,
                answer_status="needs_review" if available else "missing", **fields)


def read(path):
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict) or not isinstance(data.get("questions"), list):
        raise ValueError("expected questions array")
    meta = data.get("meta") or {}
    rows, errors = [], []
    for n, row in enumerate(data["questions"], 1):
        try:
            rows.append(question(row))
        except (TypeError, AttributeError, KeyError, ValueError):
            errors.append(n)
    return dict(version="zujuan-v1", sha256=hashlib.sha256(raw).hexdigest(), meta=meta,
                declared=meta.get("questionCount"), actual=len(data["questions"]),
                rows=rows, errors=errors)

