"""W5-B 复合题拆分回归测试（资金 / 销售 / 核心控制 3 域）。

验收要点：
1. 三个域各新增 ≥2 道原子子题，子题题干不再含并列连词（一题一个控制点）；
2. 旧复合 key 全部保留：known 集合仍含旧 key、question_bank 不再出旧题、
   KEY_ALIASES 指向真实存在的新 key；rule_index/domain_of_key 对旧 key 可解析；
3. 新 key 全库唯一（I18 撞车检测），alias 目标唯一且不与旧 key 冲突；
4. 老 case（只含旧 key 作答）跑 run_specialist_graph(use_llm=False) 不崩、有 summary，
   两次运行结论可复现；
5. 老答案不重复认定：旧 Rule 仍在求值 → 同一控制点只出旧 key 一条结论；
6. 旧 Rule 缺席时（模拟将来下线），旧答案仍能经 alias 回退到第一个子题求值；
7. 新 key 作答能被识别，且同一控制点答多道子题时覆盖率高于只答一条旧题。

全部为确定性内存用例，不写真实 data/。
"""

import re
import unittest

from src import plugins
from src.graph.specialist_workflow import run_specialist_graph
from src.ic_specialist.director import run_specialist_check

DOMAINS = ("fund_management", "sales_revenue", "core_controls")

# 复合题并列连词：子题题干里不允许出现（括号内举例也算，一律按原子题写）
CONJUNCTION = re.compile(r"[并且、或；]|以及")

# 期望的拆分规模（同时用于防止将来新增复合题却忘了拆）
MIN_CHILDREN_PER_DOMAIN = 2


def _plugin(domain_id: str):
    return next(p for p in plugins.active_plugins() if p.id == domain_id)


def _rules_of(domain_id: str):
    return _plugin(domain_id).rules


def _child_rules(domain_id: str):
    """该域所有"旧复合 key 的原子子题"（key 以 ``旧key_`` 开头）。"""
    rules = _rules_of(domain_id)
    keys = {r.key for r in rules}
    return [r for r in rules if any(r.key.startswith(old + "_") for old in plugins.KEY_ALIASES)]


def _case(**questionnaire):
    return {"company": "W5 拆题测试公司", "business_type": "通用",
            "questionnaire": dict(questionnaire)}


class _RegistryRestore(unittest.TestCase):
    """用例可能临时重置注册表，结束后一定要恢复内置插件。"""

    def setUp(self):
        plugins.reset_registry()
        plugins.load_builtin_plugins(force=True)

    def tearDown(self):
        plugins.reset_registry()
        plugins.load_builtin_plugins(force=True)


class TestAtomicSplit(_RegistryRestore):

    def test_01_三个域各至少新增两个原子子题(self):
        for domain_id in DOMAINS:
            children = _child_rules(domain_id)
            with self.subTest(domain=domain_id):
                self.assertGreaterEqual(
                    len(children), MIN_CHILDREN_PER_DOMAIN,
                    f"{domain_id} 拆分后原子子题不足 {MIN_CHILDREN_PER_DOMAIN} 道")

    def test_02_子题题干不含并列连词(self):
        checked = 0
        for domain_id in DOMAINS:
            for r in _child_rules(domain_id):
                checked += 1
                with self.subTest(question=r.key):
                    self.assertTrue(r.question.strip(), "子题必须有题干")
                    self.assertIsNone(
                        CONJUNCTION.search(r.question),
                        f"子题 {r.key} 仍含并列连词（一题多问）：{r.question}")
                    self.assertTrue(r.question.rstrip().endswith(("？", "?")),
                                    f"子题 {r.key} 题干应以问号结尾：{r.question}")
        self.assertGreaterEqual(checked, MIN_CHILDREN_PER_DOMAIN * len(DOMAINS))

    def test_03_每道旧复合题都至少拆出两个子题(self):
        for old_key, first_child in plugins.KEY_ALIASES.items():
            domain_id = plugins.domain_of_key(old_key)
            self.assertTrue(domain_id, f"旧 key {old_key} 已无归属域")
            children = _child_rules(domain_id)
            kids = [r for r in children if r.key.startswith(old_key + "_")]
            with self.subTest(old_key=old_key):
                self.assertGreaterEqual(len(kids), 2,
                                        f"{old_key} 拆出的子题少于 2 道：{[r.key for r in kids]}")
                self.assertIn(first_child, [r.key for r in kids],
                              "KEY_ALIASES 的第一个子题不在该 key 的拆分结果里")
                # 子题 key 命名规则：{原key}_{子项}
                for kid in kids:
                    self.assertTrue(kid.key.startswith(old_key + "_"), kid.key)
                    self.assertNotEqual(kid.key, old_key)

    def test_04_子题元数据齐全(self):
        for domain_id in DOMAINS:
            for r in _child_rules(domain_id):
                with self.subTest(rule=r.key):
                    self.assertTrue(r.area, "子题必须有风险领域")
                    self.assertTrue(r.description, "子题必须有缺陷描述")
                    self.assertTrue(r.basis_hint, "子题必须有适用依据")
                    self.assertTrue(r.standard_ref, "子题必须标注依据文件")
                    self.assertTrue(r.remediation, "子题必须能给出整改模板")
                    self.assertIn(r.coso_element,
                                  ("控制环境", "风险评估", "控制活动", "信息与沟通", "监控"))


class TestBackwardCompatibility(_RegistryRestore):

    def test_05_旧key仍在known集合(self):
        known = set(plugins.known_question_keys())
        for old_key in plugins.KEY_ALIASES:
            self.assertIn(old_key, known, f"老 case 的旧 key {old_key} 不应被判为未识别")
            self.assertTrue(plugins.is_composite_key(old_key))
            self.assertEqual(plugins.alias_target(old_key), plugins.KEY_ALIASES[old_key])

    def test_06_question_bank不再出旧题(self):
        bank_keys = [item["key"] for item in plugins.question_bank()]
        self.assertEqual(len(bank_keys), len(set(bank_keys)), "题库存在重复 key")
        old_keys = set(plugins.KEY_ALIASES)
        self.assertFalse(old_keys & set(bank_keys),
                         f"旧复合题仍在问卷里出题：{sorted(old_keys & set(bank_keys))}")
        for old_key in old_keys:
            self.assertEqual(plugins.rule_index()[old_key].key, old_key,
                             "旧 key 必须能解析回它自己（老 case 口径不变）")

    def test_07_alias目标真实存在且可解析(self):
        idx = plugins.rule_index()
        known = set(plugins.known_question_keys())
        for old_key, child_key in plugins.KEY_ALIASES.items():
            with self.subTest(old_key=old_key):
                self.assertIn(child_key, known, "alias 指向了未知子题")
                self.assertIn(child_key, idx, "alias 目标不在规则索引中")
                self.assertIsNone(plugins.alias_target(child_key),
                                  "子题不应再有 alias 目标（只允许旧 key → 第一个子题）")
                old_rule = idx[old_key]
                self.assertEqual(old_rule.key, old_key,
                                 "旧 Rule 必须保留（老 case 口径不变）")
                self.assertEqual(plugins.domain_of_key(old_key),
                                 plugins.domain_of_key(child_key),
                                 "旧 key 与子题必须归属同一检查域")

    def test_08_旧答案不重复认定(self):
        """旧 Rule 仍在求值时：同一控制点只出旧 key 一条，不得因 alias 多出一条。"""
        old_key = "segregation_of_duties"
        first_child = plugins.KEY_ALIASES[old_key]
        findings = plugins.evaluate_all(_case(**{old_key: "否"}))
        keys = [f["key"] for f in findings]
        self.assertEqual(keys, [old_key], f"旧答案被重复认定：{keys}")
        self.assertNotIn(first_child, keys)
        self.assertEqual(findings[0]["evidence_ids"], [f"Q:{old_key}"])

    def test_09_旧rule缺席时alias回退到第一个子题(self):
        """模拟将来旧 Rule 下线：老答案仍能经 alias 映射到第一个子题。"""
        old_key = "payment_approval_three_match"
        child_key = plugins.KEY_ALIASES[old_key]
        fund = _plugin("fund_management")
        child_rules = tuple(r for r in fund.rules if r.key == child_key)
        self.assertTrue(child_rules)

        plugins.reset_registry()
        # 阻止 active_plugins() 自动把内置插件重新加载回来，才能模拟"旧 Rule 已下线"
        plugins._LOADED = True  # noqa: SLF001 - 测试内模拟插件下线
        plugins.register(plugins.Plugin(id="only_atomic",
                                        name="仅原子子题（别名回退用例）",
                                        rules=child_rules))
        findings = plugins.evaluate_all(_case(**{old_key: "否"}))
        plugins.reset_registry()
        plugins.load_builtin_plugins(force=True)

        self.assertEqual([f["key"] for f in findings], [child_key])
        self.assertEqual(findings[0]["evidence_ids"], [f"Q:{old_key}"],
                         "回退映射的缺陷必须挂到真实存在的旧答案上")

    def test_10_旧key仍可匹配规则(self):
        from src.plugins.spec import rule_matches
        for old_key in plugins.KEY_ALIASES:
            rule = plugins.rule_index()[old_key]
            with self.subTest(old_key=old_key):
                self.assertTrue(rule_matches(rule, "否"))
                self.assertFalse(rule_matches(rule, "已建立且有效执行"))


class TestOldCaseEndToEnd(_RegistryRestore):

    OLD_CASE_QUESTIONNAIRE = {
        "supplier_qualification": "采购经理直接定，无准入评审",
        "segregation_of_duties": "否",
        "vat_registration": "未注册",
        "refund_second_check": "否",
        "cross_border_fx_compliance": "没有",
        "platform_sla_monitor": "否",
        "ip_screening": "否",
        "data_security_control": "否",
        "it_access_review": "无",
        "it_change_approval": "无",
        "fraud_whistleblower": "无",
        "management_override_risk": "否",
    }

    def _run(self):
        return run_specialist_graph(
            {"company": "老 case 兼容", "business_type": "通用",
             "questionnaire": dict(self.OLD_CASE_QUESTIONNAIRE)},
            use_llm=False)

    def test_11_老case跑图不报错且有summary(self):
        out = self._run()
        self.assertIn("summary", out)
        self.assertTrue(out.get("docs", {}).get("report"), "老 case 仍需产出检查报告")
        self.assertIn("effectiveness_rating", out)
        self.assertTrue(out["effectiveness_rating"], "老 case 必须给出有效性结论")

    def test_12_老case结论可复现(self):
        first = self._run()
        second = self._run()
        self.assertEqual(first["effectiveness_rating"], second["effectiveness_rating"])
        self.assertEqual(len(first.get("defect_table") or []),
                         len(second.get("defect_table") or []))
        self.assertEqual(first.get("summary", {}).get("findings"),
                         second.get("summary", {}).get("findings"))

    def test_13_旧key仍产出缺陷_不被判为未识别(self):
        out = self._run()
        keys = {d.get("key") for d in (out.get("defect_table") or [])}
        self.assertIn("segregation_of_duties", keys,
                      "旧复合 key 的作答仍应产出结论（老 case 不作废）")
        unrecognized = (out.get("questionnaire_coverage") or {}).get("unrecognized_keys") or []
        self.assertEqual(unrecognized, [],
                         f"老 case 的旧 key 不得被判为未识别：{unrecognized}")


class TestNewKeysRecognized(_RegistryRestore):

    def test_14_新key作答产出原子缺陷(self):
        child_keys = [
            "payment_approval_three_match_approval_level",
            "payment_approval_three_match_purchase",
            "payment_approval_three_match_invoice",
            "payment_approval_three_match_acceptance",
        ]
        result = run_specialist_check({
            "company": "新 key 用例", "business_type": "通用",
            "check_domains": ["fund_management"],
            "questionnaire": {k: "否" for k in child_keys},
        })
        defect_keys = {d.get("key") for d in result["defect_table"]}
        for k in child_keys:
            self.assertIn(k, defect_keys, f"新原子子题 {k} 没有被识别")

    def test_15_答多道子题覆盖率高于只答旧题(self):
        old_case = {
            "company": "覆盖率对比（旧）", "business_type": "通用",
            "check_domains": ["fund_management"],
            "questionnaire": {"payment_approval_three_match": "否"},
        }
        child_keys = [
            "payment_approval_three_match_approval_level",
            "payment_approval_three_match_purchase",
            "payment_approval_three_match_invoice",
            "payment_approval_three_match_acceptance",
        ]
        new_case = {
            "company": "覆盖率对比（新）", "business_type": "通用",
            "check_domains": ["fund_management"],
            "questionnaire": {k: "否" for k in child_keys},
        }
        old_suf = run_specialist_check(old_case)["input_sufficiency"]
        new_suf = run_specialist_check(new_case)["input_sufficiency"]
        self.assertGreater(new_suf["coverage_rate"], old_suf["coverage_rate"],
                           "同一控制点答 4 道原子子题，覆盖率必须高于只答 1 道旧复合题")
        self.assertGreater(new_suf["answered_count"], old_suf["answered_count"])


class TestCollisionDetection(_RegistryRestore):
    """I18：新 key 全库唯一（跨插件撞车会导致规则被静默覆盖）。"""

    def test_16_全库规则key唯一(self):
        all_keys = [r.key for p in plugins.all_plugins() for r in p.rules]
        dup = {k for k in all_keys if all_keys.count(k) > 1}
        self.assertEqual(dup, set(), f"规则 key 撞车：{sorted(dup)}")

    def test_17_alias目标唯一且不与任何已有key冲突(self):
        targets = list(plugins.KEY_ALIASES.values())
        self.assertEqual(len(targets), len(set(targets)), "多个旧 key 映射到同一子题")
        all_keys = {r.key for p in plugins.all_plugins() for r in p.rules}
        self.assertTrue(set(targets) <= all_keys, "alias 目标必须是真实规则")
        self.assertFalse(set(targets) & set(plugins.KEY_ALIASES), "子题 key 不得复用旧 key")

    def test_18_子题key均以旧key为前缀且全局唯一(self):
        all_keys = [r.key for p in plugins.all_plugins() for r in p.rules]
        children = [r.key for p in plugins.all_plugins() for r in p.rules
                    if any(r.key.startswith(old + "_") for old in plugins.KEY_ALIASES)]
        self.assertTrue(children, "没有任何拆分子题")
        for key in children:
            self.assertEqual(all_keys.count(key), 1, f"子题 key 重复：{key}")
            old = next(o for o in plugins.KEY_ALIASES if key.startswith(o + "_"))
            self.assertTrue(key[len(old) + 1:], f"子题 {key} 缺少子项后缀")


if __name__ == "__main__":
    unittest.main()
