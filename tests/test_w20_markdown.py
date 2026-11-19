# -*- coding: utf-8 -*-
"""W20 · 安全 Markdown 渲染器（src/utils/markdown.py）契约测试。

工作台右栏此前把 Markdown 直接放进 `<pre>`，报告/RCM 不可读；直接引第三方
渲染器又等于把 LLM 生成的文本当 HTML 信任。本测试同时钉住两件事：
1. **能用**：标题/粗体/行内代码/代码块/列表/**表格**/引用/水平线/链接都渲染；
2. **安全**：先转义后打标签，`<script>` 与 `javascript:` 链接不得变成可执行 HTML。
"""

import unittest

from src.utils.markdown import render


class TestMarkdownBasics(unittest.TestCase):
    def test_01_空文本返回空串(self):
        self.assertEqual(render(""), "")
        self.assertEqual(render("   \n  \t "), "")

    def test_02_标题_一到四级(self):
        self.assertIn("<h1>标题</h1>", render("# 标题"))
        self.assertIn("<h2>标题</h2>", render("## 标题"))
        self.assertIn("<h3>标题</h3>", render("### 标题"))
        self.assertIn("<h4>标题</h4>", render("#### 标题"))
        # 5 个 # 不是标题（避免把 ####### 误判）
        self.assertNotIn("<h5>", render("##### 五级"))

    def test_03_粗体(self):
        self.assertIn("<strong>重点</strong>", render("这是 **重点** 内容"))

    def test_04_行内代码(self):
        self.assertIn("<code>x = 1</code>", render("变量 `x = 1` 赋值"))

    def test_05_围栏代码块(self):
        md = "```python\nprint('hi')\n```"
        html = render(md)
        self.assertIn("<pre><code", html)
        self.assertIn("language-python", html)
        self.assertIn("print(&#x27;hi&#x27;)", html)

    def test_06_无序列表(self):
        html = render("- 甲\n- 乙\n- 丙")
        self.assertIn("<ul>", html)
        self.assertIn("<li>甲</li>", html)
        self.assertIn("<li>乙</li>", html)
        self.assertIn("<li>丙</li>", html)

    def test_07_有序列表(self):
        html = render("1. 第一步\n2. 第二步")
        self.assertIn("<ol>", html)
        self.assertIn("<li>第一步</li>", html)
        self.assertIn("<li>第二步</li>", html)

    def test_08_段落(self):
        html = render("第一段\n\n第二段")
        self.assertIn("<p>第一段</p>", html)
        self.assertIn("<p>第二段</p>", html)

    def test_09_引用(self):
        html = render("> 引用内容")
        self.assertIn("<blockquote>", html)
        self.assertIn("引用内容", html)

    def test_10_水平线(self):
        self.assertIn("<hr>", render("---"))
        self.assertIn("<hr>", render("***"))

    def test_11_链接(self):
        html = render("见 [官网](https://example.com/a?x=1&y=2)")
        self.assertIn('href="https://example.com/a?x=1&amp;y=2"', html)
        self.assertIn(">官网</a>", html)


class TestMarkdownTable(unittest.TestCase):
    def test_01_表格生成真table(self):
        md = (
            "| 领域 | 等级 | 依据 |\n"
            "| --- | :---: | ---: |\n"
            "| 资金 | 重大 | 应用指引第7号 |\n"
            "| 采购 | 一般 | 应用指引第8号 |\n"
        )
        html = render(md)
        self.assertIn("<table>", html)
        self.assertIn("<thead>", html)
        self.assertIn("<tbody>", html)
        self.assertIn("<th", html)
        self.assertIn("<td", html)
        self.assertIn("资金", html)
        self.assertIn("应用指引第8号", html)
        # 对齐行本身不得变成表格内容
        self.assertNotIn("---", html)

    def test_02_表头分隔行识别(self):
        """没有分隔行的 pipe 文本不是表格（避免把正文里的 | 误渲染）。"""
        html = render("| 这不是 | 表格 |\n| 只是 | 两行文本 |")
        self.assertNotIn("<table>", html)

    def test_03_单列表格(self):
        html = render("| 单列 |\n|---|\n| A |")
        self.assertIn("<table>", html)
        self.assertIn("<th>单列</th>", html)
        self.assertIn("<td>A</td>", html)

    def test_04_表格内粗体与转义(self):
        html = render("| 名称 | 说明 |\n|---|---|\n| **甲** | <b>不是标签</b> |")
        self.assertIn("<strong>甲</strong>", html)
        self.assertIn("&lt;b&gt;不是标签&lt;/b&gt;", html)

    def test_05_表格后接段落(self):
        html = render("| A | B |\n|---|---|\n| 1 | 2 |\n\n表格后的段落")
        self.assertIn("<table>", html)
        self.assertIn("<p>表格后的段落</p>", html)


class TestMarkdownXSS(unittest.TestCase):
    def test_01_script被转义(self):
        html = render("<script>alert(1)</script>")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_02_事件属性被转义(self):
        html = render('<img src=x onerror="alert(1)">')
        self.assertIn("&lt;img", html)
        self.assertNotIn("<img", html)

    def test_03_javascript链接不生成a标签(self):
        html = render("[点我](javascript:alert(1))")
        self.assertNotIn("<a ", html)
        self.assertIn("javascript:alert(1)", html)

    def test_04_data链接不生成a标签(self):
        self.assertNotIn("<a ", render("[x](data:text/html;base64,PHNjcmlwdD4=)"))

    def test_05_标签在代码块内也被转义(self):
        html = render("```\n<script>alert(1)</script>\n```")
        self.assertNotIn("<script>", html)
        self.assertIn("&lt;script&gt;", html)

    def test_06_粗体内嵌标签被转义(self):
        html = render("**<script>x</script>**")
        self.assertIn("<strong>", html)
        self.assertNotIn("<script>", html)


if __name__ == "__main__":
    unittest.main()
