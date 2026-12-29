import json
import re
from decimal import Decimal as D
from difflib import SequenceMatcher
from pathlib import Path
from sys import argv

from analysis.profile_bank import MODEL, corpus, tags
from check import check
from physics import calculate, chains

ROOT = Path(__file__).resolve().parent

def load(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))

def compare(a,b):
    def clean(s):
        return re.sub(r'[\W_\d]+','',s)
    x,y = clean(a),clean(b)
    if x and SequenceMatcher(None,x,y,autojunk=False).ratio() >= .72:
        return '去数值文本'
    shared = chains(a) & chains(b)
    if shared:
        return ["模型复核",*sorted(shared)]
    common = set(tags(MODEL,a)) & set(tags(MODEL,b))
    if common - {'分段','差量','停留','速度关系'} or len(common)>=2:
        return ['考点关联',*sorted(common)]
    return None

def candidates(rows,history):
    pool = [('公共'+str(r['id']),r['s']) for r in history]
    files = sorted((ROOT.parent/'EduAI-v0.2/v02/tests').glob('chapter*.json'))
    require(len(files)==6,'缺少 V0.2 六章历史夹具')
    for file in files:
        pool.extend((q['questionId'],q['stemText']) for q in load(file)['questions'])
    for q in rows:
        for key,text in pool:
            reason = compare(q['stemText'],text)
            if reason:
                yield [q['questionId'],key,reason]
        pool.append((q['questionId'],q['stemText']))

def blind(q):
    # 仅传递题干插图，禁止把解析图混入净题。
    from check import Images
    p = Images()
    p.urls = []
    p.feed(q['stemHtml'])
    return dict(questionId=q['questionId'],type=q['type'],stemText=q['stemText'],
                images=p.urls,options=[dict(label=o['label'],text=o['text']) for o in q['options']])

def require(condition,msg):
    if not condition:
        raise ValueError(msg)

def cart(s,answer):
    # 专项模板。题干参数直接提取，答案逐问核对。
    nums = re.findall(r'(\d+(?:\.\d+)?)\s*(m/s|m|s)(?![a-zA-Z/])',s)
    require([u for _,u in nums]==['m','s','s','m/s','s'],'检查题干量纲')
    distance,t1,stop,speed,t2 = [D(x) for x,_ in nums]
    require(min(distance,t1,stop,speed,t2)>0,'参数非正')
    second,_ = calculate("路程",speed,t2)
    avg,_ = calculate("全程平均速度",distance+second,t1,stop,t2)
    require(avg != (distance/t1+speed)/2,'误算与正解碰撞')
    parts = re.split('（[123]）',answer)
    require(len(parts)==4 and re.search('车板静止.*地面做匀速直线运动',parts[1]),'参照物待核')
    for part,val,unit in zip(parts[2:],[second,avg],['m','m/s']):
        m = re.match(r'(\d+(?:\.\d+)?)\s*'+unit+r'(?=[。；，]|$)',part)
        require(m and D(m[1])==val,'数值或单位不符')
    require('不合理' in parts[3] and '停车' in parts[3],'平均速度理由待核')

def audit(folder):
    data = load(folder/'questions.json')
    check(data,folder)
    rows = data['questions']
    def ordered(items):
        return sorted(items,key=lambda q:q['questionId'])
    require(ordered([blind(q) for q in rows])==ordered(load(folder/'blind.json')),'净题不一致')
    results = load(folder/'solutions.json')
    require(len(results)==len(rows),'盲解数量')
    history = corpus()
    require(history,'公共题范围为空')
    hits = list(candidates(rows,history))
    hits.sort(key=lambda h: h[2][0]=='考点关联')
    report = []
    for q in rows:
        key = q['questionId']
        matches = [b for b in results if b['questionId']==key]
        require(len(matches)==1,'盲解编号')
        b = matches[0]
        require(b['status']=='solved' and not b['warnings'] and b['analysisText'] and b['rubric'],'盲解待核')
        state = '待人工验算'
        def template(text):
            return re.sub(r'\d+(?:\.\d+)?(?=\s*(?:m|s))','#',text)
        if template(q['stemText'])==template(load(ROOT/'sample/blind.json')[0]['stemText']):
            for obj in (b,q):
                cart(q['stemText'],obj['answerText'])
            state = '推车题数值、单位和关键表述已核'
        elif q['type'] in ('单选题','多选题'):
            require(q['answerText']==b['answerText'],'选项答案分歧')
            state = '答案标签一致，待逐项复核'
        report.append([key,state])
    return dict(范围题数=len(history),验算=report,相似候选=hits,状态='待教师审核')

if __name__=='__main__':
    folder = Path(argv[1]) if len(argv)>1 else ROOT/'sample'
    print(json.dumps(audit(folder),ensure_ascii=False,indent=2))

