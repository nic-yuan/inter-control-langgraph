"""W3-B 单篇文档导出助手回归测试（doc_export）。

覆盖：
- DOC_TITLES 14 篇齐全、顺序固定，且与 specialist_web.py 的 ``const DOCS`` 对齐；
- ``list_docs`` 对缺失/空/占位符文档不抛错，available/chars 口径正确；
- ``single_doc_markdown`` 正常取原文；非法 key / 未生成抛 KeyError（调用方转 404）；
- ``single_doc_filename`` 标题+case_id 前 8 位+扩展名，恶意输入（/ \\ : * ? 等）
  不会带出路径分隔符或目录穿越；
- ``export_single_doc_word`` 生成可被 python-docx 打开的非空 docx，且**不带整份
  报告封面**（无摘要表/公司名/报告标题），只有单篇章节；quality 也能导出；
- 缺 python-docx 时延迟导入：import 模块不失败，真正导出才抛 ImportError；
- 最小扩展后的 ``export_to_word`` 默认行为未变（整份报告仍有封面与摘要表）。

不写任何真实数据（全部内存/临时进程）。
"""

import io
import os
import re
import subprocess
import sys
import unittest
import zipfile

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from src.exporters import doc_export  # noqa: E402
from src.exporters.doc_export import (  # noqa: E402
    DOC_ORDER,
    DOC_TITLES,
    export_single_doc_word,
    list_docs,
    single_doc_filename,
    single_doc_markdown,
)

try:
    from docx import Document  # python-docx
    _DOCX_OK = True
except ImportError:  # pragma: no cover - 取决于测试环境
    Document = None
    _DOCX_OK = False

_SPECIALIST_WEB = os.path.join(_REPO_ROOT, "src", "specialist_web.py")

_EXPECTED_KEYS = [
    "scope", "rcm", "walkthrough", "sampling", "defect_table", "remediation",
    "verification", "report", "mgmt_response", "tracker", "policy",
    "ic_system", "dashboard", "quality",
]

_FORBIDDEN_FILENAME_CHARS = ('/', '\\', ':', '*', '?', '"', '<', '>', '|')


def _all_docs() -> dict:
    """14 篇都有内容（字数各不相同，便于断言 chars 口径）。"""
    return {key: f"# {DOC_TITLES[key]}\n\n正文内容-{key}-" + "字" * i
            for i, key in enumerate(DOC_ORDER)}


def _docx_text(docx_bytes: bytes) -> str:
    """抽取 docx 全文（段落 + 表格单元格），用于断言封面/章节内容。"""
    doc = Document(io.BytesIO(docx_bytes))
    parts = [p.text for p in doc.paragraphs]
    for table in doc.tables:
        for row in table.rows:
            for cell in row.cells:
                parts.append(cell.text)
    return "\n".join(parts)


class TestDocTitles(unittest.TestCase):
    """14 个 key/中文标题/顺序，必须与页面 DOCS 对齐。"""

    def test_has_14_titles_in_fixed_order(self):
        self.assertEqual(len(DOC_TITLES), 14)
        self.assertEqual(list(DOC_TITLES), _EXPECTED_KEYS)
        self.assertEqual(list(DOC_ORDER), _EXPECTED_KEYS)

    def test_titles_non_empty(self):
        for key, title in DOC_TITLES.items():
            self.assertIsInstance(title, str, key)
            self.assertTrue(title.strip(), f"{key} 标题为空")

    def test_order_is_independent_from_dict_mutation(self):
        """DOC_ORDER 是固定元组，复制 DOC_TITLES 改动用不影响遍历顺序。"""
        self.assertIsInstance(DOC_ORDER, tuple)
        copy = dict(DOC_TITLES)
        copy["scope"] = "改过的标题"
        self.assertEqual(list(DOC_ORDER), _EXPECTED_KEYS)
        self.assertEqual(DOC_TITLES["scope"], "检查方案")

    def test_titles_align_with_specialist_web_docs(self):
        """与 specialist_web.py 的 ``DOC_GROUPS``（其扁平平铺为 ``DOCS``）对齐。

        web 端导航结构后续可能调整（分组/顺序），这里只要求"凡是能解析出的
        (key, 中文标题) 对"都与本模块一致；解析不到时跳过，避免把测试绑死在
        具体 JS 排版上。
        """
        with open(_SPECIALIST_WEB, "r", encoding="utf-8") as f:
            source = f.read()
        pairs = re.findall(
            r'\[\s*"(scope|rcm|walkthrough|sampling|defect_table|remediation|'
            r'verification|report|mgmt_response|tracker|ic_system|policy|'
            r'dashboard|quality)"\s*,\s*"([^"]+)"\s*(?:,|\])',
            source,
        )
        if len(pairs) < 14:
            self.skipTest(f"specialist_web.py 中未解析到完整 DOCS 列表（解析到 {len(pairs)} 对）")
        found = {}
        for key, title in pairs:
            found.setdefault(key, title)
        self.assertEqual(set(found), set(DOC_TITLES))
        for key, title in found.items():
            self.assertEqual(DOC_TITLES[key], title, f"{key} 标题与页面 DOCS 不一致")


class TestListDocs(unittest.TestCase):

    def test_all_available_with_chars(self):
        rows = list_docs(_all_docs())
        self.assertEqual([r["key"] for r in rows], _EXPECTED_KEYS)
        self.assertTrue(all(r["available"] for r in rows), rows)
        docs = _all_docs()
        for row in rows:
            self.assertEqual(row["title"], DOC_TITLES[row["key"]])
            self.assertEqual(row["chars"], len(docs[row["key"]]))

    def test_missing_docs_do_not_raise(self):
        for docs in (None, {}, {"report": ""}, {"report": "   "},
                     {"report": "（未生成）"}, {"report": "（未生成）\n"},
                     "not-a-dict"):
            rows = list_docs(docs)
            self.assertEqual(len(rows), 14)
            self.assertTrue(all(not r["available"] for r in rows), docs)
            self.assertTrue(all(r["chars"] == 0 for r in rows), docs)

    def test_partial_docs(self):
        docs = {"report": "# 检查报告", "policy": ""}
        by_key = {r["key"]: r for r in list_docs(docs)}
        self.assertTrue(by_key["report"]["available"])
        self.assertEqual(by_key["report"]["chars"], len("# 检查报告"))
        self.assertFalse(by_key["policy"]["available"])
        self.assertFalse(by_key["scope"]["available"])
        self.assertEqual(by_key["policy"]["chars"], 0)

    def test_order_stable_against_input_dict_order(self):
        reversed_docs = {k: _all_docs()[k] for k in reversed(_EXPECTED_KEYS)}
        self.assertEqual([r["key"] for r in list_docs(reversed_docs)], _EXPECTED_KEYS)


class TestSingleDocMarkdown(unittest.TestCase):

    def test_returns_original_text(self):
        docs = {"defect_table": "| 编号 | 缺陷 |\n|---|---|\n| D-01 | 越权审批 |"}
        self.assertEqual(single_doc_markdown(docs, "defect_table"), docs["defect_table"])

    def test_unknown_key_raises_keyerror(self):
        with self.assertRaises(KeyError):
            single_doc_markdown({"report": "x"}, "does_not_exist")
        with self.assertRaises(KeyError):
            single_doc_markdown({"report": "x"}, "../etc/passwd")

    def test_known_but_missing_raises_keyerror(self):
        for docs in (None, {}, {"report": ""}, {"report": "（未生成）"}):
            with self.assertRaises(KeyError):
                single_doc_markdown(docs, "report")


class TestSingleDocFilename(unittest.TestCase):

    def test_normal_name(self):
        name = single_doc_filename("a1b2c3d4-e5f6-7890-abcd-ef1234567890", "report", "docx")
        self.assertEqual(name, "检查报告_a1b2c3d4.docx")

    def test_all_keys_produce_safe_names(self):
        for key in DOC_ORDER:
            name = single_doc_filename("0123456789abcdef", key, "md")
            self.assertTrue(name.startswith(DOC_TITLES[key]), name)
            self.assertTrue(name.endswith(".md"), name)
            for ch in _FORBIDDEN_FILENAME_CHARS:
                self.assertNotIn(ch, name, name)
            self.assertEqual(os.path.basename(name), name)
            self.assertNotIn("..", name)

    def test_malicious_case_id_cannot_escape(self):
        for case_id in ("../../etc/passwd", "..\\..\\windows\\system32",
                        "a/b:c*d?e\"f<g>h|i", "C:\\Windows\\system.ini", ""):
            name = single_doc_filename(case_id, "policy", "docx")
            for ch in _FORBIDDEN_FILENAME_CHARS:
                self.assertNotIn(ch, name, f"{case_id!r} -> {name!r}")
            self.assertEqual(os.path.basename(name), name)
            self.assertNotIn("..", name)

    def test_extension_sanitized(self):
        self.assertTrue(single_doc_filename("abc123", "scope", ".MD").endswith(".md"))
        self.assertTrue(single_doc_filename("abc123", "scope", "m/d").endswith(".md"))
        self.assertTrue(single_doc_filename("abc123", "scope", "").endswith(".bin"))
        self.assertTrue(single_doc_filename("abc123", "scope", "../../x").endswith(".x"))

    def test_case_id_uses_first_8_chars(self):
        self.assertIn("abcdefgh", single_doc_filename("abcdefgh-ijkl", "scope", "md"))
        self.assertNotIn("ijkl", single_doc_filename("abcdefgh-ijkl", "scope", "md"))

    def test_unknown_key_raises_keyerror(self):
        with self.assertRaises(KeyError):
            single_doc_filename("abc123", "nope", "md")


@unittest.skipUnless(_DOCX_OK, "python-docx 未安装，跳过 Word 导出测试")
class TestExportSingleDocWord(unittest.TestCase):

    def test_generates_non_empty_openable_docx(self):
        out = export_single_doc_word(
            {"report": "## 一、检查范围\n\n本报告只覆盖单篇内容ABC。"},
            "report", {"findings": 7, "major": 2, "important": 1,
                       "general": 4, "effectiveness": "一般"}, "测试公司")
        self.assertIsInstance(out, bytes)
        self.assertGreater(len(out), 0)
        self.assertTrue(zipfile.is_zipfile(io.BytesIO(out)))
        text = _docx_text(out)
        self.assertIn("检查报告", text)
        self.assertIn("本报告只覆盖单篇内容ABC", text)

    def test_no_report_cover_or_summary_pollution(self):
        """关键回归：单篇 Word 不得带整份报告的封面/摘要表/公司名。"""
        docs = {"defect_table": "| 编号 | 缺陷 |\n|---|---|\n| D-01 | 越权审批 |"}
        out = export_single_doc_word(
            docs, "defect_table",
            {"findings": 99, "major": 8, "important": 7, "general": 84,
             "effectiveness": "无效"}, "某真实公司名")
        text = _docx_text(out)
        self.assertIn("缺陷认定表", text)
        self.assertIn("越权审批", text)
        # 封面专属内容不得出现（否则单篇文件会被误读成整份报告）
        for polluted in ("内部控制专项检查报告", "被检查单位", "检查发现总数",
                         "内控有效性结论", "某真实公司名", "99", "84"):
            self.assertNotIn(polluted, text, f"单篇 Word 出现了封面/摘要字段：{polluted}")

    def test_only_requested_doc_rendered(self):
        docs = {"report": "报告独有正文AAA", "rcm": "矩阵独有正文BBB"}
        text = _docx_text(export_single_doc_word(docs, "report"))
        self.assertIn("报告独有正文AAA", text)
        self.assertNotIn("矩阵独有正文BBB", text)

    def test_quality_key_can_export(self):
        """quality 不在 word_exporter 内置章节表里，单篇导出仍必须能出 Word。"""
        out = export_single_doc_word(
            {"quality": "## 质量评分\n\n总分：88 分"}, "quality")
        self.assertGreater(len(out), 0)
        text = _docx_text(out)
        self.assertIn("质量评分", text)
        self.assertIn("88 分", text)

    def test_no_leading_blank_page(self):
        """单篇 Word 首段就是章节标题，不应先插一张空白页（无封面时首篇不分页）。"""
        out = export_single_doc_word({"report": "## 正文"}, "report")
        doc = Document(io.BytesIO(out))
        self.assertTrue(doc.paragraphs, "docx 不应为空")
        self.assertEqual(doc.paragraphs[0].text, "检查报告")
        self.assertEqual(doc.paragraphs[0].style.name, "Heading 1")

    def test_unknown_or_missing_key_raises_keyerror(self):
        with self.assertRaises(KeyError):
            export_single_doc_word({"report": "x"}, "nope")
        with self.assertRaises(KeyError):
            export_single_doc_word({"report": ""}, "report")
        with self.assertRaises(KeyError):
            export_single_doc_word(None, "scope")

    def test_default_export_to_word_still_has_cover(self):
        """整份报告导出行为不变（最小扩展的向后兼容性）。"""
        from src.exporters.word_exporter import export_to_word
        out = export_to_word(
            {"report": "## 检查报告正文"},
            {"findings": 3, "major": 1, "important": 0, "general": 2,
             "effectiveness": "一般"},
            "测试公司")
        text = _docx_text(out)
        self.assertIn("内部控制专项检查报告", text)
        self.assertIn("被检查单位", text)
        self.assertIn("测试公司", text)
        self.assertIn("检查发现总数", text)


class TestMissingPythonDocx(unittest.TestCase):
    """缺 python-docx：模块可导入，仅真正导出时抛 ImportError（延迟导入）。"""

    def test_import_ok_but_export_raises_importerror(self):
        script = (
            "import sys\n"
            "sys.modules['docx'] = None\n"
            f"sys.path.insert(0, {_REPO_ROOT!r})\n"
            "from src.exporters.doc_export import DOC_TITLES, export_single_doc_word\n"
            "assert len(DOC_TITLES) == 14\n"
            "try:\n"
            "    export_single_doc_word({'report': '# x'}, 'report')\n"
            "except ImportError:\n"
            "    print('IMPORTERROR')\n"
            "else:\n"
            "    print('NO_ERROR')\n"
        )
        env = dict(os.environ)
        env["PYTHONPATH"] = _REPO_ROOT
        env["PYTHONIOENCODING"] = "utf-8"
        proc = subprocess.run(
            [sys.executable, "-c", script], cwd=_REPO_ROOT, env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("IMPORTERROR", proc.stdout)
        self.assertNotIn("NO_ERROR", proc.stdout)


if __name__ == "__main__":
    unittest.main()
