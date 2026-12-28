"""Build the two workbench resources from nine local catalogue exports."""
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOOKS = ["八年级上册","八年级下册","九年级全一册"] + [
    kind+"-第"+i+"册" for kind in ("必修","选择性必修") for i in "一二三"]
# Discipline per textbook chapter, in source order.
AREAS = [
    "力学 声学 热学 光学 光学 力学","力学 力学 力学 力学 力学 力学",
    "热学 热学 电学 电学 电学 电学 电学 电磁学 电磁学 能源",
    "力学 力学 力学 力学","力学 力学 力学 力学","电学 电学 电学 电学 电磁学",
    "力学 力学 波动 光学","电磁学 电磁学 电磁学 电磁学 传感器","热学 热学 热学 近代物理 近代物理"]
ALIASES = {
    "刻度尺的读数": "长度读数",
    "秒表的使用和读数": "停表读数",
    "参照物的概念": "参照物",
    "速度的定义式v=s/t": "速度定义",
    "速度单位及换算": "速度换算"
}
TASKS = [
    ("实验|探究|测量|测定|验证","辨认自变量和观测量，检查操作、对照、数据处理和误差方向"),
    ("图像|图象|曲线","先读横纵轴、单位和区间，依据图上数据解释变化，区分点值和变化量"),
    ("作图|画出|示意图","检查基准、方向、标注与题设约束，按关键图元逐项评分"),
    ("计算|求解|估算|公式|利用|应用","界定对象和适用条件，列关系式、代入并检验单位与数量级"),
    ("判断|比较|辨析|区分","固定比较条件，逐项给出证据并检验反例")]
NOTES = {
    "平均速度的计算":"总路程除以对应总时间，计入途中停留。检查是否把分段速度直接平均。",
    "不同参照物下描述运动":"指定研究对象和参照物，比较相对位置是否随时间改变。",
    "欧姆定律的简单计算":"同一段导体同一状态下 I=U/R，核对电压所跨两端与电流路径。",
    "平均速度":"位移除以相应时间间隔，标明正方向，区分路程与位移。",
    "牛顿第二定律的初步应用":"在惯性系中对质量不变的对象列合力 F=ma，核对方向和受力对象。",
    "动量守恒定律的初步应用":"划定系统与过程，核对外力冲量是否为零或可忽略，统一正方向。"}

def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def title(item):
    s = item["title"].strip()
    if not s or re.search(r'[\r\n<>]|\*\*|!\[',s):
        raise ValueError(repr(s))
    return s

def build(folder,stage):
    junior = stage=="初中"
    mapping = {}
    registry = ROOT/(stage+"编号.json")
    ids = read(registry)
    saved = {}
    if len(ids) != len(set(ids.values())):
        raise ValueError("编号登记冲突")
    data = {"stage":stage,"subject":"物理","version":"2.0","books":[]}
    guides = dict(line.split("|") for line in (ROOT/"章节提示.txt").read_text(encoding="utf8").splitlines())
    paths = {}
    tips = {}
    seq = 1
    for i,book in enumerate(BOOKS):
        if (i<3)!=junior:
            continue
        file = folder/("人教版-"+book+".json")
        src = read(file)
        if src["textbook"].replace(" ","-")!=file.stem:
            raise ValueError(file)
        data["books"].append(dict(title=src["textbook"],sha256=hashlib.sha256(file.read_bytes()).hexdigest(),chapters=src["chapters"]))
        for h,area in zip(src["chapters"],AREAS[i].split(),strict=True):
            chapter = title(h)
            for s in h["sections"]:
                section = title(s)
                for point in s["knowledgePoints"]:
                    name = title(point)
                    if name not in ids:
                        while (key:=f"P{800 if junior else 900}-{seq:04}") in ids.values():
                            seq+=1
                        ids[name]=key
                    code = ids[name]
                    saved[name]=code
                    point.clear()
                    point.update(title=name,code=code)
                    path = " · ".join([book,chapter,section])
                    paths.setdefault(code,[]).append((path,name))
                    tips.setdefault(code,guides[chapter.split(maxsplit=1)[-1]])
                    mapping.setdefault(code,[name,area,book+" · "+chapter.split(maxsplit=1)[-1]])
    doc = [f"# EduAI {stage}物理 V2.0\n\n人教版。按学段和教学进度选取编号。目录为考查范围，观察任务供审题与诊断，缺证据时待核。"]
    for code,(name,area,group) in mapping.items():
        links = paths[code]
        location = "；".join(path+" · "+alias for path,alias in links)
        task = next((v for k,v in TASKS if re.search(k,name)),"说明概念成立的条件，用题中事实解释，并辨析一个易混情形")
        note = NOTES.get(name,"章节提示 · "+tips[code])
        block = f"**{code} {name}** · {note}\n观察任务　针对「{name}」{task}"
        if junior and name in ALIASES:
            block += "\n目录别名　"+ALIASES[name]
        doc.append(f"## {code} {area} {name}\n\n"+block+"\n教材定位　"+location)
    return {stage+"物理.md":"\n\n".join(doc)+"\n",stage+"映射.json":mapping,stage+"目录.json":data,registry.name:saved}

if __name__=="__main__":
    outputs={}
    for stage in ("初中","高中"):
        outputs.update(build(Path(sys.argv[1]),stage))
    for file,value in outputs.items():
        text = value if isinstance(value,str) else json.dumps(value,ensure_ascii=False,indent=2)+"\n"
        (ROOT/file).write_text(text,encoding="utf8")
        print(file,len(value))
