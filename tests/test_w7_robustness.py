"""
W7 健壮性与质量评估测试

核心命题：**没查到 ≠ 没问题**。零输入 / 极低覆盖不得得出"体系有效"；
行业库未覆盖不得静默假装覆盖过；产出质量要能算出来而不是靠感觉。
"""

import unittest
from typing import Any, Dict

from src.ic_specialist.director import (
    run_specialist_check, assess_input_sufficiency, build_scope,
    COVERAGE_MIN_FOR_CONCLUSION,
)
from src.ic_specialist import templates as T
from src.metrics import quality as Q
from src import plugins

CONTRACT_KEYS = ("contract_sign_authority", "seal_management",
                 "contract_legal_review", "contract_register",
                 "contract_performance_monitor")


def _docs(r: Dict[str, Any]) -> Dict[str, str]:
    return {
        "scope": T.render_scope_markdown(r["scope"]),
        "rcm": T.render_rcm_markdown(r["rcm"]),
        "walkthrough": T.render_walkthrough_markdown(r["walkthrough"]),
        "sampling": T.render_sampling_markdown(r["sampling"]),
        "defect_table": T.render_defect_table_markdown(r["defect_table"]),
        "remediation": T.render_remediation_markdown(r["remediation_measures"]),
        "verification": T.render_verification_markdown(r["verification"]),
        "report": T.render_report_markdown(r),
    }


class TestNoFalseNegative(unittest.TestCase):
    """零输入不得得出"有效"。"""

    def test_01_零输入为无法评定(self):
        r = run_specialist_check({})
        self.assertEqual(r["effectiveness_rating"], "无法评定")
        self.assertNotIn("基本有效", r["effectiveness_basis"])

    def test_02_空问卷为无法评定(self):
        r = run_specialist_check({"company": "x", "questionnaire": {}})
        self.assertEqual(r["effectiveness_rating"], "无法评定")

    def test_03_低覆盖不得称有效(self):
        r = run_specialist_check({"company": "x", "questionnaire": {
            "segregation_of_duties": "否", "it_access_review": "无"}})
        self.assertNotEqual(r["effectiveness_rating"], "有效")
        self.assertIn("未发现的缺陷不等于不存在", r["effectiveness_basis"])

    def test_04_充分输入可下结论(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        self.assertIn(r["effectiveness_rating"], ("无效", "一般", "有效"))
        self.assertTrue(r["input_sufficiency"]["can_conclude"])

    def test_05_结论门槛常量合理(self):
        self.assertGreater(COVERAGE_MIN_FOR_CONCLUSION, 0)
        self.assertLessEqual(COVERAGE_MIN_FOR_CONCLUSION, 0.5)


class TestDegenerateInput(unittest.TestCase):
    def test_06_退化输入不崩溃(self):
        for case in ({}, {"questionnaire": None}, {"questionnaire": ["a"]},
                     {"questionnaire": {"it_access_review": 123}},
                     {"questionnaire": {"vat_registration": {"a": 1}}},
                     {"questionnaire": {"segregation_of_duties": "未" * 20000}},
                     {"business_type": "量子计算未知领域"}):
            with self.subTest(case=str(case)[:40]):
                r = run_specialist_check(case)
                self.assertIn("effectiveness_rating", r)

    def test_07_未知行业被披露(self):
        scope = build_scope({"company": "某量子计算公司",
                             "business_type": "量子 computing 未知领域"})
        if not scope["industry_covered"]:
            self.assertTrue(scope["warnings"])
        # 无论如何都不得静默：要么覆盖、要么披露
        self.assertTrue(scope["industry_covered"] or scope["warnings"])

    def test_08_已知行业有行业层(self):
        scope = build_scope({"company": "x", "business_type": "跨境-Temu半托管合规"})
        self.assertTrue(scope["industry_covered"])
        self.assertEqual(scope["warnings"], [])


class TestScopedCheck(unittest.TestCase):
    def test_09_声明域只查该域(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {"seal_management": "否",
                                                    "inventory_periodic_count": "无"}})
        keys = {d["key"] for d in r["defect_table"]}
        self.assertEqual(keys, {"seal_management"},
                         "未声明域的规则不应参与本次检查")

    def test_10_覆盖率按范围内计算(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        suf = r["input_sufficiency"]
        self.assertEqual(suf["known_key_count"], 5)
        self.assertAlmostEqual(suf["coverage_rate"], 1.0, places=2)

    def test_11_未声明域为全量(self):
        r = run_specialist_check({"company": "x", "questionnaire": {}})
        self.assertEqual(r["input_sufficiency"]["known_key_count"],
                         len(plugins.known_question_keys()))
        self.assertEqual(r["scope_note"], "")

    def test_12_专项结论声明范围(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        self.assertIn("专项检查", r["scope_note"])
        self.assertIn("不构成对其有效性的结论", r["scope_note"])


class TestQualityScoring(unittest.TestCase):
    def test_13_零输入不可交付(self):
        r = run_specialist_check({})
        rep = Q.assess(r, _docs(r))
        self.assertEqual(rep["verdict"], "不可交付")
        self.assertTrue(rep["blockers"])

    def test_14_充分专项检查可交付(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        rep = Q.assess(r, _docs(r))
        self.assertGreaterEqual(rep["total"], 80.0)
        self.assertEqual(rep["verdict"], "可交付")

    def test_15_无据定性被一票否决(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        for d in r["defect_table"]:
            d["evidence_ids"] = ["E-不存在"]
        rep = Q.assess(r, _docs(r))
        self.assertEqual(rep["parts"]["evidence"]["score"], 0.0)
        self.assertEqual(rep["verdict"], "不可交付")

    def test_16_缺必备章节扣分(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        full = Q.assess(r, _docs(r))
        partial = Q.assess(r, {k: v for k, v in _docs(r).items() if k != "remediation"})
        self.assertLess(partial["parts"]["report"]["score"],
                        full["parts"]["report"]["score"])

    def test_17_工作底稿占位符不惩罚交付分(self):
        """抽样/穿行底稿本就留待现场补充，不算交付瑕疵。"""
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        docs = _docs(r)
        self.assertIn("待填", docs["sampling"], "抽样底稿应保留待填占位")
        rep = Q.assess(r, docs)
        self.assertNotIn("sampling", rep["detail"]["report"]["placeholders"])

    def test_18_交付文档含占位符扣分(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        docs = _docs(r)
        docs["report"] = docs["report"] + "\n（待填：补充管理层回应）"
        rep = Q.assess(r, docs)
        self.assertIn("report", rep["detail"]["report"]["placeholders"])

    def test_19_评分确定性(self):
        case = {"company": "x", "check_domains": ["contract"],
                "questionnaire": {k: "否" for k in CONTRACT_KEYS}}
        a = Q.assess(run_specialist_check(case), None)
        b = Q.assess(run_specialist_check(case), None)
        self.assertEqual(a["total"], b["total"])

    def test_20_图与引擎结论一致(self):
        """结论判定只能有一个实现：图链路不得绕过输入充分性闸门。"""
        from src.graph.specialist_workflow import run_specialist_graph
        for name, case in (
            ("零输入", {}),
            ("低覆盖", {"questionnaire": {"segregation_of_duties": "否"}}),
            ("专项合同", {"check_domains": ["contract"],
                          "questionnaire": {k: "否" for k in CONTRACT_KEYS}}),
        ):
            c = dict(case)
            c["company"] = "测试"
            with self.subTest(name=name):
                self.assertEqual(
                    run_specialist_check(c)["effectiveness_rating"],
                    run_specialist_graph(c).get("effectiveness_rating"))

    def test_21_评分可渲染为Markdown(self):
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        md = Q.render_markdown(Q.assess(r, _docs(r)))
        self.assertIn("产出质量评分", md)
        self.assertIn("检查覆盖面", md)


    def test_22_结论无法评定时不得盖可交付章(self):
        """报告写得再规范，结论是"无法评定"就不能当成交付成果发出去。"""
        r = run_specialist_check({"company": "x", "check_domains": ["core_controls"],
                                  "questionnaire": {"segregation_of_duties": "否",
                                                    "it_access_review": "无"}})
        self.assertFalse(r["input_sufficiency"]["can_conclude"])
        self.assertEqual(r["effectiveness_rating"], "无法评定")
        rep = Q.assess(r, _docs(r))
        self.assertNotEqual(rep["verdict"], "可交付",
                            "结论不可下时不得判定为可交付")
        self.assertIn(rep["verdict"], ("需补充后交付", "不可交付"))

    def test_23_可下结论时不被误压(self):
        """反向保护：充分输入的专项检查仍应判为可交付。"""
        r = run_specialist_check({"company": "x", "check_domains": ["contract"],
                                  "questionnaire": {k: "否" for k in CONTRACT_KEYS}})
        self.assertTrue(r["input_sufficiency"]["can_conclude"])
        self.assertEqual(Q.assess(r, _docs(r))["verdict"], "可交付")


if __name__ == "__main__":
    unittest.main(verbosity=2)
