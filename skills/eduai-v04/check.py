import json,re,sys,difflib
from pathlib import Path
from itertools import combinations
from html.parser import HTMLParser
ROOT=Path(__file__).resolve().parent
points=dict(re.findall(r'^- (P\d+-\d+) (.+)$',(ROOT/'subjects/legacy-points.md').read_text(encoding='utf8'),re.M))
for stage in ("初中","高中"):
    file=ROOT.parents[1]/"knowledge/physics-v2"/(stage+"映射.json")
    if file.exists():
        points.update({"v2-"+k:v[0] for k,v in json.loads(file.read_text(encoding="utf8")).items()})
class Images(HTMLParser):
 def handle_starttag(self,t,a):
  if t=='img':self.urls.append(dict(a)['src'])
def check(d,folder):
 rows=d['questions'];assertion=len(rows)==d['meta']['questionCount']==d['meta']['answerCount']
 if not assertion:raise ValueError('批次数量')
 seen=set()
 for q in rows:
  key=q['questionId'];ans=q['answerText'];opts=q['options']
  if not key or key in seen or not all([ans,q['analysisText'],q['stemText'],q['answerAvailable']]):raise ValueError('编号或缺字段')
  seen.add(key)
  if not q['knowledgePoints'] or not set(q['knowledgePoints'])<=set(points.values()):raise ValueError('知识点')
  if not all(isinstance(q['methods'][x],list) and q['methods'][x] for x in ('解题方法','关键能力')):raise ValueError('方法标签')
  if q['type'] in ['单选题','多选题']:
   if [o['label'] for o in opts]!=list('ABCD') or len(set(o['text'] for o in opts))!=4 or not re.fullmatch('[A-D]+',ans) or ans!=''.join(sorted(set(ans))) or (len(ans)==1)!=(q['type']=='单选题'):raise ValueError('选项引用')
  v=q['difficulty']['value']
  if not 0<=v<=1 or q['difficulty']['name']!=['困难','较难','适中','较易','容易'][sum(v>=i for i in [.3,.5,.8,.9])]:raise ValueError('难度')
  parser=Images();parser.urls=[]
  parser.feed(q['contentHtml']+q['analysisHtml']+q['answerHtml'])
  if set(parser.urls)!=set(q['images']):raise ValueError('图位')
  for src in parser.urls:
   f=(folder/src).resolve()
   if not f.is_relative_to(folder.resolve()) or not f.is_file():raise ValueError('图片缺失或越界')
def pairs(rows,models):
 def clean(q):return re.sub(r'[\W\d_]+','',q['stemText'])
 for x,y in combinations(rows,2):
  a,b=x['questionId'],y['questionId']
  left,right=clean(x),clean(y)
  if left==right:reason='去数字一致'
  elif models.get(a) and models[a]==models.get(b):reason='模型相同'
  elif difflib.SequenceMatcher(None,left,right).ratio()>=.72:reason='文本近似'
  else:continue
  yield a,b,reason
if __name__=='__main__':
 rows=[];models={}
 for path in map(Path,sys.argv[1:] or [ROOT/'sample/questions.json']):
  data=json.loads(path.read_text(encoding='utf-8-sig'));check(data,path.parent);rows+=data['questions']
  review=path.with_name('review.json')
  if review.exists():
   for item in json.loads(review.read_text(encoding='utf8'))['items']:models[item['questionId']]=item.get('structure')
 if len(set(x['questionId'] for x in rows))!=len(rows):raise ValueError('跨文件重复编号')
 print(json.dumps(dict(count=len(rows),candidates=list(pairs(rows,models))),ensure_ascii=False,indent=2))

