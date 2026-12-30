"""Offline checks for EduAI's two candidate-generation paths."""
import unittest
from unittest.mock import Mock

from services.worker.answer_review import (
    CandidateRejected, calculation_issue, direct_result, equivalent, resolve,
)


class AnswerReview(unittest.TestCase):
    def test_equivalent(self):
        for left, right in [
            ("0.5","1/2"), ("0.500","50%"), ("3m/s","3.0 m/s"),
            ("36 km/h","10 m/s"), ("2.7g/cm³","2700 kg/m^3"),
            ("1.5×10^3 Pa","1.5kPa"), ("1/4 A","250mA"), ("2 L","2000 cm³"),
        ]:
            with self.subTest(left=left):
                self.assertTrue(equivalent("计算题",left,right))
        self.assertTrue(equivalent("单选题","A","A选项"))
        self.assertTrue(equivalent("多选题","AC","C、A"))
        for left,right in [("1/0","0"),("10N","10"),("5 m","5 s"),("1 mA","1 MA"),
                           ("0","0.000001"),("10 N","15 N"),("1/2","1/3"),("a","A")]:
            self.assertFalse(equivalent("填空题",left,right))
        self.assertFalse(equivalent("多选题","AC","ACD"))
        self.assertFalse(equivalent("单选题","A","A或B"))

    def test_equivalent_no_arbitration(self):
        q = dict(kind="填空题",answer="2.7g/cm³",analysis="原解析")
        raw = dict(calculation=dict(model="密度",inputs=[2.7,0.001],value=2.7,unit="g/cm³"))
        judge = Mock()
        resolve(q,raw,dict(status="solved",answer="2700 kg/m³",analysis="独立解法"),judge)
        judge.assert_not_called()
        self.assertEqual(q["analysis"],"原解析")
        self.assertFalse(calculation_issue(dict(speedCheck=dict(
            meters=100,seconds=10,candidate=36,unit="km/h"))))

    def test_physics_correction_uses_stem(self):
        q = dict(stem="金属块的质量为540 g，体积为200 cm³，求金属块的密度。",
                 kind="计算题",answer="27 kg/m³",analysis="错误解析",points=5,rubric=["旧标准"])
        raw = dict(calculation=dict(model="密度",inputs=[540,200],value=27,unit="kg/m³"))
        judge = Mock()
        resolve(q,raw,dict(status="solved",answer="2.7 g/cm³",analysis="独立解法"),judge)
        judge.assert_not_called()
        self.assertEqual(q["answer"],"2700 kg/m³")
        self.assertIn("2700",q["analysis"])
        self.assertNotIn("旧标准",q["rubric"])
        for stem, expected in [
            ("电压为12 V，电阻为4 Ω，求电流。","3 A"),
            ("压力为120 N，受力面积为2 m²，求压强。","60 Pa"),
            ("电压为3 V，电流为2 A，求电功率。","6 W"),
            ("小车在2 min内经过600 m，求平均速度。","5 m/s"),
        ]:
            self.assertEqual(direct_result(dict(q,stem=stem))[0],expected)
        for stem in ["如图，电压12 V，电阻4 Ω，求电流。",
                     "两电阻串联，电压为12 V，电阻为4 Ω，求电流。",
                     "质量为2 kg，体积为3 m³，空心部分为1 m³，求密度。"]:
            self.assertIsNone(direct_result(dict(q,stem=stem)))

    def test_arbitration_must_resolve(self):
        q = dict(kind="单选题",stem="哪项正确？",answer="A",analysis="选 A",rubric=["选 A 得分"])
        blind = dict(status="solved",answer="B",analysis="选 B")
        for verdict in [dict(status="unresolved"),dict(status="resolved",answer="B"),
                        dict(status="resolved",answer="AB",analysis="非法",rubric=["无效"])]:
            with self.assertRaises(CandidateRejected):
                resolve(q,{},blind,Mock(return_value=verdict))
            self.assertEqual(q["answer"],"A")
        judge = Mock(return_value=dict(status="resolved",answer="B选项",analysis="正确解析",rubric=["选 B 得分"]))
        resolve(q,{},blind,judge)
        judge.assert_called_once()
        self.assertEqual((q["answer"],q["analysis"],q["rubric"]),("B","正确解析",["选 B 得分"]))

    def test_uncertain_metadata_cannot_override_answer(self):
        q = dict(kind="计算题",stem="结合题图判断。",answer="8 N",analysis="原解析")
        judge = Mock(return_value={"status":"unresolved"})
        with self.assertRaises(CandidateRejected):
            resolve(q,dict(calculation={"model":"密度","inputs":[2,1]}),
                    dict(status="ambiguous"),judge)
        judge.assert_called_once()
        self.assertEqual(q["answer"],"8 N")

