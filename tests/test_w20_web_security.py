"""W1 安全止血与工作台速赢的守门测试。

覆盖 2.1.0 的六条硬约束：
S1 默认只监听本机（非本机 + 无口令拒绝启动）
S2 访问控制：启用口令后未登录 401 / 登录后写操作需 CSRF
S3 外部模型默认关闭：LLM_ENABLED=0 时访谈接口 403；检查结果声明 llm_used=False
S4 产出物在服务端已渲染为 HTML（页面不再显示原始 Markdown）
S5 待确认任务可查看 / 放弃（服务端真 cancel），不再留僵尸 pending
S6 报告/导出件披露"是否调用外部模型"
"""

import os
import re
import unittest
from unittest.mock import patch

import src.specialist_web as w
from src import config as C


def _client():
    return w.app.test_client()


class TestHealthAndConfig(unittest.TestCase):
    def test_01_healthz(self):
        r = _client().get("/healthz")
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertTrue(j["ok"])
        self.assertEqual(j["version"], C.APP_VERSION)
        self.assertIn("persistence", j)
        self.assertIn("llm_enabled", j)
        # uptime_s 必须是"已运行秒数"，不能是 monotonic 绝对值（验收发现的语义错误）
        self.assertGreaterEqual(j["uptime_s"], 0)
        self.assertLess(j["uptime_s"], 86400)

    def test_02_status_declares_safety_state(self):
        j = _client().get("/api/status").get_json()
        for key in ("llm_enabled", "llm_available", "auth_enabled",
                    "persistence", "version", "max_upload_mb"):
            self.assertIn(key, j)
        self.assertFalse(j["auth_enabled"], "测试环境不应启用登录")

    def test_03_bind_safety(self):
        # 非本机 + 无口令 = 拒绝启动
        self.assertTrue(w.bind_safety_error("0.0.0.0", ""))
        self.assertTrue(w.bind_safety_error("192.168.1.10", ""))
        # 本机可无口令
        self.assertEqual(w.bind_safety_error("127.0.0.1", ""), "")
        self.assertEqual(w.bind_safety_error("localhost", ""), "")
        # 有口令则允许对外
        self.assertEqual(w.bind_safety_error("0.0.0.0", "pwd"), "")

    def test_04_llm_disabled_by_default(self):
        with patch.dict(os.environ, {"LLM_ENABLED": "0"}, clear=False):
            self.assertFalse(C.llm_enabled())
            r = _client().post("/api/interview/outline",
                               json={"company": "x", "business_type": "通用"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.get_json().get("code"), "LLM_DISABLED")
            r2 = _client().post("/api/interview/analyze", json={"text": "问：a 答：b"})
            self.assertEqual(r2.status_code, 403)


class TestCheckOutputs(unittest.TestCase):
    def test_10_check_returns_rendered_html_and_llm_flag(self):
        with patch.dict(os.environ, {"LLM_ENABLED": "0"}, clear=False):
            r = _client().post("/api/check", data={"company": "W20 渲染用例"})
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertIn("docs_html", j)
        self.assertIn("report", j["docs_html"])
        html = j["docs_html"]["report"]
        # 真渲染：标题/表格是标签，不是原始 Markdown 记号
        self.assertTrue("<h1" in html or "<h2" in html, "报告未渲染为 HTML")
        self.assertNotIn("## ", html)
        self.assertIn("外部模型", j["docs_html"]["report"])
        self.assertIs(j["summary"].get("llm_used"), False)

    def test_11_llm_used_false_when_not_enabled_even_if_requested(self):
        with patch.dict(os.environ, {"LLM_ENABLED": "0"}, clear=False):
            r = _client().post("/api/check",
                               data={"company": "W20 勾选但服务端关闭", "use_llm": "1"})
        self.assertEqual(r.status_code, 200)
        self.assertFalse(r.get_json()["summary"]["llm_used"])

    def test_12_case_detail_has_docs_html(self):
        r = _client().post("/api/check", data={"company": "W20 案例详情"})
        case_id = r.get_json()["case_id"]
        detail = _client().get("/api/cases/" + case_id).get_json()
        self.assertIn("docs_html", detail)
        self.assertTrue(detail["docs_html"].get("scope"))


class TestPendingRuns(unittest.TestCase):
    def test_20_pending_endpoints(self):
        self.assertEqual(_client().get("/api/check/hitl/pending").status_code, 200)
        # 详情：不存在的 thread → 404
        self.assertEqual(
            _client().get("/api/check/hitl/pending/sp-not-exist").status_code, 404)
        # 取消：缺 thread_id → 400；不存在 → 404
        r = _client().post("/api/check/hitl/cancel", json={})
        self.assertEqual(r.status_code, 400)
        r = _client().post("/api/check/hitl/cancel", json={"thread_id": "sp-not-exist"})
        self.assertEqual(r.status_code, 404)

    def test_21_page_exposes_pending_and_hitl_renderer(self):
        page = _client().get("/").get_data(as_text=True)
        self.assertIn("loadPending", page)
        self.assertIn("resumePending", page)
        # S5 整改方案的关键字段必须被渲染（此前只认 findings/defect_table，S5 面板全空）
        self.assertIn("measures", page)
        self.assertIn("hitl-table", page)


class TestPageHygiene(unittest.TestCase):
    def test_30_page_has_csrf_and_print_and_llm_state(self):
        page = _client().get("/").get_data(as_text=True)
        self.assertIn('name="csrf-token"', page)
        self.assertIn("@media print", page)
        self.assertIn("LLM_SERVER_ENABLED", page)
        self.assertIn("window._docs_html", page)
        self.assertIn("docs_html", page)
        # 版本号注入（不再是写死的 v2/v3 混用）
        self.assertNotIn("__APP_VERSION__", page)
        self.assertIn(C.APP_VERSION, page)


class TestAuthAndCsrf(unittest.TestCase):
    def test_40_login_required_and_csrf(self):
        with patch.dict(os.environ, {"WEB_AUTH_PASSWORD": "s3cret"}, clear=False):
            c = _client()
            r = c.get("/")
            self.assertEqual(r.status_code, 302)
            self.assertIn("/login", r.headers.get("Location", ""))
            self.assertEqual(c.get("/api/status").status_code, 401)

            r = c.post("/login", data={"password": "wrong"})
            self.assertEqual(r.status_code, 401)
            r = c.post("/login", data={"password": "s3cret"})
            self.assertEqual(r.status_code, 302)

            page = c.get("/").get_data(as_text=True)
            m = re.search(r'name="csrf-token" content="([^"]+)"', page)
            self.assertIsNotNone(m, "页面缺少 CSRF token")
            token = m.group(1)

            # 没有 CSRF 头的写操作必须被拒
            r = c.post("/api/check", data={"company": "W20 CSRF"})
            self.assertEqual(r.status_code, 403)
            self.assertEqual(r.get_json().get("code"), "CSRF")

            # 带上 CSRF 头后正常
            r = c.post("/api/check", data={"company": "W20 CSRF ok"},
                       headers={"X-CSRF-Token": token})
            self.assertEqual(r.status_code, 200)

            # 退出后回到未登录
            self.assertEqual(c.get("/logout").status_code, 302)
            self.assertEqual(c.get("/api/status").status_code, 401)


if __name__ == "__main__":
    unittest.main()
