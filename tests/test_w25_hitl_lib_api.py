# -*- coding: utf-8 -*-
"""W25 · 库 API HITL 自动批准修复（W6-A 任务 A）测试。

背景（审计场景的"假门"）：`run_specialist_graph(hitl=True)` 原来用
`Command(resume="approved")` 自问自答跑完三处断点，调用方拿到的结果看起来
"经过人工确认"，实际上没有任何人看过。W6-A 起：

- hitl=True 且未显式 `auto_approve=True` → 抛 `ValueError`，提示改用
  start_specialist_run / resume_specialist_run；
- 仅测试/演示可 `auto_approve=True`，自动确认的决策记录必须标记
  `operator="auto"` / `auto_approved=True`（与真实人工决策可区分）；
- 人工 resume 决策可带 `operator`，不带则记 "unknown"。
"""

import unittest

from src.graph.specialist_workflow import (
    resume_specialist_run,
    run_specialist_graph,
    start_specialist_run,
)

CASE = {
    "company": "W25 HITL 库 API 测试有限公司",
    "business_type": "通用",
    "check_domains": ["core_controls"],
    "questionnaire": {"segregation_of_duties": "否", "supplier_qualification": "无"},
}


def _decisions_of(result):
    return (result.get("guardrails") or {}).get("hitl_decisions") or []


class TestHitlRequiresExplicitAutoApprove(unittest.TestCase):
    def test_01_hitl无auto_approve抛ValueError(self):
        with self.assertRaises(ValueError) as ctx:
            run_specialist_graph(dict(CASE), hitl=True)
        message = str(ctx.exception)
        # 错误信息必须能指导调用方改成正确用法，并点明风险
        self.assertIn("start_specialist_run", message)
        self.assertIn("resume_specialist_run", message)
        self.assertIn("auto_approve=True", message)
        self.assertIn("人工", message)

    def test_02_hitl_false不受影响(self):
        result = run_specialist_graph(dict(CASE), hitl=False)
        self.assertNotIn("hitl_decisions", result.get("guardrails") or {})
        self.assertIn("docs", result)

    def test_03_auto_approve对非HITL无副作用(self):
        result = run_specialist_graph(dict(CASE), hitl=False, auto_approve=True)
        self.assertNotIn("hitl_decisions", result.get("guardrails") or {})


class TestAutoApproveIsMarked(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.baseline = run_specialist_graph(dict(CASE), hitl=False)
        cls.auto = run_specialist_graph(dict(CASE), hitl=True, auto_approve=True)

    def test_01_流程可完成且产出与确定性基线一致(self):
        self.assertEqual(self.auto["summary"]["findings"],
                         self.baseline["summary"]["findings"])
        self.assertEqual(len(self.auto["defect_table"]),
                         len(self.baseline["defect_table"]))
        self.assertEqual(len(self.auto["remediation_measures"]),
                         len(self.baseline["remediation_measures"]))

    def test_02_三处决策均标记operator_auto(self):
        decisions = _decisions_of(self.auto)
        self.assertEqual([d["stage"] for d in decisions], ["S2/S3", "S4", "S5"])
        for record in decisions:
            self.assertEqual(record["operator"], "auto")
            self.assertTrue(record["auto_approved"],
                            "自动确认必须在决策记录里显式标记，否则与人工审阅无法区分")
            self.assertEqual(record["action"], "approved")

    def test_03_自动确认记录带说明不得冒充人工复核(self):
        for record in _decisions_of(self.auto):
            self.assertIn("自动确认", record.get("comment", ""))
            self.assertIn("未经人工复核", record.get("comment", ""))


class TestResumeOperator(unittest.TestCase):
    def _run_manual(self, decisions):
        started = start_specialist_run(dict(CASE))
        self.assertEqual(started["status"], "interrupted")
        out = None
        for decision in decisions:
            out = resume_specialist_run(started["thread_id"], decision)
        self.assertEqual(out["status"], "completed")
        return out["result"]

    def test_01_人工决策记录operator(self):
        result = self._run_manual([
            {"action": "approved", "operator": "审计部-张三", "comment": "看过"},
            {"action": "approved", "operator": "审计部-张三"},
            {"action": "approved", "operator": "审计部-张三"},
        ])
        for record in _decisions_of(result):
            self.assertEqual(record["operator"], "审计部-张三")
            self.assertFalse(record["auto_approved"])
        self.assertEqual(_decisions_of(result)[0]["comment"], "看过")

    def test_02_未带operator记unknown(self):
        result = self._run_manual([
            "approved",
            {"action": "approved", "comment": "无操作人字段"},
            "approved",
        ])
        operators = [r["operator"] for r in _decisions_of(result)]
        self.assertEqual(operators, ["unknown", "unknown", "unknown"])
        self.assertTrue(all(r["auto_approved"] is False for r in _decisions_of(result)))

    def test_03_人工与自动记录可区分(self):
        manual = self._run_manual([
            {"action": "approved", "operator": "李四"}, "approved", "approved"])
        auto = run_specialist_graph(dict(CASE), hitl=True, auto_approve=True)
        manual_flags = {(r["operator"], r["auto_approved"]) for r in _decisions_of(manual)}
        auto_flags = {(r["operator"], r["auto_approved"]) for r in _decisions_of(auto)}
        self.assertIn(("李四", False), manual_flags)
        self.assertIn(("unknown", False), manual_flags)
        self.assertEqual(auto_flags, {("auto", True)},
                         "自动确认与人工决策必须能一眼区分")


if __name__ == "__main__":
    unittest.main()
