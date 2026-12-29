import unittest
import sqlite3
from tempfile import TemporaryDirectory
from pathlib import Path
from audit import ROOT, audit, blind, calculate, cart, compare, corpus, load
from analysis.profile_bank import analyze

class Regression(unittest.TestCase):
    def test_scope(self):
        with TemporaryDirectory() as d:
            f = Path(d)/'fixture.db'
            c = sqlite3.connect(f)
            c.executescript("""
            CREATE TABLE questions(id,org,public,state,subject,grade,book,kind,chapter,stem,difficulty_name,difficulty_value,data);
            CREATE TABLE question_points(question,org,point,sort_order);
            CREATE TABLE knowledge_points(id,org,subject,stage,name);
            """)
            for i,(org,p,state) in enumerate([(1,1,'published'),(1,0,'published'),(1,1,'draft'),(2,1,'published'),(1,1,'disabled')]):
                c.execute("INSERT INTO questions VALUES(?,?,?,?,'physics','八年级','人教版八年级上册','判断题','测试','题干','未知',NULL,'{}')",(i,org,p,state))
            c.commit()
            c.close()
            before = f.read_bytes()
            rows = corpus(f)
            self.assertEqual([r['id'] for r in rows],[0])
            self.assertEqual(analyze(rows)['题型']['判断题']['题数'],1)
            self.assertEqual(before,f.read_bytes())
            with self.assertRaises(sqlite3.OperationalError):
                corpus(Path(d)/'missing.db')

    def test_models(self):
        s = '停车后继续前进，求平均速度'
        self.assertEqual(compare(s,'中途休息后跑完全程，计算平均速率')[0],'模型复核')
        self.assertNotEqual(compare(s,'减速至停下，求制动平均速度')[0],'模型复核')
        self.assertEqual(compare('甲走10米','甲走30米'),'去数值文本')

    def test_physics(self):
        self.assertEqual(calculate('回声测距',340,2),(340,'m'))
        self.assertEqual(calculate('密度',2,.001),(2000,'kg/m³'))
        with self.assertRaises(ValueError):
            calculate('全程平均速度',20,0)

    def test_cart(self):
        q = load(ROOT/'sample/questions.json')['questions'][0]
        self.assertEqual(set(blind(q)),{'questionId','type','stemText','options','images'})
        for a,b in [('1.2','1.35'),('90 m','90 km'),('m/s','m'),('车板静止','车板运动')]:
            with self.assertRaises(ValueError):
                cart(q['stemText'],q['answerText'].replace(a,b))

    def test_sample(self):
        self.assertEqual(audit(ROOT/'sample')['状态'],'待教师审核')

if __name__=='__main__':
    unittest.main()
