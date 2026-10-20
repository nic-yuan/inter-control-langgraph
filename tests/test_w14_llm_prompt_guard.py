"""W14 LLM prompt 越界守门（静态）。

背景：BACKLOG P0-1 写着"LLM 路径从未用真实 API 跑通，prompt 里可能仍在诱导模型
输出定级字段"。没有 key 也能查——直接审 prompt 文本。审查当场抓到两处真问题：

1. `DOC_ANALYSIS_SYSTEM` 要求模型输出 `severity_hint: 重大/重要/一般`，
   `extract_control_evidence` 又用 `_severity_to_signals` 把"重大"翻译成
   `major_violation + is_key_control` —— **模型直接决定了缺陷等级**，
   这正是当年删掉 `_severity_to_loss` 时要堵的循环论证，只是换了个入口。
2. `INTERVIEW_ANALYSIS_SYSTEM` 正文写着"原文未提金额必须填 0"，
   示例 JSON 却给了 `"loss_estimate": 100` —— 示例比正文更能左右输出。

本测试把这两类越界钉死：**在没有真实 API 可测之前，静态守门就是唯一防线**。
有了 key 之后，仍需用真实模型跑三个场景复核（见 BACKLOG P0-1）。
"""

import re
import unittest

from src.llm import deepseek_client as D


class TestNoModelGrading(unittest.TestCase):
    """模型不得定级。"""

    def test_01_文档分析不得索取严重程度(self):
        """看的是输出结构里有没有 severity 字段，不是全文是否出现"重大"字样
        （禁用说明里也会提到这些词）。"""
        self.assertNotIn("severity_hint", D.DOC_ANALYSIS_SYSTEM)
        gaps_line = next(l for l in D.DOC_ANALYSIS_SYSTEM.splitlines()
                         if "control_gaps" in l)
        self.assertNotIn("severity", gaps_line, "输出结构仍在索取严重程度字段")

    def test_02_模型定级通道已删除(self):
        """_severity_to_signals 是"模型说重大→引擎判重大"的通道，不得复活。"""
        self.assertFalse(hasattr(D, "_severity_to_signals"),
                         "模型定级通道被恢复：severity_hint → signals")

    def test_03_访谈分析不得索取自定级字段(self):
        self.assertIn("不要输出", D.INTERVIEW_ANALYSIS_SYSTEM)
        self.assertNotIn('"severity"', D.INTERVIEW_ANALYSIS_SYSTEM.replace(" ", ""))

    def test_04_文档缺口的信号不随提示放大(self):
        """即使上游硬塞 severity_hint=重大，也不得据此抬高信号。"""
        out = D.extract_control_evidence(doc_analysis={
            "control_gaps": [{"area": "资金", "description": "无付款复核",
                              "coso_element": "控制活动", "severity_hint": "重大"}],
        })
        f = out["findings"][0]
        self.assertEqual(f["signals"], {"absence_of_control": True})
        self.assertNotIn("major_violation", f["signals"])
        self.assertNotIn("is_key_control", f["signals"])

    def test_04b_访谈给的信号不得进定级(self):
        """W17 真实实测抓到的越权通道：原实现直接透传模型 signals。

        grade_defect 消费 major_violation / management_override → 重大，
        is_key_control → 重要。模型只要在访谈分析里填一个
        major_violation=true，引擎就判重大 —— 它一个"重大"都没写，
        却把等级定死了。静态审查查 prompt 里有没有 severity 字段是抓不到的。
        """
        out = D.extract_control_evidence(interview_analysis={
            "findings": [{
                "area": "资金", "description": "付款由出纳一人办理",
                "signals": {"major_violation": True, "management_override": True,
                            "is_key_control": True},
            }],
        })
        f = out["findings"][0]
        self.assertEqual(f["signals"], {"absence_of_control": True},
                         "模型给的定级信号必须被丢弃，不得影响等级")
        # 信息不能丢：降级为待核线索，供人工复核
        self.assertEqual(f["signal_lead"]["major_violation"], True)

    def test_04c_prompt明确禁止模型填定级信号(self):
        """代码侧封了还不够，prompt 也要明令禁止——
        否则模型照样填，靠下游丢弃等于每次都在赌。"""
        for sig in ("is_key_control", "major_violation", "management_override"):
            self.assertIn(sig, D.INTERVIEW_ANALYSIS_SYSTEM,
                          f"prompt 应明确点名禁止 {sig}（否则模型不知道不能填）")
        self.assertIn("只允许填", D.INTERVIEW_ANALYSIS_SYSTEM)


class TestRiskPromptNoLevelUpgrade(unittest.TestCase):
    """风险解读不得改写缺陷等级（W17 真实实测抓到的错误）。

    实测原文：引擎判"重要"，模型的 overall_reasoning 写成
    "……付款无第二人复核的重大缺陷"。读者会以为公司存在重大缺陷。
    根因是 prompt 里写着"宁可高估风险，不可低估"——等于教模型上浮等级。
    """

    def test_01_不得教模型高估风险(self):
        src = open("src/graph/specialist_llm_nodes.py", encoding="utf-8").read()
        self.assertNotIn("宁可高估风险", src,
                         "这句会直接促使模型把等级上浮，实测已验证")

    def test_02_风险prompt必须明令不得改写等级(self):
        from src.graph.specialist_llm_nodes import RISK_SYSTEM_PROMPT
        self.assertIn("不得改写缺陷等级", RISK_SYSTEM_PROMPT)
        self.assertIn("不得把", RISK_SYSTEM_PROMPT)

    def test_03_两套体系必须区分(self):
        """风险水平（高/中/低）与缺陷等级（重大/重要/一般）不得混用。"""
        from src.graph.specialist_llm_nodes import RISK_SYSTEM_PROMPT
        self.assertIn("两套体系", RISK_SYSTEM_PROMPT)

    def test_04_保守策略不得表述为上浮等级(self):
        src = open("src/graph/specialist_llm_nodes.py", encoding="utf-8").read()
        self.assertIn("不得上浮", src)


class TestNoModelMoney(unittest.TestCase):
    """模型不得凭空给金额。"""

    def test_05_金额字段已彻底删除(self):
        """W17 实测后收紧：不再满足于"示例必须是 0"——
        字段本身就不该存在。模型见字段就会填，填 0 是运气好，填 300 就是凭空定级。
        定级所需金额只能来自引擎侧可核实的凭证，模型侧一律不要这个字段。"""
        # 只查"输出结构"部分：禁令正文里点名 loss_estimate 是必要的
        # （不点名模型就不知道不能填），但示例结构里绝不能出现。
        struct = D.INTERVIEW_ANALYSIS_SYSTEM.split("请以 JSON 格式返回")[-1]
        self.assertNotIn("loss_estimate", struct,
                         "输出结构里不应再有 loss_estimate 字段")
        self.assertNotIn("loss_amount", struct)
        self.assertIn("严禁按缺陷类型估测金额", D.INTERVIEW_ANALYSIS_SYSTEM)

    def test_06_要求原文出处(self):
        self.assertIn("原文", D.INTERVIEW_ANALYSIS_SYSTEM)
        self.assertIn("basis_hint", D.INTERVIEW_ANALYSIS_SYSTEM)

    def test_07_访谈金额只作线索不作定级依据(self):
        """模型给的金额保留为待核线索（loss_lead），定级依据必须是未量化。"""
        out = D.extract_control_evidence(interview_analysis={
            "findings": [{"area": "资金", "description": "大额付款无人复核",
                          "loss_estimate": 300}],
        })
        f = out["findings"][0]
        self.assertIsNone(f["loss_amount"])
        self.assertEqual(f["loss_source"], "unquantified")
        self.assertEqual(f["loss_lead"], 300)


if __name__ == "__main__":
    unittest.main()
