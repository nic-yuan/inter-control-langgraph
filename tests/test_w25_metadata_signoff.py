# -*- coding: utf-8 -*-
"""W25 · 报告生成元数据 + 签署页（W6-A 任务 B）测试。

交付件必须自描述："谁生成的、什么时候生成的、材料有没有出过域"，
并留出编制/复核/批准三个签署位（模板留空，人工签署后生效）。

两条硬约束：
1. 新增的「生成元数据」「签署页」是**不带序号**的附录标题，
   不能打乱正文章节编号（test_w10_dashboard 对章节连续性的断言）；
2. 纯确定性模式（use_llm=False）必须明确写"未调用外部模型 / 材料未出本机"，
   LLM 模式下必须披露"材料已发送至外部 API"。
"""

import unittest

from src.ic_specialist import templates as T
from src.graph.specialist_workflow import run_specialist_graph

CASE = {
    "company": "W25 报告元数据测试有限公司",
    "business_type": "通用",
    "check_domains": ["core_controls"],
    "questionnaire": {"segregation_of_duties": "否"},
}


def _section(report: str, title: str) -> str:
    """截取某个标题到下一个同级标题之间的内容（标题不存在返回空串）。"""
    lines = report.splitlines()
    start = None
    for i, line in enumerate(lines):
        if line.strip() == title:
            start = i
            break
    if start is None:
        return ""
    out = []
    for line in lines[start + 1:]:
        if line.startswith("## "):
            break
        out.append(line)
    return "\n".join(out)


class TestDeterministicReportMetadata(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = run_specialist_graph(dict(CASE), hitl=False)
        cls.report = cls.result["docs"]["report"]

    def test_01_含生成元数据与签署页标题(self):
        self.assertIn("## 生成元数据", self.report)
        self.assertIn("## 签署页", self.report)

    def test_02_元数据含版本与生成时间(self):
        from src.config import APP_VERSION
        meta = _section(self.report, "## 生成元数据")
        self.assertIn("引擎版本", meta)
        self.assertIn(f"v{APP_VERSION}", meta)
        self.assertIn("生成时间", meta)

    def test_03_纯确定性声明未调用外部模型(self):
        meta = _section(self.report, "## 生成元数据")
        self.assertIn("未调用外部模型", meta)
        self.assertIn("材料未出本机", meta)
        self.assertNotIn("已发送至外部 API", meta)

    def test_04_签署页三栏齐全且留空(self):
        sign = _section(self.report, "## 签署页")
        for role in ("编制人", "复核人", "批准人"):
            self.assertIn(role, sign)
        self.assertIn("本页由人工签署后生效", sign)
        # 模板留空：三行数据行只有角色名，没有预填姓名/日期
        data_rows = [l for l in sign.splitlines()
                     if l.startswith("|") and any(r in l for r in ("编制人", "复核人", "批准人"))]
        self.assertEqual(len(data_rows), 3)
        for row in data_rows:
            self.assertEqual(row.count("|"), 4, f"签署行应有 3 栏且留空：{row}")

    def test_05_原有护栏声明仍在且元数据在其之前(self):
        self.assertIn("## AI 护栏声明", self.report)
        self.assertLess(self.report.index("## 生成元数据"),
                        self.report.index("## AI 护栏声明"))
        self.assertLess(self.report.index("## 签署页"),
                        self.report.index("## AI 护栏声明"))

    def test_06_正文章节编号未被附录打乱(self):
        heads = [l for l in self.report.splitlines() if l.startswith("## ") and "、" in l]
        nums = [l.split("、")[0].replace("## ", "").strip() for l in heads]
        self.assertTrue(nums, "报告应存在有序号的正文章节")
        expected = ["一", "二", "三", "四", "五", "六", "七", "八", "九", "十"]
        self.assertEqual(nums, expected[:len(nums)],
                         f"正文章节编号必须从「一」起连续，实际 {nums}")
        # 附录标题（生成元数据/签署页）不得带序号
        for title in ("## 生成元数据", "## 签署页"):
            line = next(l for l in self.report.splitlines() if l.strip() == title)
            self.assertNotIn("、", line)


class TestLlmReportMetadata(unittest.TestCase):
    def test_01_LLM模式披露材料已发送外部API(self):
        result = {
            "scope": {"company": "外部模型测试公司", "business_type": "通用"},
            "use_llm": True,
            "generated_at": "2026-11-20T10:00:00",
            "defect_table": [],
            "defect_summary": {"重大缺陷": 0, "重要缺陷": 0, "一般缺陷": 0},
        }
        report = T.render_report_markdown(result)
        meta = _section(report, "## 生成元数据")
        self.assertIn("已调用", meta)
        self.assertIn("外部 API", meta)
        self.assertIn("数据出境披露", meta)
        self.assertIn("2026-11-20T10:00:00", meta)
        self.assertNotIn("材料未出本机", meta)

    def test_02_从summary_use_llm也能识别外部模型(self):
        result = {
            "scope": {"company": "信封结果公司", "business_type": "通用"},
            "summary": {"use_llm": True, "findings": 0},
            "docs": {},
        }
        report = T.render_report_markdown(result)
        meta = _section(report, "## 生成元数据")
        self.assertIn("已调用", meta)

    def test_03_元数据函数可独立渲染(self):
        meta = "\n".join(T.render_report_metadata({
            "generated_at": "2026-01-02T03:04:05", "use_llm": False}))
        self.assertIn("## 生成元数据", meta)
        self.assertIn("2026-01-02T03:04:05", meta)
        sign = "\n".join(T.render_report_signoff())
        self.assertIn("## 签署页", sign)
        self.assertIn("批准人", sign)


if __name__ == "__main__":
    unittest.main()
