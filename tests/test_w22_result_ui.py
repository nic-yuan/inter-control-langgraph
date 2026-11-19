"""W3 结果区重构守门测试：分组导航 / 目录 / 单篇导出 / 契约校验可见。"""

import io
import time
import unittest
import zipfile

import src.specialist_web as w


def _client():
    return w.app.test_client()


def _create_case(client, company="W3 结果区用例"):
    r = client.post("/api/check", data={"company": company, "business_type": "通用",
                                        "q_segregation_of_duties": "未建立"})
    assert r.status_code == 200, r.get_data(as_text=True)[:300]
    return r.get_json()


class TestResultPage(unittest.TestCase):
    def test_01_页面含分组导航与单篇工具条(self):
        page = _client().get("/").get_data(as_text=True)
        for marker in ("resultNav", "DOC_GROUPS", "docToolbar", "docTitle",
                       "toc", "docCopy", "docDownload", "docFont", "printDoc"):
            self.assertIn(marker, page, f"缺少 {marker}")
        # 14 篇文档仍全部可达（分组后）
        for key in ("scope", "rcm", "defect_table", "report", "policy", "quality"):
            self.assertIn(key, page)
        # 打印样式必须隐藏导航与工具条（只打印正文）
        self.assertIn("#resultNav,#docToolbar,#toc", page)
        self.assertNotRegex(page, r"__[A-Z][A-Z0-9_]*__")

    def test_02_summary暴露契约校验(self):
        j = _create_case(_client())
        self.assertIn("schema_checks", j["summary"], "summary 未暴露 schema_checks")
        sc = j["summary"]["schema_checks"]
        for k in ("checked", "passed", "failed", "skipped", "envelope_status"):
            self.assertIn(k, sc)
        self.assertGreater(sc["checked"], 0, "没有任何契约被校验")
        self.assertEqual(sc["failed"], 0, f"存在契约校验失败：{sc}")


class TestSingleDocExport(unittest.TestCase):
    def test_10_导出单篇Markdown(self):
        try:
            from src.exporters.doc_export import single_doc_markdown  # noqa: F401
        except Exception:
            self.skipTest("doc_export 模块未就绪")
        j = _create_case(_client(), company="W3 单篇导出")
        r = _client().get(f"/api/export/{j['case_id']}/doc/report?format=md")
        self.assertEqual(r.status_code, 200)
        body = r.get_data(as_text=True)
        self.assertIn("#", body[:200])
        self.assertIn("attachment", r.headers.get("Content-Disposition", ""))

    def test_11_导出单篇Word(self):
        try:
            from src.exporters.doc_export import export_single_doc_word  # noqa: F401
        except Exception:
            self.skipTest("doc_export 模块未就绪")
        j = _create_case(_client(), company="W3 单篇 Word")
        r = _client().get(f"/api/export/{j['case_id']}/doc/report?format=docx")
        if r.status_code == 503:
            self.skipTest("python-docx 不可用")
        self.assertEqual(r.status_code, 200)
        blob = r.get_data()
        self.assertTrue(blob[:2] == b"PK", "返回内容不是 docx")
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            self.assertTrue(any(n.endswith("document.xml") for n in z.namelist()))

    def test_12_未知文档与未知案例(self):
        try:
            from src.exporters.doc_export import single_doc_markdown  # noqa: F401
        except Exception:
            self.skipTest("doc_export 模块未就绪")
        j = _create_case(_client(), company="W3 导出异常")
        self.assertEqual(_client().get(f"/api/export/{j['case_id']}/doc/no-such?format=md").status_code, 404)
        self.assertEqual(_client().get("/api/export/no-such-case/doc/report?format=md").status_code, 404)
        self.assertEqual(_client().get(f"/api/export/{j['case_id']}/doc/report?format=pdf").status_code, 400)


class TestProgressCounters(unittest.TestCase):
    def test_20_progress暴露events计数(self):
        c = _client()
        r = c.post("/api/check/start", data={"company": "W3 进度计数", "business_type": "通用"})
        task = r.get_json()["task_id"]
        last = {}
        deadline = time.time() + 120
        while time.time() < deadline:
            last = c.get("/api/check/progress/" + task).get_json()
            if last.get("status") in ("done", "failed"):
                break
            time.sleep(0.1)
        self.assertEqual(last.get("status"), "done", last)
        self.assertGreater(last.get("events_count", 0), 5)
        self.assertGreater(last.get("nodes_done", 0), 5)


if __name__ == "__main__":
    unittest.main()
