"""W2 填写向导 + 真实进度（S0–S8）守门测试。"""

import time
import unittest

import src.specialist_web as w
from src import config as C
from src.graph.specialist_workflow import (NODE_TO_STEP, create_specialist_workflow,
                                           run_specialist_graph_stream)


class TestWizardPage(unittest.TestCase):
    def test_01_页面含四步向导结构(self):
        page = w.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("wizard-head", page)
        for i in (1, 2, 3, 4):
            self.assertIn(f'data-w="{i}"', page)
        self.assertIn("btnNext", page)
        self.assertIn("showWizard", page)
        self.assertIn("wizard-nav", page)
        # 中栏真实进度容器
        self.assertIn("liveProgress", page)
        self.assertIn("/api/check/start", page)
        self.assertIn("_pollProgress", page)

    def test_02_版本随发布前进(self):
        ver = tuple(int(x) for x in C.APP_VERSION.split("."))
        self.assertGreaterEqual(ver, (2, 2, 0), "版本不得低于 W2 的 2.2.0")
        page = w.app.test_client().get("/").get_data(as_text=True)
        self.assertIn(C.APP_VERSION, page)
        self.assertNotIn("__APP_VERSION__", page)

    def test_03_create_app工厂可用(self):
        self.assertIs(w.create_app(), w.app)


class TestProgressStream(unittest.TestCase):
    def test_10_节点进度回调顺序(self):
        events = []

        def on_node(node, phase):
            events.append((node, phase))

        out = run_specialist_graph_stream(
            {"company": "W2 进度用例", "business_type": "通用",
             "questionnaire": {"segregation_of_duties": "未建立"}},
            use_llm=False, on_node=on_node)
        self.assertEqual(events[0], ("specialist_scope", "start"))
        self.assertIn(("specialist_report", "done"), events)
        # 每个节点都必须有 start 与 done
        starts = [e for e in events if e[1] == "start"]
        dones = [e for e in events if e[1] == "done"]
        self.assertEqual(len(starts), len(dones))
        self.assertIn("summary", out)
        self.assertIn("docs", out)
        self.assertTrue(out["docs"].get("report"))

    def test_11_进度回调抛异常不影响结论(self):
        def bad_cb(node, phase):
            raise RuntimeError("回调故障")

        out = run_specialist_graph_stream(
            {"company": "W2 回调故障", "business_type": "通用",
             "questionnaire": {"segregation_of_duties": "未建立"}},
            use_llm=False, on_node=bad_cb)
        self.assertIn("summary", out)

    def test_12_节点步骤映射覆盖S0到S8(self):
        for node in ("specialist_scope", "specialist_file_analysis",
                     "specialist_assess", "specialist_grade",
                     "specialist_remediate", "specialist_verify",
                     "specialist_report", "specialist_build_system"):
            self.assertIn(node, NODE_TO_STEP)
        self.assertEqual(NODE_TO_STEP["specialist_scope"], 0)
        self.assertEqual(NODE_TO_STEP["specialist_build_system"], 8)


class TestAsyncCheck(unittest.TestCase):
    def _client(self):
        return w.app.test_client()

    def test_20_start校验公司名(self):
        r = self._client().post("/api/check/start", data={"business_type": "通用"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("公司名称", r.get_json()["error"])

    def test_21_progress未知任务404(self):
        r = self._client().get("/api/check/progress/chk-not-exist")
        self.assertEqual(r.status_code, 404)

    def test_22_start到done全流程(self):
        c = self._client()
        r = c.post("/api/check/start", data={
            "company": "W2 异步用例", "business_type": "通用",
            "q_segregation_of_duties": "未建立",
        })
        self.assertEqual(r.status_code, 200)
        task_id = r.get_json()["task_id"]
        self.assertTrue(task_id.startswith("chk-"))

        deadline = time.time() + 90
        last = None
        while time.time() < deadline:
            j = c.get("/api/check/progress/" + task_id).get_json()
            last = j
            if j.get("status") == "done":
                break
            self.assertNotEqual(j.get("status"), "failed", j.get("error"))
            time.sleep(0.2)
        self.assertEqual(last.get("status"), "done", f"未在超时内完成：{last}")
        result = last.get("result") or {}
        self.assertIn("summary", result)
        self.assertIn("docs_html", result)
        self.assertTrue(result["case_id"])
        # 完成的任务仍可查询（工作台刷新后仍能取到结果）
        again = c.get("/api/check/progress/" + task_id).get_json()
        self.assertEqual(again["status"], "done")


if __name__ == "__main__":
    unittest.main()
