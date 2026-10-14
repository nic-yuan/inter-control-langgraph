"""W12 自由文本语义归一化 —— 防止检查引擎退化成"只认下拉框"的假阴性机器。

实测教训：改用语义归一化前，八条真实自由文本描述里只认出四条
（"财务就一个人，采购付款记账都是她做" 这类回答全部漏判）。
一台稳定输出假阴性的检查工具比直接报错更危险 —— 使用者会以为查过了。

本测试锁定两件事：
1. **召回**：口语化描述的真实缺陷必须被认出（漏判 = 缺陷凭空消失）。
2. **精度**：描述良好控制的回答不得被误报为缺陷（误报 = 凭空定级）。
"""

import unittest

from src.ic_specialist.director import run_specialist_check
from src.ic_specialist import templates as T
from src.plugins.spec import classify_answer

DOMAIN = ["core_controls"]


def _run(q: dict, **kw):
    case = {"company": "语义测试主体", "check_domains": DOMAIN, "questionnaire": q}
    case.update(kw)
    return run_specialist_check(case)


class TestClassification(unittest.TestCase):
    """归一化本身的行为。"""

    def test_01_标准取值仍可判定(self):
        """下拉框取值不得因为改语义而失效（回归保护）。"""
        for a in ("否", "无", "没有", "未建立", "未分离", "未"):
            with self.subTest(a):
                self.assertIn(classify_answer(a), ("absent", "weak"))
        for a in ("是", "有独立评审", "已建立", "每季度复核"):
            with self.subTest(a):
                self.assertEqual(classify_answer(a), "present", f"{a} 应判为存在")

    def test_02_空回答不判定(self):
        self.assertEqual(classify_answer(""), "unknown")
        self.assertEqual(classify_answer(None), "unknown")
        self.assertEqual(classify_answer("   "), "unknown")

    def test_03_含糊回答判为无法判定(self):
        """答非所问不得被猜成"有"或"没有"。"""
        for a in ("一般没问题", "视情况安排", "不清楚", "应该没问题吧"):
            with self.subTest(a):
                self.assertEqual(classify_answer(a), "unknown")

    def test_04_有但不足判为weak(self):
        """过期/口头/兼岗属于"有等于没有"，必须按缺陷处理。"""
        for a in ("去年做过一次，今年还没来得及", "走个口头同意", "凭经验，没查过"):
            with self.subTest(a):
                self.assertIn(classify_answer(a), ("absent", "weak"))

    def test_05_否定对象而非控制的说法不算缺失(self):
        self.assertNotEqual(classify_answer("复核无异常，无需整改"), "absent")


class TestFreeTextRecall(unittest.TestCase):
    """真实口语化描述必须被认出。"""

    FREE_TEXT = {
        "supplier_qualification": "采购都是老板熟人介绍的，没有正式的准入流程",
        "segregation_of_duties": "财务就一个人，采购付款记账都是她做",
        "it_access_review": "去年做过一次，今年还没来得及",
        "it_change_approval": "开发直接改线上，走个口头同意",
        "fraud_whistleblower": "没有设举报渠道",
        "vat_registration": "欧洲站还没注册VAT",
        "ip_screening": "选品的时候凭经验，没查过专利",
        "refund_second_check": "客服自己就能退款",
    }

    def test_06_自由文本零漏判(self):
        r = _run(self.FREE_TEXT)
        hit = {d["key"] for d in r["defect_table"]}
        missed = set(self.FREE_TEXT) - hit
        self.assertEqual(missed, set(), f"真实缺陷被漏判：{missed}")

    def test_07_良好控制不误报(self):
        good = {
            "supplier_qualification": "有独立评审，每季度复核供应商名录",
            "segregation_of_duties": "已分离，采购与付款由不同岗位执行",
            "it_access_review": "每季度执行一次用户权限复核，有书面记录",
            "it_change_approval": "变更均经审批并测试后上线",
            "fraud_whistleblower": "已设立匿名举报热线",
            "vat_registration": "已注册目的国VAT",
            "ip_screening": "上架前有知识产权筛查，有专人负责",
            "refund_second_check": "退款需二次复核后执行",
            "management_override_risk": "不存在管理层凌驾迹象",
        }
        r = _run(good)
        self.assertEqual(r["findings_count"], 0,
                         f"良好控制被误报为缺陷：{[d['key'] for d in r['defect_table']]}")

    def test_08_正向规则不被否定词误触发(self):
        """'不存在管理层凌驾' 不得被 '存在' 命中。"""
        r = _run({"management_override_risk": "不存在管理层凌驾于内控之上的迹象"})
        self.assertEqual(r["findings_count"], 0)
        r2 = _run({"management_override_risk": "存在，董事长可直接改账"})
        self.assertEqual(r2["findings_count"], 1)


class TestUnclassifiedDisclosure(unittest.TestCase):
    """无法判定的回答必须披露，不得静默跳过。"""

    def test_09_无法判定项进覆盖率(self):
        r = _run({"it_access_review": "由IT部门视情况安排",
                  "refund_second_check": "已建立二次复核"})
        self.assertIn("it_access_review",
                      r["questionnaire_coverage"]["unclassified_keys"])
        self.assertNotIn("refund_second_check",
                         r["questionnaire_coverage"]["unclassified_keys"])

    def test_10_无法判定项进报告(self):
        r = _run({"it_access_review": "由IT部门视情况安排"})
        md = T.render_report_markdown(r)
        self.assertIn("it_access_review", md)
        self.assertIn("无法自动判定", md)
        self.assertIn("不代表控制有效", md)


if __name__ == "__main__":
    unittest.main()
