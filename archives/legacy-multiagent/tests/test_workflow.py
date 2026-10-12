from unittest.mock import patch, MagicMock
import pytest


class TestWorkflowIntegration:
    @patch("src.agents.checklist_agent.get_default_llm")
    @patch("src.agents.collection_agent.get_collector")
    @patch("src.agents.risk_agent.get_default_llm")
    @patch("src.agents.rectification_agent.get_default_llm")
    @patch("src.agents.followup_agent.get_default_llm")
    @patch("src.agents.review_agent.get_default_llm")
    @patch("src.graph.workflow.os.getenv")
    def test_standard_workflow(
        self,
        mock_getenv,
        mock_review_llm,
        mock_followup_llm,
        mock_rect_llm,
        mock_risk_llm,
        mock_get_collector,
        mock_checklist_llm,
    ):
        mock_getenv.return_value = "simulate"

        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "interview_checklist": ["问题1", "问题2"],
            "document_checklist": ["文件1"]
        }
        mock_checklist_llm.return_value.__or__.return_value = mock_chain

        mock_collector = MagicMock()
        mock_collector.collect.return_value = {
            "interview_records": [{"question": "Q1", "answer": "A1"}],
            "collected_documents": {"doc1": "摘要1"}
        }
        mock_get_collector.return_value = mock_collector

        mock_risk_chain = MagicMock()
        mock_risk_chain.invoke.return_value = {
            "risk_level": "中",
            "probability": 0.6,
            "exposure": "50000",
            "details": [{"risk_point": "风险点", "coso_element": "控制活动"}],
            "reasoning": "评估完成"
        }
        mock_risk_llm.return_value.__or__.return_value = mock_risk_chain

        mock_rect_chain = MagicMock()
        mock_rect_chain.invoke.return_value = {
            "measures": [{"measure": "整改措施", "target_risk": "风险点", "timeline": "1个月"}],
            "timeline": "1个月",
            "priority": "高"
        }
        mock_rect_llm.return_value.__or__.return_value = mock_rect_chain

        mock_followup_chain = MagicMock()
        mock_followup_chain.invoke.return_value = "# 合规检查报告\n\n检查完成..."
        mock_followup_llm.return_value.__or__.return_value = mock_followup_chain

        mock_review_chain = MagicMock()
        mock_review_chain.invoke.return_value = {
            "passed": True,
            "overall_score": 8.0,
            "verdict": "PASS",
            "scores": {"completeness": 8, "consistency": 8, "actionability": 7, "format": 9},
            "issues": []
        }
        mock_review_llm.return_value.__or__.return_value = mock_review_chain

        from src.graph.workflow import run_compliance_check
        result = run_compliance_check(
            business_type="采购管理",
            business_mode="default",
            use_conditional=True,
            save_to_db=False,
        )

        assert "final_report" in result
        assert "risk_assessment" in result
        assert "rectification_measures" in result
        assert result["check_strategy"] == "standard"

    @patch("src.agents.checklist_agent.get_default_llm")
    @patch("src.agents.collection_agent.get_collector")
    @patch("src.agents.risk_agent.get_default_llm")
    @patch("src.agents.rectification_agent.get_default_llm")
    @patch("src.agents.followup_agent.get_default_llm")
    @patch("src.agents.review_agent.get_default_llm")
    @patch("src.graph.workflow.os.getenv")
    def test_comprehensive_workflow_routes_to_parallel(
        self,
        mock_getenv,
        mock_review_llm,
        mock_followup_llm,
        mock_rect_llm,
        mock_risk_llm,
        mock_get_collector,
        mock_checklist_llm,
    ):
        mock_getenv.return_value = "simulate"

        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "interview_checklist": ["问题1", "问题2"],
            "document_checklist": ["文件1"]
        }
        mock_checklist_llm.return_value.__or__.return_value = mock_chain

        mock_collector = MagicMock()
        mock_collector.collect.return_value = {
            "interview_records": [{"question": "Q1", "answer": "A1"}],
            "collected_documents": {"doc1": "摘要1"}
        }
        mock_get_collector.return_value = mock_collector

        mock_risk_chain = MagicMock()
        mock_risk_chain.invoke.return_value = {
            "risk_level": "高",
            "probability": 0.8,
            "exposure": "100000",
            "details": [{"risk_point": "风险点"}],
            "reasoning": "完成"
        }
        mock_risk_llm.return_value.__or__.return_value = mock_risk_chain

        mock_rect_chain = MagicMock()
        mock_rect_chain.invoke.return_value = {
            "measures": [{"measure": "整改措施", "timeline": "1个月"}],
            "timeline": "1个月",
            "priority": "高"
        }
        mock_rect_llm.return_value.__or__.return_value = mock_rect_chain

        mock_followup_chain = MagicMock()
        mock_followup_chain.invoke.return_value = "# 报告..."
        mock_followup_llm.return_value.__or__.return_value = mock_followup_chain

        mock_review_chain = MagicMock()
        mock_review_chain.invoke.return_value = {
            "passed": True,
            "overall_score": 8.0,
            "verdict": "PASS",
            "scores": {"completeness": 8, "consistency": 8, "actionability": 7, "format": 9},
            "issues": []
        }
        mock_review_llm.return_value.__or__.return_value = mock_review_chain

        from src.graph.workflow import run_compliance_check
        result = run_compliance_check(
            business_type="采购管理",
            business_mode="即时零售平台",
            check_strategy="comprehensive",
            use_parallel=True,
            use_conditional=True,
            save_to_db=False,
        )

        assert "final_report" in result
        assert result["check_strategy"] == "comprehensive"
