# -*- coding: utf-8 -*-
"""LLM 不可用时的降级路径守门（P0 配套）。

背景：2026-10-14 用真实 DeepSeek key 实测时拿到 401（key 无效），
三条 LLM 路径全部走降级分支。这次"失败的实测"反而验证了真实异常下
系统不崩——但它当时只是被观察到，没有固化为测试，改回去没人会发现。

本测试的价值：把"LLM 挂了系统还得能出报告"钉死。
注意这里 mock 的是**异常**，不是 mock 成功返回——成功路径另有测试覆盖。
"""
import unittest
from unittest import mock

from src.llm import deepseek_client as D
from src.graph.specialist_llm_nodes import llm_rectification_node


class TestLlmDegradation(unittest.TestCase):
    """LLM 全链路不可用时，三条路径都必须静默降级，不得把异常抛给调用方。"""

    def setUp(self):
        self.boom = mock.patch.object(
            D, "chat_json", side_effect=ConnectionError("模拟：API 401 / 网络不可达")
        )
        self.boom.start()
        self.addCleanup(self.boom.stop)

    def test_01_文档分析降级不抛异常(self):
        r = D.analyze_documents({"制度.txt": "第三条 采购由一人完成。"})
        self.assertEqual(r.get("existing_controls"), [])
        self.assertEqual(r.get("control_gaps"), [])
        self.assertIn("error", r, "降级必须留下可诊断的错误信息，不能静默假装成功")

    def test_02_访谈分析降级不抛异常(self):
        r = D.analyze_interview_records(
            [{"question": "是否分离？", "answer": "没有", "respondent": "出纳"}]
        )
        self.assertEqual(r.get("control_evidence"), [])
        self.assertEqual(r.get("findings"), [])
        self.assertIn("error", r)

    def test_03_整改润色降级返回None不抛异常(self):
        out = llm_rectification_node(
            {
                "business_type": "通用",
                "company": "X",
                "remediation_measures": [{"id": "D-01", "measure": "三岗分离"}],
                "input_materials": {},
            }
        )
        self.assertIsNone(out.get("llm_rectification_enhancements"))

    def test_04_整改节点无措施时直接跳过不调LLM(self):
        out = llm_rectification_node({"business_type": "通用", "remediation_measures": []})
        self.assertIsNone(out.get("llm_rectification_enhancements"))

    def test_05_空输入不发起调用(self):
        # 空输入走短路，不应产生任何网络调用（否则会在无 key 环境下误报）
        self.assertEqual(
            D.analyze_documents({}).get("overall_assessment"), "未提供文档。"
        )
        self.assertEqual(D.analyze_interview_records([]).get("findings"), [])


class TestContractCatchesModelOverreach(unittest.TestCase):
    """出口契约必须能拦住模型越权（定级 / 无出处金额 / 自造引用）。"""

    def test_01_顶层出现severity字段时契约不通过(self):
        ok, _ = D.validate_against_schema(
            {"findings": [{"area": "资金", "description": "未分离"}], "severity": "重大"},
            "llm_analysis",
        )
        self.assertFalse(ok, "顶层 severity 是模型直接定级，必须被门3拦下")

    def test_02_条目给出无出处金额时契约不通过(self):
        ok, _ = D.validate_against_schema(
            {"findings": [{"area": "资金", "description": "未分离",
                           "loss_amount": 500, "evidence_quote": ""}]},
            "llm_analysis",
        )
        self.assertFalse(ok, "无原文出处的金额会导致凭空定级，必须被拦下")

    def test_03_合规输出能通过(self):
        ok, err = D.validate_against_schema(
            {"findings": [{"area": "资金", "description": "出纳一人保管印鉴与支票",
                           "evidence_quote": "出纳同时保管支票、财务专用章与法人名章"}]},
            "llm_analysis",
        )
        self.assertTrue(ok, f"合规输出不应被拦: {err}")


if __name__ == "__main__":
    unittest.main()
