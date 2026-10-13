"""
LLM 增强端到端测试

使用真实测试数据（访谈记录 + 制度文件 + 组织架构）跑完整流程：
1. LLM 文档分析：从制度文件和组织架构中提取控制证据/缺口
2. LLM 访谈分析：从访谈记录中提取控制发现
3. 综合证据 → 合并确定性引擎规则 → S0-S8 全流程
4. 验证产出物完整性和专业性
"""

import os, sys, unittest

# 确保 agent/ 在 path
_agent_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _agent_root not in sys.path:
    sys.path.insert(0, _agent_root)

# W0 补充：本套件需要真实 LLM API key，属"手动画像验证"，不进 CI 门槛。
# 未配置 key 时整体跳过，避免无 API key 环境出现伪失败。
_HAS_LLM_KEY = bool(os.environ.get("MEOO_PROJECT_API_KEY") or os.environ.get("DEEPSEEK_API_KEY"))
if not _HAS_LLM_KEY:
    raise unittest.SkipTest("未配置 MEOO_PROJECT_API_KEY / DEEPSEEK_API_KEY，跳过 LLM 端到端套件")

_TEST_DATA = os.path.join(os.path.dirname(__file__), "test_data")


def _read_file(name):
    path = os.path.join(_TEST_DATA, name)
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def _build_case(existing_system: bool = False):
    return {
        "company": "星海跨境贸易（深圳）有限公司",
        "business_type": "跨境-Temu半托管合规",
        "platforms": ["Temu", "Amazon"],
        "markets": ["美国", "欧洲"],
        "has_existing_system": existing_system,
        "employee_count": "80人",
        "annual_revenue": "约3000万元",
        "main_business": "通过 Temu/Amazon 向欧美销售家居用品",
        "org_structure": "采购部、运营部、财务部、仓储部，共4个部门",
        "questionnaire": {},
        "uploaded_files": {
            "existing_policy.txt": _read_file("existing_policy.txt"),
            "org_structure.txt": _read_file("org_structure.txt"),
        },
        "uploaded_interviews": [
            {
                "question": "公司是否有书面的内控制度或员工手册？",
                "answer": "没有正式的内控手册。有一些零散的口头规定，各部门基本按习惯做事。",
                "respondent": "陈建国（总经理）",
            },
            {
                "question": "关键岗位的职责是否有明确分离？",
                "answer": "财务部只有李芳一个人，她既管记账也管出纳。采购这边，王强从选供应商到下单都是他负责。",
                "respondent": "陈建国（总经理）",
            },
            {
                "question": "公司有没有定期评估经营风险？",
                "answer": "没有正式的流程。看到新闻或者同行出事才关注。没有定期做的习惯。",
                "respondent": "陈建国（总经理）",
            },
            {
                "question": "采购下单前有没有独立的审批流程？",
                "answer": "王强自己看库存决定采购量，然后微信和我说一声就下单了。没有系统审批，也没有第二人复核。",
                "respondent": "王强（采购经理）",
            },
            {
                "question": "退款退货有独立的审核吗？",
                "answer": "客服收到退货申请后自己判断能不能退。金额小的就直接退了。没有财务或者第二人复核。",
                "respondent": "李芳（财务负责人）",
            },
            {
                "question": "跨境收付款有没有做外汇合规核对？",
                "answer": "没有专门做。收了美金直接结汇，没核对过汇率是否合理。",
                "respondent": "李芳（财务负责人）",
            },
            {
                "question": "上架商品前会不会做知识产权筛查？",
                "answer": "没有系统做。运营看到什么好卖就上什么，碰到投诉再下架。之前被投诉过两次。",
                "respondent": "王强（采购经理）",
            },
            {
                "question": "公司的财务数据能不能追溯到原始业务单据？",
                "answer": "财务做账基本靠Excel，没有和平台数据打通。月底根据截图和流水手工记账。",
                "respondent": "李芳（财务负责人）",
            },
            {
                "question": "公司有没有内部审计或定期自查的机制？",
                "answer": "没有。年底会让外面的代账公司帮忙看看账。",
                "respondent": "陈建国（总经理）",
            },
        ],
    }


class TestLLMEnhanced(unittest.TestCase):
    """LLM 增强端到端测试"""

    def test_01_doc_analysis(self):
        """文档分析：从制度文件和组织架构中提取控制证据"""
        from src.llm.deepseek_client import analyze_documents
        docs = {
            "existing_policy.txt": _read_file("existing_policy.txt"),
            "org_structure.txt": _read_file("org_structure.txt"),
        }
        result = analyze_documents(docs)
        self.assertIn("existing_controls", result)
        self.assertIn("control_gaps", result)
        self.assertIn("risk_signals", result)
        self.assertIn("overall_assessment", result)
        self.assertGreater(len(result["control_gaps"]), 0, "文档分析应发现控制缺口")
        print(f"  [文档分析] 已存在控制 {len(result['existing_controls'])} 项, "
              f"缺口 {len(result['control_gaps'])} 项, "
              f"风险信号 {len(result['risk_signals'])} 条")

    def test_02_interview_analysis(self):
        """访谈分析：从访谈记录中提取控制发现"""
        from src.llm.deepseek_client import analyze_interview_records
        records = _build_case()["uploaded_interviews"]
        result = analyze_interview_records(records)
        self.assertIn("findings", result)
        self.assertIn("control_evidence", result)
        self.assertIn("overall_assessment", result)
        self.assertGreater(len(result["findings"]), 0, "访谈分析应发现控制缺陷")
        print(f"  [访谈分析] 控制证据 {len(result['control_evidence'])} 项, "
              f"控制发现 {len(result['findings'])} 项")

    def test_03_evidence_extraction(self):
        """综合证据提取：合并文档+访谈发现"""
        from src.llm.deepseek_client import (
            analyze_documents, analyze_interview_records, extract_control_evidence,
        )
        case = _build_case()
        doc_result = analyze_documents(case["uploaded_files"])
        int_result = analyze_interview_records(case["uploaded_interviews"])
        evidence = extract_control_evidence(
            doc_analysis=doc_result,
            interview_analysis=int_result,
        )
        self.assertIn("findings", evidence)
        self.assertIn("sources", evidence)
        self.assertGreater(len(evidence["findings"]), 0, "综合提取应有发现")
        print(f"  [综合提取] 发现 {len(evidence['findings'])} 项, "
              f"来源：文档 {evidence['sources']['documents']} + 访谈 {evidence['sources']['interviews']}")

    def test_04_full_pipeline_with_llm(self):
        """全流程：LLM 分析 + 确定性引擎 → 缺陷认定 → 整改 → 报告（S8 从零建制度）"""
        from src.graph.specialist_workflow import run_specialist_graph
        case = _build_case(existing_system=False)
        out = run_specialist_graph(case, hitl=False)
        s = out["summary"]
        docs = out["docs"]
        self.assertGreater(s["findings"], 4, "应发现至少5项缺陷（含LLM发现）")
        self.assertGreater(s["major"], 0, "应有重大缺陷")
        self.assertTrue(s["ic_built"], "无现成制度应触发S8建制度")
        self.assertIn("scope", docs)
        self.assertIn("defect_table", docs)
        self.assertIn("ic_system", docs)
        self.assertIn("report", docs)
        self.assertIn("policy", docs)
        # S8 路径：无缺陷整改，remediation/verification 可能为空
        # 验证专业性：产出物应包含关键术语
        self.assertIn("COSO", docs["scope"])
        self.assertIn("缺陷", docs["defect_table"])
        # 报告应有整改相关描述
        self.assertIn("整改", docs["report"])
        print(f"  [全流程 S8] 发现 {s['findings']} 项 → "
              f"重大{s['major']}/重要{s['important']}/一般{s['general']} | "
              f"建制度:是 | 政策{s['policy_count']}条")

    def test_05_full_pipeline_existing_system(self):
        """全流程（已有制度）：不触发S8，产生整改+验证"""
        from src.graph.specialist_workflow import run_specialist_graph
        case = _build_case(existing_system=True)
        out = run_specialist_graph(case, hitl=False)
        s = out["summary"]
        self.assertFalse(s["ic_built"], "有现成制度不应触发S8")
        self.assertGreater(s["verification_total"], 0, "应有整改验证项")
        self.assertIn("verification", out["docs"])
        self.assertNotIn("ic_system", out["docs"])
        print(f"  [已有制度] 发现 {s['findings']} 项 | "
              f"整改闭环 {s['verification_closed']}/{s['verification_total']} | "
              f"建制度:否")

    def test_06_defect_grading_quality(self):
        """缺陷分级质量：验证LLM发现的缺陷被正确分级"""
        from src.graph.specialist_workflow import run_specialist_graph
        from src.knowledge.defect_grading import grade_defect
        case = _build_case(existing_system=True)
        out = run_specialist_graph(case, hitl=False)
        # 从产出报告中提取缺陷表
        doc = out["docs"]["defect_table"]
        self.assertIn("重大缺陷", doc, "应包含重大缺陷")
        self.assertIn("设计缺陷", doc, "应标识缺陷类型")
        print(f"  [分级质量] 缺陷表包含完整标识: "
              f"{'重大缺陷' in doc}/{('设计缺陷' in doc or '运行缺陷' in doc)}")

    def test_07_output_completeness(self):
        """产出物完整性：从零建制度应有 scope/defect/ic_system/report/policy"""
        from src.graph.specialist_workflow import run_specialist_graph
        # 从零建制度 — 无整改路径（缺陷发现但无现成制度，走 S8）
        case = _build_case(existing_system=False)
        out = run_specialist_graph(case, hitl=False)
        required = ["scope", "defect_table", "report", "ic_system", "policy"]
        for key in required:
            self.assertIn(key, out["docs"], f"从零建制度应包含 {key}")
            self.assertGreater(len(out["docs"][key]), 100, f"{key} 不应为空白")
        # remediation/verification 在 S8 路径下可选（取决于是否有问卷驱动的缺陷整改）
        optional = ["remediation", "verification"]
        present = [k for k in optional if k in out["docs"]]
        print(f"  [从零建] {len(required)} 项必选全部/ "
              f"{len(present)} 项可选({present}) -> {len(out['docs'])} 产出物")

    def test_08_policy_radar_integration(self):
        """政策雷达集成：基于公司信息推送相关策略"""
        from src.policy_radar import match_policy_alerts
        alerts = match_policy_alerts({
            "industry": "跨境",
            "platforms": ["Temu", "Amazon"],
            "markets": ["美国", "欧洲"],
            "business_type": "跨境-Temu半托管合规",
        })
        self.assertGreater(len(alerts), 0, "跨境+Temu+欧美市场应匹配政策警报")
        # "欧洲"市场应匹配到含"欧盟"或"EU"的相关策略
        has_eu_policy = any(
            "欧盟" in str(a.get("title", "")) or "EU" in str(a.get("id", ""))
            for a in alerts
        )
        self.assertTrue(has_eu_policy, "欧洲市场应有EU相关策略")
        print(f"  [政策雷达] 匹配 {len(alerts)} 条: "
              f"{', '.join(a.get('title','')[:25] for a in alerts[:3])}")

    def test_09_interview_outline_generation(self):
        """访谈提纲生成：基于公司信息生成COSO五要素提纲"""
        from src.llm.deepseek_client import generate_interview_outline
        info = {
            "company": "星海跨境", "business_type": "跨境-Temu半托管合规",
            "main_business": "跨境家居销售", "employee_count": "80人",
            "annual_revenue": "3000万",
            "org_structure": "采购/运营/财务/仓储",
            "platforms": ["Temu"], "markets": ["美国", "欧盟"],
        }
        outline = generate_interview_outline(info)
        self.assertIn("outline", outline)
        self.assertIn("interview_objective", outline)
        self.assertGreaterEqual(len(outline["outline"]), 3, "至少覆盖3个COSO要素")
        coso_elements = [o["coso_element"] for o in outline["outline"]]
        expected = ["控制环境", "风险评估", "控制活动"]
        for e in expected:
            self.assertTrue(any(e in ce for ce in coso_elements),
                            f"提纲应包含 {e}")
        print(f"  [访谈提纲] 覆盖 {len(outline['outline'])} 个COSO要素, "
              f"建议对象: {outline.get('interviewees',[])}")

    def test_10_industry_knowledge_routing(self):
        """行业知识路由：跨境业务应加载跨境知识层"""
        from src.knowledge import get_industry_layer, get_knowledge_for_business_type
        name, knowledge, risks, regs = get_industry_layer("跨境-Temu半托管合规")
        self.assertEqual(name, "跨境")
        self.assertIsNotNone(knowledge)
        self.assertGreater(len(knowledge), 0)
        # get_knowledge_for_business_type 返回知识字符串（包含跨境术语如 VAT/关税）
        combined = get_knowledge_for_business_type("跨境-Temu半托管合规")
        self.assertIsInstance(combined, str)
        has_crossborder_terms = "VAT" in combined or "关税" in combined or "跨境" in combined
        self.assertTrue(has_crossborder_terms,
                        "跨境知识层应包含 VAT/关税/跨境 等专用术语")
        print(f"  [知识路由] 跨境-Temu → {name} 行业层, "
              f"知识 {len(knowledge)} 字符, 风险 {len(risks)} 条")


if __name__ == "__main__":
    unittest.main(verbosity=2)
