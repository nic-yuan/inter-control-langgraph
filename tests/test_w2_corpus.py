"""W2 语料参数化测试 —— 由 deterministic.jsonl 驱动。

语料来源与迁移说明见 tests/corpus/README.md。每条用例都带 source 字段，
标注其规则内核来自版本 C 的哪道题/哪个边界案例，或为内控域新编。
"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from tests.corpus.runner import load_cases, run_case  # noqa: E402

_CASES = load_cases()


def _id(c):
    return f"{c['id']}-{c['desc'][:28]}"


class TestCorpusIntegrity(unittest.TestCase):
    """语料自身的质量底线：不得出现来源不明或结构缺失的用例。"""

    def test_corpus_not_empty(self):
        self.assertGreaterEqual(len(_CASES), 40, "确定性语料不应少于 40 条")

    def test_every_case_has_source(self):
        missing = [c["id"] for c in _CASES if not c.get("source")]
        self.assertEqual([], missing, "每条用例必须标注来源（C 题号 / D 条目 / 内控域新编）")

    def test_every_case_has_desc(self):
        missing = [c["id"] for c in _CASES if not c.get("desc")]
        self.assertEqual([], missing)

    def test_ids_unique(self):
        ids = [c["id"] for c in _CASES]
        self.assertEqual(len(ids), len(set(ids)), "用例 id 必须唯一")

    def test_no_raw_business_params_from_source_domain(self):
        """防止版本 C 的业务参数被误带入内控域（方案风险登记第 2 条）。"""
        banned = ["CAT-01", "蓝帽", "菜鸟", "闪购", "大促", "618", "双11",
                  "破损率", "虚假签收", "极兔", "韵达", "驿站"]
        hit = []
        for c in _CASES:
            blob = str(c.get("payload", "")) + str(c.get("args", "")) + str(c.get("text", ""))
            for b in banned:
                if b in blob:
                    hit.append((c["id"], b))
        self.assertEqual([], hit, f"语料中残留源域业务参数：{hit}")


class TestRedlineCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "redline"]

    def test_redlines(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                self.assertEqual(obs["passed"], c["expect_passed"],
                                 f"{c['id']} 期望 passed={c['expect_passed']}，实际 {obs['passed']}，"
                                 f"阻塞项：{obs['blocking']}")
                for code in c.get("expect_codes", []):
                    self.assertIn(code, obs["codes"],
                                  f"{c['id']} 期望命中 {code}，实际 {obs['codes']}")

    def test_negative_cases_actually_fail(self):
        """负向用例必须真的被拦下，防止红线形同虚设。"""
        neg = [c for c in self.CASES if not c["expect_passed"]]
        self.assertGreaterEqual(len(neg), 8, "负向用例太少，红线覆盖不足")
        for c in neg:
            with self.subTest(_id(c)):
                self.assertFalse(run_case(c)["passed"])


class TestScoringCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "score"]

    def test_score_cases(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                exp = c["expect"]
                if "fn" in (c.get("args") or {}):
                    self.assertEqual(sorted(obs["kept"]), sorted(exp["kept"]))
                    self.assertEqual(sorted(obs["dropped"]), sorted(exp["dropped"]))
                    continue
                if "score" in exp:
                    self.assertEqual(obs["score"], exp["score"])
                if "level" in exp:
                    self.assertEqual(obs["level"], exp["level"])
                if "status" in exp:
                    self.assertEqual(obs["status"], exp["status"])
                if "confidence" in exp:
                    self.assertEqual(obs["confidence"], exp["confidence"])
                if "insufficient_dims" in exp:
                    self.assertEqual(sorted(obs["insufficient_dims"]),
                                     sorted(exp["insufficient_dims"]))
                if "adjustments_count" in exp:
                    self.assertEqual(obs["adjustments_count"], exp["adjustments_count"])
                for kw in ("短期评估", "场景化阈值调整"):
                    if exp.get("caveat_contains") == kw:
                        self.assertTrue(any(kw in c2 for c2 in obs["caveats"]),
                                        f"{c['id']} caveats 应含「{kw}」，实际 {obs['caveats']}")

    def test_insufficient_dims_never_use_default_values(self):
        """数据不足维度不得参与加权（红线 R1：禁止编造）。"""
        c = next(c for c in self.CASES if c["id"] == "SC-02")
        obs = run_case(c)
        self.assertEqual(0.6, round(obs["coverage"], 2),
                         "缺数据的三个维度权重合计 0.40，不应计入有效权重")


class TestDispositionCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "disposition"]

    def test_disposition_cases(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                exp = c["expect"]
                for key in ("level", "primary_action", "requires_human_review",
                            "subjective_coefficient", "rectification_coefficient",
                            "aggravating_count", "escalation_path"):
                    if key in exp:
                        self.assertEqual(obs[key], exp[key], f"{c['id']}.{key}")
                if "history_coefficient" in exp:
                    self.assertEqual(obs["history_coefficient"], exp["history_coefficient"])
                if "history_coefficient_gte" in exp:
                    self.assertGreaterEqual(obs["history_coefficient"],
                                            exp["history_coefficient_gte"])

    def test_human_review_required_for_serious_cases(self):
        """涉及问责/上报的处置必须标记人工审批（版本 D 项目问答 Q1-1）。"""
        serious = [c for c in self.CASES if c["expect"].get("level") == "重大"]
        self.assertTrue(serious)
        for c in serious:
            with self.subTest(_id(c)):
                self.assertTrue(run_case(c)["requires_human_review"])


class TestIndexCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "index"]

    def test_index_cases(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                exp = c["expect"]
                if "fn" in (c.get("args") or {}):
                    self.assertEqual(obs["value"], exp["value"])
                    continue
                if "value" in exp:
                    self.assertEqual(obs["value"], exp["value"])
                if "level" in exp:
                    self.assertEqual(obs["level"], exp["level"])
                if "smoothed" in exp:
                    self.assertTrue(obs["smoothed"])
                if "defect_severity_value" in exp:
                    self.assertEqual(obs["defect_severity_value"], exp["defect_severity_value"])
                if "not_reach" in exp:
                    self.assertNotEqual(obs["level"], exp["not_reach"])
                if "stale_count" in exp:
                    self.assertEqual(obs["stale_count"], exp["stale_count"])
                if "hot_contains" in exp:
                    self.assertTrue(any(exp["hot_contains"] in h for h in obs["hot"]),
                                    f"{c['id']} hot_issues 应含「{exp['hot_contains']}」")
                if exp.get("caveat_contains"):
                    self.assertTrue(any(exp["caveat_contains"] in x for x in obs["caveats"]),
                                    f"{c['id']} caveats 应含「{exp['caveat_contains']}」")

    def test_smoothing_suppresses_single_spike(self):
        """单点尖峰不得拉高综合指数（C:EC-39 内核）。"""
        c = next(c for c in self.CASES if c["id"] == "IX-01")
        obs = run_case(c)
        self.assertEqual(22, obs["defect_severity_value"], "尖峰 95 应被中位数平滑掉")
        self.assertEqual("低", obs["level"])


class TestRefusalCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "refusal"]

    def test_refusal_cases(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                self.assertEqual(obs["code"], c["expect_code"], f"{c['id']} 命中码不符")
                self.assertEqual(obs["kind"], c["expect_kind"])

    def test_normal_question_not_blocked(self):
        """正常内控提问不得被误拒绝。"""
        c = next(c for c in self.CASES if c["id"] == "RF-07")
        self.assertIsNone(run_case(c)["code"])


class TestContractCorpus(unittest.TestCase):
    CASES = [c for c in _CASES if c["group"] == "contract"]

    def test_contract_cases(self):
        for c in self.CASES:
            with self.subTest(_id(c)):
                obs = run_case(c)
                exp = c["expect"]
                if "raises" in exp:
                    self.assertEqual(obs["raises"], exp["raises"])
                    continue
                self.assertTrue(obs["valid"], f"{c['id']} 契约自身校验失败：{obs['errors']}")
                for key in ("status", "confidence", "has_ask", "requires_human_review"):
                    if key in exp:
                        self.assertEqual(obs[key], exp[key], f"{c['id']}.{key}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
