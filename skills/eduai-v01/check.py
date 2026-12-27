from pathlib import Path
import zipfile,json,re,sys
from copy import deepcopy
from decimal import Decimal
base=Path(__file__).resolve().parent
sys.path.insert(0,str(base.parents[1]))
from packages.ai_core import gateway
from validation.zujuan import question
for name in ['question-author','independent-solver']:
    folder=base/name
    path=base/(name+'.zip')
    with zipfile.ZipFile(path,'w',zipfile.ZIP_DEFLATED) as z:
        for f in sorted(folder.rglob('*')):
            if f.is_file():z.write(f,f.relative_to(folder).as_posix())
    docs=gateway.parse_package(path.read_bytes())
    print(name,len(gateway.modules(docs['SKILL.md'],docs)),len(gateway.workflow(docs)))
book=Path(base/'question-author/references/book.md').read_text(encoding='utf8')
names=set(re.findall(r'^- \S+ (.*?)：',book,re.M))
def check(rows):
    seen=set()
    for x in rows:
        if question(x)['issues'] or not x['knowledgePoints'] or set(x['knowledgePoints'])-names:raise ValueError('标签或题面')
        key=re.sub(r'\d+|\s','',x['stemText'])
        if key in seen:raise ValueError('同构')
        seen.add(key)
rows=[json.loads(p.read_text(encoding='utf8'))['questions'][0] for p in sorted((base/'samples').glob('[1-6].json'))]
check(rows)
expected=[f'{(72+48)/(24+6+10):g} m/s','C','液化',f'{90-32}°',f'{(42-12)/2:g} cm',f'{80-162/2.7:g} cm³；{162+(80-162/2.7)*1.1:g} g']
assert [r['answerText'] for r in rows]==expected
for idx,field,value in [(1,'answerText','Z'),(0,'knowledgePoints',['越界测试']),(0,'stemText',rows[3]['stemText'])]:
    copy=deepcopy(rows)
    copy[idx][field]=value
    try:check(copy)
    except ValueError:continue
    raise AssertionError(field)
blind=[{k:x[k] for k in ('questionId','type','stemText','options')} for x in rows]
(base/'blind.json').write_text(json.dumps(blind,ensure_ascii=False,indent=2),encoding='utf8')
print('6 samples, 3 negative fixtures OK')
