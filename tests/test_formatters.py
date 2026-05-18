from src.utils.formatters import (
    format_interview_records,
    format_collected_documents,
    format_risk_details,
    format_risk_assessment,
    format_rectification_measures,
)


class TestFormatInterviewRecords:
    def test_dict_input(self):
        records = {"问题1": "回答1", "问题2": "回答2"}
        result = format_interview_records(records)
        assert "Q: 问题1" in result
        assert "A: 回答1" in result
        assert "Q: 问题2" in result

    def test_list_input(self):
        records = [{"question": "Q1", "answer": "A1"}]
        result = format_interview_records(records)
        assert "Q1" in result
        assert "A1" in result

    def test_empty_list(self):
        assert format_interview_records([]) == ""

    def test_empty_dict(self):
        assert format_interview_records({}) == ""


class TestFormatCollectedDocuments:
    def test_dict_input(self):
        docs = {"制度文件": "制度完善"}
        result = format_collected_documents(docs)
        assert "制度文件" in result
        assert "制度完善" in result

    def test_list_input(self):
        docs = [{"document": "doc1", "summary": "摘要1"}]
        result = format_collected_documents(docs)
        assert "doc1" in result
        assert "摘要1" in result

    def test_empty(self):
        assert format_collected_documents({}) == ""


class TestFormatRiskDetails:
    def test_list_of_dicts(self):
        details = [{"risk_point": "风险点A", "coso_element": "控制活动"}]
        result = format_risk_details(details)
        assert "风险点A" in result
        assert "控制活动" in result

    def test_list_of_strings(self):
        details = ["风险点A", "风险点B"]
        result = format_risk_details(details)
        assert "风险点A" in result
        assert "风险点B" in result

    def test_empty(self):
        assert format_risk_details([]) == "无详细风险点信息"
        assert format_risk_details(None) == "无详细风险点信息"


class TestFormatRiskAssessment:
    def test_full_input(self, sample_state):
        ra = sample_state["risk_assessment"]
        result = format_risk_assessment(ra)
        assert "中" in result
        assert "供应商准入不严格" in result

    def test_none_input(self):
        assert format_risk_assessment(None) == "未进行风险评估"


class TestFormatRectificationMeasures:
    def test_list_of_dicts(self):
        measures = [{"measure": "建立标准", "target_risk": "风险点A", "timeline": "1个月"}]
        result = format_rectification_measures(measures)
        assert "建立标准" in result
        assert "风险点A" in result
        assert "1个月" in result

    def test_list_of_strings(self):
        measures = ["措施1", "措施2"]
        result = format_rectification_measures(measures)
        assert "措施1" in result
        assert "措施2" in result

    def test_empty(self):
        assert format_rectification_measures([]) == "无"
        assert format_rectification_measures(None) == "无"
