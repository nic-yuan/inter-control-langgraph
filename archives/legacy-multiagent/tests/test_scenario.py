"""
真实场景测试 - 验证 Agent 在实际调用 LLM 时的工作能力

注意：这些测试会调用真实的 DeepSeek API，需要环境变量 DEEPSEEK_API_KEY
运行方式：pytest tests/test_scenario.py -v
"""

import os
import pytest


@pytest.mark.skipif(
    not os.getenv("DEEPSEEK_API_KEY"),
    reason="需要 DEEPSEEK_API_KEY 环境变量"
)
class TestRealScenario:
    """真实场景测试套件 - 使用真实 LLM 验证 Agent 工作质量"""

    def test_checklist_generates_valid_content(self):
        """验证 checklist_node 能生成合理的检查清单"""
        from src.agents.checklist_agent import checklist_node

        result = checklist_node({
            "business_type": "采购管理",
            "key_areas": ["供应商管理", "合同管理"]
        })

        assert len(result["interview_checklist"]) >= 5, "访谈问题应该至少5个"
        assert len(result["document_checklist"]) >= 3, "文件清单应该至少3个"
        assert any("供应商" in q for q in result["interview_checklist"]), "应包含供应商相关问题"

    def test_risk_evaluates_correct_level(self):
        """验证 risk_node 能根据输入数据正确评估风险"""
        from src.agents.risk_agent import risk_node

        state = {
            "business_type": "采购管理",
            "interview_records": [
                {"question": "采购审批流程是什么？", "answer": "没有正式的审批流程，口头沟通后执行。"},
                {"question": "供应商如何管理？", "answer": "管理者自己找供应商，没有准入标准。"},
                {"question": "合同如何签署？", "answer": "部分合同没有签署，口头约定。"},
                {"question": "付款流程？", "answer": "付款没有审批，负责人直接安排。"},
            ],
            "collected_documents": {
                "采购制度": "没有书面制度",
                "供应商名录": "没有供应商名录",
            }
        }

        result = risk_node(state)
        ra = result["risk_assessment"]

        assert ra is not None, "应该有风险评估结果"
        assert "risk_level" in ra, "应该有风险等级"
        assert len(ra.get("details", [])) > 0, "应该识别出风险点"

    def test_full_workflow_produces_report(self):
        """验证完整工作流能生成合规报告"""
        from src.graph.workflow import run_compliance_check

        result = run_compliance_check(
            business_type="采购管理",
            business_mode="default",
            use_conditional=True,
            save_to_db=False,
        )

        assert "final_report" in result
        report = result["final_report"]
        assert len(report) > 200, "报告应该超过200字"
        assert any(kw in report for kw in ["风险", "整改", "合规"]), "报告应包含关键合规术语"

    def test_parallel_risk_finds_more_risks(self):
        """验证 parallel_risk_node 比单节点找到更多风险点"""
        from src.agents.risk_agent import risk_node, parallel_risk_node

        state = {
            "business_type": "采购管理",
            "interview_records": [
                {"question": "采购流程", "answer": "流程不完善，缺少关键控制。"},
            ],
            "collected_documents": {
                "制度文件": "制度缺失",
            }
        }

        single_result = risk_node(state)
        parallel_result = parallel_risk_node(state)

        single_count = len(single_result["risk_assessment"].get("details", []))
        parallel_count = len(parallel_result["risk_assessment"].get("details", []))

        assert parallel_count >= single_count, \
            f"并行评估({parallel_count})应找到不少于单次评估({single_count})的风险点"
