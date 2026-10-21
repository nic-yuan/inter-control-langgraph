"""
W19 / R1 · 问卷四态测试

背景：问卷此前只有「是 / 否 / 未回答」三个格子，而真实控制状态有四种。
最要命的是"有制度但不执行"——实务中最常见的情况——在两个格子之间无处安放：
选"是"缺陷凭空消失（漏判），选"否"被判成设计缺陷（制度明明存在，错判）。
整改建议随之跑偏：让人去建一个早就存在的制度。

本文件钉死两条不变式：

  I29  任何一条规则，作答为 weak（执行不到位）时，缺陷类型必须是「运行缺陷」，
       且不得同时留下 absence_of_control（控制缺失）——认定理由不能自相矛盾。
  I30  weak 不是"更轻的缺陷"：缺陷类型与严重度是两个维度，weak 不得下调严重度。

另含「不适用」护栏（I31）：选它必须付出代价——既不计入已作答，也不计入覆盖率
分母，且须在报告中逐条披露交人工确认。否则全选"不适用"就能把覆盖率刷满。
"""

import unittest
from typing import Any, Dict, List

from src import plugins
from src.ic_specialist.director import (
    assess_controls, run_specialist_check, assess_input_sufficiency, build_scope,
)
from src.knowledge.defect_grading import grade_defect
from src.plugins.spec import classify_answer

WEAK = "有制度但执行不到位"      # control 类题目的 weak 取值
ABSENT = "未建立"
NA = "不适用"
PRESENT = "已建立且有效执行"


def _case(**q) -> Dict[str, Any]:
    return {"company": "测试公司", "business_type": "通用", "questionnaire": dict(q)}


def _all_rules() -> List[Any]:
    plugins.load_builtin_plugins(force=True)
    return [(p, r) for p in plugins.active_plugins() for r in p.rules]


class TestFourStateMapping(unittest.TestCase):
    """界面取值必须显式命中，不许靠词表猜。"""

    def test_01_控制类四态取值(self):
        self.assertEqual(classify_answer(PRESENT), "present")
        self.assertEqual(classify_answer(WEAK), "weak")
        self.assertEqual(classify_answer(ABSENT), "absent")
        self.assertEqual(classify_answer(NA), "unknown")

    def test_02_风险类四态取值(self):
        self.assertEqual(classify_answer("存在风险迹象"), "present")
        self.assertEqual(classify_answer("偶有发生"), "weak")
        self.assertEqual(classify_answer("不存在"), "absent")
        self.assertEqual(classify_answer(NA), "unknown")

    def test_03_不适用不得被词表反推成控制缺失(self):
        """「不适用」含"不"，若走词表会被判 absent —— 把回避当成缺陷。"""
        self.assertEqual(classify_answer(NA), "unknown")
        self.assertFalse(plugins.is_not_applicable("未建立"))
        self.assertTrue(plugins.is_not_applicable(NA))

    def test_04_旧取值兼容_既有case零回归(self):
        """改成四态后，历史 case 里的"是/否"仍须能跑出同样结论。"""
        self.assertEqual(classify_answer("是"), "present")
        self.assertEqual(classify_answer("否"), "absent")
        self.assertEqual(classify_answer("无"), "absent")


class TestWeakYieldsOperatingDefect(unittest.TestCase):
    """I29：weak → 运行缺陷，且不得留下"控制缺失"。"""

    def test_05_全量规则_weak必出运行缺陷(self):
        missed = []
        contradictory = []
        for plugin, rule in _all_rules():
            case = _case(**{rule.key: WEAK})
            findings = plugins.evaluate_all(case, [plugin.id])
            hit = [f for f in findings if f["key"] == rule.key]
            if not hit:
                continue
            sig = hit[0]["signals"]
            if not sig.get("control_designed_not_run"):
                missed.append(f"{plugin.id}.{rule.key}")
            if sig.get("absence_of_control") or sig.get("control_missing"):
                contradictory.append(f"{plugin.id}.{rule.key}")
        self.assertEqual(missed, [], "这些规则答 weak 却没补运行缺陷信号")
        self.assertEqual(contradictory, [],
                         "这些规则同时带着『控制缺失』与『未有效执行』，认定理由自相矛盾")

    def test_06_全量规则_weak经分级后缺陷类型为运行缺陷(self):
        wrong = []
        for plugin, rule in _all_rules():
            case = _case(**{rule.key: WEAK})
            findings = plugins.evaluate_all(case, [plugin.id])
            hit = [f for f in findings if f["key"] == rule.key]
            if not hit:
                continue
            d = grade_defect(hit[0]["description"], signals=hit[0]["signals"])
            if d["defect_type"] != "运行缺陷":
                wrong.append(f"{plugin.id}.{rule.key}→{d['defect_type']}")
        self.assertEqual(wrong, [], "答『执行不到位』却未判为运行缺陷")

    def test_07_未建立仍是设计缺陷_未被误伤(self):
        wrong = []
        for plugin, rule in _all_rules():
            case = _case(**{rule.key: ABSENT})
            findings = plugins.evaluate_all(case, [plugin.id])
            hit = [f for f in findings if f["key"] == rule.key]
            if not hit:
                continue
            sig = hit[0]["signals"]
            if sig.get("control_designed_not_run"):
                wrong.append(f"{plugin.id}.{rule.key}")
        self.assertEqual(wrong, [], "答『未建立』却带着运行缺陷信号")

    def test_08_有效执行不触发反向规则(self):
        """答『已建立且有效执行』不该出缺陷。"""
        for plugin, rule in _all_rules():
            if rule.positive:
                continue
            case = _case(**{rule.key: PRESENT})
            findings = plugins.evaluate_all(case, [plugin.id])
            self.assertNotIn(rule.key, [f["key"] for f in findings],
                             f"{plugin.id}.{rule.key} 控制有效却仍被判缺陷")


class TestWeakDoesNotDowngrade(unittest.TestCase):
    """I30：缺陷类型与严重度是两个维度，weak 不得顺带把严重度压低。"""

    def test_09_关键控制的weak仍是重要缺陷(self):
        d = grade_defect("付款审批", signals={
            "is_key_control": True, "control_designed_not_run": True})
        self.assertEqual(d["defect_type"], "运行缺陷")
        self.assertEqual(d["severity"], "重要缺陷")

    def test_10_重大违规叠加weak仍是重大缺陷(self):
        d = grade_defect("资金支付", signals={
            "major_violation": True, "control_designed_not_run": True})
        self.assertEqual(d["severity"], "重大缺陷")

    def test_11_weak与设计缺陷的严重度一致_不因类型而变(self):
        a = grade_defect("采购审批", signals={"is_key_control": True,
                                            "absence_of_control": True})
        b = grade_defect("采购审批", signals={"is_key_control": True,
                                            "control_designed_not_run": True})
        self.assertEqual(a["severity"], b["severity"])


class TestNotApplicableGuardrail(unittest.TestCase):
    """I31：不适用必须付出代价——扣分母 + 逐条披露。"""

    def test_12_不适用不计入分母与分子(self):
        plugins.load_builtin_plugins(force=True)
        keys = list(plugins.known_question_keys())[:6]
        base = _case(**{k: ABSENT for k in keys})
        with_na = _case(**{k: ABSENT for k in keys[:4]}, **{keys[4]: NA, keys[5]: NA})
        scope = build_scope(base)
        s0 = assess_input_sufficiency(base, scope)
        s1 = assess_input_sufficiency(with_na, scope)
        self.assertEqual(s1["not_applicable_keys"], sorted(keys[4:]))
        self.assertEqual(s1["effective_key_count"], s0["known_key_count"] - 2)
        self.assertEqual(s1["answered_count"], s0["answered_count"] - 2)

    def test_13_不适用须在局限中逐条披露(self):
        plugins.load_builtin_plugins(force=True)
        keys = list(plugins.known_question_keys())[:4]
        case = _case(**{keys[0]: NA}, **{k: ABSENT for k in keys[1:]})
        scope = build_scope(case)
        s = assess_input_sufficiency(case, scope)
        joined = "".join(s["limitations"])
        self.assertIn("不适用", joined)
        self.assertIn(keys[0], joined, "不适用项必须逐条列出交人工确认")

    def test_14_全选不适用刷不出覆盖率(self):
        """若计入分母，全选'不适用'会让覆盖率变 100% —— 给回避发通行证。"""
        plugins.load_builtin_plugins(force=True)
        keys = list(plugins.known_question_keys())
        case = _case(**{k: NA for k in keys})
        scope = build_scope(case)
        s = assess_input_sufficiency(case, scope)
        self.assertEqual(s["answered_count"], 0)
        self.assertEqual(s["effective_key_count"], 0)
        self.assertEqual(s["coverage_rate"], 0.0)
        self.assertFalse(s["can_conclude"])


class TestWebRendersFourStates(unittest.TestCase):
    """界面必须真的给出四个格子，否则底层支持四态等于白支持。"""

    def test_15_问卷渲染含四态且无二值残留(self):
        from src.specialist_web import _render_questionnaire_section
        html = _render_questionnaire_section()
        for label in (PRESENT, WEAK, ABSENT, NA):
            self.assertIn(label, html, f"界面缺少选项：{label}")
        self.assertNotIn('value="是"', html, "界面仍在用二值取值『是』")
        self.assertNotIn('value="否"', html, "界面仍在用二值取值『否』")


class TestEndToEnd(unittest.TestCase):
    def test_16_端到端_有制度不执行出运行缺陷(self):
        plugins.load_builtin_plugins(force=True)
        key = "segregation_of_duties"
        result = run_specialist_check({
            "company": "测试公司",
            "business_type": "通用",
            "check_domains": ["core_controls"],
            "questionnaire": {key: WEAK},
        })
        defects = [d for d in result["defect_table"] if d.get("key") == key]
        self.assertTrue(defects, "答『执行不到位』应产生缺陷")
        self.assertEqual(defects[0]["defect_type"], "运行缺陷")
        self.assertIn("未有效执行", defects[0].get("reasoning", ""))

    def test_17_端到端_不适用从分母扣除并披露(self):
        plugins.load_builtin_plugins(force=True)
        keys = list(plugins.known_question_keys())[:3]
        result = run_specialist_check({
            "company": "测试公司",
            "business_type": "通用",
            "questionnaire": {keys[0]: NA, keys[1]: ABSENT, keys[2]: ABSENT},
        })
        cov = result["questionnaire_coverage"]
        self.assertIn(keys[0], cov["not_applicable_keys"])


if __name__ == "__main__":
    unittest.main()
