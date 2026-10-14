"""W9：两期对比（整改跟踪）与交付包。

核心不变式：**「本期没查到」不得被当成「已整改」**。
这是内控跟踪里最危险的误判，必须有测试守住。
"""

from __future__ import annotations

import os
import shutil
import tempfile
import unittest

from src.ic_specialist.director import run_specialist_check
from src.persistence.compare import compare_results, render_compare_markdown

BASE = {"company": "测试公司", "business_type": "通用", "check_domains": ["core_controls"]}


def _run(**q):
    return run_specialist_check({**BASE, "questionnaire": dict(q)})


class TestCompare(unittest.TestCase):
    def test_01_已整改项进入resolved(self):
        prev = _run(segregation_of_duties="否", it_access_review="无",
                    vat_registration="未注册", refund_second_check="否",
                    ip_screening="否", data_security_control="否")
        curr = _run(segregation_of_duties="是，已分离", it_access_review="无",
                    vat_registration="已注册", refund_second_check="是",
                    ip_screening="是", data_security_control="是")
        c = compare_results(prev, curr, "上期", "本期")
        self.assertTrue(c["resolved"], "应识别出已整改项")
        self.assertFalse(any("未复测" in (x.get("note") or "") for x in c["resolved"]))

    def test_02_范围缩小不得认定为已整改(self):
        """上期查过 A/B 两域，本期只查 A —— B 域缺陷只能算未复测。"""
        prev = run_specialist_check({**BASE, "check_domains": ["core_controls", "contract"],
                                     "questionnaire": {"segregation_of_duties": "否",
                                                       "seal_management": "无"}})
        curr = run_specialist_check({**BASE, "check_domains": ["core_controls"],
                                     "questionnaire": {"segregation_of_duties": "否",
                                                       "seal_management": "无"}})
        c = compare_results(prev, curr, "上期", "本期")
        self.assertTrue(c["not_retested"],
                        "范围缩小时消失的缺陷必须标记为未复测，不得计入已整改")
        for x in c["not_retested"]:
            self.assertIn("未复测", x.get("note") or "")

    def test_03_作答变少不得认定为已整改(self):
        prev = _run(segregation_of_duties="否", it_access_review="无",
                    it_change_approval="否", fraud_whistleblower="无")
        curr = _run(segregation_of_duties="否")
        c = compare_results(prev, curr, "上期", "本期")
        self.assertTrue(c["not_retested"],
                        "本期作答项变少时，消失的缺陷只能算未复测")

    def test_04_新增与持续存在识别(self):
        prev = _run(segregation_of_duties="否", it_access_review="无",
                    refund_second_check="否", ip_screening="否",
                    data_security_control="否", vat_registration="未注册")
        curr = _run(segregation_of_duties="否", it_access_review="无",
                    refund_second_check="否", ip_screening="否",
                    data_security_control="否", vat_registration="未注册",
                    supplier_qualification="无独立评审")
        c = compare_results(prev, curr)
        self.assertEqual(len(c["new"]), 1)
        self.assertIn("供应商", c["new"][0]["description"])
        self.assertTrue(c["persistent"])

    def test_05_等级变化被识别(self):
        """同 key 缺陷等级变化必须单列，否则跟踪表看不出恶化。"""
        prev = {"defect_table": [{"key": "k1", "description": "D1",
                                  "severity": "一般缺陷", "id": "D-03", "area": "A"}]}
        curr = {"defect_table": [{"key": "k1", "description": "D1",
                                  "severity": "重大缺陷", "id": "D-01", "area": "A"}]}
        c = compare_results(prev, curr)
        self.assertEqual(len(c["worsened"]), 1)
        self.assertEqual(c["worsened"][0]["prev_severity"], "一般缺陷")
        self.assertEqual(c["worsened"][0]["severity"], "重大缺陷")

    def test_06_按key匹配_描述变化仍能对齐(self):
        prev = {"defect_table": [{"key": "k1", "description": "旧文案", "severity": "重要缺陷"}]}
        curr = {"defect_table": [{"key": "k1", "description": "新文案", "severity": "重要缺陷"}]}
        c = compare_results(prev, curr)
        self.assertEqual(len(c["persistent"]), 1)
        self.assertEqual(c["new"], [])
        self.assertEqual(c["resolved"], [])

    def test_07_渲染含未复测警示(self):
        prev = run_specialist_check({**BASE, "check_domains": ["core_controls", "contract"],
                                     "questionnaire": {"segregation_of_duties": "否",
                                                       "seal_management": "无"}})
        curr = run_specialist_check({**BASE, "check_domains": ["core_controls"],
                                     "questionnaire": {"segregation_of_duties": "否",
                                                       "seal_management": "无"}})
        md = render_compare_markdown(compare_results(prev, curr))
        self.assertIn("未复测", md)
        self.assertIn("不得", md)
        self.assertIn("缺陷总数", md)


class TestDeliveryPackage(unittest.TestCase):
    def test_08_交付包生成必备文件(self):
        import sys
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))), "scripts"))
        from deliver import build_package
        case = {**BASE, "questionnaire": {"segregation_of_duties": "否",
                                          "it_access_review": "无",
                                          "vat_registration": "未注册",
                                          "ip_screening": "否",
                                          "data_security_control": "否",
                                          "refund_second_check": "否"}}
        tmp = tempfile.mkdtemp()
        try:
            info = build_package(case, tmp)
            names = set(os.listdir(tmp))
            for must in ("README.md", "00_检查方案.md", "04_缺陷认定表.md",
                         "07_专项检查报告.md", "12_产出质量评分.md",
                         "13_内控量化看板.md", "14_证据清单.md", "result.json"):
                self.assertIn(must, names, f"交付包缺少 {must}")
            self.assertGreater(info["files"], 5)
            self.assertIn(info["verdict"], ("可交付", "需补充后交付", "不可交付"))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
