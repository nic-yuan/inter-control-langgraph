"""
W4 插件机制测试

核心验收：**新增检查域不改基座**。因此这里除了测功能，还断言基座源码里
不得出现任何具体业务域的检查项（否则说明插件化只是形式）。
"""

import os
import re
import unittest
from typing import Any, Dict

from src import plugins
from src.ic_specialist.director import (
    assess_controls, run_specialist_check, build_rcm, build_remediation,
    QUESTIONNAIRE_KEYS,
)
from src.plugins.spec import rule_matches

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DIRECTOR_PATH = os.path.join(REPO_ROOT, "src", "ic_specialist", "director.py")

# 迁移前基座硬编码的 12 项（用于等价性回归）
LEGACY_KEYS = (
    "supplier_qualification", "segregation_of_duties", "vat_registration",
    "refund_second_check", "cross_border_fx_compliance", "platform_sla_monitor",
    "ip_screening", "data_security_control", "it_access_review",
    "it_change_approval", "fraud_whistleblower", "management_override_risk",
)


def _case(**q) -> Dict[str, Any]:
    return {"company": "测试公司", "business_type": "通用", "questionnaire": dict(q)}


class TestPluginRegistry(unittest.TestCase):
    def test_01_插件全部被发现(self):
        plugins.load_builtin_plugins(force=True)
        self.assertGreaterEqual(len(plugins.all_plugins()), 13)

    def test_02_规则数量远超迁移前(self):
        plugins.load_builtin_plugins(force=True)
        stats = plugins.coverage_stats()
        self.assertGreaterEqual(stats["rule_active"], 60,
                                "插件化后检查规则应显著多于迁移前的 12 条")

    def test_03_规则键全局唯一(self):
        plugins.load_builtin_plugins(force=True)
        keys = [r.key for p in plugins.all_plugins() for r in p.rules]
        dup = {k for k in keys if keys.count(k) > 1}
        self.assertEqual(dup, set(), f"存在重复规则键：{dup}")

    def test_04_每条规则都有依据与整改(self):
        plugins.load_builtin_plugins(force=True)
        for p in plugins.all_plugins():
            for r in p.rules:
                with self.subTest(rule=r.key):
                    self.assertTrue(r.basis_hint, "依据不得为空，否则缺陷无出处")
                    self.assertTrue(r.standard_ref, "须标注所依据的指引/法规")
                    self.assertTrue(r.description)
                    self.assertIn(r.coso_element,
                                  ("控制环境", "风险评估", "控制活动", "信息与沟通", "监控"))
        # 整改可按领域复用，但同一插件内每个领域至少应有一条自带整改模板
        for p in plugins.all_plugins():
            for a in {r.area for r in p.rules}:
                self.assertTrue(any(r.remediation for r in p.rules if r.area == a),
                                f"插件 {p.id} 的领域 {a} 缺少整改模板")

    def test_05_需外部数据的插件默认关闭(self):
        plugins.load_builtin_plugins(force=True)
        ids = {p.id for p in plugins.active_plugins()}
        self.assertNotIn("license_review", ids,
                         "证照核验需官方数据源，未接入时不得参与检查")
        plugins.enable_external(["license_review"])
        try:
            ids2 = {p.id for p in plugins.active_plugins()}
            self.assertIn("license_review", ids2)
        finally:
            plugins.reset_registry()
            plugins.load_builtin_plugins(force=True)

    def test_06_题库覆盖且键唯一(self):
        bank = plugins.question_bank()
        self.assertGreaterEqual(len(bank), 60)
        keys = [b["key"] for b in bank]
        self.assertEqual(len(keys), len(set(keys)))
        for b in bank:
            self.assertTrue(b["question"])
            self.assertTrue(b["standard_ref"])

    def test_07_画像优先排序(self):
        bank = plugins.question_bank("公司有大量工程项目与担保业务")
        top_keys = [b["key"] for b in bank[:10]]
        self.assertTrue(any(k.startswith("eng_") or k.startswith("guarantee_")
                            for k in top_keys),
                        "命中画像的插件题目应排在前面")


class TestBaseNotHardcoded(unittest.TestCase):
    """验收标准：新增检查域不得改动基座。"""

    def test_08_基座不含具体业务域检查项(self):
        with open(DIRECTOR_PATH, "r", encoding="utf-8") as f:
            src = f.read()
        # 只扫描"检查规则相关"区段（S8 制度生成章节里出现业务域名属正常文案，
        # 与"是否硬编码检查项"无关），并去掉注释行避免文档误判
        head = src.split("def build_ic_system")[0]
        code = "\n".join(l for l in head.splitlines() if not l.strip().startswith("#"))
        forbidden = ["存货管理", "固定资产", "担保业务", "工程项目", "全面预算",
                     "合同管理", "研究与开发", "业务外包", "人力资源", "财务报告"]
        hit = [w for w in forbidden if w in code]
        self.assertEqual(hit, [], f"基座仍硬编码业务域：{hit}")

    def test_09_基座不含逐条触发判断(self):
        with open(DIRECTOR_PATH, "r", encoding="utf-8") as f:
            src = f.read()
        # assess_controls 若还有逐条 if 判断，说明规则没真正外置
        m = re.search(r"def assess_controls.*?(?=\ndef |\n# -{10,})", src, re.S)
        self.assertIsNotNone(m)
        body = m.group(0)
        self.assertNotIn("if ", body.replace("if not", ""),
                         "assess_controls 不应保留逐条触发判断")


class TestMigrationEquivalence(unittest.TestCase):
    """迁移前后行为等价：原 12 项的触发词与归属不得改变。"""

    def test_10_原12项全部仍在(self):
        keys = set(plugins.known_question_keys())
        for k in LEGACY_KEYS:
            self.assertIn(k, keys)

    def test_11_反向规则被否定词触发(self):
        f = assess_controls(_case(segregation_of_duties="否"))
        self.assertEqual([x["key"] for x in f], ["segregation_of_duties"])
        self.assertEqual(f[0]["area"], "资金管理")
        self.assertEqual(f[0]["coso_element"], "控制活动")
        self.assertTrue(f[0]["signals"]["is_key_control"])

    def test_12_正向规则只被肯定词触发(self):
        hit = assess_controls(_case(management_override_risk="存在"))
        self.assertEqual([x["key"] for x in hit], ["management_override_risk"])
        miss = assess_controls(_case(management_override_risk="否"))
        self.assertEqual(miss, [], "正向规则不得被否定回答误触发")

    def test_13_空回答不触发任何规则(self):
        self.assertEqual(assess_controls(_case(segregation_of_duties="")), [])
        self.assertEqual(assess_controls(_case(inventory_periodic_count="")), [])
        self.assertEqual(assess_controls(_case(guarantee_authorization=None)), [])

    def test_14_整改文案与迁移前一致(self):
        plugins.load_builtin_plugins(force=True)
        from src.ic_specialist import director
        old = director.REMEDIATION_PLAYBOOK
        for area, tpl in old.items():
            got = plugins.remediation_for("", area)
            self.assertEqual(got, tpl, f"领域 {area} 整改文案与迁移前不一致")

    def test_15_外汇合规仍用专属文案(self):
        plugins.load_builtin_plugins(force=True)
        got = plugins.remediation_for("cross_border_fx_compliance", "资金管理")
        self.assertIn("外汇合规核对流程", got[0])


class TestNewDomains(unittest.TestCase):
    def test_16_新检查域可触发(self):
        f = assess_controls(_case(inventory_periodic_count="未建立盘点制度"))
        self.assertEqual(len(f), 1)
        self.assertEqual(f[0]["area"], "存货管理")
        self.assertEqual(f[0]["evidence_ids"], ["Q:inventory_periodic_count"])
        self.assertEqual(f[0]["standard_ref"], "应用指引第8号——资产管理")

    def test_17_多域并发命中(self):
        f = assess_controls(_case(
            guarantee_authorization="未经董事会审批",
            contract_seal="印章无登记",
            seal_management="无审批登记",
            budget_adjustment_control="预算调整无审批",
        ))
        keys = {x["key"] for x in f}
        self.assertTrue({"guarantee_authorization", "seal_management",
                         "budget_adjustment_control"} <= keys)
        self.assertNotIn("contract_seal", keys, "未注册的键不应被静默当作已查项")

    def test_18_loss_hint不参与分级(self):
        """无量化依据时，等级只能由 signals 定性判定。"""
        plugins.load_builtin_plugins(force=True)
        from src.knowledge.defect_grading import grade_defect
        d = grade_defect("测试缺陷", signals={"absence_of_control": True},
                         loss_amount=None, loss_source="unquantified")
        self.assertFalse(d["loss_quantified"])
        self.assertIn("定性", d["severity_basis"])

    def test_19_提供量化金额才走阈值(self):
        case = _case(segregation_of_duties="否")
        case["loss_estimates"] = {"segregation_of_duties": 600}
        res = run_specialist_check(case)
        d = res["defect_table"][0]
        self.assertTrue(d["loss_quantified"])
        self.assertEqual(d["severity"], "重大缺陷")

    def test_20_rcm取自插件声明的责任与频率(self):
        plugins.load_builtin_plugins(force=True)
        f = assess_controls(_case(inventory_periodic_count="无"))
        rcm = build_rcm(f, {})
        self.assertEqual(rcm[0]["responsible"], "仓储部/财务部")
        self.assertEqual(rcm[0]["control_frequency"], "月度抽盘/年度全盘")
        self.assertEqual(rcm[0]["standard_ref"], "应用指引第8号——资产管理")

    def test_21_整改取自插件而非通用兜底(self):
        plugins.load_builtin_plugins(force=True)
        f = assess_controls(_case(eng_bidding_compliance="未招标"))
        from src.knowledge.defect_grading import grade_defect
        d = [grade_defect(x["description"], coso_element=x["coso_element"],
                           signals=x["signals"], basis=x["basis_hint"])
             for x in f]
        for x, src in zip(d, f):
            x["area"] = src["area"]
            x["key"] = src["key"]
        m = build_remediation(d, {})
        self.assertIn("招标", m[0]["measure"])
        self.assertNotIn("补充控制设计或强化执行", m[0]["measure"])


class TestCoverageDisclosure(unittest.TestCase):
    def test_22_结果披露检查覆盖面(self):
        res = run_specialist_check(_case(segregation_of_duties="否"))
        cov = res["check_coverage"]
        self.assertGreater(cov["plugin_stats"]["rule_active"], 60)
        self.assertIn("应用指引第8号——资产管理", cov["standards_covered"])

    def test_23_未识别问卷键被披露(self):
        res = run_specialist_check(_case(segregation_of_duties="否", 某个未知项="x"))
        cov = res["questionnaire_coverage"]
        self.assertIn("某个未知项", cov["unrecognized_keys"])
        self.assertEqual(cov["unrecognized_count"], 1)

    def test_24_结果通过结果契约校验(self):
        from src.guardrails.schemas import validate_output
        res = run_specialist_check(_case(segregation_of_duties="否"))
        ok, errs = validate_output(res, "specialist_result")
        # run_specialist_check 产出的是内部结果，不含信封字段属预期；
        # 此处只校验 check_coverage 字段本身不违反契约
        payload = {"output_type": "specialist_result", "schema_version": "1.0.0",
                   "generated_at": "2026-10-14T00:00:00", "status": "ok",
                   "summary": {"company": "x", "use_llm": False, "findings": 1},
                   "docs": {}, "check_coverage": res["check_coverage"]}
        ok2, errs2 = validate_output(payload, "specialist_result")
        self.assertTrue(ok2, f"check_coverage 违反结果契约：{errs2}")

    def test_25_已知键数随插件增长(self):
        self.assertGreater(len(QUESTIONNAIRE_KEYS), 60)


class TestRuleMatching(unittest.TestCase):
    def test_26_子串匹配兼容口语回答(self):
        r = plugins.rule_index()["segregation_of_duties"]
        self.assertTrue(rule_matches(r, "否"))
        self.assertTrue(rule_matches(r, "未分离"))
        self.assertTrue(rule_matches(r, "采购与付款由同一人负责，没有分离"))
        self.assertFalse(rule_matches(r, "已分离"))

    def test_27_默认词表区分正反措辞(self):
        r = plugins.rule_index()["management_override_risk"]
        self.assertTrue(r.positive)
        self.assertTrue(rule_matches(r, "存在"))
        self.assertFalse(rule_matches(r, "不存在"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
