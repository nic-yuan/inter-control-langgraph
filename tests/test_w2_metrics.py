"""W2 量化公式测试 —— 纯计算边界与方向一致性。"""
from __future__ import annotations

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.guardrails import validate_output, screen  # noqa: E402
from src.metrics import (  # noqa: E402
    DEFAULT_WEIGHTS, DEFAULT_SUB_WEIGHTS,
    MIN_COVERAGE_RATIO, UNSCORABLE_COVERAGE, HISTORY_MAX,
    DimensionInput, Adjustment, SubIndex, Violation,
    assess, confidence_from_coverage, confidence_ceiling, drop_outliers,
    decide, history_coefficient,
    compose, smooth, severity_index, remediation_lag_index,
)


def _full(**over):
    base = {"控制设计": 72, "执行有效性": 65, "合规符合性": 88, "监督整改": 70, "趋势": 60}
    base.update(over)
    return [DimensionInput(k, v) for k, v in base.items()]


class TestWeightIntegrity(unittest.TestCase):
    def test_default_weights_sum_to_one(self):
        self.assertAlmostEqual(1.0, sum(DEFAULT_WEIGHTS.values()), places=6)
        self.assertAlmostEqual(1.0, sum(DEFAULT_SUB_WEIGHTS.values()), places=6)


class TestRiskScoring(unittest.TestCase):
    def test_full_coverage_scoring(self):
        r = assess("甲公司", _full())
        self.assertAlmostEqual(71.9, r["overall_score"], places=1)
        self.assertEqual("中风险", r["risk_level"])
        self.assertEqual("ok", r["status"])

    def test_empty_dimensions_do_not_crash(self):
        r = assess("空主体", [])
        self.assertIsNone(r["overall_score"])
        self.assertEqual("无法评定", r["risk_level"])
        self.assertEqual(0.0, r["completeness"]["coverage_ratio"])

    def test_scores_are_clamped(self):
        r = assess("越界", [DimensionInput(k, 150) for k in DEFAULT_WEIGHTS])
        self.assertLessEqual(r["overall_score"], 100.0)
        r2 = assess("越界", [DimensionInput(k, -50) for k in DEFAULT_WEIGHTS])
        self.assertGreaterEqual(r2["overall_score"], 0.0)

    def test_insufficient_dims_excluded_from_weighting(self):
        """数据不足维度不得参与加权，也不得用默认值凑数（红线 R1）。"""
        dims = [DimensionInput("控制设计", 70), DimensionInput("执行有效性", 68),
                DimensionInput("合规符合性", None), DimensionInput("监督整改", None),
                DimensionInput("趋势", None)]
        r = assess("乙公司", dims)
        self.assertAlmostEqual(0.60, r["completeness"]["coverage_ratio"], places=2)
        self.assertEqual(["合规符合性", "监督整改", "趋势"],
                         sorted(r["completeness"]["insufficient_dimensions"]))
        # 仅两维参与：70*0.3 + 68*0.3 = 41.4 / 0.6 = 69.0
        self.assertAlmostEqual(69.0, r["overall_score"], places=1)

    def test_unscorable_when_coverage_below_floor(self):
        dims = [DimensionInput("控制设计", 70)] + \
               [DimensionInput(k, None) for k in list(DEFAULT_WEIGHTS)[1:]]
        r = assess("丙公司", dims)
        self.assertIsNone(r["overall_score"])
        self.assertEqual("无法评定", r["risk_level"])
        self.assertEqual(0.5, r["confidence"])

    def test_short_period_flagged(self):
        r = assess("丁公司", _full(), period_days=30)
        self.assertTrue(any("短期评估" in c for c in r["caveats"]))

    def test_adjustments_must_be_disclosed(self):
        r = assess("戊公司", _full(), adjustments=[Adjustment("重大变动期调整")])
        self.assertEqual(1, len(r["adjustments_applied"]))
        self.assertTrue(any("场景化阈值调整" in c for c in r["caveats"]))

    def test_unknown_adjustment_is_neutral(self):
        self.assertEqual(0.0, Adjustment("不存在的调整").shift())


class TestConfidenceTiers(unittest.TestCase):
    def test_three_tiers(self):
        self.assertEqual(0.9, confidence_from_coverage(1.0, False))
        self.assertEqual(0.8, confidence_from_coverage(1.0, True))
        self.assertEqual(0.8, confidence_from_coverage(0.5, False))
        self.assertEqual(0.5, confidence_from_coverage(0.3, False))

    def test_never_exceeds_r2_ceiling_for_partial(self):
        for cov in (0.3, 0.5, 0.6, 0.9, 1.0):
            for insuf in (True, False):
                c = confidence_from_coverage(cov, insuf)
                if cov < MIN_COVERAGE_RATIO or insuf:
                    self.assertLessEqual(c, 0.8, f"cov={cov} insuf={insuf} 越过了 R2 上限")

    def test_ceiling_from_result(self):
        r = assess("X", _full())
        self.assertEqual(confidence_ceiling(r), r["confidence"])


class TestOutliers(unittest.TestCase):
    def test_spike_dropped(self):
        kept, dropped = drop_outliers([80, 82, 79, 0, 81, 83, 78])
        self.assertEqual([0], dropped)
        self.assertNotIn(0, kept)

    def test_too_few_points_kept_as_is(self):
        kept, dropped = drop_outliers([1, 2])
        self.assertEqual([], dropped)

    def test_empty(self):
        self.assertEqual(([], []), drop_outliers([]))


class TestDisposition(unittest.TestCase):
    def test_history_coefficient_capped(self):
        self.assertEqual(1.0, history_coefficient(0))
        self.assertEqual(1.0, history_coefficient(-5))
        self.assertAlmostEqual(1.15, history_coefficient(1), places=2)
        self.assertAlmostEqual(1.45, history_coefficient(3), places=2)   # EC-35：连续3次
        self.assertEqual(HISTORY_MAX, history_coefficient(4))            # 第 4 次起封顶
        self.assertEqual(HISTORY_MAX, history_coefficient(100))

    def test_force_majeure_reduces(self):
        d = decide(violations=[Violation("延误")], subjective_fault="不可抗力")
        self.assertEqual(0.5, d["assessment"]["subjective_coefficient"])

    def test_worst_violation_determines_level(self):
        """多违规并存按最严重定级，其余为从重情节（EC-37 内核）。"""
        d = decide(violations=[Violation("台账缺失", "一般"), Violation("越权审批", "重大")],
                   subjective_fault="一般过错", history_count=0, impact_scope="局部")
        self.assertEqual("重大", d["disposition"]["level"])
        self.assertTrue(any("台账缺失" in a for a in d["assessment"]["aggravating_factors"]))

    def test_rectification_relief(self):
        d = decide(violations=[Violation("x")], rectified=True)
        self.assertEqual(0.8, d["assessment"]["rectification_coefficient"])

    def test_serious_cases_require_human_review(self):
        d = decide(violations=[Violation("资金挪用", "重大")], subjective_fault="故意",
                   impact_scope="系统性")
        self.assertTrue(d["requires_human_review"])
        self.assertEqual("升级至董事会/审计委员会", d["escalation"]["path"])

    def test_empty_violations_still_returns_structure(self):
        d = decide(violations=[])
        self.assertIn(d["disposition"]["level"], ("重大", "重要", "一般", "提示", "待定"))


class TestRiskIndex(unittest.TestCase):
    def test_smoothing_suppresses_spike(self):
        self.assertEqual(22, smooth([20, 22, 21, 95, 23]))
        self.assertEqual(95, smooth([95]))

    def test_smooth_mean_mode(self):
        self.assertEqual(36.2, smooth([20, 22, 21, 95, 23], method="mean"))

    def test_smooth_empty(self):
        self.assertIsNone(smooth([]))

    def test_window_limits_points(self):
        self.assertEqual(5, smooth([1, 2, 3, 4, 5, 100, 200], window=5))

    def test_severity_mapping(self):
        self.assertEqual(55.0, severity_index([{"severity": "重大缺陷"},
                                               {"severity": "一般缺陷"}]))
        self.assertEqual(0.0, severity_index([]))
        self.assertEqual(100.0, severity_index([{"severity": "重大缺陷"}] * 5))

    def test_remediation_lag_overdue(self):
        v = remediation_lag_index(
            [{"status": "整改中", "deadline": "2020-01-01"},
             {"status": "未启动"},
             {"status": "整改中", "deadline": "2099-01-01"}], as_of="2026-10-13")
        self.assertEqual(17.0, v)   # 逾期 10 + 未启动 5 + 整改中 2

    def test_compose_stale_disclosure(self):
        r = compose([SubIndex("控制失效", [45, 46, 44], staleness_hours=6)])
        self.assertTrue(any("数据延迟" in c for c in r["caveats"]))

    def test_compose_no_data(self):
        r = compose([SubIndex("缺陷严重度", [])])
        self.assertIsNone(r["composite_index"]["value"])
        self.assertEqual("无法评定", r["composite_index"]["level"])


class TestDirectionConsistency(unittest.TestCase):
    """健全度分与风险指数方向相反，是最容易搞反的地方，必须钉死。"""

    def test_scoring_high_is_good(self):
        good = assess("好", _full(控制设计=95, 执行有效性=95, 合规符合性=95,
                                  监督整改=95, 趋势=95))
        bad = assess("差", _full(控制设计=20, 执行有效性=20, 合规符合性=20,
                                  监督整改=20, 趋势=20))
        self.assertEqual("低风险", good["risk_level"])
        self.assertEqual("高风险", bad["risk_level"])
        self.assertGreater(good["overall_score"], bad["overall_score"])

    def test_index_high_is_bad(self):
        low = compose([SubIndex(n, [10, 11, 10]) for n in DEFAULT_SUB_WEIGHTS])
        high = compose([SubIndex(n, [90, 91, 90]) for n in DEFAULT_SUB_WEIGHTS])
        self.assertEqual("低", low["composite_index"]["level"])
        self.assertEqual("高", high["composite_index"]["level"])
        self.assertGreater(high["composite_index"]["value"],
                           low["composite_index"]["value"])


class TestMetricsOutputConformance(unittest.TestCase):
    """量化模块的输出必须能直接过 Schema 契约与护栏，不留二次加工成本。"""

    def test_scoring_output_passes(self):
        r = assess("甲公司", _full())
        ok, errors = validate_output(r)
        self.assertTrue(ok, errors)
        rep = screen(r)
        self.assertTrue(rep["passed"], rep["blocking"])

    def test_disposition_output_passes(self):
        d = decide(violations=[Violation("越权审批", "重大")], subjective_fault="重大过失",
                   history_count=3, impact_scope="广泛", entity_name="乙公司",
                   description="未经授权审批付款")
        ok, errors = validate_output(d)
        self.assertTrue(ok, errors)
        self.assertTrue(screen(d)["passed"])

    def test_index_output_passes(self):
        r = compose([SubIndex(n, [40, 41, 40]) for n in DEFAULT_SUB_WEIGHTS])
        ok, errors = validate_output(r)
        self.assertTrue(ok, errors)
        self.assertTrue(screen(r)["passed"])

    def test_low_coverage_output_still_passes_guardrails(self):
        """覆盖率不足时输出本身合法，只是置信度被收紧，不应被误判为违规。"""
        dims = [DimensionInput("控制设计", 70)] + \
               [DimensionInput(k, None) for k in list(DEFAULT_WEIGHTS)[1:]]
        r = assess("丙公司", dims)
        ok, errors = validate_output(r)
        self.assertTrue(ok, errors)
        self.assertTrue(screen(r)["passed"], screen(r)["blocking"])
        self.assertLessEqual(r["confidence"], 0.5)


if __name__ == "__main__":
    unittest.main(verbosity=2)
