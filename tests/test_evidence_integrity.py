"""证据完整性测试（P0/P1 修复的回归闸门）

背景（2026-10-14 实测发现）：
1. 缺陷分级使用的"估计损失"是规则硬编码常量（如 VAT 未注册 = 300 万），
   被检查单位未提供任何金额，报告却输出"估计损失约 300 万元"，
   而等级又由该数字决定 —— 等于凭空定级。
2. 缺陷"依据"栏输出行业类名，无文号无条款，W1 建的制度库完全没被引用。
3. 政策雷达的"未独立核实"标记不进交付物（渲染绕过了 format_alerts）。
4. 问卷中未被规则识别的项静默丢弃，造成"填了就等于查了"的假安全感。

本文件把这四类问题固化为断言，防止回退。
"""

import re
import unittest

from src.knowledge.defect_grading import (
    grade_defect, resolve_basis, LOSS_FROM_INPUT, LOSS_UNQUANTIFIED,
    MAJOR_LOSS_THRESHOLD, IMPORTANT_LOSS_THRESHOLD,
)
from src.ic_specialist.director import (
    assess_controls, grade_findings, unrecognized_question_keys, QUESTIONNAIRE_KEYS,
    run_specialist_check,
)
from src import plugins as _plugins
from src.ic_specialist.templates import render_defect_table_markdown, render_report_markdown
from src.graph.specialist_workflow import run_specialist_graph

# 凭空金额的特征：报告里出现"估计损失约 X 万元"但并无输入依据
LOSS_CLAIM = re.compile(r"估计损失约\s*[\d.]+\s*万元")


def _case(**q):
    return {
        "company": "测试主体",
        "business_type": "跨境-Temu半托管合规",
        "platforms": ["Temu"], "markets": ["美国"],
        "has_existing_system": False,
        "questionnaire": dict(q),
    }


class TestNoFabricatedLossAmount(unittest.TestCase):
    """P0-1：未提供量化依据时，不得产出金额，也不得用金额阈值定级。"""

    def test_unquantified_has_no_amount_and_no_claim(self):
        d = grade_defect("X", signals={"absence_of_control": True})
        self.assertIsNone(d["loss_amount"])
        self.assertFalse(d["loss_quantified"])
        self.assertEqual(d["loss_source"], LOSS_UNQUANTIFIED)
        self.assertNotRegex(d["reasoning"], LOSS_CLAIM)
        self.assertIn("未取得量化损失依据", d["reasoning"])
        self.assertIn("定性", d["severity_basis"])

    def test_amount_ignored_without_declared_source(self):
        """即便误传金额，未声明来源为输入证据时也不得启用阈值。"""
        d = grade_defect("X", loss_amount=600.0, signals={})
        self.assertEqual(d["severity"], "一般缺陷")
        self.assertIsNone(d["loss_amount"])
        self.assertFalse(d["loss_quantified"])

    def test_quantified_uses_thresholds(self):
        d = grade_defect("X", loss_amount=600.0, loss_source=LOSS_FROM_INPUT, signals={})
        self.assertEqual(d["severity"], "重大缺陷")
        self.assertTrue(d["loss_quantified"])
        self.assertEqual(d["loss_amount"], 600.0)
        self.assertRegex(d["reasoning"], LOSS_CLAIM)

    def test_qualitative_signals_still_grade(self):
        """去掉金额后，定性信号必须仍能定级，否则分级会整体塌成"一般"。"""
        self.assertEqual(
            grade_defect("X", signals={"is_key_control": True})["severity"], "重要缺陷")
        self.assertEqual(
            grade_defect("X", signals={"major_violation": True})["severity"], "重大缺陷")
        self.assertEqual(
            grade_defect("X", signals={"management_override": True})["severity"], "重大缺陷")
        self.assertEqual(grade_defect("X", signals={})["severity"], "一般缺陷")

    def test_pipeline_default_is_qualitative(self):
        """走 director 全链路时默认无量化依据。"""
        defects = grade_findings(assess_controls(_case(vat_registration="未注册")))
        self.assertTrue(defects)
        for d in defects:
            self.assertFalse(d["loss_quantified"], d["description"])
            self.assertIsNone(d["loss_amount"])
            self.assertNotRegex(d["reasoning"], LOSS_CLAIM)

    def test_pipeline_accepts_provided_loss(self):
        """被检查单位提供金额时应走定量口径，且该金额进入认定理由。"""
        case = _case(vat_registration="未注册")
        case["loss_estimates"] = {"vat_registration": 800}
        defects = grade_findings(assess_controls(case))
        vat = [d for d in defects if d.get("key") == "vat_registration"]
        self.assertTrue(vat)
        self.assertTrue(vat[0]["loss_quantified"])
        self.assertEqual(vat[0]["loss_amount"], 800)
        self.assertIn("定量", vat[0]["severity_basis"])
        self.assertRegex(vat[0]["reasoning"], LOSS_CLAIM)

    def test_end_to_end_report_has_no_fabricated_amount(self):
        """端到端：报告全文不得出现凭空金额（未传 loss_estimates 时）。"""
        out = run_specialist_graph(
            _case(segregation_of_duties="否", vat_registration="未注册"), use_llm=False)
        for name, doc in (out.get("docs") or {}).items():
            self.assertNotRegex(
                doc, LOSS_CLAIM,
                f"产出物 {name} 出现无来源的损失金额（应为未量化口径）")


class TestLlmPathHasNoLossInvention(unittest.TestCase):
    """LLM 路径曾经用"严重程度"反推金额（重大→300万），再用金额定级 —— 循环论证。"""

    def test_severity_to_loss_removed(self):
        from src.llm import deepseek_client as dc
        self.assertFalse(
            hasattr(dc, "_severity_to_loss"),
            "_severity_to_loss 已删除，不得恢复：由严重度猜金额再按金额定级属循环论证")

    def test_prompt_does_not_teach_amount_invention(self):
        from src.llm import deepseek_client as dc
        for name in ("INTERVIEW_ANALYSIS_SYSTEM", "DOC_ANALYSIS_SYSTEM"):
            prompt = getattr(dc, name, "") or ""
            self.assertNotIn("的估计参考", prompt,
                             f"{name} 不该再教模型按缺陷类型估测金额")
        self.assertIn("严禁按缺陷类型估测金额", dc.INTERVIEW_ANALYSIS_SYSTEM)

    def test_llm_findings_carry_no_loss_amount(self):
        """LLM 产出的 finding 必须显式标注未量化（其金额无法区分原文与幻觉）。"""
        from src.llm import deepseek_client as dc
        import inspect
        src = inspect.getsource(dc.extract_control_evidence)
        self.assertIn("LOSS_UNQUANTIFIED", src)
        self.assertIn("loss_lead", src)
        self.assertNotIn("_severity_to_loss", src)

    def test_defect_prompt_renders_unquantified(self):
        """未量化不得渲染成 0 —— 0 会被模型读成"已评估为无损失"。"""
        from src.graph.specialist_llm_nodes import _defects_to_text
        text = _defects_to_text([{"severity": "重大缺陷", "area": "资金管理",
                                  "description": "越权审批", "basis": "x",
                                  "loss_amount": None}])
        self.assertIn("未量化", text)
        self.assertNotIn("0 万元", text)


class TestDefectsCarryEvidence(unittest.TestCase):
    """缺陷定级必须有证据支撑，否则安全层 R1_NO_EVIDENCE 会拦截。"""

    def test_finding_carries_evidence_id(self):
        findings = assess_controls(_case(vat_registration="未注册"))
        self.assertTrue(findings)
        for f in findings:
            self.assertTrue(f.get("evidence_ids"), f"{f.get('key')} 缺证据编号")

    def test_defect_carries_evidence_id(self):
        defects = grade_findings(assess_controls(_case(vat_registration="未注册")))
        for d in defects:
            self.assertTrue(d.get("evidence_ids"), f"{d.get('key')} 缺证据编号")

    def test_evidence_registry_emitted(self):
        case = _case(segregation_of_duties="否")
        reg = run_specialist_check(case)["evidence_registry"]
        ids = [e["evidence_id"] for e in reg]
        self.assertIn("Q:segregation_of_duties", ids)

    def test_critic_accepts_defects_with_evidence(self):
        """Critic 不得把"挂了证据"的缺陷判为无据定性。"""
        from src.safety import review_output
        case = _case(vat_registration="未注册", segregation_of_duties="否")
        base = run_specialist_check(case)
        c = review_output(base)
        self.assertEqual(c.review_status, "approved", c.major_concerns)
        self.assertGreaterEqual(c.overall_score, 6.0)

    def test_critic_still_catches_fabricated_evidence(self):
        """负向：缺陷挂不存在的证据编号时，Critic 必须抓到。"""
        from src.safety import review_output
        case = _case(vat_registration="未注册")
        base = run_specialist_check(case)
        base = dict(base)
        base["defects"] = [dict(d) for d in base["defect_table"]]
        base["defects"][0]["evidence_ids"] = ["Q:does_not_exist"]
        c = review_output(base, confirmed_evidence_ids=[])
        self.assertNotEqual(c.review_status, "approved")
        self.assertTrue(
            any("证据" in str(x) for x in c.major_concerns), c.major_concerns)

    def test_graph_result_passes_gate(self):
        """端到端：基座真实产出应完整过闸（Schema + Critic + 封印）。"""
        from src.safety import gate_output, GatePolicy
        out = run_specialist_graph(
            _case(vat_registration="未注册", segregation_of_duties="否"), use_llm=False)
        r = gate_output(out, policy=GatePolicy(fail_mode="annotate"))
        self.assertTrue(r.passed, r.blocked_by)
        self.assertTrue(r.sealed)
        self.assertEqual(r.critic.review_status, "approved")


class TestBasisTraceability(unittest.TestCase):
    """P0-2：依据必须可回溯到制度库原文，未收录的不得冒充可回溯。"""

    def test_resolved_basis_carries_doc_no(self):
        for text, expect_id in [
            ("企业内部控制基本规范", "jbgs"),
            ("应用指引第7号", "yyzy7"),
            ("国资委令第37号", "gzw37"),
            ("企业内部控制评价指引", "pjzy"),
        ]:
            r = resolve_basis(text)
            self.assertEqual(r["doc_id"], expect_id, text)
            self.assertTrue(r["verified"])
            self.assertTrue(r["doc_no"], f"{text} 缺文号")

    def test_unregistered_basis_not_faked(self):
        """制度库未收录的文件（境外税法、平台规则等）不得伪造 doc_id。

        注：W5 已把 18 项应用指引全部入库，因此"应用指引第N号"不再属于未收录，
        测试对象改为确实无可核实原文的类别。
        """
        for text in ["跨境税务(VAT/关税)", "平台规则", "某个根本不存在的法规"]:
            r = resolve_basis(text)
            self.assertIsNone(r["doc_id"], f"{text} 不应映射到制度库")
            self.assertFalse(r["verified"])
            self.assertIn("未收录", r["note"])

    def test_defect_table_shows_traceability_marker(self):
        defects = grade_findings(assess_controls(_case(vat_registration="未注册")))
        md = render_defect_table_markdown(defects)
        self.assertIn("制度库", md)
        # 未收录的必须显式标注，不能让读者误以为已核对原文
        self.assertIn("制度库未收录，须核对原文", md)
        # 定级口径必须出现，否则读者无法判断等级是否经过量化
        self.assertIn("定级口径", md)
        self.assertIn("定性", md)

    def test_defect_table_marks_verified_ref(self):
        """命中制度库的依据应显示文号与可核验标记。"""
        d = grade_defect("供应商准入缺乏独立评审", basis="应用指引第7号",
                         signals={"is_key_control": True})
        md = render_defect_table_markdown([d])
        # 只检查数据行：表格底部有图例说明，含"未收录"字样属正常
        row = [l for l in md.splitlines() if l.startswith("| D-01 |")][0]
        self.assertIn("制度库原文可核验", row)
        self.assertIn("财会〔2010〕11号", row)
        self.assertNotIn("制度库未收录", row)


class TestPolicyVerificationVisible(unittest.TestCase):
    """P1：政策雷达的核实状态必须进入交付物。"""

    def test_report_marks_unverified_alerts(self):
        out = run_specialist_graph(
            _case(vat_registration="未注册"), use_llm=False)
        md = out["docs"]["report"]
        self.assertIn("核实状态", md)
        self.assertIn("未独立核实", md)
        self.assertIn("须二次确认", md)

    def test_policy_doc_also_marks(self):
        out = run_specialist_graph(_case(vat_registration="未注册"), use_llm=False)
        self.assertIn("核实", out["docs"]["policy"])


class TestQuestionnaireCoverageDisclosed(unittest.TestCase):
    """P1：未识别问卷项必须披露，不得静默丢弃。"""

    def test_unrecognized_detected(self):
        case = _case(segregation_of_duties="否",
                     authorization_matrix="无", physical_inventory="未定期盘点")
        self.assertEqual(
            unrecognized_question_keys(case),
            ["authorization_matrix", "physical_inventory"])
        self.assertIn("segregation_of_duties", QUESTIONNAIRE_KEYS)

    def test_coverage_in_result(self):
        case = _case(segregation_of_duties="否", authorization_matrix="无")
        r = run_specialist_check(case)
        cov = r["questionnaire_coverage"]
        self.assertEqual(cov["unrecognized_keys"], ["authorization_matrix"])
        # 未声明检查域时按作答反推范围，分母是**范围内**检查点数而非全部 90+ 项
        # （否则任何聚焦式检查的覆盖率都被稀释到无法下结论）
        self.assertEqual(r["domain_source"], "inferred")
        self.assertEqual(cov["known_key_count"],
                         len(_plugins.known_question_keys(r["check_domains"])))
        self.assertLess(cov["known_key_count"], len(QUESTIONNAIRE_KEYS))

    def test_coverage_declared_domain_uses_declared_scope(self):
        """明确声明了域的一律以声明为准，不做推断。"""
        case = _case(segregation_of_duties="否")
        case["check_domains"] = ["contract"]
        r = run_specialist_check(case)
        self.assertEqual(r["domain_source"], "declared")
        self.assertEqual(r["check_domains"], ["contract"])

    def test_coverage_in_graph_result(self):
        out = run_specialist_graph(
            _case(segregation_of_duties="否", authorization_matrix="无"), use_llm=False)
        self.assertEqual(
            out["questionnaire_coverage"]["unrecognized_keys"], ["authorization_matrix"])

    def test_report_discloses_unrecognized(self):
        """报告必须出现该节——S7 渲染早于 _assemble，容易漏传。"""
        out = run_specialist_graph(
            _case(segregation_of_duties="否", authorization_matrix="无"), use_llm=False)
        md = out["docs"]["report"]
        self.assertIn("资料覆盖与未识别项", md)
        self.assertIn("authorization_matrix", md)
        self.assertIn("不代表无风险", md)

    def test_no_unrecognized_means_no_section(self):
        """全部识别时不该出现该节，避免噪音。"""
        out = run_specialist_graph(_case(segregation_of_duties="否"), use_llm=False)
        self.assertNotIn("资料覆盖与未识别项", out["docs"]["report"])


class TestNoEmptySection(unittest.TestCase):
    """交付质量：不得出现空标题。"""

    @staticmethod
    def _section(md: str, title: str) -> str:
        """按标题取章节，不硬编码序号（章节增减时不必改测试）。"""
        import re
        heads = [(m.start(), m.group(0))
                 for m in re.finditer(r"^## .+$", md, re.M)]
        for i, (pos, head) in enumerate(heads):
            if title in head:
                end = heads[i + 1][0] if i + 1 < len(heads) else len(md)
                return md[pos:end]
        raise AssertionError(f"报告缺少章节：{title}（现有：{[h for _, h in heads]}）")

    def test_remediation_section_not_empty_on_s8_path(self):
        """从零建制度路径也必须出整改建议（原实现留下空的『整改建议』节）。"""
        out = run_specialist_graph(_case(vat_registration="未注册"), use_llm=False)
        md = out["docs"]["report"]
        section = self._section(md, "整改建议")
        body = [l for l in section.splitlines() if l.strip() and not l.startswith("##")]
        self.assertTrue(body, "整改建议节不得为空")

    def test_no_empty_conclusion_label(self):
        """不得出现"结论："后直接换行无内容（S8 路径曾留下空的整改验证结论）。"""
        out = run_specialist_graph(_case(vat_registration="未注册"), use_llm=False)
        for name, doc in (out.get("docs") or {}).items():
            self.assertNotRegex(
                doc, r"结论：\s*$", f"产出物 {name} 存在空白的结论项（多行模式需加 re.M）")
        md = out["docs"]["report"]
        section = self._section(md, "整改验证")
        self.assertNotIn("结论：\n", section)
        body = [l for l in section.splitlines()
                if l.strip() and not l.startswith("##")]
        self.assertTrue(body)
        self.assertNotRegex(body[0], r"[：:]\s*$")


if __name__ == "__main__":
    unittest.main()
