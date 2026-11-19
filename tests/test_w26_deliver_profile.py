"""W7-A 交付包档位（core/full）+ Excel 台账回归测试。

验收要点：
1. core 档（CLI 默认）恰好产出 9 件核心 md + README.md + result.json：
   - 不含 12 产出质量评分、不含 10 政策雷达独立文件（并入 07 报告附录）；
   - 不含 08 管理层回复 / 11 内控制度 / 14 证据清单 / 13 看板（后者需 --with-dashboard）。
2. full 档保持 W9 以来的完整交付包行为（12/13/8/11/14 等齐全），且 core/full 的
   非政策雷达文档内容一致（core 的 07 = full 的 07 + 政策雷达附录）。
3. 兼容：`build_package(case, out)` 两参旧调用仍等价 full（W9 回归测试依赖）。
4. Excel：缺陷台账/整改跟踪表可被 openpyxl 打开，列头正确、冻结首行、表头深色底；
   空数据返回只有表头的合法 xlsx（不抛错）；多案例/单案例、数字与日期类型安全。
5. CLI：`--profile core|full`、`--with-dashboard` 可解析并生效。

测试全部使用 tmp 目录与确定性 use_llm=False 链路，不写仓库 data/。
"""

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_REPO_ROOT, "scripts")
for _p in (_REPO_ROOT, _SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from openpyxl import load_workbook  # noqa: E402

from src.exporters.excel_ledger import (  # noqa: E402
    DEFECT_COLUMNS,
    TRACKER_COLUMNS,
    export_defect_ledger,
    export_rectification_tracker,
)
from src.ic_specialist.director import run_specialist_check  # noqa: E402


def _deliver():
    """延迟导入 scripts/deliver.py，并撤销其 bootstrap() 对 os.environ 的污染。

    deliver.py 是脚本入口，import 时会 bootstrap() 加载仓库 .env；若在测试模块
    顶部直接 import，pytest 收集阶段就会把 DEEPSEEK_MODEL 等变量写进进程环境，
    导致后续 test_w20_config「业务开关默认值」变成红灯。这里导入后立即还原
    环境快照——交付包生成不依赖 .env（use_llm=False）。
    """
    global _DELIVER_MODULE
    if _DELIVER_MODULE is None:
        env_snapshot = dict(os.environ)
        try:
            import deliver as deliver_module
        finally:
            os.environ.clear()
            os.environ.update(env_snapshot)
        _DELIVER_MODULE = deliver_module
    return _DELIVER_MODULE


_DELIVER_MODULE = None

# 客户交付最小集（W7-A R3）：9 件核心 md（文件名精确断言）
CORE_MD = (
    "00_检查方案.md",
    "01_风险控制矩阵.md",
    "02_穿行测试底稿.md",
    "03_抽样测试记录.md",
    "04_缺陷认定表.md",
    "05_整改建议书.md",
    "06_整改验证报告.md",
    "07_专项检查报告.md",
    "09_整改跟踪台账.md",
)
FULL_ONLY = (
    "08_管理层回复函.md",
    "10_政策雷达提示.md",
    "11_内控制度.md",
    "12_产出质量评分.md",
    "13_内控量化看板.md",
    "14_证据清单.md",
)

# 一个能同时产出 9 件核心与 full 额外件（内控制度走 S8）的确定性用例
PACKAGE_CASE = {
    "company": "交付包档位测试公司",
    "business_type": "通用",
    "has_existing_system": False,
    "check_domains": ["core_controls"],
    "questionnaire": {
        "segregation_of_duties": "否",
        "it_access_review": "无",
        "vat_registration": "未注册",
        "ip_screening": "否",
        "data_security_control": "否",
        "refund_second_check": "否",
    },
}


def _md_files(files) -> set:
    """交付文档 md（README.md 是索引，不计入 9 件核心）。"""
    return {f for f in files if f.endswith(".md") and f != "README.md"}


class TestCoreProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="w26-core-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.out = os.path.join(cls.tmp, "core")
        cls.info = _deliver().build_package(PACKAGE_CASE, cls.out, "core")
        cls.files = set(os.listdir(cls.out))

    def test_01_core恰好9件md加README与result(self):
        self.assertEqual(self.info["profile"], "core")
        self.assertEqual(_md_files(self.files), set(CORE_MD),
                         f"core 档 md 清单不符：{sorted(self.files)}")
        self.assertEqual(len(_md_files(self.files)), 9)
        self.assertIn("README.md", self.files)
        self.assertIn("result.json", self.files)
        self.assertEqual(len(self.files), 11, f"core 档应恰好 11 个文件：{sorted(self.files)}")
        self.assertEqual(self.info["files"], 11)

    def test_02_质量评分与政策雷达不独立成文(self):
        self.assertNotIn("12_产出质量评分.md", self.files,
                         "质量评分属内部工作底稿，不得随 core 交付包提供")
        self.assertNotIn("10_政策雷达提示.md", self.files,
                         "政策雷达应并入报告附录，不再独立成文")

    def test_03_可选文件默认不出(self):
        for name in ("08_管理层回复函.md", "11_内控制度.md",
                     "14_证据清单.md", "13_内控量化看板.md"):
            self.assertNotIn(name, self.files, f"core 默认不应包含 {name}")

    def test_04_政策雷达并入报告附录(self):
        report = open(os.path.join(self.out, "07_专项检查报告.md"), encoding="utf-8").read()
        self.assertIn("政策雷达", report)
        self.assertIn("附录", report)
        self.assertIn("## 附录：政策雷达", report)

    def test_05_README索引与核心内容(self):
        readme = open(os.path.join(self.out, "README.md"), encoding="utf-8").read()
        for name in CORE_MD:
            self.assertIn(name, readme, f"README 索引缺少 {name}")
        self.assertNotIn("12_产出质量评分.md", readme)
        # 质量评分移出交付包：README 也不得展示分数
        self.assertNotIn("产出质量评分：", readme)

    def test_06_result_json可解析且含底稿数据(self):
        with open(os.path.join(self.out, "result.json"), encoding="utf-8") as f:
            result = json.load(f)
        self.assertIn("defect_table", result)
        self.assertIn("effectiveness_rating", result)
        self.assertTrue(result.get("defect_table"), "用例应有缺陷，否则不足以验证交付包")

    def test_07_内部质量分仍在返回值里_供控制台提示(self):
        self.assertIsNotNone(self.info["quality"])
        self.assertIn(self.info["verdict"], ("可交付", "需补充后交付", "不可交付"))
        self.assertTrue(self.info["rating"])


class TestCoreWithDashboard(unittest.TestCase):
    def test_08_with_dashboard才出13看板(self):
        tmp = tempfile.mkdtemp(prefix="w26-dash-")
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "core-dash")
        info = _deliver().build_package(PACKAGE_CASE, out, "core", with_dashboard=True)
        files = set(os.listdir(out))
        self.assertIn("13_内控量化看板.md", files)
        self.assertIn("13_内控量化看板.md", info["md_files"])
        self.assertEqual(len(_md_files(files)), 10)
        self.assertEqual(len(files), 12)


class TestFullProfile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="w26-full-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.core_out = os.path.join(cls.tmp, "core")
        cls.full_out = os.path.join(cls.tmp, "full")
        cls.core_info = _deliver().build_package(PACKAGE_CASE, cls.core_out, "core")
        cls.full_info = _deliver().build_package(PACKAGE_CASE, cls.full_out, "full")
        cls.core_files = set(os.listdir(cls.core_out))
        cls.full_files = set(os.listdir(cls.full_out))

    def test_09_full包含全部既有交付物(self):
        self.assertEqual(self.full_info["profile"], "full")
        for name in CORE_MD + FULL_ONLY:
            self.assertIn(name, self.full_files, f"full 档缺少 {name}")
        self.assertIn("README.md", self.full_files)
        self.assertIn("result.json", self.full_files)
        # W9 以来完整包：15 类 md + README + result.json
        self.assertEqual(len(_md_files(self.full_files)), 15)
        self.assertEqual(len(self.full_files), 17)
        self.assertEqual(self.full_info["files"], 17)

    def test_10_full与core非政策雷达文档内容一致(self):
        """回归：core 不是另写一套，除 07 附录外与 full 逐字节一致。

        报告里有"生成时间"（秒级），core/full 是两次独立运行，比较前先剔除该行。
        """
        def strip_volatile(text: str) -> str:
            return "\n".join(line for line in text.splitlines() if "生成时间" not in line)

        for name in CORE_MD:
            core_path = os.path.join(self.core_out, name)
            full_path = os.path.join(self.full_out, name)
            with open(core_path, encoding="utf-8") as f:
                core_text = strip_volatile(f.read())
            with open(full_path, encoding="utf-8") as f:
                full_text = strip_volatile(f.read())
            if name == "07_专项检查报告.md":
                self.assertTrue(
                    core_text.startswith(full_text.rstrip()),
                    "core 的报告应是在 full 报告后追加政策雷达附录")
                self.assertIn("附录：政策雷达", core_text)
            else:
                self.assertEqual(core_text, full_text, f"{name} core/full 内容不一致")

    def test_11_旧两参调用等价full_兼容W9(self):
        out = os.path.join(self.tmp, "legacy")
        info = _deliver().build_package(PACKAGE_CASE, out)
        self.assertEqual(info["profile"], "full")
        self.assertEqual(set(os.listdir(out)), self.full_files,
                         "build_package(case, out) 两参调用必须保持完整包行为")

    def test_12_档位常量口径(self):
        mod = _deliver()
        self.assertEqual(mod.DEFAULT_PROFILE, "core", "客户命令行默认必须是 core")
        self.assertEqual(tuple(mod.PROFILES), ("core", "full"))
        self.assertEqual(len(mod.CORE_DOC_FILES), 9)
        self.assertEqual([name for name, _key in mod.CORE_DOC_FILES],
                         [name[:-3] for name in CORE_MD])

    def test_13_未知档位被拒绝(self):
        with self.assertRaises(ValueError):
            _deliver().build_package(PACKAGE_CASE, os.path.join(self.tmp, "bad"), "mini")


class TestCliProfile(unittest.TestCase):
    def _run(self, *args):
        env = dict(os.environ)
        env["PYTHONPATH"] = _REPO_ROOT
        env["PYTHONIOENCODING"] = "utf-8"
        return subprocess.run(
            [sys.executable, os.path.join(_SCRIPTS, "deliver.py"), *args],
            cwd=_REPO_ROOT, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180)

    def test_14_package_help含档位参数(self):
        proc = self._run("package", "--help")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("--profile", proc.stdout)
        self.assertIn("--with-dashboard", proc.stdout)
        self.assertIn("core", proc.stdout)

    def test_15_cli默认core可生成9件核心(self):
        tmp = tempfile.mkdtemp(prefix="w26-cli-")
        self.addCleanup(shutil.rmtree, tmp, True)
        case_path = os.path.join(tmp, "case.json")
        with open(case_path, "w", encoding="utf-8") as f:
            json.dump(PACKAGE_CASE, f, ensure_ascii=False)
        out = os.path.join(tmp, "pkgs")
        proc = self._run("package", "--case", case_path, "--out", out)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        files = set(os.listdir(out))
        self.assertEqual(_md_files(files), set(CORE_MD))
        self.assertEqual(len(files), 11)
        self.assertIn("档位 core", proc.stdout)
        self.assertIn("不随包交付", proc.stdout)

    def test_16_非法档位退出码非零(self):
        tmp = tempfile.mkdtemp(prefix="w26-cli-bad-")
        self.addCleanup(shutil.rmtree, tmp, True)
        case_path = os.path.join(tmp, "case.json")
        with open(case_path, "w", encoding="utf-8") as f:
            json.dump(PACKAGE_CASE, f, ensure_ascii=False)
        proc = self._run("package", "--case", case_path, "--out",
                         os.path.join(tmp, "out"), "--profile", "mini")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("invalid choice", (proc.stdout + proc.stderr))


# ---------------------------------------------------------------------------
# Excel 台账
# ---------------------------------------------------------------------------

def _result(**questionnaire):
    return run_specialist_check({
        "company": "台账测试公司", "business_type": "通用",
        "check_domains": ["core_controls"],
        "questionnaire": dict(questionnaire),
    })


class TestExcelLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.result = _result(segregation_of_duties="否", vat_registration="未注册",
                             ip_screening="否")
        cls.case = {"case_id": "CASE-0001", "company": "台账测试公司",
                    "result": cls.result}

    def _load(self, payload: bytes):
        self.assertGreater(len(payload), 0, "xlsx 不应为空")
        return load_workbook(io.BytesIO(payload))

    def test_17_缺陷台账表头与数据完整(self):
        wb = self._load(export_defect_ledger(self.case))
        ws = wb.active
        self.assertEqual([c.value for c in ws[1]], DEFECT_COLUMNS)
        self.assertEqual(ws.freeze_panes, "A2", "必须冻结首行")
        self.assertEqual(ws.max_row, len(self.result["defect_table"]) + 1)
        first = ws.cell(row=2, column=1).value
        self.assertEqual(first, "CASE-0001")
        # 表头深色底（0C447C）
        fill = ws.cell(row=1, column=1).fill
        self.assertEqual(fill.fgColor.rgb[-6:].upper(), "0C447C")
        # 缺陷编号/领域/等级来自 defect_table；责任/时限来自整改建议
        self.assertTrue(ws.cell(row=2, column=3).value.startswith("D-"))
        self.assertTrue(ws.cell(row=2, column=5).value.endswith("缺陷"))
        self.assertTrue(ws.cell(row=2, column=9).value, "责任列应有值")
        self.assertTrue(ws.cell(row=2, column=10).value, "时限列应有值")
        self.assertTrue(ws.cell(row=2, column=11).value, "状态列应有值")

    def test_18_多案例缺陷台账含案例ID分组(self):
        other = {"case_id": "CASE-0002", "company": "第二家公司",
                 "result": _result(segregation_of_duties="否")}
        wb = self._load(export_defect_ledger([self.case, other]))
        ws = wb.active
        case_ids = {ws.cell(row=r, column=1).value for r in range(2, ws.max_row + 1)}
        self.assertEqual(case_ids, {"CASE-0001", "CASE-0002"})
        self.assertEqual(ws.max_row,
                         1 + len(self.result["defect_table"])
                         + len(other["result"]["defect_table"]))

    def test_19_整改跟踪表表头与数据(self):
        wb = self._load(export_rectification_tracker(self.case["result"]))
        ws = wb.active
        self.assertEqual([c.value for c in ws[1]], TRACKER_COLUMNS)
        self.assertEqual(ws.freeze_panes, "A2")
        self.assertEqual(ws.max_row, len(self.result["remediation_measures"]) + 1)
        self.assertTrue(str(ws.cell(row=2, column=1).value).startswith("D-"))
        self.assertTrue(ws.cell(row=2, column=2).value, "措施列应有值")

    def test_20_空数据返回只有表头的合法xlsx(self):
        for payload, headers in ((export_defect_ledger([]), DEFECT_COLUMNS),
                                 (export_rectification_tracker({}), TRACKER_COLUMNS),
                                 (export_defect_ledger(None), DEFECT_COLUMNS)):
            wb = self._load(payload)
            ws = wb.active
            self.assertEqual(ws.max_row, 1, "空数据只能有表头行")
            self.assertEqual([c.value for c in ws[1]], headers)

    def test_21_数字与日期单元格类型安全(self):
        result = {
            "defect_table": [{
                "id": "D-01", "area": "资金管理", "severity": "重大缺陷",
                "defect_type": "设计缺陷", "description": "测试描述",
                "basis": "应用指引第6号", "loss_amount": 123.45,
            }],
            "remediation_measures": [{
                "id": "M01", "defect_id": "D-01", "measure": "整改措施",
                "responsible": "财务部", "deadline": datetime(2026, 3, 4, 5, 6),
            }],
            "verification": {"rows": [{"id": "M01", "status": "已闭环",
                                       "closed_at": datetime(2026, 4, 5, 6, 7)}]},
        }
        wb = self._load(export_defect_ledger([{"case_id": "C-NUM",
                                               "company": "数字公司", "result": result}]))
        ws = wb.active
        self.assertEqual(ws.cell(row=2, column=3).value, "D-01")
        self.assertEqual(ws.cell(row=2, column=10).value, "2026-03-04 05:06",
                         "datetime 时限应被安全格式化为可读字符串")
        self.assertIn("123", json.dumps(result, ensure_ascii=False, default=str))

        tracker = self._load(export_rectification_tracker(result))
        ws2 = tracker.active
        self.assertEqual(ws2.cell(row=2, column=5).value, "已闭环")
        self.assertIn("2026-04-05", str(ws2.cell(row=2, column=6).value))

    def test_22_存库案例result_json字符串输入兼容(self):
        stored = {"id": "CASE-STR", "company": "存库公司",
                  "result_json": json.dumps(self.result, ensure_ascii=False)}
        wb = self._load(export_defect_ledger(stored))
        ws = wb.active
        self.assertEqual(ws.cell(row=2, column=1).value, "CASE-STR")
        self.assertEqual(ws.cell(row=2, column=2).value, "存库公司")

    def test_23_与交付包result_json联动(self):
        """交付包 result.json 可直接喂给 Excel 台账（同一 result 结构）。"""
        tmp = tempfile.mkdtemp(prefix="w26-xlsx-")
        self.addCleanup(shutil.rmtree, tmp, True)
        out = os.path.join(tmp, "core")
        _deliver().build_package(PACKAGE_CASE, out, "core")
        with open(os.path.join(out, "result.json"), encoding="utf-8") as f:
            result = json.load(f)
        wb = self._load(export_defect_ledger(
            [{"case_id": "CASE-PKG", "company": PACKAGE_CASE["company"], "result": result}]))
        ws = wb.active
        self.assertEqual(ws.max_row, len(result["defect_table"]) + 1)


if __name__ == "__main__":
    unittest.main()
