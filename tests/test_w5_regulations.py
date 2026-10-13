"""
W5 制度库扩充测试

核心原则：**引用必须可回溯到制度库原文，未收录就诚实标注，禁止编造条文**。
因此这里既测"覆盖面够不够"，也测"有没有冒充已核验"。
"""

import os
import unittest

from src.knowledge import regulations as R
from src.knowledge.defect_grading import resolve_basis
from src import plugins

DOCS_DIR = R.DOCS_DIR


class TestLibrarySize(unittest.TestCase):
    def test_01_制度库规模(self):
        self.assertGreaterEqual(len(R.list_regulations()), 36,
                                "W5 后应含 18 项应用指引 + 原有制度")

    def test_02_十八项应用指引全部入库(self):
        ids = {d["id"] for d in R.list_regulations()}
        for n in range(1, 19):
            with self.subTest(n=n):
                self.assertIn(f"yyzy{n}", ids, f"缺少应用指引第{n}号")
        # 第7号沿用版本D已入库的官方原文，不应出现两份副本
        dup = [d["file"] for d in R.list_regulations() if d["id"] == "yyzy7"]
        self.assertEqual(len(dup), 1)

    def test_03_应用指引均为官方文件(self):
        for n in range(1, 19):
            d = R.get_regulation(f"yyzy{n}")
            with self.subTest(n=n):
                self.assertIsNotNone(d)
                self.assertTrue(d["official"], "应用指引是财政部正式发布文件")

    def test_04_官方文件都有文号(self):
        for d in R.list_regulations():
            if d["official"]:
                with self.subTest(id=d["id"]):
                    self.assertTrue(d["doc_no"] or d["source"],
                                    f"{d['id']} 缺少文号/来源，无法回溯")


class TestBasisResolvable(unittest.TestCase):
    def test_05_应用指引依据可解析(self):
        for n in range(1, 19):
            for text in (f"应用指引第{n}号", f"应用指引第 {n} 号——某某"):
                r = resolve_basis(text)
                with self.subTest(text=text):
                    self.assertEqual(r["doc_id"], f"yyzy{n}")
                    self.assertTrue(r["verified"])

    def test_06_未收录依据不伪造doc_id(self):
        r = resolve_basis("某个根本不存在的法规XYZ")
        self.assertIsNone(r["doc_id"])
        self.assertFalse(r["verified"])
        self.assertFalse(r["official"])
        self.assertIn("未收录", r["note"])

    def test_07_规则依据可回溯率(self):
        plugins.load_builtin_plugins(force=True)
        idx = plugins.rule_index()
        ok = sum(1 for r in idx.values()
                 if resolve_basis(r.basis_hint, r.description)["verified"])
        rate = ok / len(idx)
        self.assertGreaterEqual(rate, 0.9,
                                f"可回溯依据占比仅 {rate:.0%}，制度库覆盖不足")

    def test_08_未收录项如实标注(self):
        """平台规则/境外税法无可核实原文，必须保持"未收录"，不得伪造。"""
        for k in ("platform_sla_monitor",):
            r = plugins.rule_index()[k]
            self.assertFalse(resolve_basis(r.basis_hint)["verified"])


class TestOriginalText(unittest.TestCase):
    def test_09_原文可检索(self):
        hits = R.search_fulltext("盘点清查", top_k=3)
        self.assertTrue(hits, "制度库应能按关键词定位原文片段")
        self.assertTrue(any(h["id"] == "yyzy8" for h in hits))

    def test_10_条文结构完整(self):
        for n in range(1, 19):
            d = R.get_regulation(f"yyzy{n}")
            body = d["body"]
            with self.subTest(n=n):
                self.assertIn("第一条", body)
                self.assertIn("本指引", body)

    def test_11_条文可核验_存货盘点(self):
        """引用核验：缺陷依据指向的条文，原文里必须真的有这句话。"""
        d = R.get_regulation("yyzy8")
        self.assertIn("存货盘点清查制度", d["body"])
        self.assertIn("每年年度终了开展全面盘点清查", d["body"])

    def test_12_条文可核验_担保审批(self):
        d = R.get_regulation("yyzy12")
        self.assertIn("担保", d["body"])
        self.assertTrue(any(k in d["body"] for k in ("董事会", "股东")))

    def test_13_不做改写_保留原文措辞(self):
        """导入只做格式转换：不得出现"根据要求""企业应"这类改写式措辞替换。"""
        d = R.get_regulation("yyzy16")
        self.assertIn("制定本指引", d["body"])


class TestProfileRouting(unittest.TestCase):
    def test_14_按业务域推荐应用指引(self):
        cases = [
            ("公司有大量存货与固定资产盘点问题", "yyzy8"),
            ("工程项目招标与概预算", "yyzy11"),
            ("对外担保", "yyzy12"),
            ("财务报告与合并报表", "yyzy14"),
            ("合同签署与印章管理", "yyzy16"),
        ]
        for text, expected in cases:
            with self.subTest(text=text):
                ids = {d["id"] for d in R.regulations_for_profile(
                    company="", business_type=text, industry=text)}
                self.assertIn(expected, ids)

    def test_15_央企画像仍推国资委系列(self):
        ids = {d["id"] for d in R.regulations_for_profile(
            company="某中央企业", business_type="", industry="")}
        self.assertTrue({"gzw37", "gzw101"} <= ids)


if __name__ == "__main__":
    unittest.main(verbosity=2)
