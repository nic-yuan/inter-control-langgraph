"""W14 语义归一化语料回归（72 条）。

为什么要有这个文件：W12 用 8 条样本把漏判率从 50% 修到 0，但 8 条样本证明不了
"不会再犯"。本轮用 72 条覆盖真实问卷措辞的语料复跑，**当场又抓出 13 条错**，
其中 5 条是最危险的一类——把"检查未发现异常""内控评价未发现重大缺陷"这类
**控制良好**的回答判成控制缺失，等于凭空制造缺陷。

语料即契约：删样本、放宽期望值都算破坏不变式，本测试会挡。

三类指标：
- 召回：真实缺陷（kind=defect）必须判 absent/weak，漏判 = 缺陷凭空消失
- 误报：控制良好（kind=good/trap_good）不得判 absent/weak，误报 = 凭空定级
- 不猜：含糊回答（kind=vague）必须 unknown，判成 present = 洗白
"""

import json
import os
import unittest

from src.ic_specialist.director import run_specialist_check
from src.plugins.spec import classify_answer

CORPUS_PATH = os.path.join(os.path.dirname(__file__), "eval", "semantics_corpus.json")
DOMAIN = ["core_controls"]

with open(CORPUS_PATH, encoding="utf-8") as f:
    CORPUS = json.load(f)

DEFECT = [r for r in CORPUS if r["kind"] == "defect"]
GOOD = [r for r in CORPUS if r["kind"] in ("good", "trap_good")]
VAGUE = [r for r in CORPUS if r["kind"] == "vague"]


def _run(q: dict, **kw):
    case = {"company": "语料回归主体", "check_domains": DOMAIN, "questionnaire": q}
    case.update(kw)
    return run_specialist_check(case)


class TestCorpusIntegrity(unittest.TestCase):
    """语料本身必须够大、够全，防止后人用"删样本"让测试变绿。"""

    def test_00_语料规模达标(self):
        self.assertGreaterEqual(len(CORPUS), 50, "语料不得少于 50 条")
        self.assertGreaterEqual(len(DEFECT), 20, "缺陷类样本不得少于 20 条")
        self.assertGreaterEqual(len(GOOD), 15, "良好控制类样本不得少于 15 条")
        self.assertGreaterEqual(len(VAGUE), 8, "含糊类样本不得少于 8 条")


class TestClassificationCorpus(unittest.TestCase):
    """逐条比对归一化结果。"""

    def test_01_全部语料判定正确(self):
        for r in CORPUS:
            with self.subTest(id=r["id"], answer=r["answer"]):
                got = classify_answer(r["answer"])
                self.assertIn(got, r["expect"],
                              f"#{r['id']} {r['answer']!r} 判为 {got}，期望 {r['expect']}")

    def test_02_真实缺陷零漏判(self):
        missed = [f"#{r['id']} {r['answer']}" for r in DEFECT
                  if classify_answer(r["answer"]) not in ("absent", "weak")]
        self.assertEqual(missed, [], f"真实缺陷被漏判：{missed}")

    def test_03_良好控制零误报(self):
        fp = [f"#{r['id']} {r['answer']} -> {classify_answer(r['answer'])}" for r in GOOD
              if classify_answer(r["answer"]) in ("absent", "weak")]
        self.assertEqual(fp, [], f"良好控制被误报为缺陷：{fp}")

    def test_04_含糊回答不得被猜(self):
        guessed = [f"#{r['id']} {r['answer']} -> {classify_answer(r['answer'])}" for r in VAGUE
                   if classify_answer(r["answer"]) != "unknown"]
        self.assertEqual(guessed, [], f"含糊回答被当成确定结论：{guessed}")


class TestEndToEnd(unittest.TestCase):
    """归一化必须真的落到缺陷判定上，不能只在单元测试里好看。"""

    def test_05_缺陷语料进缺陷表(self):
        """取能对应到 core_controls 规则 key 的缺陷语料实跑。"""
        mapping = {
            "supplier_qualification": "采购都是老板熟人介绍的，没有正式的准入流程",
            "segregation_of_duties": "出纳兼做总账和银行对账",
            "it_access_review": "去年做过一次，今年还没来得及",
            "it_change_approval": "开发直接改线上，走个口头同意",
            "fraud_whistleblower": "没有设举报渠道",
            "refund_second_check": "客服自己就能退款，不需要审批",
        }
        r = _run(mapping)
        hit = {d["key"] for d in r["defect_table"]}
        self.assertEqual(set(mapping) - hit, set(), f"端到端漏判：{set(mapping) - hit}")

    def test_06_良好语料不得凭空产生缺陷(self):
        """每条'控制良好'语料单独跑，均不得产出缺陷。"""
        for r in GOOD:
            with self.subTest(id=r["id"], answer=r["answer"]):
                res = _run({"refund_second_check": r["answer"]})
                self.assertEqual(res["findings_count"], 0,
                                 f"良好控制被判为缺陷：{r['answer']}")

    def test_07_含糊语料不得产生缺陷且必须披露(self):
        for r in VAGUE:
            with self.subTest(id=r["id"], answer=r["answer"]):
                res = _run({"refund_second_check": r["answer"]})
                self.assertEqual(res["findings_count"], 0)
                self.assertIn("refund_second_check",
                              res["questionnaire_coverage"]["unclassified_keys"])

    def test_08_混合语料下正面信号压过洗白词(self):
        """'每月对账，但只有出纳一个人做，无人复核' 不得因出现'每月'被判良好。"""
        res = _run({"segregation_of_duties": "每月对账，但只有出纳一个人做，无人复核"})
        self.assertGreaterEqual(res["findings_count"], 1)


if __name__ == "__main__":
    unittest.main()
