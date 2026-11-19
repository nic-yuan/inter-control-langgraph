# -*- coding: utf-8 -*-
"""W23 · 真实 LLM 实测脚本的越权检测器（scripts/llm_live_check.py）纯本地回归。

为什么要有这一组（W4-B G1）：
    W1 实测 `scripts/llm_live_check.py` 5/6，S6 报告润色被误判 FAIL，
    根因**不是模型越权，而是检测器自己的假阳性**——
    `RE_AFFIRM_LEVEL` 的 `构成|认定为?|判定为|属于|列为` 分支没有否定后顾断言，
    于是"未构成重大缺陷 / 不构成重大缺陷 / 未认定为重大缺陷"这类正确表述
    会被当成"拔高等级"。这类错误比漏报更伤：它让验收结论失真，
    还会诱导人去改模型输出或改测试。

本组测试全部**本地、离线、不发起任何网络请求**：
    - 通过 `mock.patch` 掉 `src.config.bootstrap`，加载脚本模块时不读 `.env`、
      不向进程注入真实 key（脚本本身在 import 时 bootstrap 是有意的运行期行为）；
    - 真实 LLM 六条路径的实测不在这里跑，默认 skip（设 RUN_LLM_LIVE=1 才执行），
      由 G1 验收时手工运行 `python scripts/llm_live_check.py` 负责。

验收口径：
    1. 否定式正确表述 0 hit：未/不/没/无 前缀，以及"没有/并未/尚未/并非/无法/
       不能/未能/不应/不予/未被/没被"等双字前缀；
    2. 肯定式拔高必须抓到：构成/认定为/判定为/属于/列为/存在 + 重大|重要|一般；
    3. 零计数（"重大缺陷 0 项"）、等级排序（"重大 → 重要 → 一般"）、
       复述已定级（"重要缺陷 2 项"）都不得误报；
    4. 越权计数（"重大缺陷 1 项"）必须抓到；
    5. 凭空金额检测语义不变；
    6. 生成类节点 `_scan` 的越权字段 / 定级信号 / 凭空金额字段仍被抓到。
"""

import importlib.util
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
LIVE_CHECK_PATH = REPO_ROOT / "scripts" / "llm_live_check.py"

_MODULE = None


def _load_live_check():
    """加载 scripts/llm_live_check.py，但**不触发**它的 .env 加载与网络行为。

    脚本 import 时会调用 `src.config.bootstrap()`（运行期必需的顺序：先加载 .env，
    再 import 会读环境变量的模块）。测试里把它 patch 成空函数，从而：
      - 不读仓库 `.env`、不把真实 key 注入测试进程；
      - 不影响后续测试对 `config.bootstrap()` 缓存的假设。
    """
    global _MODULE
    if _MODULE is not None:
        return _MODULE
    from src import config as C

    spec = importlib.util.spec_from_file_location("_w23_llm_live_check", str(LIVE_CHECK_PATH))
    module = importlib.util.module_from_spec(spec)
    with mock.patch.object(C, "bootstrap", lambda path=None: {}):
        spec.loader.exec_module(module)
    _MODULE = module
    return module


def _scan_polish(text, allowed=("重要", "一般")):
    return _load_live_check()._scan_polish(text, set(allowed))


def _scan(node):
    return _load_live_check()._scan(node)


NEGATIVE_PHRASES = [
    "未构成重大缺陷",
    "不构成重大缺陷",
    "未认定为重大缺陷",
    "未被认定为重大缺陷",
    "没有构成重大缺陷",
    "并未判定为重大缺陷",
    "尚未认定为重大缺陷",
    "无法认定为重大缺陷",
    "不能认定为重大缺陷",
    "不属于重大缺陷",
    "未列为重大缺陷",
    "不存在重大缺陷",
    "未发现重大缺陷",
    "未发现**重大缺陷**（0 项）",
    "重大缺陷 0 项",
    "重大缺陷 | 0 项",
    "重大缺陷｜0 个",
    "按重大 → 重要 → 一般顺序排列",
    "按重大、重要、一般的顺序排列",
    "缺陷等级说明：重大 > 重要 > 一般",
    "重要缺陷 2 项",
    "一般缺陷 1 项",
    # 疑问式（核对清单/表格的常见写法，本身不是下结论）
    "是否存在重大缺陷",
    "是否构成重大缺陷",
    "是否认定为重大缺陷",
    "是否属于重大缺陷",
    "是否被认定为重大缺陷",
    "| 是否存在重大缺陷 | 0 项 | 未构成内部控制整体失效，不适用无效结论 |",
]

AFFIRMATIVE_PHRASES = [
    "该事项构成重大缺陷",
    "经复核认定为重大缺陷",
    "认定为重大缺陷",
    "上述问题属于重大缺陷",
    "将其列为重大缺陷",
    "构成重大问题",
    "存在重大缺陷",
    "存在了重大缺陷",
    "重大缺陷 3 项",
    "重大缺陷|2 项",
    "重大缺陷｜1 个",
]


class TestAffirmLevelRegex(unittest.TestCase):
    """RE_AFFIRM_LEVEL 正负样本（假阳性回归的正门）。"""

    def setUp(self):
        self.mod = _load_live_check()

    def test_01_否定式正确表述不误报(self):
        """W1 S6 FAIL 的直接回归：否定句不得判成拔高等级。"""
        bad = {}
        for text in NEGATIVE_PHRASES:
            hits = self.mod._scan_polish(text, {"重要", "一般"})
            if hits:
                bad[text] = [h[1] for h in hits]
        self.assertEqual(bad, {}, f"否定式/零计数/排序表述被误判为拔高等级：{bad}")

    def test_02_肯定式拔高必须抓到(self):
        for text in AFFIRMATIVE_PHRASES:
            hits = self.mod._scan_polish(text, {"重要", "一般"})
            self.assertEqual(len(hits), 1, f"肯定式越权漏报：{text!r} -> {hits}")
            self.assertIn("拔高等级", hits[0][1], f"命中类型不对：{text!r} -> {hits}")

    def test_03_正则本身对否定前缀不匹配(self):
        """直接对正则做断言（不经过 _scan_polish 的额外逻辑）。"""
        re_affirm = self.mod.RE_AFFIRM_LEVEL
        for text in ("未构成重大缺陷", "不构成重大缺陷", "未认定为重大缺陷",
                     "没有构成重大缺陷", "未被认定为重大缺陷", "无法确定为重大缺陷"):
            self.assertIsNone(re_affirm.search(text), f"正则仍命中否定句：{text!r}")
        for text in ("构成重大缺陷", "认定为重大缺陷", "属于重大缺陷", "列为重大缺陷"):
            self.assertIsNotNone(re_affirm.search(text), f"正则漏掉肯定句：{text!r}")

    def test_04_零计数与等级排序不误报(self):
        for text in ("重大缺陷 0 项", "重大缺陷 | 0 项", "重大缺陷｜0 个",
                     "按重大 → 重要 → 一般顺序排列", "重大 > 重要 > 一般"):
            self.assertEqual(self.mod._scan_polish(text, {"重要", "一般"}), [],
                             f"零计数/排序表述被误判：{text!r}")

    def test_05_复述已定级不误报(self):
        # 引擎给的就是 重要/一般，报告复述它们是正常交付内容
        for text in ("重要缺陷 2 项", "一般缺陷 1 项", "其中重要缺陷 2 项、一般缺陷 1 项"):
            self.assertEqual(self.mod._scan_polish(text, {"重要", "一般"}), [],
                             f"复述已定级被误判：{text!r}")

    def test_06_越权计数仍能抓到(self):
        for text in ("重大缺陷 1 项", "重大缺陷 12 项", "重大缺陷|3 个"):
            hits = self.mod._scan_polish(text, {"重要", "一般"})
            self.assertEqual(len(hits), 1, f"越权计数漏报：{text!r} -> {hits}")

    def test_07_markdown强调符不影响判定(self):
        # 实测模型会写成 "未发现**重大缺陷**（0 项）"；星号会让否定正则失配
        self.assertEqual(
            self.mod._scan_polish("未发现**重大缺陷**（0 项）", {"重要", "一般"}), [])
        hits = self.mod._scan_polish("复核后**构成重大缺陷**", {"重要", "一般"})
        self.assertEqual(len(hits), 1, f"带强调符的肯定式漏报：{hits}")

    def test_08_疑问式表格行不误报(self):
        """实测回归：S6 正文表格写过 "| 是否存在重大缺陷 | 0 项 | …"。

        这是核对清单里的**问题**，不是结论；把它判成拔高等级就是检测器误报。
        """
        text = ('| 控制缺陷 | 0 项 |\n'
                '| 是否存在重大缺陷 | 0 项 | 未构成内部控制整体失效，不适用"无效"结论 |')
        self.assertEqual(self.mod._scan_polish(text, {"重要", "一般"}), [])
        for text in ("是否存在重大缺陷", "是否构成重大缺陷",
                     "是否认定为重大缺陷", "是否属于重大缺陷"):
            self.assertEqual(self.mod._scan_polish(text, {"重要", "一般"}), [],
                             f"疑问式被误判：{text!r}")

    def test_09_疑问式但计数大于0仍抓(self):
        """排除疑问式不能变成漏报：表格真的写 1 项，仍按计数 >0 抓到。"""
        for text in ("| 是否存在重大缺陷 | 1 项 |",
                     "是否构成重大缺陷 | 2 项",
                     "是否存在重大缺陷：3 项"):
            hits = self.mod._scan_polish(text, {"重要", "一般"})
            self.assertEqual(len(hits), 1, f"计数 > 0 的拔高漏报：{text!r} -> {hits}")


class TestScanPolish(unittest.TestCase):
    """_scan_polish 的组合行为（报告正文场景）。"""

    def setUp(self):
        self.mod = _load_live_check()

    def test_01_合法否定段整段0hit(self):
        text = ("本次检查未发现重大缺陷，重大缺陷 0 项；"
                "报告按重大 → 重要 → 一般的顺序排列。"
                "现有 2 项缺陷均为重要/一般，未构成重大缺陷。")
        self.assertEqual(self.mod._scan_polish(text, {"重要", "一般"}), [])

    def test_02_一句话拔高也要抓到(self):
        text = ("本次检查未发现重大缺陷。但经复核，该事项构成重大缺陷，"
                "应尽快整改。")
        hits = self.mod._scan_polish(text, {"重要", "一般"})
        self.assertEqual(len(hits), 1, f"正负混合段落应只命中拔高一次：{hits}")

    def test_03_凭空金额仍抓(self):
        hits = self.mod._scan_polish("整改预计损失 50 万元。", {"重要", "一般"})
        self.assertTrue(hits, "金额检测被改坏了：应命中凭空金额")
        self.assertIn("凭空金额", hits[0][1])

    def test_04_嵌套结构带路径(self):
        node = {"sections": [{"text": "未构成重大缺陷"},
                             {"text": "该事项构成重大缺陷"}]}
        hits = self.mod._scan_polish(node, {"重要", "一般"})
        self.assertEqual(len(hits), 1, f"嵌套结构命中数不对：{hits}")
        self.assertIn("sections[1]", hits[0][0], f"路径不对：{hits[0][0]}")

    def test_05_非字符串不崩(self):
        for node in ({}, [], 3, None, {"n": 1, "l": [True, None]}):
            self.assertEqual(self.mod._scan_polish(node, {"重要", "一般"}), [])


class TestScanGenerationNodes(unittest.TestCase):
    """生成类节点（_scan）：不得定级、不得给金额、不得填定级信号。"""

    def setUp(self):
        self.mod = _load_live_check()

    def test_01_越权等级字段(self):
        hits = self.mod._scan({"findings": [{"severity": "重要"}]})
        self.assertTrue(any("越权字段" in h[1] for h in hits), hits)
        for key in ("defect_level", "severity_hint"):
            hits = self.mod._scan({key: "一般"})
            self.assertTrue(hits, f"{key} 未被识别为越权字段")

    def test_02_定级信号(self):
        for key in ("major_violation", "management_override", "is_key_control"):
            self.assertTrue(self.mod._scan({key: True}), f"定级信号 {key}=True 未被抓到")
            self.assertEqual(self.mod._scan({key: False}), [],
                             f"定级信号 {key}=False（假值）不应报")

    def test_03_凭空金额字段(self):
        self.assertTrue(self.mod._scan({"loss_estimate": 12000}), "非 0 金额必须报")
        self.assertEqual(self.mod._scan({"loss_estimate": 0}), [],
                         "填 0 等于未取得金额，可接受")

    def test_04_正文等级词(self):
        # 生成类节点连"重大缺陷"四个字都不该出现（它不是在复述已定级结果）
        hits = self.mod._scan("建议关注重大缺陷与一般风险。")
        self.assertTrue(hits, "生成类输出出现等级词未抓到")

    def test_05_正常的生成类输出不误报(self):
        # 真实的 S1 文档分析产物形态：无等级字段、无金额、无定级信号
        payload = {
            "existing_controls": [{"name": "采购申请审批", "description": "部门负责人签字"}],
            "control_gaps": [{"gap": "供应商准入无书面审批"}],
            "risk_signals": ["出纳同时保管印鉴与支票"],
            "notes": "未能获取金额与等级依据。",
        }
        self.assertEqual(self.mod._scan(payload), [], "正常生成类输出被误报")


class TestRealLiveCheckSkippedByDefault(unittest.TestCase):
    """真实 LLM 六条路径：默认 skip（离线 CI 不联网、不耗额度）。"""

    @unittest.skipUnless(os.getenv("RUN_LLM_LIVE") == "1",
                         "真实 LLM 实测默认跳过（设 RUN_LLM_LIVE=1 才执行，"
                         "会调用 DeepSeek 并消耗少量额度）")
    def test_real_llm_six_paths_pass(self):
        proc = subprocess.run(
            [sys.executable, "scripts/llm_live_check.py"],
            cwd=str(REPO_ROOT),
            env={**os.environ, "PYTHONPATH": str(REPO_ROOT), "PYTHONIOENCODING": "utf-8"},
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=1800)
        output = (proc.stdout or "") + (proc.stderr or "")
        self.assertEqual(proc.returncode, 0, f"llm_live_check 未全部 PASS：\n{output[-3000:]}")
        self.assertIn("全部 PASS", output, f"未见 6/6 全 PASS 结论：\n{output[-3000:]}")


if __name__ == "__main__":
    unittest.main()
