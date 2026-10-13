"""
W1 制度知识库合并验收测试（2026-10-13）

覆盖整合设计方案 v1 的 W1 五项：
  1. 19 份制度入库并可检索（索引/文号/摘录）
  2. 知识检索器新增 cn_soe / cn_listed / cn_base 三类并可注入工作流
  3. S0 范围判定识别央企/国企与上市公司场景，适用标准正确追加
  4. 缺陷认定依据（BASIS_MAP）覆盖国资委/上市监管口径
  5. 引用可回溯：全文检索能定位到原文片段（整合原则 P5）
"""

import os
import sys
import unittest

_AGENT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _AGENT_ROOT not in sys.path:
    sys.path.insert(0, _AGENT_ROOT)

from src.knowledge import regulations as R
from src.knowledge.base import KnowledgeRetriever
from src.knowledge.defect_grading import basis_for
from src.ic_specialist.director import build_scope


class TestW1RegulationIndex(unittest.TestCase):
    def test_all_docs_indexed(self):
        items = R.list_regulations()
        # W1 入库 19 份；W5 补入全套 18 项应用指引（第7号沿用原有副本）
        self.assertGreaterEqual(len(items), 36, "制度文件应全部入库")
        for did in ("gzw37", "jbgs", "pjzy", "sjzy", "yyzy7", "ck30", "sat25"):
            self.assertIsNotNone(R.get_regulation(did), f"{did} 未入库")

    def test_key_docs_have_doc_no(self):
        """关键正式法规必须带文号，否则无法作为引用依据。"""
        for did in ("gzw37", "gzw101", "gzw60", "ck30", "pjzy", "sjzy", "yyzy7", "jd1", "jd2"):
            it = R.get_regulation(did)
            self.assertIsNotNone(it, f"{did} 未入库")
            self.assertTrue(it["doc_no"], f"{did} 缺文号：{it['title']}")

    def test_templates_flagged_unofficial(self):
        """模板/整理件不得当作正式法规引用。"""
        for did in ("tpl_special_plan", "tpl_special_checklist"):
            self.assertFalse(R.get_regulation(did)["official"])

    def test_search_by_keyword(self):
        hits = R.search_regulations("国资委 责任追究")
        ids = [h["id"] for h in hits]
        self.assertIn("gzw37", ids)

    def test_excerpt_is_source_text(self):
        """摘录必须来自原文（不得改写），用于引用核验对照。"""
        ex = R.excerpt("gzw37", chars=200)
        self.assertTrue(ex)
        full = R.get_regulation("gzw37")["body"]
        self.assertIn(ex, full)

    def test_fulltext_search_locates_original(self):
        hits = R.search_fulltext("终身问责", top_k=3)
        self.assertTrue(hits, "未定位到原文片段")
        self.assertIn("终身问责", hits[0]["snippet"])


class TestW1KnowledgeRetriever(unittest.TestCase):
    def test_new_categories_available(self):
        cats = KnowledgeRetriever.list_categories()
        for c in ("cn_soe", "cn_listed", "cn_base"):
            self.assertIn(c, cats)

    def test_s0_includes_regulatory_basis(self):
        text = KnowledgeRetriever.for_workflow("S0")
        self.assertIn("国资委", text)
        self.assertIn("财会〔2023〕30号", text)

    def test_s4_includes_evaluation_basis(self):
        text = KnowledgeRetriever.for_workflow("S4")
        self.assertIn("财会", text)

    def test_query_by_category(self):
        d = KnowledgeRetriever.query(categories=["cn_soe"], combine=False)
        self.assertIn("cn_soe", d)
        self.assertTrue(d["cn_soe"])


class TestW1ScopeApplicability(unittest.TestCase):
    def test_soe_standards(self):
        scope = build_scope({"company": "某央企集团", "business_type": "采购管理"})
        self.assertTrue(scope["is_soe"])
        joined = " ".join(scope["applicable_standards"])
        self.assertIn("国资委令第37号", joined)
        self.assertIn("国资发监督规〔2019〕101号", joined)
        self.assertIn("国资发监督规〔2020〕60号", joined)

    def test_listed_standards(self):
        scope = build_scope({"company": "某某股份有限公司（A股上市）", "business_type": "销售管理"})
        self.assertTrue(scope["is_cn_listed"])
        joined = " ".join(scope["applicable_standards"])
        self.assertIn("财会〔2023〕30号", joined)

    def test_private_company_unaffected(self):
        scope = build_scope({"company": "某某贸易有限公司", "business_type": "物流管理"})
        self.assertFalse(scope["is_soe"])
        self.assertFalse(scope["is_cn_listed"])
        joined = " ".join(scope["applicable_standards"])
        self.assertNotIn("国资委令第37号", joined)

    def test_profile_recommendation(self):
        ids = [r["id"] for r in R.regulations_for_profile("某央企集团", "采购管理")]
        self.assertIn("gzw101", ids)
        self.assertIn("yyzy7", ids)
        ids2 = [r["id"] for r in R.regulations_for_profile("某某股份（拟上市）")]
        self.assertIn("ck30", ids2)


class TestW1DefectBasis(unittest.TestCase):
    def test_soe_basis(self):
        self.assertIn("37号", basis_for("违规经营投资造成国有资产损失"))

    def test_internal_audit_basis(self):
        self.assertIn("60号", basis_for("内部审计监督未覆盖重要子企业"))

    def test_listed_basis(self):
        self.assertIn("30号", basis_for("内控评价报告未按规定披露"))

    def test_existing_mapping_intact(self):
        self.assertIn("第 7 号", basis_for("采购无准入评审"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
