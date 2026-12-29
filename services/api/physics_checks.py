"""八上物理专项。按 SI 单位独立复算。"""

from decimal import Decimal as D
import re


def calculate(model, *inputs):
    x = [D(str(n)) for n in inputs]
    if not all(n.is_finite() and n > 0 for n in x):
        raise ValueError("要求正有限量")
    if model == "全程平均速度":
        # 顺序为总路程、各段时间（含停留）
        if len(x) < 2:
            raise ValueError("缺少时间")
        return x[0] / sum(x[1:]), "m/s"
    a, b = x
    if model == "回声测距":
        return a * b / 2, "m"
    if model == "密度":
        return a / b, "kg/m³"
    if model == "路程":
        return a * b, "m"
    raise ValueError("模型或条件待核")


def chains(s):
    laws = {
        "路程求和/含停留总时长": (
            "平均速度|平均速率|全程.*速度",
            "停留|停车|停了|停靠|等候|休息|停顿|静止了|中途停",
        ),
        "声程折半": ("声速|声音|声波", "返回|反射|回声|回音"),
        "差量除体积": ("密度", "倒出|剩余|排开|溢出|空杯|空瓶"),
        "车长加桥长": ("车长|列车全长|火车长", "桥|隧道"),
        "距离差除速度差": ("追及|追上|追赶", "速度|每秒|每小时"),
        "像物对称": ("平面镜|平静.*水面", "距离|相距|多远|靠近"),
        "焦距区间": ("凸透镜", "范围|可能", "实像|虚像"),
    }
    return {
        k for k, conditions in laws.items() if all(re.search(p, s) for p in conditions)
    }
