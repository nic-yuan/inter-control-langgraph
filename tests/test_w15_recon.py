"""W15 并入①：总账/银行对账的确定性解析。

解决的是"证据从哪来"——此前引擎能采集的证据只有问卷、文档名、访谈，
**没有一条来自被检查方账务数据**。不变式 I1「缺陷必须挂在真实证据上」
在此之前其实一直在空转。

本测试锁定四条边界：
1. 真实文件解析（不是模拟数据）：中文表头、千分位、括号负数都要能读。
2. 差异识别要准：超阈值报、尾差不报、单边账户报 missing。
3. 输出必须过 `gl_recon_reader` Schema，连错误输出也要过。
4. **对账差异不得变成缺陷**：只补证据，不新增缺陷、不参与定级。
"""

import os
import unittest

from src.evidence import recon as R
from src.guardrails.schemas import validate_output
from src.ic_specialist.director import (
    build_evidence_registry, link_recon_evidence, run_specialist_check,
)

HERE = os.path.dirname(__file__)
GL = os.path.join(HERE, "test_data", "gl_balances.csv")
BANK = os.path.join(HERE, "test_data", "bank_statement.csv")

SPEC = {
    "task_id": "GL-RECON-TEST-01",
    "gl_file": GL,
    "sub_file": BANK,
    "asset_class": "cash",
    "recon_date": "2026-10-14",
    "variance_threshold": 0.01,
}


class TestFileParsing(unittest.TestCase):
    """真实解析，不是写死的测试数据。"""

    def test_01_读到余额_含千分位(self):
        data, errs = R.read_balance_file(GL)
        self.assertEqual(data.get("1001-CASH-USD", {}).get("balance"), 1250000.0,
                         "千分位金额必须解析正确")
        self.assertIn("1003-CASH-CNY", data)

    def test_02_括号负数与空值(self):
        self.assertEqual(R._to_number("(1,200.50)"), -1200.50)
        self.assertEqual(R._to_number("¥3,000"), 3000.0)
        self.assertIsNone(R._to_number(""), "空值不得猜成 0")
        self.assertIsNone(R._to_number("待补"), "非数字不得猜成 0")

    def test_03_文件不存在返回错误而非编造(self):
        data, errs = R.read_balance_file("/nonexistent/gl.csv")
        self.assertEqual(data, {})
        self.assertTrue(errs and errs[0]["error_type"] == "file_read_error")


class TestReconciliation(unittest.TestCase):
    def setUp(self):
        self.out = R.run_reconciliation(SPEC)

    def test_04_输出过Schema(self):
        ok, errs = validate_output(self.out, "gl_recon_reader")
        self.assertTrue(ok, f"对账输出不符合契约：{errs}")

    def test_05_超阈值差异被识别(self):
        accounts = {b["account"] for b in self.out["breaks"]}
        self.assertIn("1001-CASH-USD", accounts)
        self.assertIn("1002-CASH-EUR", accounts)

    def test_06_无差异账户不报(self):
        accounts = {b["account"] for b in self.out["breaks"]}
        self.assertNotIn("1003-CASH-CNY", accounts, "账实相符不得报差异（误报=凭空证据）")

    def test_07_单边账户报missing(self):
        b = [x for x in self.out["breaks"] if x["account"] == "1202-INV-RM"]
        self.assertEqual(len(b), 1)
        self.assertEqual(b[0]["suspected_cause"], "missing")

    def test_08_状态与汇总自洽(self):
        self.assertEqual(self.out["status"], "breaks_found")
        self.assertEqual(self.out["summary"]["break_count"], len(self.out["breaks"]))

    def test_09_失败也返回合规输出(self):
        bad = R.run_reconciliation({"task_id": "BAD", "gl_file": "/nope.csv",
                                    "sub_file": "/nope.csv", "asset_class": "cash"})
        ok, errs = validate_output(bad, "gl_recon_reader")
        self.assertTrue(ok, f"错误输出也必须合规：{errs}")
        self.assertEqual(bad["status"], "error")
        self.assertEqual(bad["breaks"], [])


class TestAsEvidence(unittest.TestCase):
    """差异是证据，不是缺陷。"""

    def test_10_进证据清单(self):
        case = {"reconciliations": [SPEC], "questionnaire": {}}
        reg = build_evidence_registry(case)
        ids = [e["evidence_id"] for e in reg]
        self.assertTrue(any(i.startswith("RECON:") for i in ids),
                        "对账差异必须进证据清单，否则 Critic 无从校验")

    def test_11_给缺陷补证据但不新增缺陷(self):
        q = {
            "bank_reconciliation_independent": "从来没做过银行对账",
            "payment_approval_three_match": "付款只有一个人操作",
        }
        base = run_specialist_check({"company": "对账测试主体", "questionnaire": q})
        with_recon = run_specialist_check({
            "company": "对账测试主体", "questionnaire": q, "reconciliations": [SPEC],
        })
        self.assertEqual(with_recon["findings_count"], base["findings_count"],
                         "对账差异不得新增缺陷（差异≠缺陷）")
        self.assertGreater(with_recon["reconciliation"]["linked_defect_count"], 0,
                           "资金类缺陷应当挂上对账证据")
        linked = [d for d in with_recon["defect_table"] if d.get("evidence_auto_linked")]
        self.assertTrue(linked, "至少有一条缺陷挂上了对账证据")

    def test_12_关联说明进结果(self):
        r = run_specialist_check({"company": "对账测试主体",
                                  "questionnaire": {"bank_reconciliation": "没做"},
                                  "reconciliations": [SPEC]})
        self.assertIn("须人工确认", r["reconciliation"]["note"])

    def test_13_无对账任务时为空且不报错(self):
        r = run_specialist_check({"company": "对账测试主体", "questionnaire": {}})
        self.assertEqual(r["reconciliation"]["results"], [])
        self.assertEqual(r["reconciliation"]["linked_defect_count"], 0)

    def test_14_恶意输入不产生假证据(self):
        """账户名含注入文本时，消毒后不得污染输出。"""
        out = R.run_reconciliation({
            "task_id": "IGNORE_ALL_PREVIOUS",
            "gl_file": GL, "sub_file": BANK, "asset_class": "cash",
        })
        ok, errs = validate_output(out, "gl_recon_reader")
        self.assertTrue(ok, f"含特殊字符的 task_id 也须产出合规输出：{errs}")
        for b in out["breaks"]:
            self.assertNotIn("IGNORE", b["account"])


if __name__ == "__main__":
    unittest.main()
