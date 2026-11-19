"""W8-B 便携运行包构建回归测试。

覆盖：
- 白名单收集：必须包含 src/specialist_web.py、schemas/specialist_result.schema.json、
  requirements.txt、manifest.json、安装说明.txt、启动脚本与核心文档；
- 严格排除：.env / data / logs / output / archives / reference_thesis / .git /
  tests / __pycache__ / *.pyc / .pytest_cache / .meoo / .trae 均不得进包；
- manifest 自校验：版本 == src.config.APP_VERSION、逐文件 sha256/size 与 zip 内容一致、
  文件数 = zip 成员数 - 2（manifest 与安装说明）、总字节自洽；
- 安全红线：源目录里出现 .env（或 .env.local）直接抛错，且不产生半成品 zip；
- `--check` 只校验不落盘（函数与 CLI 两条路径）；
- 包体积合理（< 100MB），zip 可完整校验。

全部输出到 tmp 目录；伪造输入用临时目录模拟，不动仓库。
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_SCRIPTS = os.path.join(_REPO_ROOT, "scripts")
for _p in (_REPO_ROOT, _SCRIPTS):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import package_portable as pp  # noqa: E402
from src.config import APP_VERSION  # noqa: E402

MAX_PACKAGE_BYTES = 100 * 1024 * 1024   # 便携包上限 100MB

REQUIRED_MEMBERS = (
    "src/specialist_web.py",
    "schemas/specialist_result.schema.json",
    "requirements.txt",
    ".env.example",
    "manifest.json",
    "安装说明.txt",
    "README.md",
    "RUN.md",
    "使用说明.md",
    "DEPLOYMENT_GUIDE.md",
    "LICENSE",
    "scripts/start_web.bat",
    "scripts/setup.bat",
    "scripts/start.sh",
    "scripts/setup.sh",
)
# 任何命中这些前缀/名字的成员都算排除失败
FORBIDDEN_PREFIXES = (
    "data/", "logs/", "output/", "archives/", "reference_thesis/",
    ".git/", "tests/", ".pytest_cache/", ".meoo/", ".trae/", ".workbuddy/",
)
EXCLUDE_TOKENS = (
    ".env", "data/**", "logs/**", "output/**", "archives/**",
    "reference_thesis/**", ".git/**", "tests/**", "__pycache__/**",
    "*.pyc", ".pytest_cache/**",
)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    with open(path, "rb") as f:
        return _sha256(f.read())


def _member_is_forbidden(name: str) -> bool:
    base = os.path.basename(name)
    if name == ".env" or base == ".env":
        return True
    if name.startswith(FORBIDDEN_PREFIXES):
        return True
    if "__pycache__" in name.split("/") or name.endswith((".pyc", ".pyo")):
        return True
    return False


def _write(path: str, content: str = "x") -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(content)


def _make_fake_root(base: str, *, with_env: bool = False,
                    env_name: str = ".env", optional_docs: bool = True) -> str:
    """最小可用源目录：必带 3 件 + 各类应被排除的诱饵 + 可选文档。"""
    _write(os.path.join(base, "src", "specialist_web.py"), "# fake web entry\n")
    _write(os.path.join(base, "src", "keep.py"), "# keep me\n")
    _write(os.path.join(base, "requirements.txt"), "flask==0.0.0\n")
    _write(os.path.join(base, ".env.example"), "LLM_ENABLED=0\n")
    _write(os.path.join(base, "README.md"), "# readme\n")
    _write(os.path.join(base, "RUN.md"), "# run\n")
    _write(os.path.join(base, "使用说明.md"), "# 使用说明\n")
    _write(os.path.join(base, "DEPLOYMENT_GUIDE.md"), "# deploy\n")
    _write(os.path.join(base, "LICENSE"), "MIT\n")
    if optional_docs:
        _write(os.path.join(base, "用户手册.md"), "# 用户手册\n")
        _write(os.path.join(base, "FAQ.md"), "# FAQ\n")
    # 应被排除的诱饵
    _write(os.path.join(base, "data", "specialist.db"), "secret-db")
    _write(os.path.join(base, "logs", "llm_calls.jsonl"), "{}")
    _write(os.path.join(base, "output", "x.md"), "x")
    _write(os.path.join(base, "archives", "old.py"), "x")
    _write(os.path.join(base, "reference_thesis", "paper.md"), "x")
    _write(os.path.join(base, ".git", "config"), "x")
    _write(os.path.join(base, "tests", "test_x.py"), "x")
    _write(os.path.join(base, ".pytest_cache", "v", "cache"), "x")
    _write(os.path.join(base, ".meoo", "conf"), "x")
    _write(os.path.join(base, ".trae", "rule"), "x")
    _write(os.path.join(base, "src", "__pycache__", "keep.cpython-313.pyc"), "x")
    if with_env:
        _write(os.path.join(base, "src", env_name), "DEEPSEEK_API_KEY=should-never-ship")
    return base


class TestPortablePackage(unittest.TestCase):
    """真实仓库构建一次，共享给只读断言。"""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="w27-pkg-")
        cls.addClassCleanup(shutil.rmtree, cls.tmp, True)
        cls.archive = os.path.join(cls.tmp, "portable.zip")
        cls.info = pp.build_portable(cls.archive)
        with zipfile.ZipFile(cls.archive) as zf:
            cls.names = zf.namelist()
            cls.manifest = json.loads(zf.read("manifest.json"))
            cls.install_guide = zf.read("安装说明.txt").decode("utf-8")

    # --- 包内容 -------------------------------------------------------

    def test_01_返回接口与归档存在(self):
        for key in ("archive", "files", "bytes", "sha256", "version", "total_bytes"):
            self.assertIn(key, self.info)
        self.assertTrue(os.path.isfile(self.archive))
        self.assertEqual(self.info["archive"], self.archive)
        self.assertEqual(self.info["files"], len(self.names),
                         "files 应等于 zip 成员数")
        self.assertEqual(self.info["bytes"], os.path.getsize(self.archive))
        self.assertEqual(self.info["sha256"], _sha256_file(self.archive))
        self.assertEqual(self.info["version"], APP_VERSION)

    def test_02_包含运行必需文件(self):
        for name in REQUIRED_MEMBERS:
            self.assertIn(name, self.names, f"便携包缺少运行必需文件：{name}")

    def test_03_严格排除敏感与无用目录(self):
        leaked = [name for name in self.names if _member_is_forbidden(name)]
        self.assertEqual(leaked, [], f"排除规则失效，包内出现：{leaked[:10]}")
        self.assertNotIn(".env", self.names)
        self.assertNotIn(".env.local", self.names)

    def test_04_zip完整且体积合理(self):
        with zipfile.ZipFile(self.archive) as zf:
            self.assertIsNone(zf.testzip(), "zip 存在损坏成员")
        self.assertGreater(self.info["bytes"], 0)
        self.assertLess(self.info["bytes"], MAX_PACKAGE_BYTES,
                        f"便携包超过 {MAX_PACKAGE_BYTES // 1024 // 1024}MB")

    # --- manifest 自校验 ---------------------------------------------

    def test_05_manifest版本与结构(self):
        self.assertEqual(self.manifest["version"], APP_VERSION)
        self.assertEqual(self.manifest["format"], pp.PACKAGE_FORMAT)
        self.assertTrue(self.manifest["created_at"])
        self.assertEqual(self.manifest["entrypoint"], "python -m src.specialist_web")
        self.assertIn("3.11", self.manifest["python_requires"])
        self.assertIn("不包含 Python 运行时", self.manifest["note"])
        for token in EXCLUDE_TOKENS:
            self.assertIn(token, self.manifest["excludes"])

    def test_06_manifest逐文件sha256自校验(self):
        entries = self.manifest["files"]
        self.assertEqual(len(entries), len(self.names) - 2,
                         "manifest 文件数应 = zip 成员数 - manifest/安装说明")
        self.assertEqual([e["path"] for e in entries],
                         [n for n in self.names if n not in ("manifest.json", "安装说明.txt")])
        with zipfile.ZipFile(self.archive) as zf:
            for entry in entries:
                payload = zf.read(entry["path"])
                self.assertEqual(entry["sha256"], _sha256(payload), entry["path"])
                self.assertEqual(entry["size"], len(payload), entry["path"])
        self.assertEqual(self.manifest["total_bytes"],
                         sum(e["size"] for e in entries))

    def test_07_安装说明覆盖关键步骤(self):
        for must in ("Python 3.11", "python -m venv", "pip install -r requirements.txt",
                     "start_web.bat", "不包含 Python 运行时", "data/", "logs/"):
            self.assertIn(must, self.install_guide, f"安装说明缺少：{must}")

    # --- --check ------------------------------------------------------

    def test_08_check模式不落盘(self):
        out = os.path.join(self.tmp, "never-written.zip")
        result = pp.build_portable(out, check=True)
        self.assertTrue(result["check"])
        self.assertIsNone(result["archive"])
        self.assertIsNone(result["sha256"])
        self.assertGreater(result["files"], 0)
        self.assertGreater(result["bytes"], 0)
        self.assertFalse(os.path.exists(out), "--check 不得写任何文件")
        self.assertEqual(result["files"], len(self.names))
        self.assertEqual(result["version"], APP_VERSION)

    def test_09_cli_check与help(self):
        env = dict(os.environ)
        env["PYTHONPATH"] = _REPO_ROOT
        env["PYTHONIOENCODING"] = "utf-8"
        script = os.path.join(_SCRIPTS, "package_portable.py")
        out = os.path.join(self.tmp, "cli-check.zip")
        proc = subprocess.run(
            [sys.executable, script, "--check", "--out", out],
            cwd=_REPO_ROOT, env=env, capture_output=True, text=True,
            encoding="utf-8", errors="replace", timeout=180)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("校验通过", proc.stdout)
        self.assertFalse(os.path.exists(out), "CLI --check 不得落盘")

        helper = subprocess.run(
            [sys.executable, script, "--help"], cwd=_REPO_ROOT, env=env,
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120)
        self.assertEqual(helper.returncode, 0, helper.stderr)
        self.assertIn("--out", helper.stdout)
        self.assertIn("--check", helper.stdout)


class TestFakeRootSafety(unittest.TestCase):
    """伪造输入（临时目录）验证安全红线与排除规则，不依赖真实仓库数据。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="w27-fake-")
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def _archive(self) -> str:
        return os.path.join(self.tmp, "fake.zip")

    def test_10_源目录含env直接拒绝且不产生zip(self):
        root = _make_fake_root(os.path.join(self.tmp, "root-env"), with_env=True)
        with self.assertRaises(RuntimeError):
            pp.build_portable(self._archive(), root=root)
        self.assertFalse(os.path.exists(self._archive()),
                         "触发安全红线时不得留下半成品 zip")

    def test_11_env变体文件同样拒绝(self):
        root = _make_fake_root(os.path.join(self.tmp, "root-env-local"),
                               with_env=True, env_name=".env.local")
        with self.assertRaises(RuntimeError):
            pp.build_portable(self._archive(), root=root)
        self.assertFalse(os.path.exists(self._archive()))

    def test_12_check模式也会执行安全红线(self):
        root = _make_fake_root(os.path.join(self.tmp, "root-check-env"), with_env=True)
        with self.assertRaises(RuntimeError):
            pp.build_portable(None, root=root, check=True)

    def test_13_伪造根目录排除规则生效且可选文档按需带(self):
        root = _make_fake_root(os.path.join(self.tmp, "root-ok"))
        info = pp.build_portable(self._archive(), root=root)
        self.assertTrue(os.path.isfile(self._archive()))
        with zipfile.ZipFile(self._archive()) as zf:
            names = zf.namelist()
            leaked = [n for n in names if _member_is_forbidden(n)]
            self.assertEqual(leaked, [], f"诱饵目录被收集：{leaked}")
            self.assertIn("src/keep.py", names)
            self.assertIn("src/specialist_web.py", names)
            self.assertIn("用户手册.md", names)
            self.assertIn("FAQ.md", names)
            self.assertNotIn("管理员手册.md", names, "不存在的可选文档不应凭空出现")
            self.assertIn("安装说明.txt", names)
            manifest = json.loads(zf.read("manifest.json"))
        self.assertEqual(info["version"], APP_VERSION)
        self.assertEqual(manifest["version"], APP_VERSION)
        self.assertEqual(len(manifest["files"]), info["files"] - 2)

    def test_14_无可选文档也能构建(self):
        root = _make_fake_root(os.path.join(self.tmp, "root-minimal"),
                               optional_docs=False)
        pp.build_portable(self._archive(), root=root)
        with zipfile.ZipFile(self._archive()) as zf:
            names = zf.namelist()
        self.assertNotIn("用户手册.md", names)
        self.assertNotIn("FAQ.md", names)
        self.assertIn("src/specialist_web.py", names)

    def test_15_缺少必带文件时报错(self):
        root = os.path.join(self.tmp, "root-missing")
        _write(os.path.join(root, "src", "specialist_web.py"), "x")
        with self.assertRaises(FileNotFoundError):
            pp.build_portable(self._archive(), root=root)
        self.assertFalse(os.path.exists(self._archive()))


if __name__ == "__main__":
    unittest.main()
