"""W7 响应式与可访问性守门测试。"""

import re
import unittest

import src.specialist_web as w


class TestResponsiveAndA11y(unittest.TestCase):
    def test_01_三断点响应式(self):
        page = w.app.test_client().get("/").get_data(as_text=True)
        for bp in ("max-width:1439px", "max-width:1024px", "max-width:767px"):
            self.assertIn(bp, page, f"缺少响应式断点 {bp}")
        # 旧 1180 断点不应与三断点并存（避免布局互相覆盖）
        self.assertNotIn("max-width:1180px", page)

    def test_02_可访问性基础(self):
        page = w.app.test_client().get("/").get_data(as_text=True)
        self.assertIn('class="skip-link"', page, "缺少跳转正文链接")
        self.assertIn(":focus-visible", page, "缺少焦点可见样式")
        self.assertIn('aria-label="产出物导航"', page)
        self.assertIn('role="status"', page)
        self.assertIn('aria-live="polite"', page)
        self.assertIn('role="document"', page)

    def test_03_问卷可键盘访问(self):
        page = w.app.test_client().get("/").get_data(as_text=True)
        selects = re.findall(r'<select id="q_([^"]+)" name="q_\1"', page)
        labels = re.findall(r'<label for="q_([^"]+)"', page)
        self.assertGreater(len(selects), 100, "问卷 select 数量异常")
        self.assertEqual(len(selects), len(labels), "label/select 数量不一致")
        # id 与 for 一一对应
        self.assertEqual(set(selects), set(labels))

    def test_04_打印只保留正文(self):
        page = w.app.test_client().get("/").get_data(as_text=True)
        self.assertIn("@media print", page)
        # 打印规则里必须隐藏导航/工具条/目录/表单
        for sel in ("#resultNav", "#docToolbar", "#toc", ".col.left"):
            self.assertIn(sel, page, f"打印隐藏缺少 {sel}")


if __name__ == "__main__":
    unittest.main()
