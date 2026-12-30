"""Answer checks for original and variant batches only."""
from decimal import Decimal as D, DecimalException
import re

from fastapi import HTTPException
from services.api.physics_checks import calculate

class CandidateRejected(HTTPException):
    """Only content checks may trigger automatic regeneration."""


# Canonical units are case-sensitive. Unknown expressions go to arbitration.
UNITS = {}
for base, scales in {
    "": {"": 1, "%": ".01"},
    "m": {"m":1, "km":1000, "cm":".01", "mm":".001"},
    "s": {"s":1, "min":60, "h":3600, "ms":".001"},
    "kg": {"kg":1, "g":".001", "mg":".000001"},
    "m²": {"m²":1, "cm²":"1e-4", "mm²":"1e-6"},
    "m³": {"m³":1, "cm³":"1e-6", "L":".001", "mL":"1e-6"},
    "kg/m³": {"kg/m³":1, "g/cm³":1000, "g/mL":1000, "kg/L":1000, "g/L":1},
    "m/s": {"m/s":1, "km/h":D(1)/D("3.6"), "cm/s":".01"},
    "N": {"N":1, "kN":1000, "mN":".001"},
    "Pa": {"Pa":1, "kPa":1000, "MPa":1000000, "N/m²":1},
    "A": {"A":1, "mA":".001", "μA":"1e-6"},
    "V": {"V":1, "mV":".001", "kV":1000},
    "Ω": {"Ω":1, "kΩ":1000, "MΩ":1000000},
    "W": {"W":1, "kW":1000, "mW":".001"},
    "J": {"J":1, "kJ":1000, "kW·h":3600000, "kWh":3600000},
    "m/s²": {"m/s²":1, "N/kg":1},
}.items():
    for unit, scale in scales.items():
        UNITS[unit] = (base, D(scale))

ALIASES = {
    "千克/立方米":"kg/m³","克/立方厘米":"g/cm³","米/秒":"m/s","千米/小时":"km/h",
    "千克":"kg","克":"g","立方厘米":"cm³","立方米":"m³","厘米":"cm","米":"m",
    "千米":"km","秒":"s","分钟":"min","小时":"h","牛顿":"N","牛":"N","安培":"A",
    "伏特":"V","欧姆":"Ω","帕斯卡":"Pa","焦耳":"J","瓦特":"W",
}
NUMBER = r"[+-]?(?:\d{1,32}(?:\.\d{0,32})?|\.\d{1,32})(?:[eE][+-]?\d{1,2})?"
UNIT = "|".join(map(re.escape,sorted((set(UNITS)|set(ALIASES))-{""},key=len,reverse=True)))
GIVEN = re.compile(rf"(?<![\w.])({NUMBER})\s*({UNIT})(?![a-zA-Z/²³])",re.ASCII)


def choice(text):
    text = re.sub(r"^(?:正确)?答案(?:是|为)?[:：]?|^选(?:项)?|选项$","",re.sub(r"\s+","",text)).upper()
    if not re.fullmatch(r"[A-D](?:[、,，和]?[A-D])*",text):
        return ""
    letters = re.findall("[A-D]",text)
    return "".join(sorted(letters)) if len(set(letters)) == len(letters) else ""


def normalize_units(s):
    return (s.replace("−","-").replace("＾","^").replace("m^3","m³").replace("m^2","m²")
            .replace("m3","m³").replace("m2","m²").replace("s^2","s²").replace("s2","s²"))


def quantity(text):
    if not isinstance(text,str) or len(text)>160:
        return None
    text = normalize_units(text.strip().strip("$").strip().rstrip("。"))
    text = re.sub(r"\\(?:d?frac)\{(-?\d+)\}\{(\d+)\}",r"\1/\2",text)
    text = re.sub(r"\\(?:mathrm|text)\{([^{}]+)\}",r"\1",text).replace("\\,", " ")
    text = re.sub(r"(?:×|\\times)\s*10\^\{?([+-]?\d{1,2})\}?",r"e\1",text)
    match = re.fullmatch(rf"({NUMBER})(?:\s*/\s*(\d{{1,32}}))?\s*(.*)",text)
    if not match:
        return None
    num, den, unit = match.groups()
    unit = re.sub(r"\s+", "",unit)
    key = ALIASES.get(unit,unit)
    if key not in UNITS or den and not int(den):
        return None
    base, scale = UNITS[key]
    return D(num)/D(den or 1)*scale, base


def close(a,b):
    return abs(a-b) <= max(abs(a),abs(b))*D("1e-9")


def equivalent(kind,a,b):
    if not all(isinstance(s,str) and s.strip() for s in (a,b)):
        return False
    if kind in ("单选题","多选题"):
        left = choice(a)
        return bool(left and left==choice(b) and (len(left)==1)==(kind=="单选题"))
    if a.strip()==b.strip():
        return True
    x,y = quantity(a),quantity(b)
    return bool(x and y and x[1]==y[1] and close(x[0],y[0]))


def calculation_issue(raw):
    """Model-provided arithmetic is a cross-check, never proof of the givens."""
    checks = []
    if "calculation" in raw:
        checks.append(raw["calculation"])
    if "speedCheck" in raw:
        speed = raw["speedCheck"]
        if not isinstance(speed,dict):
            return "速度复算参数不完整"
        checks.append(dict(model="全程平均速度",inputs=[speed.get("meters"),speed.get("seconds")],
                           value=speed.get("candidate"),unit=speed.get("unit")))
    for c in checks:
        try:
            inputs = c["inputs"]
            if not isinstance(inputs,list) or not 1<=len(inputs)<=32 or any(type(n) not in (int,float) for n in inputs):
                raise ValueError
            value,unit = calculate(c["model"],*inputs)
            if not equivalent("计算题",str(value)+unit,str(c["value"])+c["unit"]):
                raise ValueError
        except (ValueError,KeyError,TypeError,DecimalException,OverflowError):
            return "专项复算参数、数值或单位不一致"
    return ""


# Restrict automatic corrections to simple, single-goal questions with explicit givens.
RULES = [
    ("密度","kg","m³","kg/m³","ρ = m / V","密度"),
    ("平均速度|速度|速率","m","s","m/s","v = s / t","全程平均速度"),
    ("路程","m/s","s","m","s = vt","路程"),
    ("距离","m/s","s","m","s = vt / 2","回声测距"),
    ("电流","V","Ω","A","I = U / R","/"),
    ("电压","A","Ω","V","U = IR","*"),
    ("电阻","V","A","Ω","R = U / I","/"),
    ("电功率|功率","V","A","W","P = UI","*"),
    ("压强","N","m²","Pa","p = F / S","/"),
    ("功率","J","s","W","P = W / t","/"),
    ("电功|电能","W","s","J","W = Pt","*"),
]


def direct_result(q):
    stem = normalize_units(q["stem"])
    if q["kind"] not in ("计算题","填空题","应用题") or q.get("figure") or q.get("options"):
        return None
    if re.search(r"如图|空心|混合|容器|停留|往返|串联|并联|额定|误差|约为|保留|精确|取整|分别|第[一二]问|[（(][12][）)]",stem):
        return None
    matches = list(GIVEN.finditer(stem))
    if len(matches)!=2 or re.search(r"[\d×/^负]|[一二三四五六七八九十]分之",GIVEN.sub("",stem)):
        return None
    givens = {}
    for m in matches:
        value,unit = quantity(m.group())
        if value<=0 or unit in givens:
            return None
        givens[unit]=value
    tail = stem[matches[-1].end():]
    for goal,x,y,unit,formula,op in RULES:
        if set(givens)!={x,y} or not re.search(rf"(?:求|问|则|计算|的)(?:[^，。；？]{{0,16}})(?:{goal})(?:大小)?(?:为|是|有|多少|多大|多快|[？。?：: _])*?$",tail):
            continue
        if op=="回声测距" and not re.search("回声|回音",stem):
            continue
        a,b = givens[x],givens[y]
        if op not in ("*", "/"):
            result,unit=calculate(op,a,b)
        elif op=="/":
            result=a/b
        else:
            result=a*b
        if len(result.normalize().as_tuple().digits)>12:
            return None
        answer = f"{result.normalize():f} {unit}"
        return answer,f"已知 {a.normalize():f} {x}、{b.normalize():f} {y}，由 {formula} 得 {answer}。"
    return None


def resolve(q,raw,blind,arbitrate):
    """Only return checked fields. The judge cannot change the question or its source."""
    kind = q["kind"]
    solved = blind.get("status")=="solved"
    same = solved and equivalent(kind,q["answer"],blind.get("answer"))
    issue = calculation_issue(raw)
    q["blindAnalysis"] = blind["analysis"] if solved else "独立解题未能确定答案"
    if same and not issue:
        q["verification"]="答案等价，独立核验通过"
        return
    reason = issue or ("盲解答案不同" if solved else "独立解题未能确定答案")
    tool = direct_result(q)
    if tool and solved:
        answer,analysis = tool
        # A matching independent solution guards against misreading the stem.
        if any(equivalent(kind,answer,x) for x in (q["answer"],blind["answer"])):
            q.update(answer=answer,analysis=analysis,verification="题干条件复算通过")
            if q.get("rubric"):
                q["rubric"]=[f"正确列式并计算得 {answer}，单位正确，共 {q['points']} 分。"]
            return
    verdict = arbitrate(reason,tool)
    if not isinstance(verdict,dict) or verdict.get("status")!="resolved":
        raise CandidateRejected(422, reason+"，仲裁未能确认唯一答案")
    answer,analysis = verdict.get("answer"),verdict.get("analysis")
    if not all(isinstance(x,str) and x.strip() for x in (answer,analysis)):
        raise CandidateRejected(422, reason+"，仲裁答案或解析不完整")
    answer = answer.strip()
    if kind in ("单选题","多选题"):
        answer = choice(answer)
        if not equivalent(kind,answer,answer):
            raise CandidateRejected(422, "仲裁选项无效")
    if "【题图" in answer or "<img" in answer.lower():
        raise CandidateRejected(422, "仲裁答案需完整独立")
    if tool and not equivalent(kind,answer,tool[0]):
        raise CandidateRejected(422, "仲裁结果与题干复算不一致")
    if q.get("rubric"):
        rubric = verdict.get("rubric")
        if not isinstance(rubric,list) or not rubric or not all(isinstance(x,str) and x.strip() for x in rubric):
            raise CandidateRejected(422, "仲裁未提供有效评分依据")
        q["rubric"]=rubric
    q.update(answer=answer, analysis=analysis.strip(), verification="AI 仲裁已核验并同步答案与解析")
