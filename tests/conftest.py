import pytest
from unittest.mock import MagicMock, patch


@pytest.fixture
def mock_llm():
    mock = MagicMock()
    mock.invoke.return_value = {}
    return mock


@pytest.fixture
def mock_simulate_collector():
    mock = MagicMock()
    mock.collect.return_value = {
        "interview_records": [],
        "collected_documents": {}
    }
    return mock


@pytest.fixture
def sample_state():
    return {
        "business_type": "采购管理",
        "business_mode": "default",
        "check_id": "CHECK_TEST",
        "interview_checklist": [
            "采购部门的组织架构是怎样的？",
            "供应商准入标准包括哪些？"
        ],
        "document_checklist": [
            "采购管理制度",
            "供应商名录"
        ],
        "interview_records": [
            {"question": "采购部门的组织架构是怎样的？", "answer": "有采购部和验收部，职责分离。"},
            {"question": "供应商准入标准包括哪些？", "answer": "包括资质审查、现场考察和样品测试。"}
        ],
        "collected_documents": {
            "采购管理制度": "制度完善，有三级审批流程。",
            "供应商名录": "共有50家合格供应商。"
        },
        "risk_assessment": {
            "risk_level": "中",
            "probability": 0.6,
            "exposure": "50000",
            "details": [
                {"risk_point": "供应商准入不严格", "coso_element": "控制活动", "reasoning": "缺少现场考察环节"}
            ],
            "reasoning": "评估完成"
        },
        "rectification_measures": [
            {"measure": "建立供应商准入标准", "target_risk": "供应商准入不严格", "timeline": "1个月"}
        ],
        "rectification_timeline": "1个月",
        "rectification_priority": "高",
        "rectification_status": "待整改",
        "rectification_tracking": None,
        "final_report": None,
        "review_result": None,
        "needs_revision": False,
        "revision_count": 0,
        "check_strategy": "standard",
        "key_areas": []
    }
