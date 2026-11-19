# -*- coding: utf-8 -*-
"""W18：交付链路守门测试。

这一组测的是"代码与配置是否自洽"，不是业务逻辑。之所以要写成测试，
是因为本轮修的四个问题**全都不会让 pytest 变红**：

1. `src/collectors/__init__.py` 导入已删除的 `.simulate`
   → Web 端 `try/except` 静默吞掉 → 上传功能变成死功能，没人报错。
2. `extract_text` 用 PyPDF2，而 requirements.txt 锁的是 pdfplumber
   → PDF 上传一律"库未安装"。
3. Dockerfile COPY 不存在的 streamlit_app.py、CMD 指向已删除的
   src/dingtalk/server.py → docker build 必失败。
4. 端口散落 5000 / 8501 / 9000 三个值 → 部署后必然 502。

这类"文档/配置漂移"必须钉死，否则每次重构都会重新长出来。

**注意**：断言一律作用于**去掉注释与文档字符串之后的代码**。
本轮首跑时有 7 条失败，全部是因为断言扫到了"解释旧问题"的注释本身——
注释里提到 `PyPDF2`、`.simulate`、`5000` 恰恰是**应当**的，被误判成回退。
"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

_DOCSTRING = re.compile(r'""".*?"""', re.S)


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _code_only(rel: str, comment_prefixes=("#",)) -> str:
    """去掉注释行与模块文档字符串，只留真正会被执行/生效的内容。"""
    text = _read(rel)
    if rel.endswith(".py"):
        text = _DOCSTRING.sub("", text)
    kept = []
    for line in text.splitlines():
        s = line.strip()
        if any(s.startswith(p) for p in comment_prefixes):
            continue
        kept.append(line)
    return "\n".join(kept)


class TestCollectorsImportable(unittest.TestCase):
    """I23：collectors 包必须可导入，且不得引用已删除的模块。"""

    def test_01_包可导入(self):
        import importlib
        mod = importlib.import_module("src.collectors")
        # 上传解析是 Web 端唯一的确定性文件通道，导入失败等于功能消失
        self.assertTrue(hasattr(mod, "process_uploads"))

    def test_02_不得引用已删除的模块(self):
        body = _code_only("src/collectors/__init__.py")
        for dead in ("simulate", "registry", "web"):
            self.assertNotIn(
                f".{dead}", body,
                f"collectors/__init__.py 不应再导入已删除的 {dead} 模块",
            )

    def test_03_包内每个模块都可导入(self):
        import importlib
        for name in ("base", "cli", "file_upload", "interview"):
            importlib.import_module(f"src.collectors.{name}")


class TestUploadFormats(unittest.TestCase):
    """I24：Web 端允许上传的格式，后端必须真的能解析。"""

    def test_01_支持格式与依赖一致(self):
        from src.collectors.file_upload import SUPPORTED_EXTS
        self.assertIn(".pdf", SUPPORTED_EXTS)
        self.assertIn(".xlsx", SUPPORTED_EXTS)
        self.assertNotIn(".doc", SUPPORTED_EXTS,
                         "旧版 .doc 是二进制格式，python-docx 打不开，不该列为支持")

    def test_02_不得使用未安装的_PDF_库(self):
        body = _code_only("src/collectors/file_upload.py")
        self.assertIn("pdfplumber", body)
        self.assertNotIn("PyPDF2", body,
                         "requirements.txt 锁的是 pdfplumber，用 PyPDF2 会让 PDF 上传全部失败")

    def test_03_requirements_必须包含解析所需依赖(self):
        req = _read("requirements.txt")
        for pkg in ("pdfplumber", "openpyxl", "python-docx"):
            self.assertIn(pkg, req)

    def test_04_页面accept属性与后端支持一致(self):
        """UI 允许 .xlsx，后端若不支持就会出现"选了文件但没反应"的假可用。"""
        from src.collectors.file_upload import SUPPORTED_EXTS
        page = _read("src/specialist_web.py")
        m = re.search(r'accept="([^"]+)"', page)
        self.assertIsNotNone(m, "页面未找到文件上传的 accept 属性")
        accepted = {e.strip().lower() for e in m.group(1).split(",")}
        for ext in SUPPORTED_EXTS:
            self.assertIn(ext, accepted, f"后端支持 {ext} 但页面未接受")

    def test_05_表格解析可用(self):
        """用内存构造文件实测，不依赖仓库里的二进制样本。"""
        import io
        from src.collectors.file_upload import extract_text
        from openpyxl import Workbook
        wb = Workbook()
        ws = wb.active
        ws.append(["科目", "余额"])
        ws.append(["银行存款", 1000])
        buf = io.BytesIO()
        wb.save(buf)
        text, err = extract_text(buf.getvalue(), "t.xlsx")
        self.assertIsNone(err)
        self.assertIn("银行存款", text)

    def test_06_不支持的格式必须明确报错而不是静默成功(self):
        from src.collectors.file_upload import extract_text
        text, err = extract_text(b"\x00\x01", "旧版.doc")
        self.assertIsNotNone(err, ".doc 必须给出明确提示")
        self.assertIn("docx", err)


class TestPortConsistency(unittest.TestCase):
    """I25：端口在应用、容器、反代、文档之间必须一致（8501）。"""

    def test_01_应用默认端口(self):
        """2.1.0 起端口收敛到 src/config.py 单一入口，应用只能通过 C.web_port() 取。"""
        web = _read("src/specialist_web.py")
        cfg = _read("src/config.py")
        self.assertIn("C.web_port()", web, "应用未通过统一配置读取端口")
        self.assertIn('env_int("PORT", 8501)', cfg, "config 默认端口必须为 8501")

    def test_02_容器与反代端口(self):
        self.assertIn('"8501:8501"', _read("docker-compose.yml"))
        self.assertIn("server app:8501", _read("nginx.conf"))
        self.assertIn("EXPOSE 8501", _read("Dockerfile"))

    def test_03_不得残留5000端口(self):
        for rel in ("docker-compose.yml", "nginx.conf", "Dockerfile", ".env.example"):
            body = _code_only(rel)
            self.assertNotIn("5000", body, f"{rel} 仍残留旧端口 5000")

    def test_04_文档端口正确(self):
        for rel in ("README.md", "RUN.md", "使用说明.md", "DEPLOYMENT_GUIDE.md"):
            self.assertIn("8501", _read(rel), f"{rel} 未写明端口 8501")

    def test_05_启动脚本端口回显不得拼接错误(self):
        """旧写法 echo on port %PORT%8501 在 PORT=8080 时会显示 80808501。"""
        body = _code_only("scripts/start_web.bat", comment_prefixes=("REM", "rem", "@"))
        self.assertNotIn("%PORT%8501", body)
        self.assertIn("SHOWN_PORT", body)


class TestDeploymentFilesExist(unittest.TestCase):
    """I26：Dockerfile / compose 引用的文件必须真实存在。"""

    def test_01_dockerfile引用的文件存在(self):
        body = _code_only("Dockerfile")
        for m in re.finditer(r"^COPY\s+(\S+)\s", body, re.M):
            src = m.group(1)
            self.assertTrue((ROOT / src).exists(), f"Dockerfile COPY 了不存在的 {src}")

    def test_02_dockerfile启动命令指向现存入口(self):
        body = _code_only("Dockerfile")
        self.assertIn("src.specialist_web", body)
        self.assertNotIn("dingtalk", body)
        self.assertNotIn("streamlit", body)

    def test_03_compose不得编排已下线服务(self):
        body = _code_only("docker-compose.yml").lower()
        self.assertNotIn("streamlit", body)


class TestBatchFilesWindowsCompatible(unittest.TestCase):
    """I27：.bat 必须是 CRLF —— LF 换行会让 cmd 解析错乱，双击直接失败。"""

    def test_01_所有bat为CRLF(self):
        bats = list(ROOT.rglob("*.bat"))
        self.assertTrue(bats, "未找到任何 .bat 文件")
        for p in bats:
            raw = p.read_bytes()
            lf_only = raw.replace(b"\r\n", b"").count(b"\n")
            self.assertEqual(lf_only, 0, f"{p.name} 存在 LF-only 换行，cmd 会解析错乱")

    def test_02_启动脚本不得硬依赖venv(self):
        """原脚本要求 .venv 存在，本机没建 venv 时双击就退出。"""
        for rel in ("scripts/start_web.bat", "scripts/run_demo.bat"):
            body = _read(rel)
            self.assertNotIn("venv not found", body)
            self.assertIn("PYEXE", body, f"{rel} 缺少解释器回退逻辑")


class TestNoStaleReferences(unittest.TestCase):
    """I28：现行文档不得再指向已删除的入口。"""

    def test_01_使用说明不含已删除文件(self):
        body = _read("使用说明.md")
        for dead in ("streamlit_app.py", "src/main.py"):
            self.assertNotIn(dead, body)

    def test_02_env样例与代码读取项一致(self):
        body = _read(".env.example")
        for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL", "PORT"):
            self.assertIn(key, body)
        for dead in ("DINGTALK", "FEISHU", "DATABASE_URL"):
            self.assertNotIn(dead, body, f".env.example 仍保留已废弃的 {dead} 配置")

    def test_03_env样例不得示例不存在的模型(self):
        """deepseek-chat 别名已下线，示例它会让人配了就用不了。"""
        body = _read(".env.example")
        self.assertNotIn("DEEPSEEK_MODEL=deepseek-chat", body)


if __name__ == "__main__":
    unittest.main()
