"""W5 HITL 逐项决策 UI 与接口守门测试。"""

import time
import unittest

import src.specialist_web as w


def _client():
    return w.app.test_client()


class TestHitlPanelUI(unittest.TestCase):
    def test_01_页面含逐项决策控件(self):
        page = _client().get("/").get_data(as_text=True)
        for marker in ("data-hitl-action", "data-hitl-severity",
                       "_collectHitlItems", '"items"', "重试"):
            self.assertIn(marker, page, f"缺少 {marker}")
        # 逐项决策结构：通过/驳回 + 等级可改
        self.assertIn("通过", page)
        self.assertIn("驳回", page)

    def test_02_同意与驳回两种动作都能发(self):
        page = _client().get("/").get_data(as_text=True)
        self.assertIn('value="approve"', page)
        self.assertIn('value="reject"', page)


class TestHitlDecisionFlow(unittest.TestCase):
    """真实三断点流程：用 per-item 决策完成一次 HITL，结果可读且记录决策。"""

    def _run_hitl(self, decisions):
        c = _client()
        r = c.post("/api/check/hitl", data={
            "company": "W5 HITL 决策用例", "business_type": "通用",
            "q_segregation_of_duties": "未建立", "q_vat_registration": "未建立",
        })
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        interrupts_seen = []
        steps = 0
        while j.get("status") == "interrupted" and steps < 6:
            interrupts_seen.append(j.get("interrupts"))
            tid = j.get("thread_id") or (j.get("interrupts") or [{}])
            decision = decisions[steps] if steps < len(decisions) else {"action": "approved"}
            r2 = c.post("/api/check/hitl/resume", json={
                "thread_id": j.get("thread_id") or tid, "decision": decision})
            self.assertEqual(r2.status_code, 200, r2.get_data(as_text=True)[:300])
            j = r2.get_json()
            steps += 1
        return j, interrupts_seen, steps

    def test_10_逐项决策完成流程并留痕(self):
        # 三个断点各给一次逐项决策：第一处驳回第 1 条，其余全通过
        decisions = [
            {"action": "items", "comment": "第 1 条证据不足，驳回",
             "items": [{"index": 0, "action": "reject"}]},
            {"action": "items", "comment": "等级维持", "items": [{"index": 0, "action": "approve",
                                                             "severity": "重要"}]},
            {"action": "items", "comment": "措施通过", "items": [{"index": 0, "action": "approve"}]},
        ]
        j, interrupts, steps = self._run_hitl(decisions)
        self.assertEqual(j.get("status"), "completed", j)
        self.assertGreaterEqual(steps, 3, "HITL 应有三处决策点")
        result = j.get("result") or {}
        # 决策记录：引擎把 hitl_decisions 放 result 顶层或 guardrails 下
        decisions_recorded = (result.get("hitl_decisions")
                              or (result.get("guardrails") or {}).get("hitl_decisions"))
        self.assertTrue(decisions_recorded, "引擎未记录 hitl_decisions")
        self.assertGreaterEqual(len(decisions_recorded), 1)

    def test_11_非法items不崩溃(self):
        decisions = [
            {"action": "items", "items": [{"index": 999, "action": "reject"},
                                          {"index": "bad", "action": "reject"},
                                          {"nonsense": True}]},
        ]
        j, _, _ = self._run_hitl(decisions)
        self.assertEqual(j.get("status"), "completed", j)
        self.assertIn("summary", (j.get("result") or {}))


if __name__ == "__main__":
    unittest.main()
