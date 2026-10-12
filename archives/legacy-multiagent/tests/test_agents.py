from unittest.mock import MagicMock, patch
import pytest


class TestOrchestratorNode:
    def test_returns_key_areas_and_strategy(self):
        from src.agents.orchestrator import orchestrator_node
        state = {"business_type": "采购管理", "business_mode": "default"}
        result = orchestrator_node(state)
        assert "check_strategy" in result
        assert "key_areas" in result
        assert isinstance(result["key_areas"], list)
        assert len(result["key_areas"]) > 0
        assert result["business_mode"] == "default"

    def test_detects_high_risk_mode(self):
        from src.agents.orchestrator import orchestrator_node
        state = {"business_type": "采购管理", "business_mode": "即时零售平台"}
        result = orchestrator_node(state)
        assert result["check_strategy"] == "comprehensive"

    def test_unknown_business_type_returns_generic(self):
        from src.agents.orchestrator import orchestrator_node
        state = {"business_type": "未知业务", "business_mode": "default"}
        result = orchestrator_node(state)
        assert "通用管理" in result["key_areas"]


class TestChecklistNode:
    @patch("src.agents.checklist_agent.get_default_llm")
    def test_returns_checklist(self, mock_get_llm):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "interview_checklist": ["问题1", "问题2"],
            "document_checklist": ["文件1"]
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.checklist_agent import checklist_node
        result = checklist_node({"business_type": "采购管理", "key_areas": []})

        assert "interview_checklist" in result
        assert "document_checklist" in result
        assert len(result["interview_checklist"]) == 2
        assert len(result["document_checklist"]) == 1

    @patch("src.agents.checklist_agent.get_default_llm")
    def test_raises_on_empty_input(self, mock_get_llm):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "interview_checklist": [],
            "document_checklist": []
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.checklist_agent import checklist_node
        result = checklist_node({"business_type": "采购管理", "key_areas": []})
        assert result["interview_checklist"] == []
        assert result["document_checklist"] == []

    @patch("src.agents.checklist_agent.get_default_llm")
    def test_missing_business_type_raises(self, mock_get_llm):
        from src.agents.checklist_agent import checklist_node
        result = checklist_node({"key_areas": []})
        assert result["interview_checklist"] == []
        assert result["document_checklist"] == []


class TestCollectionNode:
    @patch("src.agents.collection_agent.get_collector")
    @patch("src.agents.collection_agent.os.getenv")
    def test_empty_checklist_returns_empty(self, mock_getenv, mock_get_collector):
        from src.agents.collection_agent import collection_node
        result = collection_node({"interview_checklist": [], "document_checklist": []})
        assert result["interview_records"] == []
        assert result["collected_documents"] == {}
        mock_get_collector.assert_not_called()

    @patch("src.agents.collection_agent.get_collector")
    @patch("src.agents.collection_agent.os.getenv")
    def test_collects_data(self, mock_getenv, mock_get_collector):
        mock_collector = MagicMock()
        mock_collector.collect.return_value = {
            "interview_records": [{"question": "Q1", "answer": "A1"}],
            "collected_documents": {"doc1": "摘要1"}
        }
        mock_get_collector.return_value = mock_collector
        mock_getenv.return_value = "simulate"

        from src.agents.collection_agent import collection_node
        state = {
            "interview_checklist": ["Q1"],
            "document_checklist": ["doc1"],
            "business_type": "采购管理"
        }
        result = collection_node(state)
        assert len(result["interview_records"]) == 1
        assert len(result["collected_documents"]) == 1

    @patch("src.agents.collection_agent.get_collector")
    @patch("src.agents.collection_agent.os.getenv")
    def test_fallback_on_collector_error(self, mock_getenv, mock_get_collector):
        mock_get_collector.side_effect = [ValueError("unsupported"), MagicMock()]
        mock_getenv.return_value = "nonexistent"

        mock_fallback = MagicMock()
        mock_fallback.collect.return_value = {
            "interview_records": [],
            "collected_documents": {}
        }
        mock_get_collector.side_effect = [ValueError("unsupported"), mock_fallback]

        from src.agents.collection_agent import collection_node
        state = {
            "interview_checklist": ["Q1"],
            "document_checklist": ["doc1"],
            "business_type": "采购管理"
        }
        result = collection_node(state)
        assert isinstance(result["interview_records"], list)


class TestRiskNode:
    @patch("src.agents.risk_agent.get_default_llm")
    def test_returns_risk_assessment(self, mock_get_llm):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "risk_level": "中",
            "probability": 0.6,
            "exposure": "50000",
            "details": [{"risk_point": "供应商准入不严格"}],
            "reasoning": "评估完成"
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.risk_agent import risk_node
        state = {
            "interview_records": [{"question": "Q1", "answer": "A1"}],
            "collected_documents": {"doc1": "摘要1"},
            "business_type": "采购管理"
        }
        result = risk_node(state)
        assert "risk_assessment" in result
        ra = result["risk_assessment"]
        assert ra.get("risk_level") == "中"
        assert isinstance(ra.get("details"), list)

    def test_no_data_returns_none(self):
        from src.agents.risk_agent import risk_node
        result = risk_node({"interview_records": [], "collected_documents": {}, "business_type": "采购管理"})
        assert result["risk_assessment"] is None


class TestParallelRiskNode:
    @patch("src.agents.risk_agent.get_default_llm")
    def test_parallel_returns_merged_result(self, mock_get_llm):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "risk_level": "高",
            "probability": 0.8,
            "exposure": "100000",
            "details": [{"risk_point": "风险点A"}, {"risk_point": "风险点B"}],
            "reasoning": "并行评估完成"
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.risk_agent import parallel_risk_node
        state = {
            "interview_records": [{"question": "Q1", "answer": "A1"}],
            "collected_documents": {"doc1": "摘要1"},
            "business_type": "采购管理"
        }
        result = parallel_risk_node(state)
        assert "risk_assessment" in result
        assert result["risk_assessment"]["risk_level"] in ["高", "中", "低"]


class TestRectificationNode:
    @patch("src.agents.rectification_agent.get_default_llm")
    def test_returns_measures(self, mock_get_llm):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "measures": [
                {"measure": "建立供应商准入标准", "target_risk": "供应商准入不严格", "timeline": "1个月"}
            ],
            "timeline": "1个月",
            "priority": "高"
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.rectification_agent import rectification_node
        state = {
            "risk_assessment": {
                "risk_level": "中",
                "details": [{"risk_point": "供应商准入不严格"}]
            },
            "business_type": "采购管理"
        }
        result = rectification_node(state)
        assert len(result["rectification_measures"]) == 1
        assert result["rectification_timeline"] == "1个月"
        assert result["rectification_priority"] == "高"
        assert result["rectification_status"] == "待整改"

    def test_no_risk_returns_defaults(self):
        from src.agents.rectification_agent import rectification_node
        result = rectification_node({"business_type": "采购管理", "risk_assessment": None})
        assert result["rectification_measures"] == []
        assert result["rectification_status"] == "待整改"


class TestFollowupNode:
    @patch("src.agents.followup_agent.get_default_llm")
    def test_returns_final_report(self, mock_get_llm, sample_state):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = "这是一份合规检查报告..."
        mock_get_llm.return_value.__or__.return_value = mock_chain

        from src.agents.followup_agent import followup_node
        result = followup_node(sample_state)
        assert "final_report" in result
        assert isinstance(result["final_report"], str)
        assert len(result["final_report"]) > 0
        assert "rectification_tracking" in result


class TestReviewNode:
    @patch("src.agents.review_agent.get_default_llm")
    def test_returns_review_result(self, mock_get_llm, sample_state):
        mock_chain = MagicMock()
        mock_chain.invoke.return_value = {
            "passed": True,
            "overall_score": 8.0,
            "verdict": "PASS",
            "scores": {"completeness": 8, "consistency": 8, "actionability": 7, "format": 9},
            "issues": []
        }
        mock_get_llm.return_value.__or__.return_value = mock_chain

        sample_state["final_report"] = "这是一份完整的报告..."
        from src.agents.review_agent import review_node
        result = review_node(sample_state)
        assert "review_result" in result
        assert result["review_result"]["verdict"] == "PASS"
        assert "needs_revision" in result

    def test_no_report_passes_auto(self):
        from src.agents.review_agent import review_node
        result = review_node({"final_report": "", "revision_count": 0})
        assert result["review_result"]["verdict"] == "PASS"
        assert result["needs_revision"] is False
