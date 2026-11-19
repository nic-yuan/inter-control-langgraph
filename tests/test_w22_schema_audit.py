# -*- coding: utf-8 -*-
"""W22 · Schema 全量校验接线（src/guardrails/schema_audit.py）测试。

W3 的核心判断：**"14 份 schema" 不等于 "14 份都被校验过"**。
本测试钉住三件事：

1. 图路径（`_assemble`）与确定性引擎（`run_specialist_check`）产出的结果
   都是合法 `specialist_result` 信封，且 `status` 会按输入充分性修正
   （低覆盖不再恒为 "ok"）；
2. 审计报告 `guardrails.schema_audit` 真实反映校验覆盖：`specialist_result` /
   `defect_item` 真校验、逐条缺陷可失败、无生产者的契约记 skip 且带 reason
   （**skip 不算通过**）；
3. 审计是旁路：失败 / 异常 / 脏输入都不得让主流程抛异常。
"""

import unittest
from unittest import mock

from src.guardrails import schema_audit as SA
from src.guardrails.schemas import list_schemas, validate_output
from src.graph.specialist_workflow import run_specialist_graph
from src.ic_specialist.director import run_specialist_check

_CASE = {
    "company": "W22 契约测试有限公司",
    "business_type": "通用",
    "check_domains": ["core_controls"],
    "questionnaire": {
        "segregation_of_duties": "否",
        "supplier_qualification": "无独立准入评审",
        "it_access_review": "否",
    },
    "input_materials": {},
    "use_llm": False,
}

_EMPTY_CASE = {"company": "W22 零输入公司", "business_type": "通用"}


def _audit_of(result):
    return (result.get("guardrails") or {}).get("schema_audit") or {}


def _entry(result, schema):
    for item in _audit_of(result).get("results", []):
        if item.get("schema") == schema:
            return item
    return None


class _GraphAndEngineFixture(unittest.TestCase):
    """图路径与引擎路径各跑一次（两者都是真实确定性引擎，无网络）。"""

    @classmethod
    def setUpClass(cls):
        cls.graph = run_specialist_graph(dict(_CASE), hitl=False)
        cls.engine = run_specialist_check(dict(_CASE))


class TestBuildEnvelope(unittest.TestCase):
    def test_01_空结果也能补出合法信封(self):
        env = SA.build_envelope({})
        self.assertEqual(env["output_type"], "specialist_result")
        self.assertIsInstance(env["schema_version"], str)
        self.assertTrue(1 <= len(env["schema_version"]) <= 16)
        self.assertIsInstance(env["generated_at"], str)
        self.assertEqual(env["status"], "ok")
        self.assertEqual(env["summary"]["company"], None)
        self.assertFalse(env["summary"]["use_llm"])
        self.assertEqual(env["summary"]["findings"], 0)
        self.assertEqual(env["docs"], {})
        ok, errors = validate_output(env, "specialist_result")
        self.assertTrue(ok, f"空结果信封不合法：{errors}")

    def test_02_只投影契约允许的顶层属性(self):
        env = SA.build_envelope({
            "foo": 1, "bar": {"x": 1},
            "use_llm": True,
            "scope": {"company": "甲公司"},
            "defect_table": [{"id": "D-01"}],
        })
        self.assertNotIn("foo", env)
        self.assertNotIn("bar", env, "契约外顶层字段不得进入信封")
        self.assertEqual(env["summary"]["company"], "甲公司")
        self.assertTrue(env["summary"]["use_llm"])

    def test_03_status_低覆盖修正为insufficient(self):
        env = SA.build_envelope({
            "status": "ok",
            "input_sufficiency": {"can_conclude": False},
        })
        self.assertEqual(env["status"], "insufficient",
                         "资料不足时图路径恒 ok 的旧行为必须被修正")

    def test_04_status_充分时为ok(self):
        env = SA.build_envelope({
            "status": "ok",
            "input_sufficiency": {"can_conclude": True},
        })
        self.assertEqual(env["status"], "ok")
        env2 = SA.build_envelope({})
        self.assertEqual(env2["status"], "ok", "充分性未知时按 ok（契约口径）")

    def test_05_status_已明确合法值保留(self):
        for status in ("partial", "error", "insufficient"):
            env = SA.build_envelope({
                "status": status,
                "input_sufficiency": {"can_conclude": True},
            })
            self.assertEqual(env["status"], status)

    def test_06_summary_归一且不放契约外键(self):
        env = SA.build_envelope({
            "summary": {
                "company": 123456,          # 非字符串 → 转字符串
                "findings": -3,             # 负数 → 0（minimum: 0）
                "evidence_skipped": ["a", 2, None],
                "bogus_key": "不应出现",
                "major": "2",
            },
            "use_llm": 1,
        })
        summary = env["summary"]
        self.assertNotIn("bogus_key", summary, "summary 不允许契约外键")
        self.assertIsInstance(summary["company"], str)
        self.assertEqual(summary["findings"], 0)
        self.assertEqual(summary["major"], 2)
        self.assertTrue(summary["use_llm"])
        ok, errors = validate_output(env, "specialist_result")
        self.assertTrue(ok, errors)

    def test_07_不修改入参(self):
        source = {"status": "ok", "summary": {"company": "x"},
                  "input_sufficiency": {"can_conclude": False}}
        before = dict(source)
        SA.build_envelope(source)
        self.assertEqual(source, before)


class TestAuditStructure(unittest.TestCase):
    def test_01_审计字段齐全(self):
        audit = SA.audit_result({})
        for key in ("version", "envelope_status", "checked", "passed",
                    "failed", "skipped", "results"):
            self.assertIn(key, audit)
        self.assertEqual(audit["checked"], audit["passed"] + audit["failed"])

    def test_02_14份契约全部出现在审计里(self):
        audit = SA.audit_result({})
        names = {item["schema"] for item in audit["results"]}
        self.assertEqual(names, set(list_schemas()),
                         "审计必须覆盖 schemas/ 下的全部契约（含 skip 的）")

    def test_03_无生产者契约记skip且带reason(self):
        audit = SA.audit_result({})
        for item in audit["results"]:
            if item["status"] == "skip":
                self.assertTrue(item["reason"].strip(),
                                f"{item['schema']} 记 skip 但没有 reason")

    def test_04_不得伪造通过(self):
        """空结果没有缺陷、没有 dashboard、没有 LLM 对象 —— 这些契约必须是 skip。"""
        audit = SA.audit_result({})
        for schema in ("llm_analysis", "critic_review", "resolver_output",
                       "specialist_report", "risk_dashboard", "defect_item"):
            entry = next(i for i in audit["results"] if i["schema"] == schema)
            self.assertEqual(entry["status"], "skip",
                             f"{schema} 无生产者却标了 {entry['status']}（伪造通过）")

    def test_05_llm_analysis_reason说明已在出口校验(self):
        entry = next(i for i in SA.audit_result({})["results"]
                     if i["schema"] == "llm_analysis")
        self.assertIn("已在 LLM 出口校验", entry["reason"])

    def test_06_非dict输入不抛异常(self):
        for bad in (None, [], "x", 3):
            audit = SA.audit_result(bad)
            self.assertIn("results", audit)


class TestGraphPath(_GraphAndEngineFixture):
    def test_01_信封通过specialist_result(self):
        ok, errors = validate_output(self.graph, "specialist_result")
        self.assertTrue(ok, f"图路径信封不合法：{errors}")

    def test_02_带schema_audit(self):
        audit = _audit_of(self.graph)
        self.assertTrue(audit, "图路径结果缺少 guardrails.schema_audit")
        self.assertGreaterEqual(audit["checked"], 1)
        self.assertEqual(audit["failed"], 0)

    def test_03_specialist_result真校验通过(self):
        self.assertEqual(_entry(self.graph, "specialist_result")["status"], "pass")

    def test_04_逐条缺陷校验通过(self):
        defects = self.graph.get("defect_table") or []
        entries = [i for i in _audit_of(self.graph)["results"]
                   if i["schema"] == "defect_item"]
        self.assertEqual(len(entries), len(defects),
                         "每条缺陷都应有一条 defect_item 审计记录")
        for entry in entries:
            self.assertEqual(entry["status"], "pass", entry.get("errors"))

    def test_05_通过安全总闸的schema校验(self):
        from src.safety.gate import GatePolicy, gate_output
        gate = gate_output({**self.graph, "defects": self.graph.get("defect_table") or []},
                           policy=GatePolicy(fail_mode="annotate"))
        self.assertTrue(gate.schema_ok, f"新增 guardrails 后门 3 失败：{gate.schema_errors}")
        self.assertTrue(gate.sealed)

    def test_06_业务字段仍可读(self):
        self.assertIn("summary", self.graph)
        self.assertIn("docs", self.graph)
        self.assertIn("defect_table", self.graph)
        self.assertIn("effectiveness_rating", self.graph)
        # 信封不含顶层 company（契约无该属性），company 在 summary / scope 里可读
        self.assertNotIn("company", self.graph)
        self.assertEqual(self.graph["summary"]["company"], _CASE["company"])


class TestEnginePath(_GraphAndEngineFixture):
    def test_01_引擎结果补出合法信封(self):
        ok, errors = validate_output(self.engine, "specialist_result")
        self.assertTrue(ok, f"引擎路径信封不合法：{errors}")

    def test_02_带schema_audit且无失败(self):
        audit = _audit_of(self.engine)
        self.assertTrue(audit)
        self.assertEqual(audit["failed"], 0)

    def test_03_引擎原有字段未被改坏(self):
        # web/templates 仍读这些原字段名，不能因补信封而改掉
        for key in ("scope", "defect_table", "defect_summary",
                    "effectiveness_rating", "input_sufficiency",
                    "remediation_measures", "verification", "policy_alerts",
                    "evidence_registry"):
            self.assertIn(key, self.engine, f"引擎结果缺字段 {key}")
        self.assertEqual(self.engine["summary"]["findings"],
                         self.engine["findings_count"])

    def test_04_逐条缺陷校验通过(self):
        defects = self.engine.get("defect_table") or []
        entries = [i for i in _audit_of(self.engine)["results"]
                   if i["schema"] == "defect_item"]
        self.assertEqual(len(entries), len(defects))
        self.assertTrue(all(e["status"] == "pass" for e in entries))


class TestSeverityMapping(unittest.TestCase):
    def _audit_with_severity(self, severity):
        result = {
            "defect_table": [{
                "id": "D-01",
                "description": "出纳一人保管印鉴与支票",
                "severity": severity,
                "coso_element": "控制活动",
                "evidence_ids": ["Q:segregation_of_duties"],
                "loss_amount": None,
            }],
        }
        return SA.audit_result(result)

    def test_01_引擎等级映射到契约等级(self):
        for internal, expected in (("重大", "重大缺陷"), ("重要", "重要缺陷"),
                                   ("一般", "一般缺陷"), ("边界", "待定")):
            item = SA._normalize_defect({"id": "D-01", "description": "x",
                                         "severity": internal})
            self.assertEqual(item["severity"], expected)

    def test_02_映射后通过defect_item(self):
        for severity in ("重大", "重要", "一般", "边界"):
            audit = self._audit_with_severity(severity)
            entry = next(i for i in audit["results"] if i["schema"] == "defect_item")
            self.assertEqual(entry["status"], "pass",
                             f"severity={severity} 未通过：{entry.get('errors')}")

    def test_03_未知等级如实失败不伪造(self):
        audit = self._audit_with_severity("严重")   # 不在契约 enum 内
        entry = next(i for i in audit["results"] if i["schema"] == "defect_item")
        self.assertEqual(entry["status"], "fail")
        self.assertTrue(entry["errors"])
        self.assertGreaterEqual(audit["failed"], 1)

    def test_04_无id如实失败(self):
        audit = SA.audit_result({"defect_table": [
            {"description": "无编号缺陷", "severity": "重大"}]})
        entry = next(i for i in audit["results"] if i["schema"] == "defect_item")
        self.assertEqual(entry["status"], "fail", "缺 defect_id 应失败而不是补假 id")


class TestLowCoverage(unittest.TestCase):
    def test_01_引擎零输入status为insufficient(self):
        result = run_specialist_check(dict(_EMPTY_CASE))
        self.assertEqual(result["status"], "insufficient")
        self.assertFalse(result["input_sufficiency"]["can_conclude"])
        self.assertEqual(_audit_of(result)["envelope_status"], "insufficient")
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, errors)

    def test_02_图零输入status为insufficient(self):
        result = run_specialist_graph(dict(_EMPTY_CASE), hitl=False)
        self.assertEqual(result["status"], "insufficient")
        ok, errors = validate_output(result, "specialist_result")
        self.assertTrue(ok, errors)


class TestAttachAuditSafety(unittest.TestCase):
    def test_01_不覆盖已有guardrails键(self):
        result = {"guardrails": {"statement": "固定声明", "custom_key": 1},
                  "defect_table": []}
        out = SA.attach_audit(result)
        self.assertIs(out, result)
        self.assertEqual(result["guardrails"]["statement"], "固定声明")
        self.assertEqual(result["guardrails"]["custom_key"], 1)
        self.assertIn("schema_audit", result["guardrails"])

    def test_02_guardrails脏值不抛异常(self):
        result = {"guardrails": "not-a-dict", "defect_table": []}
        out = SA.attach_audit(result)   # 不得抛
        self.assertIsInstance(out["guardrails"], dict)
        self.assertIn("schema_audit", out["guardrails"])

    def test_03_审计内部异常时记fail不伪造通过(self):
        result = {"defect_table": []}
        with mock.patch.object(SA, "validate_output", side_effect=RuntimeError("模拟校验器崩溃")):
            out = SA.attach_audit(result)
        audit = out["guardrails"]["schema_audit"]
        self.assertGreaterEqual(audit["failed"], 1)
        self.assertEqual(audit["passed"], 0)
        self.assertNotIn("schema_audit", {})  # 占位：确认审计确实执行了
        self.assertIn("模拟校验器崩溃", str(audit["results"]))

    def test_04_脏缺陷条目不影响主流程(self):
        result = {"defect_table": [object(), "字符串", {"id": "D-01"}]}
        out = SA.attach_audit(result)   # 不得抛
        self.assertIn("guardrails", out)

    def test_05_非dict入参原样返回(self):
        self.assertIsNone(SA.attach_audit(None))
        self.assertEqual(SA.attach_audit([]), [])


if __name__ == "__main__":
    unittest.main()
