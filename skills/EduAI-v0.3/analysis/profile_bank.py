"""本地受限分析。只输出分组统计。"""
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT.parents[1] / '.local/eduai.db'
SCOPE = (1, 'physics', '八年级', '人教版八年级上册')
SQL = """
SELECT q.id,q.kind,q.chapter,q.stem,q.difficulty_name,q.difficulty_value,
       q.data,k.name
FROM questions q
LEFT JOIN question_points p ON p.question=q.id AND p.org=q.org
LEFT JOIN knowledge_points k ON k.id=p.point AND k.org=q.org
 AND k.subject=q.subject AND k.stage='初中'
WHERE q.public=1 AND q.state='published'
 AND q.org=? AND q.subject=? AND q.grade=? AND q.book=?
ORDER BY q.id,p.sort_order
"""

def corpus(db=DB):
    rows = {}
    with closing(sqlite3.connect(db.resolve().as_uri()+'?mode=ro', uri=True)) as c:
        c.execute('PRAGMA query_only=ON')
        for i,kind,ch,s,d,v,raw,k in c.execute(SQL,SCOPE):
            if i not in rows:
                data = json.loads(raw)
                rows[i] = dict(id=i,kind=kind,ch=ch,s=s,d=d,v=v,data=data,k=set())
            if k:
                rows[i]['k'].add(k)
    return list(rows.values())

TASK = {'计算':'计算|求出|多少|求：|多远|多长','解释':'为什么|原因|解释|说明',
        '比较':'比较|大于|小于|相同|大小|快慢','测量':'测量|测定|读数|刻度',
        '判断':'正确|错误|判断|合理','作图':'画出|作图|补全','实验':'探究|实验|器材'}
SCENE = {'交通':'火车|汽车|高铁|列车|动车|公路|交通','校园':'学校|校园|同学|操场|教室',
         '运动':'跑步|比赛|游泳|骑行|运动员','家庭':'厨房|家中|家里|妈妈|爸爸',
         '人物互动线索':'认为|说：|说“|讨论|商量|争论|建议|交接'}
FIG = {'图像':'图像|图象|坐标|曲线','仪器':'刻度尺|量筒|天平|停表|秒表|温度计',
       '示意':'示意图|光路|光线','多图':'图甲|甲图|图乙|乙图','表格':'表格|下表|表中'}
MODEL = {'平均速度':'平均速度|全程平均','停留':'停车|停留|休息|停了|停靠|停站|等候',
         '参照物':'参照物|相对静止|相对于','分段':'前半|后半|分段|剩余|两段|全程|后段',
         '追及':'追上|追及','相遇':'相遇|相向','过桥':'过桥|隧道|通过大桥',
         '回声':'回声|回音|声呐','密度':'密度|质量.{0,12}体积','差量':'剩余|倒出|溢出|排开',
         '平面镜':'平面镜|镜面成像','折射':'折射','反射':'反射','透镜':'透镜|焦距',
         '相变':'熔化|凝固|液化|汽化|升华|凝华','声特性':'响度|音调|音色',
         '速度关系':'速度|路程|车速|时速|匀速'}
TRAP = {'绝对限定':'一定|必然|只能|不可能|总是','比较方向':'大于|小于|相等|更快|更慢',
        '动静方向':'静止|向[东西南北左右]|运动','量值单位':r'\d|千米|厘米|秒',
        '物理量辨析':'音调|响度|音色|质量|密度|体积'}

def tags(rules,s):
    return [name for name,pattern in rules.items() if re.search(pattern,s)]

def analyze(rows):
    groups = {'总体':{}}
    for r in rows:
        data,s = r['data'],r['s']
        source = data.get('source') or {}
        options = source.get('options') or []
        ans = re.sub(r'\s','',data.get('answer') or '')
        traps = Counter()
        verified = False
        if r['kind'] in ('单选题','多选题') and options and all(isinstance(o,dict) for o in options):
            labels = [o.get('label') for o in options]
            if labels == list('ABCD') and re.fullmatch('[A-D]+',ans) and len(set(ans))==len(ans) and (len(ans)==1)==(r['kind']=='单选题'):
                verified = True
                for o in options:
                    if o['label'] not in ans:
                        traps.update(tags(TRAP,o['text']) or ['其他'])
        n = len(re.findall(r'[(（]\d+[）)]',s))
        dims = [('总体','全部'),('题型',r['kind']),('章节',r['ch']),('难度',r['d'])]
        dims += [('知识点',k) for k in sorted(r['k'])]
        for dim,name in dims:
            g = groups.setdefault(dim,{}).setdefault(name,dict(题数=0,系数和=0,有系数=0))
            g['题数'] += 1
            if r['v'] is not None:
                g['系数和'] += r['v']
                g['有系数'] += 1
            for key,values in {
                '题型':[r['kind']], '难度':[r['d']], '任务线索':tags(TASK,s),
                '场景线索':tags(SCENE,s),'图表线索':tags(FIG,s),
                '模型线索':tags(MODEL,s),'干扰项线索按项':traps,
                '结构':[f'{len(r["k"])}知识点',f'{len(options)}选项',f'{n}小问编号',
                        '题面含图' if '<img' in (source.get('contentHtml') or '').lower() else '未检出题面图',
                        *(['可识别选项答案'] if verified else [])]
            }.items():
                g.setdefault(key,Counter()).update(values)
    for table in groups.values():
        for g in table.values():
            total = g.pop('系数和')
            g['平均系数'] = round(total/g['有系数'],4) if g['有系数'] else None
    return groups

if __name__ == '__main__':
    rows = corpus()
    if not rows:
        raise SystemExit('范围内无题，保留原库')
    result = analyze(rows)
    (ROOT/'author/patterns.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8')
    print(len(result['知识点']),result['总体'])
