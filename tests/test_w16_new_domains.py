"""W16 并入②③④⑤：新增与补充的检查域。

并入来源与转化口径：
- `channel_agent`（代理商/渠道）← 原 Skill 02 代理商风险识别（v1.1.0）
- `post_investment`（投后管理）← 原 Skill 04 投后管理（v3.0）
- 销售域 3 条激励/返利规则 ← 原 Skill 03 激励估算（v1.1.0）
- 证照域 3 条操作层规则 ← 原 Skill 01 证照资质审核（v1.3.0）

**原 Skill 是"业务怎么干"的作业 SOP，本测试检查的是"内控有没有"的规则。**
两者不是一回事，转化时逐条重述为控制存在性问题，而不是照抄作业步骤。

守门要点：
1. 新域能被专项检查单独选中（不是只能全量跑）。
2. 依据必须能回溯到制度库原文（不变式 I2），不许出现"未收录"却冒充可回溯。
3. 新增规则不得与既有 key 撞车（撞车会静默覆盖，等于把旧规则悄悄换掉）。
"""

import unittest

from src import plugins as _plugins
from src.ic_specialist.director import run_specialist_check
from src.knowledge.defect_grading import resolve_basis
from src.plugins import domain_of_key

CHANNEL_KEYS = (
    "agent_entry_due_diligence", "agent_grading_authorization",
    "agent_ongoing_monitoring", "agent_blacklist_exit",
    "agent_rebate_deposit_control", "agent_related_party_declaration",
    "agent_authorization_letter", "agent_renewal_assessment",
)
POST_INV_KEYS = (
    "post_inv_management_system", "post_inv_milestone_tracking",
    "post_inv_financial_monitoring", "post_inv_material_events",
    "post_inv_team_stability", "post_inv_valuation_impairment",
    "post_inv_governance_participation", "post_inv_exit_management",
)
ADDED_KEYS = (
    "incentive_policy_approval", "incentive_calculation_review",
    "incentive_payment_segregation",
)


class TestDomainRegistration(unittest.TestCase):
    def test_01_新域已注册(self):
        _plugins.load_builtin_plugins()
        ids = _plugins.domain_ids()
        self.assertIn("channel_agent", ids)
        self.assertIn("post_investment", ids)

    def test_02_新规则键无撞车(self):
        """key 撞车会静默覆盖旧规则——等于不知不觉换掉一条检查项。"""
        _plugins.load_builtin_plugins()
        for k in CHANNEL_KEYS:
            with self.subTest(k):
                self.assertEqual(domain_of_key(k), "channel_agent", f"{k} 归属异常")
        for k in POST_INV_KEYS:
            with self.subTest(k):
                self.assertEqual(domain_of_key(k), "post_investment", f"{k} 归属异常")
        for k in ADDED_KEYS:
            with self.subTest(k):
                self.assertEqual(domain_of_key(k), "sales_revenue", f"{k} 归属异常")


class TestChannelAgentDomain(unittest.TestCase):
    def test_03_专项检查可选中该域(self):
        r = run_specialist_check({
            "company": "渠道测试主体", "check_domains": ["channel_agent"],
            "questionnaire": {"agent_entry_due_diligence": "没有，都是熟人介绍的",
                              "agent_related_party_declaration": "从来没申报过"},
        })
        self.assertGreaterEqual(r["findings_count"], 2)
        hit = {d["key"] for d in r["defect_table"]}
        self.assertIn("agent_entry_due_diligence", hit)
        self.assertIn("agent_related_party_declaration", hit)

    def test_04_依据可回溯(self):
        r = run_specialist_check({
            "company": "渠道测试主体", "check_domains": ["channel_agent"],
            "questionnaire": {"agent_entry_due_diligence": "没有做尽调"},
        })
        d = r["defect_table"][0]
        basis = resolve_basis(d.get("basis", ""), d.get("description", ""))
        self.assertTrue(basis.get("doc_id"), f"依据未命中制度库：{d.get('basis')}")


class TestPostInvestmentDomain(unittest.TestCase):
    def test_05_投后缺陷可识别(self):
        r = run_specialist_check({
            "company": "投后测试主体", "check_domains": ["post_investment"],
            "questionnaire": {"post_inv_management_system": "投后没人管",
                              "post_inv_valuation_impairment": "从来没做过减值测试"},
        })
        keys = {d["key"] for d in r["defect_table"]}
        self.assertIn("post_inv_management_system", keys)
        self.assertIn("post_inv_valuation_impairment", keys)

    def test_06_依据可回溯到资金活动指引(self):
        r = run_specialist_check({
            "company": "投后测试主体", "check_domains": ["post_investment"],
            "questionnaire": {"post_inv_financial_monitoring": "拿不到报表"},
        })
        d = r["defect_table"][0]
        self.assertIn("资金活动", str(d.get("basis", "")), "投后依据应为应用指引第6号")


class TestAddedRules(unittest.TestCase):
    def test_07_激励检查点生效(self):
        r = run_specialist_check({
            "company": "激励测试主体", "check_domains": ["sales_revenue"],
            "questionnaire": {"incentive_policy_approval": "口头说的，没有书面政策",
                              "incentive_calculation_review": "谁算谁发，没人复核"},
        })
        keys = {d["key"] for d in r["defect_table"]}
        self.assertIn("incentive_policy_approval", keys)
        self.assertIn("incentive_calculation_review", keys)

    def test_08_证照操作层检查点生效(self):
        """证照域需外部数据源，默认不启用；启用后新增的三条必须可用。"""
        _plugins.enable_external(["license_review"])
        try:
            r = run_specialist_check({
                "company": "证照测试主体", "check_domains": ["license_review"],
                "questionnaire": {"license_ledger_completeness": "没有台账",
                                  "license_authenticity_verification": "从来没核验过真伪"},
            })
            keys = {d["key"] for d in r["defect_table"]}
            self.assertIn("license_ledger_completeness", keys)
            self.assertIn("license_authenticity_verification", keys)
        finally:
            _plugins.reset_registry()
            _plugins.load_builtin_plugins(force=True)

    def test_09_新规则不破坏既有判定(self):
        """良好控制仍不得被误报（防新增规则带来的假阳性）。"""
        r = run_specialist_check({
            "company": "良好控制主体", "check_domains": ["channel_agent", "post_investment"],
            "questionnaire": {"agent_entry_due_diligence": "已建立准入尽调，每季度复核",
                              "post_inv_management_system": "已建立投后管理制度，有专人负责"},
        })
        self.assertEqual(r["findings_count"], 0,
                         f"良好控制被误报：{[d['key'] for d in r['defect_table']]}")


if __name__ == "__main__":
    unittest.main()
