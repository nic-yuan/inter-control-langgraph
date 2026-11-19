"""W10：量化看板 —— 把 W2 建好却一直没被调用的量化模块接上真实结果。

不变式：
  I1 健全度分与风险指数方向相反，且都在 0-100
  I2 公式必须公开（不公开公式的量化分等于用数字包装判断）
  I3 数据不足的维度不参与评分，不得用默认值凑数
  I4 覆盖率不足 40% 时不出健全度分
  I5 重大缺陷的处置建议一律标须人工审批
"""

from __future__ import annotations

import unittest

from src.graph.specialist_workflow import run_specialist_graph
from src.metrics.dashboard import build_dashboard, render_dashboard_markdown

BASE = {"company": "测试公司", "business_type": "通用", "check_domains": ["core_controls"]}


def _run(**q):
    return run_specialist_graph({**BASE, "questionnaire": dict(q)})


class TestDashboard(unittest.TestCase):
    def test_01_两个分数方向相反且落在0到100(self):
        r = _run(segregation_of_duties="否", vat_registration="未注册",
                 ip_screening="否", data_security_control="否",
                 refund_second_check="否", it_access_review="无",
                 # W5-B 拆题后 core_controls 的检查点分母变大（12 题拆为 18 个原子题），
                 # 原 6 项作答覆盖率 33% 低于看板 40% 出分门槛；补答 2 项以覆盖同一不变式。
                 platform_sla_monitor="否", fraud_whistleblower="无")
        d = r.get("dashboard") or {}
        hs, rs = d.get("health_score"), d.get("risk_score")
        self.assertIsNotNone(hs)
        self.assertIsNotNone(rs)
        for v in (hs, rs):
            self.assertGreaterEqual(v, 0.0)
            self.assertLessEqual(v, 100.0)
        # 缺陷多 → 健全度低、风险高；此处至少要求二者不同时向好
        self.assertFalse(hs >= 90 and rs <= 10, "健全度与风险指数方向矛盾")

    def test_02_公式与口径必须公开(self):
        r = _run(segregation_of_duties="否")
        md = r["docs"].get("dashboard") or ""
        self.assertTrue(md, "看板文档不得为空")
        self.assertIn("计算口径", md)
        self.assertIn("范围内检查点数", md)

    def test_03_趋势维度数据不足不参与评分(self):
        d = build_dashboard(_run(segregation_of_duties="否"))
        dims = d["health"]["dimension_scores"]
        self.assertIsNone(dims["趋势"]["score"], "趋势需历史数据，不得用默认值凑数")
        self.assertFalse(dims["趋势"]["data_sufficient"])
        self.assertIn("趋势", (d["health"].get("completeness") or {}).get(
            "insufficient_dimensions") or [])

    def test_04_覆盖率不足40不出分(self):
        d = build_dashboard({"defect_table": [{"severity": "重大缺陷"}],
                             "check_coverage": {"plugin_stats": {"domains": []}},
                             "input_sufficiency": {"coverage_rate": 0.2},
                             "questionnaire_coverage": {"known_key_count": 0}})
        md = render_dashboard_markdown(d)
        self.assertIn("无法评定", md)
        self.assertNotIn("| 内控健全度分 | 4", md)

    def test_05_重大缺陷处置须人工审批(self):
        r = _run(vat_registration="未注册", ip_screening="否",
                 segregation_of_duties="否", data_security_control="否",
                 refund_second_check="否")
        d = build_dashboard(r)
        self.assertTrue(d["dispositions"], "存在重大缺陷时应给出处置建议")
        for x in d["dispositions"]:
            self.assertTrue(x.get("requires_human_review"),
                            "重大缺陷处置涉及问责/上报，必须标须人工审批")
        md = render_dashboard_markdown(d)
        self.assertIn("须人工审批", md)

    def test_06_无缺陷时不虚构处置建议(self):
        r = run_specialist_graph({**BASE, "questionnaire": {}})
        d = build_dashboard(r)
        self.assertEqual(d["dispositions"], [])

    def test_07_专项检查按范围内检查点计算(self):
        from src import plugins as _plugins
        # 全量检查须显式声明全部域：留空会按作答反推范围（W13），拿不到全量分母
        full = run_specialist_graph({**BASE,
                                     "check_domains": list(_plugins.domain_ids()),
                                     "questionnaire": {"segregation_of_duties": "否"}})
        scoped = run_specialist_graph({**BASE, "check_domains": ["core_controls"],
                                       "questionnaire": {"segregation_of_duties": "否"}})
        df, ds = build_dashboard(full), build_dashboard(scoped)
        scoped_n = ds["scope_checkpoints"]
        # W5-B 拆题后 core_controls 的检查点数以插件注册表为准（原硬编码 12 已随
        # 原子子题增加；此处只验"专项范围小于全量"，不锁死具体题数）。
        self.assertEqual(
            scoped_n, len(_plugins.known_question_keys(["core_controls"])),
            "core_controls 域的检查点数应与该域已知问卷键数一致")
        self.assertGreater(df["scope_checkpoints"], scoped_n,
                           "全量检查的检查点数应多于单域专项")

    def test_07b_未声明域时按作答反推范围(self):
        """留空即全量会导致覆盖率被稀释到永远无法下结论 —— 改为按作答反推。"""
        r = run_specialist_graph({**BASE, "check_domains": [],
                                  "questionnaire": {"seal_management": "无",
                                                    "contract_legal_review": "否"}})
        self.assertEqual(r["domain_source"], "inferred")
        self.assertEqual(r["check_domains"], ["contract"])
        self.assertIn("由本次实际作答反推", r["scope_note"])
        # 声明了域的一律以声明为准
        r2 = run_specialist_graph({**BASE, "check_domains": ["guarantee"],
                                   "questionnaire": {"seal_management": "无"}})
        self.assertEqual(r2["domain_source"], "declared")
        self.assertEqual(r2["check_domains"], ["guarantee"])

    def test_08_看板进报告且章节编号连续(self):
        r = _run(segregation_of_duties="否", vat_registration="未注册",
                 ip_screening="否", data_security_control="否",
                 refund_second_check="否")
        md = r["docs"]["report"]
        heads = [l for l in md.splitlines() if l.startswith("## ") and "、" in l]
        nums = [l.split("、")[0].replace("## ", "").strip() for l in heads]
        self.assertEqual(nums, ["一", "二", "三", "四", "五", "六"],
                         f"章节编号必须连续，实际 {nums}")
        self.assertIn("内控量化看板", md)


    def test_09_零输入不得出分(self):
        """零输入 → 健全度 100 分/低风险 = 用数字包装"没查"。

        撤分必须在 build_dashboard 里完成，而不是只写在渲染函数里：
        此前 Web 摘要直接消费 build_dashboard，拿到的是 100 分。
        """
        from src.metrics.dashboard import build_dashboard, render_dashboard_markdown
        d = build_dashboard(_run())
        self.assertTrue(d.get("score_suppressed"), "覆盖率不足必须撤分")
        self.assertIsNone((d["health"] or {}).get("overall_score"),
                          "零输入不得给健全度分")
        self.assertIsNone(((d["risk"] or {}).get("composite_index") or {}).get("value"),
                          "零输入不得给风险指数")
        md = render_dashboard_markdown(d)
        self.assertIn("无法评定", md)
        self.assertNotIn("| 内控健全度分 | 100", md)

    def test_10_撤分后所有消费方一致(self):
        """Web 摘要与看板必须看到同一个撤分结果。"""
        from src.specialist_web import app as flask_app
        client = flask_app.test_client()
        resp = client.post("/api/check", data={"company": "零输入主体"})
        s = resp.get_json()["summary"]
        self.assertEqual(s["effectiveness"], "无法评定")
        self.assertIsNone(s["health_score"])
        self.assertIsNone(s["risk_index"])
        # 有充分输入时才出分
        resp2 = client.post("/api/check", data={
            "company": "充分输入主体", "check_domains": ["contract"],
            "q_contract_sign_authority": "否", "q_seal_management": "无",
            "q_contract_legal_review": "否", "q_contract_register": "无"})
        s2 = resp2.get_json()["summary"]
        self.assertIsNotNone(s2["health_score"], "覆盖充分时应出分")
        self.assertIsNotNone(s2["risk_index"])


if __name__ == "__main__":
    unittest.main()
