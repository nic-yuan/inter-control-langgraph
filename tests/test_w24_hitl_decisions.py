# -*- coding: utf-8 -*-
"""W24 · HITL 逐项决策落到引擎（W5-A）测试。

背景：三处 `interrupt({...})` 的返回值此前被直接丢弃——resume 传什么决策都不影响结论，
前端只能"整体通过 + 一句话意见"。W5-A 把 resume 决策规范化后真正应用：

- S2/S3：逐项驳回控制发现（findings 减少，findings_count 同步，工作底稿同步）；
- S4：逐项驳回缺陷 / 覆盖等级（用同一 summarize_defects 重算 summary，不改证据与依据）；
- S5：逐项驳回整改措施；
- 所有决策记录进 `guardrails.hitl_decisions`（specialist_result 顶层不允许任意字段）。

本测试走真实的 `start_specialist_run` / `resume_specialist_run`（带持久化检查点），
不 mock 图，确保"断点 → 决策 → 续跑 → 产出"整条链路真的生效。
"""

import unittest

from src.guardrails.schemas import validate_output
from src.graph.specialist_workflow import (
    resume_specialist_run,
    run_specialist_graph,
    start_specialist_run,
)

CASE = {
    "company": "W24 HITL 决策测试有限公司",
    "business_type": "通用",
    "check_domains": ["core_controls"],
    "questionnaire": {
        "segregation_of_duties": "否",
        "supplier_qualification": "无",
        "it_access_review": "否",
        "it_change_approval": "否",
    },
}

_APPROVED = "approved"


def _result_of(out):
    return out.get("result") or {}


class _HitlBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 同一输入的确定性基线（hitl=False），用于对比决策效果
        cls.baseline = run_specialist_graph(dict(CASE), hitl=False)
        cls.base_findings = cls.baseline["summary"]["findings"]
        cls.base_defects = len(cls.baseline["defect_table"])
        cls.base_measures = len(cls.baseline["remediation_measures"])
        cls.base_summary = dict(cls.baseline["defect_summary"])

    # -- 工具 -------------------------------------------------------------
    def _start(self):
        started = start_specialist_run(dict(CASE))
        self.assertEqual(started["status"], "interrupted")
        self.assertTrue(started["interrupts"], "首次启动应停在 S2/S3 决策点")
        return started

    def _resume(self, thread_id, decision):
        return resume_specialist_run(thread_id, decision)

    def _run_all(self, decisions):
        """按顺序注入三次决策，返回 (result, 各阶段 interrupt 载荷)。"""
        self.assertEqual(len(decisions), 3, "确定性链路应恰好 3 个决策点（S2/S3 → S4 → S5）")
        started = self._start()
        thread_id = started["thread_id"]
        payloads = [started["interrupts"][0]]
        out = None
        for index, decision in enumerate(decisions):
            out = self._resume(thread_id, decision)
            if index < len(decisions) - 1:
                self.assertEqual(out["status"], "interrupted",
                                 f"第 {index + 1} 次 resume 后应进入下一个决策点")
                payloads.append(out["interrupts"][0])
            else:
                self.assertEqual(out["status"], "completed")
        return _result_of(out), payloads

    def _decisions_of(self, result):
        return (result.get("guardrails") or {}).get("hitl_decisions") or []


class TestHitlRecordsAndCompat(_HitlBase):
    def test_01_三次决策均记录且旧格式兼容(self):
        result, _ = self._run_all([
            "approved",                                   # 旧格式：字符串
            {"action": "approved", "comment": "无异议"},   # 旧格式：dict
            "approved",
        ])
        # 旧格式 = 整体通过，产出与确定性基线一致
        self.assertEqual(result["summary"]["findings"], self.base_findings)
        self.assertEqual(len(result["defect_table"]), self.base_defects)
        self.assertEqual(len(result["remediation_measures"]), self.base_measures)

        decisions = self._decisions_of(result)
        self.assertEqual([d["stage"] for d in decisions], ["S2/S3", "S4", "S5"])
        for record in decisions:
            self.assertEqual(record["action"], "approved")
            self.assertEqual(record["removed"], 0)
            self.assertEqual(record["changed"], 0)
            self.assertIn("decided_at", record)
            self.assertIsInstance(record["items"], list)
        self.assertEqual(decisions[1]["comment"], "无异议")

    def test_02_决策记录位置在guardrails且信封合法(self):
        result, _ = self._run_all(["approved", "approved", "approved"])
        self.assertNotIn("hitl_decisions", result,
                         "specialist_result 顶层不允许 hitl_decisions（additionalProperties:false）")
        self.assertIn("hitl_decisions", result["guardrails"])
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, f"带决策记录的信封不合法：{errors}")

    def test_03_未启用HITL时不产生决策记录(self):
        result = run_specialist_graph(dict(CASE), hitl=False)
        guardrails = result.get("guardrails") or {}
        self.assertNotIn("hitl_decisions", guardrails,
                         "hitl=False 不应写入人工决策记录")

    def test_04_图内自动确认也走同一决策链(self):
        # W6-A 起 hitl=True 必须显式 auto_approve=True 才允许自动确认；
        # 决策链同样生效（只是全部通过、operator=auto），且不得减少产出。
        result = run_specialist_graph(dict(CASE), hitl=True, auto_approve=True)
        decisions = self._decisions_of(result)
        self.assertEqual(len(decisions), 3)
        self.assertEqual(result["summary"]["findings"], self.base_findings)
        self.assertEqual(len(result["defect_table"]), self.base_defects)


class TestFindingRejection(_HitlBase):
    def test_01_驳回一条finding后续缺陷同步减少(self):
        # 第一处：驳回 findings[0]
        result, payloads = self._run_all([
            {"action": "items", "comment": "第一条证据不足",
             "items": [{"index": 0, "action": "reject"}]},
            "approved",
            "approved",
        ])
        self.assertEqual(result["summary"]["findings"], self.base_findings - 1)
        self.assertEqual(len(result["defect_table"]), self.base_defects - 1)

        # 被驳回的那条不应再出现在最终结果里
        rejected_desc = payloads[0]["findings"][0]["description"]
        kept_descs = [f.get("description") for f in result.get("findings") or []]
        defect_descs = [d.get("description") for d in result.get("defect_table") or []]
        self.assertNotIn(rejected_desc, kept_descs)
        self.assertNotIn(rejected_desc, defect_descs)

        record = self._decisions_of(result)[0]
        self.assertEqual(record["stage"], "S2/S3")
        self.assertEqual(record["removed"], 1)
        self.assertEqual(record["items"][0]["index"], 0)
        self.assertEqual(record["items"][0]["action"], "reject")
        self.assertEqual(record["comment"], "第一条证据不足")

    def test_02_整体驳回等于全部不采用(self):
        result, payloads = self._run_all([
            "rejected",   # S2/S3 整体驳回
            "approved",
            "approved",
        ])
        self.assertEqual(result["summary"]["findings"], 0)
        self.assertEqual(result["defect_table"], [])
        self.assertEqual(result["remediation_measures"], [])
        record = self._decisions_of(result)[0]
        self.assertEqual(record["action"], "rejected")
        self.assertEqual(record["removed"], len(payloads[0]["findings"]))
        # 报告仍须可交付且评级合法；"驳回全部发现"不改变输入充分性口径
        self.assertIn(result["effectiveness_rating"], ("有效", "一般", "无效", "无法评定"))
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, errors)


class TestSeverityOverride(_HitlBase):
    def test_01_改等级并按summarize_defects重算summary(self):
        # S4 用 id 匹配（D-02）+ 新等级"一般"；同时用 index 把 D-01 提到"重大"
        result, payloads = self._run_all([
            "approved",
            {"action": "items", "comment": "人工定级",
             "items": [
                 {"index": 0, "action": "approve", "severity": "重大"},
                 {"id": "D-02", "action": "approve", "severity": "一般"},
             ]},
            "approved",
        ])
        defects = result["defect_table"]
        by_id = {d["id"]: d for d in defects}
        self.assertEqual(by_id["D-01"]["severity"], "重大缺陷", "内部值应为『重大缺陷』")
        self.assertEqual(by_id["D-02"]["severity"], "一般缺陷")

        summary = result["defect_summary"]
        expected = dict(self.base_summary)
        expected["重要缺陷"] -= 2      # D-01 重要→重大；D-02 重要→一般
        expected["重大缺陷"] += 1
        expected["一般缺陷"] += 1
        self.assertEqual(summary, expected)
        self.assertEqual(result["summary"]["major"], expected["重大缺陷"])
        self.assertEqual(result["summary"]["important"], expected["重要缺陷"])
        self.assertEqual(result["summary"]["general"], expected["一般缺陷"])

        record = self._decisions_of(result)[1]
        self.assertEqual(record["stage"], "S4")
        self.assertEqual(record["changed"], 2)
        self.assertEqual(record["removed"], 0)
        severities = {item["index"]: item.get("severity") for item in record["items"]}
        self.assertEqual(severities.get(0), "重大缺陷")
        self.assertEqual(severities.get(1), "一般缺陷")

    def test_02_改等级不动证据与依据字段(self):
        result, _ = self._run_all([
            "approved",
            {"action": "items",
             "items": [{"index": 0, "action": "approve", "severity": "重大"}]},
            "approved",
        ])
        base_defect = self.baseline["defect_table"][0]
        new_defect = result["defect_table"][0]
        self.assertEqual(new_defect["severity"], "重大缺陷")
        # 只改等级：依据/证据/描述必须原样保留（不得为了自洽改写依据文本）
        for field in ("basis", "basis_ref", "evidence_ids", "description",
                      "severity_basis", "defect_type"):
            self.assertEqual(new_defect.get(field), base_defect.get(field),
                             f"改等级不应改动 {field}")
        self.assertEqual([d["id"] for d in result["defect_table"]],
                         [d["id"] for d in self.baseline["defect_table"]],
                         "驳回/改级不应重排缺陷编号（保持可追溯）")

    def test_03_驳回缺陷后用同一函数重算summary(self):
        first_defect_id = self.baseline["defect_table"][0]["id"]
        result, _ = self._run_all([
            "approved",
            {"action": "items", "comment": "证据不足驳回",
             "items": [{"id": first_defect_id, "action": "reject"}]},
            "approved",
        ])
        self.assertEqual(len(result["defect_table"]), self.base_defects - 1)
        from src.knowledge.defect_grading import summarize_defects
        self.assertEqual(result["defect_summary"], summarize_defects(result["defect_table"]))
        self.assertEqual(self._decisions_of(result)[1]["removed"], 1)


class TestMeasureRejection(_HitlBase):
    def test_01_按id驳回整改措施(self):
        result, payloads = self._run_all([
            "approved",
            "approved",
            {"action": "items", "comment": "M01 不可行",
             "items": [{"id": "M01", "action": "reject"}]},
        ])
        self.assertEqual(len(result["remediation_measures"]), self.base_measures - 1)
        ids = [m["id"] for m in result["remediation_measures"]]
        self.assertNotIn("M01", ids)
        record = self._decisions_of(result)[2]
        self.assertEqual(record["stage"], "S5")
        self.assertEqual(record["removed"], 1)
        self.assertEqual(record["items"][0]["id"], "M01")


class TestBadInputsAreSafe(_HitlBase):
    def test_01_非法items不抛错且记录parse_error(self):
        result, _ = self._run_all([
            {"action": "items", "items": "not-a-list"},          # items 类型非法
            {"action": "items", "items": [{"index": 999}, "x", {"bad": 1}]},  # 条目非法/越界
            "unknown-decision-token",                            # 未知字符串
        ])
        # 解析异常按"整体通过"处理：结论与基线一致，不中断、不丢数据
        self.assertEqual(result["summary"]["findings"], self.base_findings)
        self.assertEqual(len(result["defect_table"]), self.base_defects)
        decisions = self._decisions_of(result)
        self.assertEqual(len(decisions), 3)
        for record in decisions:
            self.assertEqual(record["action"], "approved")
            self.assertTrue(record.get("parse_error"), "解析异常必须留痕（不静默）")
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, errors)

    def test_02_非法severity忽略改级但保留驳回(self):
        result, _ = self._run_all([
            {"action": "items",
             "items": [{"index": 0, "action": "reject"},
                       {"index": 1, "action": "approve", "severity": "特别重大"}]},
            "approved",
            "approved",
        ])
        # 驳回生效；非法等级被忽略（缺陷等级保持原值），但记录 parse_error
        self.assertEqual(len(result["defect_table"]), self.base_defects - 1)
        record = self._decisions_of(result)[0]
        self.assertEqual(record["removed"], 1)
        self.assertIn("severity", record.get("parse_error", ""))
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, errors)


if __name__ == "__main__":
    unittest.main()
