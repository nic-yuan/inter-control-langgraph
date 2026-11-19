"""W7 Excel 台账导出接口守门测试。"""

import io
import zipfile
import unittest

import src.specialist_web as w


def _client():
    return w.app.test_client()


def _case(c):
    r = c.post("/api/check", data={"company": "W7 Excel 用例", "business_type": "通用",
                                   "q_segregation_of_duties": "未建立",
                                   "q_vat_registration": "未建立"})
    assert r.status_code == 200, r.get_data(as_text=True)[:200]
    return r.get_json()


class TestExcelExport(unittest.TestCase):
    def test_10_缺陷台账可下载并被openpyxl打开(self):
        c = _client()
        case = _case(c)
        r = c.get(f"/api/export/{case['case_id']}/excel?kind=defect")
        if r.status_code != 200:
            self.fail("HTTP %s: %s" % (r.status_code, r.get_data(as_text=True)[:200]))
        blob = r.get_data()
        self.assertEqual(blob[:2], b"PK", "返回内容不是 xlsx")
        self.assertIn("spreadsheetml", r.headers.get("Content-Type", ""))
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(blob))
        ws = wb.active
        headers = [str(c.value) for c in ws[1]]
        self.assertIn("缺陷编号", headers)
        self.assertIn("等级", headers)
        self.assertGreaterEqual(ws.max_row, 2)

    def test_11_整改跟踪表可下载(self):
        c = _client()
        case = _case(c)
        r = c.get(f"/api/export/{case['case_id']}/excel?kind=tracker")
        self.assertEqual(r.status_code, 200)
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(r.get_data()))
        headers = [str(c.value) for c in wb.active[1]]
        self.assertIn("措施", headers)
        self.assertIn("验证状态", headers)

    def test_12_异常参数(self):
        c = _client()
        case = _case(c)
        self.assertEqual(c.get(f"/api/export/{case['case_id']}/excel?kind=nope").status_code, 400)
        self.assertEqual(c.get("/api/export/no-such-case/excel?kind=defect").status_code, 404)


if __name__ == "__main__":
    unittest.main()
