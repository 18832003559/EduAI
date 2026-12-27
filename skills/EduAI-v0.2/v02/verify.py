"""Recheck numeric fixture answers against stem data and drawing specifications."""
from check import *
from copy import deepcopy
from fractions import Fraction as F
def nums(s):return [F(t) for t in re.findall(r'\d+/\d+|\d+(?:\.\d+)?',s)]
def verify(row,n):
 m=row['methods']['解题方法'][0];a=nums(row['stemText'])
 rules={
 '端点作差':lambda:[n],
 '图线分段':lambda:[n,F(n,2)],
 '区间合计':lambda:[a[1]/a[0]+a[2]+a[4]/a[3],(a[1]+a[4])/(a[1]/a[0]+a[2]+a[4]/a[3])],
 '追及区间':lambda:[x/a[0]-(x-a[1])/a[2] for x in (a[4],a[3])],
 '往返折半':lambda:[a[0]*a[1]/2],
 '跨零温差':lambda:[sum(a)],
 '余角转换':lambda:[90-a[0],180-2*a[0]],
 '光程计算':lambda:[3*a[-1],10],
 '凸透镜成像':lambda:[a[0]/4],
 '焦距交集':lambda:[a[1]/2,a[0]/2],
 '差量测密度':lambda:[(a[0]-a[1])/a[2]],
 '空腔体积':lambda:[a[0]-a[1]/a[2]],
 '由体积求质量':lambda:[a[0]*a[1]]}
 if m not in rules:return 0
 if nums(row['answerText'])!=rules[m]():raise ValueError(row['questionId'])
 return 1
folder=ROOT/'tests'
rows=[q for path in sorted(folder.glob('chapter*.json')) for q in json.loads(path.read_text(encoding='utf8'))['questions']]
r=json.loads((folder/'review.json').read_text(encoding='utf8'))['items']
count=sum(verify(q,i['parameter']) for q,i in zip(rows,r,strict=True))
print('numeric',count)
for k,v in [('answerText','Z'),('knowledgePoints',['越界']),('methods',{'解题方法':[],'关键能力':[]}),('difficulty',{'name':'容易','value':0.3}),('images',['missing.png'])]:
 d=json.loads((ROOT/'author/example.json').read_text(encoding='utf8'));d['questions'][0][k]=v
 try:check(d,folder)
 except ValueError:continue
 raise AssertionError(k)
bad=dict(rows[0],answerText='99')
try:verify(bad,2)
except ValueError:print('6 negative checks OK')
else:raise AssertionError()
