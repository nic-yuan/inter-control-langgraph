"""W6 Web 四个能力入口守门测试：两期对比 / 案例重开 / 访谈分析 / 证据关联。"""

import unittest

import src.specialist_web as w
from unittest.mock import patch
import os


def _client():
    return w.app.test_client()


def _make_case(c):
    r = c.post("/api/check", data={"company": "W6 能力用例", "business_type": "通用",
                                   "q_segregation_of_duties": "未建立"})
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    return r.get_json()


class TestEntryPointsInPage(unittest.TestCase):
    def test_01_页面含四能力入口(self):
        page = _client().get("/").get_data(as_text=True)
        markers = {
            "两期对比": "compareDialog",
            "案例在工作台内打开": 'fetch("/api/cases/"+caseId)',
            "访谈分析": "analyzeInterview",
            "证据关联下拉": 'id="evFindingRef"',
        }
        for name, m in markers.items():
            self.assertIn(m, page, f"{name} 入口缺失")
        # 草稿能力
        for m in ("DRAFT_KEY", "restoreDraft", "beforeunload"):
            self.assertIn(m, page, f"草稿能力缺失 {m}")


class TestCompareCapability(unittest.TestCase):
    def test_10_两期对比接口可用于UI(self):
        c = _client()
        a = _make_case(c)
        b = _make_case(c)
        r = c.get(f"/api/cases/compare?a={a['case_id']}&b={b['case_id']}")
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertIn("markdown", j)
        self.assertTrue(j["markdown"])
        self.assertIn("compare", j)


class TestCaseReopenCapability(unittest.TestCase):
    def test_20_案例详情含渲染HTML与结构化结果(self):
        c = _client()
        case = _make_case(c)
        j = c.get("/api/cases/" + case["case_id"]).get_json()
        self.assertIn("docs_html", j)
        self.assertTrue(j["docs_html"].get("report"))
        self.assertIn("result_json", j)
        self.assertTrue((j["result_json"] or {}).get("defect_table") is not None)


class TestInterviewAnalyzeEntry(unittest.TestCase):
    def test_30_LLM关闭时访谈分析返回403(self):
        with patch.dict(os.environ, {"LLM_ENABLED": "0"}, clear=False):
            r = _client().post("/api/interview/analyze", json={"text": "问：a 答：b"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.get_json().get("code"), "LLM_DISABLED")


class TestEvidenceLinkCapability(unittest.TestCase):
    def test_40_案例结果可用于生成缺陷下拉(self):
        c = _client()
        case = _make_case(c)
        j = c.get("/api/cases/" + case["case_id"]).get_json()
        defects = (j.get("result_json") or {}).get("defect_table") or []
        self.assertTrue(defects, "本次检查未产生缺陷，无法验证证据关联")
        self.assertTrue(any(d.get("id") for d in defects), "缺陷缺少编号")


if __name__ == "__main__":
    unittest.main()
