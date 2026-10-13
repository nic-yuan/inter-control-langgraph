"""W2 Schema 层测试 —— 契约目录自身的完整性与约束力。"""
from __future__ import annotations

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from jsonschema import Draft7Validator  # noqa: E402

from src.guardrails import (  # noqa: E402
    SCHEMA_DIR, list_schemas, load_schema, validate_output, validate_and_raise,
)


class TestSchemaCatalog(unittest.TestCase):
    def test_all_schemas_are_valid_draft7(self):
        names = list_schemas()
        self.assertGreaterEqual(len(names), 12)
        for n in names:
            with self.subTest(n):
                Draft7Validator.check_schema(load_schema(n))

    # 默认出口契约面向"各任务字段不同"的 LLM 输出，只能做越界锁定、
    # 不能枚举字段，因此允许附加属性。除此之外全部 Schema 必须封死。
    ALLOW_EXTRA = {"llm_analysis"}

    def test_all_schemas_forbid_extra_properties(self):
        """additionalProperties:false 是防 LLM 私自扩字段绕过校验的关键约束。"""
        for n in list_schemas():
            if n in self.ALLOW_EXTRA:
                continue
            with self.subTest(n):
                self.assertIs(load_schema(n).get("additionalProperties"), False)

    def test_default_gate_schema_allows_extra_but_locks_overreach(self):
        """默认出口契约：允许业务字段，但必须拦住自行定级/无出处金额。"""
        from src.guardrails.schemas import validate_output
        ok, _ = validate_output({"findings": [{"area": "a", "severity_hint": "重要"}]},
                                "llm_analysis")
        self.assertTrue(ok)
        bad, _ = validate_output({"findings": [{"area": "a", "severity": "重大缺陷"}]},
                                 "llm_analysis")
        self.assertFalse(bad)

    def test_expected_schemas_present(self):
        expect = {"common", "source_ref", "insufficient", "refusal", "defect_item",
                  "specialist_report", "risk_assessment", "disposition", "risk_dashboard",
                  "critic_review", "resolver_output", "gl_recon_reader"}
        self.assertTrue(expect.issubset(set(list_schemas())),
                        f"缺失：{expect - set(list_schemas())}")

    def test_refs_are_inlined(self):
        """$ref 必须已就地展开，否则校验时找不到被引用 Schema。"""
        raw = json.dumps(load_schema("specialist_report"))
        self.assertNotIn('"$ref"', raw, "specialist_report 中不应残留未展开的 $ref")

    def test_unknown_schema_raises(self):
        with self.assertRaises(KeyError):
            load_schema("不存在的_schema")


class TestSchemaEnforcement(unittest.TestCase):
    def _base_report(self):
        return {
            "output_type": "specialist_report", "schema_version": "1.0.0",
            "generated_at": "2026-10-13T10:00:00", "status": "ok",
            "report_id": "R1", "company": "甲公司", "as_of": "2026-10-13",
            "summary": {"findings": 0, "major": 0, "important": 0, "general": 0},
            "guardrails": {"statement": "【AI护栏声明】测试"},
            "limitations": {"scope_limitations": [], "accuracy_limitations": []},
        }

    def test_valid_report_passes(self):
        ok, errors = validate_output(self._base_report())
        self.assertTrue(ok, errors)

    def test_missing_required_block_fails(self):
        bad = self._base_report()
        bad.pop("limitations")
        ok, errors = validate_output(bad)
        self.assertFalse(ok)
        self.assertTrue(any("limitations" in e for e in errors))

    def test_extra_field_rejected(self):
        bad = self._base_report()
        bad["模型自己加的字段"] = "x"
        ok, errors = validate_output(bad)
        self.assertFalse(ok)
        self.assertIn("Additional properties", " ".join(errors))

    def test_bad_enum_rejected(self):
        bad = self._base_report()
        bad["status"] = "差不多了"          # 非受控枚举
        ok, _ = validate_output(bad)
        self.assertFalse(ok)

    def test_bad_date_format_rejected(self):
        bad = self._base_report()
        bad["as_of"] = "2026/10/13"
        ok, _ = validate_output(bad)
        self.assertFalse(ok)

    def test_output_type_inferred_from_payload(self):
        ok, _ = validate_output(self._base_report())   # 未显式传 output_type
        self.assertTrue(ok)

    def test_validate_and_raise(self):
        bad = self._base_report()
        bad.pop("report_id")
        with self.assertRaises(ValueError):
            validate_and_raise(bad)

    def test_non_dict_rejected(self):
        ok, errors = validate_output(["不是对象"])
        self.assertFalse(ok)


class TestDefectItemNesting(unittest.TestCase):
    """缺陷条目嵌套在报告内时不必重复信封字段，单独输出时必须带。"""

    def _defect(self):
        return {"defect_id": "D1", "title": "验收单无签字", "severity": "一般缺陷",
                "evidence_ids": ["E1"]}

    def test_nested_defect_without_envelope_ok(self):
        ok, errors = validate_output(self._defect(), "defect_item")
        self.assertTrue(ok, errors)

    def test_standalone_defect_requires_envelope(self):
        d = self._defect()
        d["output_type"] = "defect_item"     # 声明了 output_type 即视为独立输出
        ok, _ = validate_output(d, "defect_item")
        self.assertFalse(ok)

    def test_standalone_defect_with_full_envelope_ok(self):
        d = self._defect()
        d.update({"output_type": "defect_item", "schema_version": "1.0.0",
                  "generated_at": "2026-10-13T10:00:00", "status": "ok"})
        ok, errors = validate_output(d, "defect_item")
        self.assertTrue(ok, errors)


class TestInsufficientContractSchema(unittest.TestCase):
    def test_insufficient_requires_fields_and_asks(self):
        bad = {"output_type": "insufficient", "schema_version": "1.0.0",
               "generated_at": "2026-10-13T10:00:00", "status": "insufficient"}
        ok, _ = validate_output(bad, "insufficient")
        self.assertFalse(ok, "缺 required_fields/ask_user 应被 if/then 拦下")

    def test_partial_requires_checks(self):
        bad = {"output_type": "insufficient", "schema_version": "1.0.0",
               "generated_at": "2026-10-13T10:00:00", "status": "partial"}
        ok, _ = validate_output(bad, "insufficient")
        self.assertFalse(ok, "缺 completed_checks/skipped_checks 应被 else 分支拦下")

    def test_confidence_hard_ceiling_in_schema(self):
        bad = {"output_type": "insufficient", "schema_version": "1.0.0",
               "generated_at": "2026-10-13T10:00:00", "status": "insufficient",
               "confidence": 0.95, "required_fields": ["a"], "ask_user": ["b"]}
        ok, _ = validate_output(bad, "insufficient")
        self.assertFalse(ok, "Schema 层应有 0.8 硬上限")


class TestIndustrySchemaMigration(unittest.TestCase):
    """从版本 D 迁入的三份 Schema 必须原样可用（W3 直接依赖）。"""

    def test_critic_review_usable(self):
        payload = {
            "task_id": "T1", "review_status": "approved", "overall_score": 8.0,
            "break_reviews": [],
            "review_summary": {"total_reviewed": 0, "confirmed_count": 0, "disputed_count": 0},
        }
        ok, errors = validate_output(payload, "critic_review")
        self.assertTrue(ok, errors)

    def test_resolver_output_accepts_internal_control_types(self):
        from src.guardrails import GUARDRAILS_STATEMENT
        base = {
            "report_id": "R1", "report_type": "internal_control_special_check",
            "generation_time": "2026-10-13T10:00:00Z",
            "content": {"executive_summary": {}, "detailed_findings": [], "recommendations": []},
            "guardrails": {"statement": GUARDRAILS_STATEMENT,
                           "human_approval_required_items": []},
            "limitations": {"scope_limitations": [], "accuracy_limitations": []},
        }
        ok, errors = validate_output(base, "resolver_output")
        self.assertTrue(ok, errors)
        base["report_type"] = "gl_reconciliation_report"   # 原始取值仍可用
        ok, _ = validate_output(base, "resolver_output")
        self.assertTrue(ok)

    def test_guardrails_statement_cannot_be_rewritten(self):
        """护栏声明由 enum 锁定，LLM 不得改写或弱化。"""
        base = {
            "report_id": "R1", "report_type": "internal_control_special_check",
            "generation_time": "2026-10-13T10:00:00Z",
            "content": {"executive_summary": {}, "detailed_findings": [], "recommendations": []},
            "guardrails": {"statement": "本报告仅供参考", "human_approval_required_items": []},
            "limitations": {"scope_limitations": [], "accuracy_limitations": []},
        }
        ok, _ = validate_output(base, "resolver_output")
        self.assertFalse(ok, "弱化后的护栏声明必须被拒绝")

    def test_guardrails_statement_matches_policy_module(self):
        """Schema 中的内控域声明须与 policy.GUARDRAILS_STATEMENT 逐字一致，防止两处漂移。"""
        from src.guardrails import GUARDRAILS_STATEMENT
        schema = load_schema("resolver_output")
        allowed = schema["properties"]["guardrails"]["properties"]["statement"]["enum"]
        self.assertIn(GUARDRAILS_STATEMENT, allowed,
                      "policy.GUARDRAILS_STATEMENT 未登记进 resolver_output 的 enum 白名单")


if __name__ == "__main__":
    unittest.main(verbosity=2)
