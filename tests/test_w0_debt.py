"""
W0 技术债修复验收测试（2026-10-13）

对应整合设计方案 v1 的 W0 五项：
  R1 隐性 LLM 通道：use_llm=False 时全链路零 LLM 调用
  R2 HITL 生产化：中断可持久化、可跨"进程"恢复（重新构建图后仍能续跑）
  R3 政策雷达新鲜度：核对日期生效，输出不再带过期警示
  R4 死代码清理：src/main.py 与 v1 孤儿 utils 已移出主树
  R5 时间炸弹：检查时点取当前日期，不再写死 2026-07
"""

import os
import sys
import unittest
from datetime import date

_AGENT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from src.graph import specialist_workflow as wf_mod
from src.graph.specialist_workflow import (
    run_specialist_graph,
    start_specialist_run,
    resume_specialist_run,
)
from src.policy_radar import freshness_notice, match_policy_alerts
from src.ic_specialist.director import _as_of


class _LLMTripwire:
    """替换 deepseek_client，任何一次真实 LLM 调用都会计数。"""

    def __init__(self):
        self.calls = 0

    def install(self):
        import src.llm.deepseek_client as dc
        self._orig = {k: getattr(dc, k) for k in ("chat", "chat_json", "chat_text")}
        for k in self._orig:
            setattr(dc, k, lambda *a, _n=k, **kw: self._record(_n))
        # 模块级懒加载缓存需重置，确保 _ensure_llm 能"成功"导入后命中 tripwire
        wf_mod._LLM_AVAILABLE = None
        return self

    def _record(self, name):
        self.calls += 1
        raise AssertionError(f"use_llm=False 下不应调用 LLM（触发：{name}）")

    def uninstall(self):
        import src.llm.deepseek_client as dc
        for k, v in self._orig.items():
            setattr(dc, k, v)
        wf_mod._LLM_AVAILABLE = None


CASE_WITH_UPLOADS = {
    "company": "W0 用例有限公司",
    "business_type": "物流管理",
    "has_existing_system": True,
    "questionnaire": {"segregation_of_duties": "否", "supplier_qualification": "有准入评审"},
    # 关键：带上上传材料——修复前正是这条路径绕过 use_llm 开关偷偷调用 LLM
    "uploaded_files": {"内控手册.txt": "采购与付款流程：由采购部单独完成，无第二人复核。"},
    "uploaded_interviews": [{"question": "付款审批是否双签？", "answer": "没有双签，采购经理一人审批。"}],
}


class TestW0R1DeterministicMode(unittest.TestCase):
    """R1：确定性模式下，即便上传了材料也不得发生任何 LLM 调用。"""

    def test_no_llm_call_with_uploads(self):
        trip = _LLMTripwire().install()
        try:
            out = run_specialist_graph(CASE_WITH_UPLOADS, hitl=False, use_llm=False)
        finally:
            trip.uninstall()
        self.assertEqual(trip.calls, 0, "确定性模式下发生了 LLM 调用")
        self.assertFalse(out["summary"]["use_llm"])

    def test_evidence_skipped_is_reported(self):
        trip = _LLMTripwire().install()
        try:
            out = run_specialist_graph(CASE_WITH_UPLOADS, hitl=False, use_llm=False)
        finally:
            trip.uninstall()
        skipped = out["summary"].get("evidence_skipped") or []
        self.assertTrue(skipped, "跳过证据分析时应在产出中显式告知，而不是静默忽略")
        self.assertTrue(any("use_llm=False" in s for s in skipped))

    def test_findings_still_deterministic(self):
        """上传材料前后，确定性 findings 必须一致（可复现）。"""
        base = dict(CASE_WITH_UPLOADS)
        base_nofiles = {k: v for k, v in base.items()
                        if k not in ("uploaded_files", "uploaded_interviews")}
        trip = _LLMTripwire().install()
        try:
            a = run_specialist_graph(base, hitl=False, use_llm=False)
            b = run_specialist_graph(base_nofiles, hitl=False, use_llm=False)
        finally:
            trip.uninstall()
        self.assertEqual(a["summary"]["findings"], b["summary"]["findings"])


class TestW0R2HitlPersistence(unittest.TestCase):
    """R2：中断可持久化，重建图（模拟进程重启）后仍能继续。"""

    def test_start_then_resume_to_completion(self):
        run = start_specialist_run(CASE_WITH_UPLOADS, use_llm=False)
        self.assertEqual(run["status"], "interrupted")
        self.assertTrue(run["interrupts"], "未取到待人工确认的中断载荷")

        seen = 0
        # 每次 resume 都重新 create_specialist_workflow，等价于进程重启后恢复
        while run["status"] == "interrupted":
            seen += 1
            run = resume_specialist_run(run["thread_id"], decision="approved")
            self.assertLess(seen, 10, "恢复循环未收敛")

        self.assertEqual(run["status"], "completed")
        self.assertIn("report", run["result"]["docs"])
        self.assertGreaterEqual(seen, 3, "三处 HITL 确认点应全部触发")

    def test_resume_unknown_thread_raises(self):
        with self.assertRaises(KeyError):
            resume_specialist_run("sp-nonexistent", decision="approved")


class TestW0R2HitlWebApi(unittest.TestCase):
    """R2 产品侧：三处确认在工作台接口上真实可达（原先 Web 固定 hitl=False）。"""

    @classmethod
    def setUpClass(cls):
        from src.specialist_web import app as flask_app
        cls.client = flask_app.test_client()

    def test_start_resume_via_http(self):
        r = self.client.post("/api/check/hitl", data={
            "company": "HITL 接口用例", "business_type": "物流管理",
            "has_existing_system": "on", "segregation_of_duties": "否",
        })
        self.assertEqual(r.status_code, 200)
        j = r.get_json()
        self.assertEqual(j["status"], "interrupted")

        rounds = 0
        while j.get("status") == "interrupted":
            rounds += 1
            r = self.client.post("/api/check/hitl/resume",
                                 json={"thread_id": j["thread_id"], "decision": {"action": "approved"}})
            j = r.get_json()
            self.assertLess(rounds, 10)
        self.assertEqual(j["status"], "completed")
        self.assertIn("report", j["result"]["docs"])

    def test_pending_endpoint(self):
        r = self.client.get("/api/check/hitl/pending")
        self.assertEqual(r.status_code, 200)
        self.assertIn("pending", r.get_json())


class TestW0R3PolicyFreshness(unittest.TestCase):
    """新鲜度告警的判据是『距最后核对日 > POLICY_STALE_DAYS』。

    原测试直接断言「不出现未人工核对」，用的是墙钟——写于 2026-10-13，
    到 2026-12-14 就必然失败。这里改成注入核对日期，测逻辑而不是测今天几号。
    """

    def _with_reviewed(self, reviewed: str):
        import src.policy_radar as pr

        old = pr.LAST_REVIEWED
        pr.LAST_REVIEWED = reviewed
        try:
            return pr.freshness_notice()
        finally:
            pr.LAST_REVIEWED = old

    def test_fresh_policy_has_no_stale_warning(self):
        notice = self._with_reviewed(date.today().isoformat())
        self.assertNotIn("未人工核对", notice)

    def test_stale_policy_warns(self):
        from datetime import timedelta

        reviewed = (date.today() - timedelta(days=100)).isoformat()
        notice = self._with_reviewed(reviewed)
        self.assertIn("未人工核对", notice)
        self.assertIn(reviewed, notice)

    def test_alerts_carry_verification_flag(self):
        alerts = match_policy_alerts({"industry": "跨境",
                                      "platforms": ["Temu"], "markets": ["美国", "欧盟"]})
        self.assertTrue(alerts)
        for a in alerts:
            self.assertIn("verified", a)


class TestW0R4DeadCode(unittest.TestCase):
    def test_main_entry_removed(self):
        self.assertFalse(os.path.exists(os.path.join(_AGENT_ROOT, "src", "main.py")))

    def test_legacy_utils_moved_out(self):
        for name in ("formatters.py", "llm.py", "export.py"):
            self.assertFalse(os.path.exists(os.path.join(_AGENT_ROOT, "src", "utils", name)))


class TestW0R5NoHardcodedDate(unittest.TestCase):
    def test_as_of_is_today(self):
        self.assertEqual(_as_of({}).date(), date.today())


if __name__ == "__main__":
    unittest.main(verbosity=2)
