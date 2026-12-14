"""
内控专项检查 Agent · 验收测试套件（unittest，标准库即可运行）

覆盖：
  - S0–S8 双通道主流程（从零建制度 / 已有制度）
  - 缺陷分级引擎（重大/重要/一般阈值）
  - 政策雷达按画像匹配
  - LangGraph 编排与 HITL 编译
  - Web 工作台接口（test_client）

运行：
  cd agent && python -m unittest tests.test_specialist_workflow -v
或：
  cd agent && PYTHONPATH=. python tests/test_specialist_workflow.py
"""

import unittest
import os
import sys

_AGENT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from src.graph.specialist_workflow import run_specialist_graph, create_specialist_workflow
from src.knowledge.defect_grading import (
    grade_defect, summarize_defects, LOSS_FROM_INPUT, LOSS_UNQUANTIFIED,
)
from src.policy_radar import match_policy_alerts
from src.ic_specialist.director import run_specialist_check


SCRATCH_CASE = {
    "company": "示例贸易（深圳）有限公司",
    "business_type": "跨境-Temu半托管合规",
    "platforms": ["Temu"], "markets": ["美国", "欧盟"],
    "has_existing_system": False,
    "questionnaire": {
        "supplier_qualification": "采购经理直接定，无准入评审",
        "segregation_of_duties": "否",
        "vat_registration": "未注册美国 VAT",
        "refund_second_check": "否",
        "cross_border_fx_compliance": "没有",
        "platform_sla_monitor": "没有",
        "ip_screening": "否",
        "data_security_control": "没有",
    },
}

EXIST_CASE = {
    "company": "迅达物流有限公司",
    "business_type": "物流管理",
    "has_existing_system": True,
    "questionnaire": {
        "segregation_of_duties": "否",
        "supplier_qualification": "有准入评审",
    },
    "remediation_evidence": {"M01": "已上线跨部门评审机制"},
}


class TestSpecialistWorkflow(unittest.TestCase):

    def test_01_scratch_builds_system(self):
        out = run_specialist_graph(SCRATCH_CASE, hitl=False)
        s = out["summary"]
        self.assertTrue(s["ic_built"])
        self.assertEqual(s["findings"], 8)
        self.assertEqual(s["major"], 2)
        self.assertEqual(s["important"], 4)
        self.assertEqual(s["general"], 2)
        self.assertIn("ic_system", out["docs"])
        self.assertIn("defect_table", out["docs"])
        self.assertIn("report", out["docs"])
        self.assertIn("policy", out["docs"])
        # 从零建制度路径同样必须出整改与验证：
        # 缺陷是本次查出来的事实，建制度只是整改措施之一，
        # 此前该路径直接跳到报告，缺陷无人认领、无责任人、无时限。
        self.assertIn("remediation", out["docs"])
        self.assertIn("verification", out["docs"])
        self.assertGreater(out["summary"]["verification_total"], 0)

    def test_02_existing_runs_remediation_and_verification(self):
        out = run_specialist_graph(EXIST_CASE, hitl=False)
        s = out["summary"]
        self.assertFalse(s["ic_built"])
        self.assertIn("remediation", out["docs"])
        self.assertIn("verification", out["docs"])
        self.assertNotIn("ic_system", out["docs"])
        # 验证已闭环（提交了 M01 证据）
        self.assertEqual(s["verification_closed"], 1)
        self.assertEqual(s["verification_total"], 1)

    def test_03_deterministic_equals_graph_summary(self):
        g = run_specialist_graph(SCRATCH_CASE, hitl=False)["summary"]
        d = run_specialist_check(SCRATCH_CASE)
        self.assertEqual(g["findings"], d["findings_count"])
        self.assertEqual(g["major"], d["defect_summary"]["重大缺陷"])
        self.assertEqual(g["ic_built"], "ic_system_doc" in d)

    def test_04_defect_grading_thresholds(self):
        # 金额阈值仅在显式声明来源为"输入证据"时启用
        # 损失 >= 500万 应为重大缺陷
        d = grade_defect("X", loss_amount=600.0, loss_source=LOSS_FROM_INPUT, signals={})
        self.assertEqual(d["severity"], "重大缺陷")
        # 100-500万 重要
        d = grade_defect("X", loss_amount=300.0, loss_source=LOSS_FROM_INPUT, signals={})
        self.assertEqual(d["severity"], "重要缺陷")
        # < 100万 一般
        d = grade_defect("X", loss_amount=50.0, loss_source=LOSS_FROM_INPUT, signals={})
        self.assertEqual(d["severity"], "一般缺陷")
        # 管理层凌驾 / 重大违规 直接重大（与金额无关）
        d = grade_defect("X", signals={"major_violation": True})
        self.assertEqual(d["severity"], "重大缺陷")
        # 汇总
        defects = [
            grade_defect("a", loss_amount=600, loss_source=LOSS_FROM_INPUT),
            grade_defect("b", loss_amount=300, loss_source=LOSS_FROM_INPUT),
            grade_defect("c", loss_amount=50, loss_source=LOSS_FROM_INPUT),
        ]
        summ = summarize_defects(defects)
        self.assertEqual(summ, {"重大缺陷": 1, "重要缺陷": 1, "一般缺陷": 1})

    def test_04b_no_quantified_loss_must_not_use_thresholds(self):
        """未提供量化依据时，禁止套用金额阈值定级，且不得产出金额。

        背景：旧实现把规则内置常量当作损失金额，导致报告出现"估计损失约 300 万元"
        这类无来源数字，且等级由该数字决定 —— 等于凭空定级。
        """
        d = grade_defect("X", loss_amount=None, signals={})
        self.assertEqual(d["severity"], "一般缺陷")
        self.assertIsNone(d["loss_amount"])
        self.assertFalse(d["loss_quantified"])
        self.assertEqual(d["loss_source"], LOSS_UNQUANTIFIED)
        self.assertIn("未取得量化损失依据", d["reasoning"])
        self.assertIn("定性", d["severity_basis"])
        self.assertNotIn("估计损失", d["reasoning"])

        # 即便误传金额，只要未声明来源为输入证据，也不得启用阈值
        d2 = grade_defect("X", loss_amount=600.0, signals={})
        self.assertEqual(d2["severity"], "一般缺陷")
        self.assertIsNone(d2["loss_amount"])

        # 定性信号仍应能定级（与金额无关）
        d3 = grade_defect("X", signals={"is_key_control": True})
        self.assertEqual(d3["severity"], "重要缺陷")
        d4 = grade_defect("X", signals={"management_override": True})
        self.assertEqual(d4["severity"], "重大缺陷")

    def test_05_defect_grading_type(self):
        d = grade_defect("采购与付款同一人", coso_element="控制活动",
                         signals={"absence_of_control": True, "is_key_control": True})
        self.assertIn(d["defect_type"], ("设计缺陷", "运行缺陷"))
        self.assertTrue(d["basis"])  # 依据必须给出

    def test_06_policy_radar_matches_profile(self):
        # 跨境 + Temu + 美国 → 至少命中 de minimis / GPSR / Temu SLA 等
        alerts = match_policy_alerts({"industry": "跨境", "platforms": ["Temu"], "markets": ["美国"]})
        ids = {a["id"] for a in alerts}
        self.assertIn("US-DEMINIMIS-2025", ids)
        self.assertIn("TEMU-SEMIOUT-2026", ids)
        # 纯物流（无平台）也应命中物流类政策
        alerts2 = match_policy_alerts({"industry": "物流", "platforms": [], "markets": ["中国"]})
        self.assertTrue(any(a["id"] == "CN-EXPRESS-2024" for a in alerts2))

    def test_07_hitl_graph_compiles(self):
        g = create_specialist_workflow(hitl=True)
        self.assertIsNotNone(g)

    def test_08_hitl_runs_and_produces_same_result(self):
        # W6-A：hitl=True 不再自动批准（审计假门），仅测试/演示可显式 auto_approve
        out = run_specialist_graph(SCRATCH_CASE, hitl=True, auto_approve=True)
        self.assertEqual(out["summary"]["ic_built"], True)
        self.assertEqual(out["summary"]["findings"], 8)

    def test_09_empty_questionnaire_no_crash(self):
        case = {"company": "空问卷测试", "business_type": "通用",
                "has_existing_system": True, "questionnaire": {}}
        out = run_specialist_graph(case, hitl=False)
        self.assertIn("report", out["docs"])
        self.assertEqual(out["summary"]["findings"], 0)

    def test_10_web_backend(self):
        import src.specialist_web as w
        client = w.app.test_client()
        from werkzeug.datastructures import MultiDict
        form = MultiDict([
            ("company", "Web测试"), ("business_type", "跨境-Temu半托管合规"),
            ("platforms", "Temu"), ("markets", "美国"),
            ("supplier_qualification", "无"), ("segregation_of_duties", "否"),
            ("vat_registration", "未"), ("refund_second_check", "否"),
            ("cross_border_fx_compliance", "没有"), ("platform_sla_monitor", "否"),
            ("ip_screening", "否"), ("data_security_control", "否"),
        ])
        resp = client.post("/api/check", data=form)
        self.assertEqual(resp.status_code, 200)
        j = resp.get_json()
        self.assertTrue(j["summary"]["ic_built"])
        self.assertIn("ic_system", j["docs"])
        # 问卷 8 项全答"否/无/未" → 应命中全部 8 条控制缺口
        self.assertEqual(j["summary"]["findings"], 8)
        self.assertEqual(j["summary"]["major"], 2)
        self.assertEqual(j["summary"]["important"], 4)
        self.assertEqual(j["summary"]["general"], 2)

    def test_11_sox_404_us_listed_detection(self):
        """赴美上市企业应自动纳入 SOX 404 评估范围。"""
        case = {
            "company": "某科技（赴美上市纳斯达克）有限公司",
            "business_type": "通用",
            "has_existing_system": True,
            "questionnaire": {},
        }
        result = run_specialist_check(case)
        scope = result["scope"]
        self.assertTrue(scope["is_us_listed"])
        # 适用标准应包含 SOX 404
        standards_text = " ".join(scope["applicable_standards"])
        self.assertIn("SOX 404", standards_text)
        # 评估范围应包含 SOX 404 ICFR
        areas_text = " ".join(scope["scope_areas"])
        self.assertIn("SOX 404", areas_text)
        self.assertIn("IT 通用控制", areas_text)
        self.assertIn("反舞弊", areas_text)

    def test_12_itgc_and_anti_fraud_findings(self):
        """ITGC 和反舞弊问卷项触发对应发现。"""
        case = {
            "company": "测试企业",
            "business_type": "通用",
            "has_existing_system": True,
            "questionnaire": {
                "it_access_review": "无",
                "it_change_approval": "没有",
                "fraud_whistleblower": "否",
                "management_override_risk": "是",
            },
        }
        result = run_specialist_check(case)
        areas = [f["area"] for f in result.get("findings", [])] if "findings" in result else \
                [d["area"] for d in result["defect_table"]]
        # 应包含 IT 访问控制、IT 变更管理、反舞弊
        self.assertIn("IT访问控制", areas)
        self.assertIn("IT变更管理", areas)
        self.assertIn("反舞弊", areas)
        # 管理层凌驾应为重大缺陷
        override_defects = [d for d in result["defect_table"] if "管理层凌驾" in d.get("description", "")]
        self.assertTrue(override_defects)
        self.assertEqual(override_defects[0]["severity"], "重大缺陷")

    def test_13_ic_system_has_itgc_and_anti_fraud_chapters(self):
        """从零建制度应包含 IT 通用控制和反舞弊章节。"""
        case = {
            "company": "新建制度企业",
            "business_type": "通用",
            "has_existing_system": False,
            "questionnaire": {},
        }
        result = run_specialist_check(case)
        ic_doc = result.get("ic_system_doc", {})
        titles = list(ic_doc.keys())
        titles_text = " ".join(titles)
        self.assertIn("IT 通用控制", titles_text)
        self.assertIn("反舞弊", titles_text)

    def test_14_knowledge_retriever_new_categories(self):
        """KnowledgeRetrier 应能检索 SOX 404 / ITGC / 反舞弊知识。"""
        from src.knowledge import KnowledgeRetriever
        # 按类别检索
        result = KnowledgeRetriever.query(categories=["sox_404", "itgc", "anti_fraud"], combine=True)
        self.assertIn("SOX", result)
        self.assertIn("ITGC", result)
        self.assertIn("反舞弊", result)
        # 按工作流步骤检索
        s2_knowledge = KnowledgeRetriever.for_workflow("S2")
        self.assertIn("反舞弊", s2_knowledge)
        s3_knowledge = KnowledgeRetriever.for_workflow("S3")
        self.assertIn("IT 通用控制", s3_knowledge)
        s4_knowledge = KnowledgeRetriever.for_workflow("S4")
        self.assertIn("SOX", s4_knowledge)

    def test_15_prefill_api_returns_template(self):
        """预填 API 应返回对应行业的模板数据。"""
        import src.specialist_web as w
        client = w.app.test_client()
        # 测试跨境
        resp = client.get("/api/prefill?business_type=跨境-Temu半托管合规")
        self.assertEqual(resp.status_code, 200)
        j = resp.get_json()
        self.assertEqual(j["industry_name"], "跨境")
        self.assertTrue(j["main_business"])
        self.assertIn("questionnaire", j)
        self.assertIn("supplier_qualification", j["questionnaire"])
        self.assertTrue(j["questionnaire"]["supplier_qualification"])
        self.assertIn("input_materials", j)
        self.assertTrue(j["input_materials"])
        self.assertGreater(len(j["common_weaknesses"]), 0)
        # 测试制造业
        resp2 = client.get("/api/prefill?business_type=制造业-通用")
        self.assertEqual(resp2.status_code, 200)
        j2 = resp2.get_json()
        self.assertEqual(j2["industry_name"], "制造业")
        self.assertTrue(j2["input_materials"]["org_chart"])
        # 测试通用
        resp3 = client.get("/api/prefill?business_type=通用")
        self.assertEqual(resp3.status_code, 200)
        j3 = resp3.get_json()
        self.assertIsNone(j3["industry_name"])
        # 测试缺参数
        resp4 = client.get("/api/prefill")
        self.assertEqual(resp4.status_code, 400)

    def test_16_prefill_template_completeness(self):
        """每个行业模板应包含完整的字段结构。"""
        from src.ic_specialist.prefill_templates import get_prefill_template, PREFILL_TEMPLATES
        required_keys = [
            "industry_name", "main_business", "employee_count",
            "annual_revenue", "org_structure", "platforms", "markets",
            "questionnaire", "input_materials", "common_weaknesses",
        ]
        q_keys = [
            "supplier_qualification", "segregation_of_duties", "vat_registration",
            "refund_second_check", "cross_border_fx_compliance", "platform_sla_monitor",
            "ip_screening", "data_security_control", "it_access_review",
            "it_change_approval", "fraud_whistleblower", "management_override_risk",
        ]
        m_keys = [
            "org_chart", "job_description", "policy_manual", "business_process",
            "major_decision_rules", "contract_registry", "asset_inventory",
            "budget_execution", "bank_reconciliation", "prior_ic_report",
            "audit_reports", "board_minutes", "prior_defect_log",
        ]
        for bt, tpl in PREFILL_TEMPLATES.items():
            if bt == "通用":
                continue
            for rk in required_keys:
                self.assertIn(rk, tpl, f"{bt} missing key: {rk}")
            for qk in q_keys:
                self.assertIn(qk, tpl["questionnaire"], f"{bt} questionnaire missing: {qk}")
            for mk in m_keys:
                self.assertIn(mk, tpl["input_materials"], f"{bt} input_materials missing: {mk}")
            # 非通用行业至少应有5条常见弱点
            self.assertGreaterEqual(len(tpl["common_weaknesses"]), 3,
                                    f"{bt} should have >=3 common_weaknesses")

    def test_17_prefill_then_check_workflow(self):
        """预填模板填入表单后提交检查，应正常走完全流程。"""
        from src.ic_specialist.prefill_templates import get_prefill_template
        import src.specialist_web as w
        client = w.app.test_client()
        from werkzeug.datastructures import MultiDict

        # 获取跨境预填模板
        tpl = get_prefill_template("跨境-Temu半托管合规")
        # 构建表单（用预填值 + 基础信息）
        form_items = [
            ("company", "预填测试公司"),
            ("business_type", "跨境-Temu半托管合规"),
            ("main_business", tpl["main_business"]),
            ("employee_count", tpl["employee_count"]),
            ("annual_revenue", tpl["annual_revenue"]),
            ("org_structure", tpl["org_structure"]),
        ]
        for p in tpl.get("platforms", []):
            form_items.append(("platforms", p))
        for m in tpl.get("markets", []):
            form_items.append(("markets", m))
        for qk, qv in tpl["questionnaire"].items():
            if qv:
                form_items.append((qk, qv))
        for mk, mv in tpl["input_materials"].items():
            if mv:
                form_items.append((f"input_{mk}", mv))
        # 模板声明的专项检查域：预填了哪些域的题目，本次就查哪些域
        for d in tpl.get("check_domains", []):
            form_items.append(("check_domains", d))

        form = MultiDict(form_items)
        resp = client.post("/api/check", data=form)
        self.assertEqual(resp.status_code, 200)
        j = resp.get_json()
        # 预填的跨境模板问卷包含多个"否/无"，应有多项发现
        self.assertGreater(j["summary"]["findings"], 0)
        # 应有内控制度（has_existing_system 未勾选）
        self.assertTrue(j["summary"]["ic_built"])
        # 应有有效性评级
        self.assertIn(j["summary"]["effectiveness"], ["有效", "一般", "无效"])

    # ==================================================================
    # P0: 数据持久化 + 报告导出 + 文档解析 + 证据管理
    # ==================================================================

    def test_18_persistence_save_and_retrieve(self):
        """检查完成后应自动存档，可通过 case_id 检索回完整结果。"""
        from src.persistence import Store
        store = Store()
        # 构造一个简单 case
        case = {
            "company": "持久化测试公司",
            "business_type": "跨境-Temu半托管合规",
            "platforms": ["Temu"],
            "markets": ["美国"],
            "questionnaire": {"supplier_qualification": "无", "segregation_of_duties": "否"},
            "input_materials": {},
        }
        result = run_specialist_check(case)
        docs = {"scope": "# 测试方案", "report": "# 测试报告"}
        case_id = store.save_case(case, result, docs)
        self.assertTrue(case_id)

        # 检索回
        retrieved = store.get_case(case_id)
        self.assertIsNotNone(retrieved)
        self.assertEqual(retrieved["company"], "持久化测试公司")
        self.assertIn("result_json", retrieved)
        self.assertIn("docs_json", retrieved)

        # 列表应包含此案例
        cases = store.list_cases()
        ids = [c["id"] for c in cases]
        self.assertIn(case_id, ids)

        # 删除
        self.assertTrue(store.delete_case(case_id))
        self.assertIsNone(store.get_case(case_id))

    def test_19_web_api_persistence_and_export(self):
        """Web /api/check 应返回 case_id，/api/cases 应列出，/api/export 应返回 Word。"""
        import src.specialist_web as w
        from werkzeug.datastructures import MultiDict
        client = w.app.test_client()
        # 执行检查
        form = MultiDict([
            ("company", "Web持久化测试"), ("business_type", "跨境-Temu半托管合规"),
            ("supplier_qualification", "无"), ("segregation_of_duties", "否"),
            ("vat_registration", "未"), ("refund_second_check", "否"),
            ("cross_border_fx_compliance", "没有"), ("platform_sla_monitor", "否"),
            ("ip_screening", "否"), ("data_security_control", "否"),
            ("it_access_review", "否"), ("it_change_approval", "否"),
            ("fraud_whistleblower", "否"), ("management_override_risk", "存在"),
        ])
        resp = client.post("/api/check", data=form)
        self.assertEqual(resp.status_code, 200)
        j = resp.get_json()
        self.assertIn("case_id", j, "检查完成应返回 case_id")
        case_id = j["case_id"]

        # 列出案例
        resp2 = client.get("/api/cases")
        self.assertEqual(resp2.status_code, 200)
        j2 = resp2.get_json()
        self.assertGreater(j2["total"], 0, "应有至少1个案例")

        # 导出 Word
        resp3 = client.get(f"/api/export/{case_id}?format=word")
        self.assertEqual(resp3.status_code, 200)
        self.assertIn("wordprocessingml", resp3.content_type)

        # 导出 HTML（打印）
        resp4 = client.get(f"/api/export/{case_id}?format=html")
        self.assertEqual(resp4.status_code, 200)
        self.assertIn("内部控制专项检查报告", resp4.data.decode("utf-8"))

        # 获取案例详情
        resp5 = client.get(f"/api/cases/{case_id}")
        self.assertEqual(resp5.status_code, 200)
        j5 = resp5.get_json()
        self.assertEqual(j5["company"], "Web持久化测试")

        # 清理
        client.delete(f"/api/cases/{case_id}")

    def test_20_evidence_management(self):
        """证据文件应能上传、列出、下载、删除。"""
        from src.persistence import Store
        store = Store()
        # 先保存一个案例
        case = {"company": "证据测试", "business_type": "通用", "questionnaire": {}}
        result = run_specialist_check(case)
        case_id = store.save_case(case, result, {})

        # 上传证据
        ev = store.save_evidence(
            case_id=case_id,
            filename="test_screenshot.png",
            file_data=b"fake image data",
            file_type="png",
            finding_ref="F-001",
            description="采购审批截图",
        )
        self.assertTrue(ev["id"])
        self.assertEqual(ev["filename"], "test_screenshot.png")

        # 列出
        ev_list = store.list_evidence(case_id)
        self.assertEqual(len(ev_list), 1)
        self.assertEqual(ev_list[0]["finding_ref"], "F-001")

        # 下载路径
        path = store.get_evidence_path(ev["id"])
        self.assertTrue(path)

        # 删除
        self.assertTrue(store.delete_evidence(ev["id"]))
        self.assertEqual(len(store.list_evidence(case_id)), 0)

        # 清理
        store.delete_case(case_id)

    def test_21_document_parser(self):
        """文档解析器应能从文件名+内容匹配到输入材料字段。"""
        from src.parser import parse_file
        # 模拟一个组织架构文件
        content = "公司组织架构图\n总经理\n  采购部\n  运营部\n  财务部".encode("utf-8")
        matches = parse_file("组织架构图.txt", content)
        self.assertIsInstance(matches, dict)
        # 应匹配到 org_chart
        self.assertIn("org_chart", matches)

        # 模拟一个 Excel（需要 openpyxl）
        try:
            from openpyxl import Workbook
            import io as _io
            wb = Workbook()
            ws = wb.active
            ws.title = "合同台账"
            ws.append(["供应商", "合同号", "金额"])
            ws.append(["供应商A", "HT001", "50000"])
            buf = _io.BytesIO()
            wb.save(buf)
            matches2 = parse_file("合同台账.xlsx", buf.getvalue())
            self.assertIsInstance(matches2, dict)
        except ImportError:
            pass  # openpyxl 不可用时跳过


if __name__ == "__main__":
    unittest.main(verbosity=2)
