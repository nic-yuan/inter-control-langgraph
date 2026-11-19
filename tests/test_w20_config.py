# -*- coding: utf-8 -*-
"""W20 · 配置层（src/config.py + 持久化后端选择）契约测试。

这些测试只做两件事：
1. 钉死"安全默认值"——持久化默认 sqlite（不因机器上有 SUPABASE_* 就上云）、
   外部模型默认关闭、端口/宿主默认 127.0.0.1 + 8501、上传默认 32MB；
2. 钉死 bootstrap 的语义——不覆盖已有环境变量、支持 BOM/export/引号/注释、
   幂等、**import 时绝不自动加载**（否则测试进程会被真实 key 唤醒并发网络请求）。
"""

import importlib
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from src import config as C
from src.persistence import SQLiteStore, get_store


class _EnvTestBase(unittest.TestCase):
    """每个测试前后恢复进程环境与 config 的 bootstrap 缓存。"""

    def setUp(self):
        self._snapshot = dict(os.environ)
        C.reset_for_tests()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._snapshot)
        C.reset_for_tests()

    def _write_env(self, body: str, *, name: str = ".env",
                   bom: bool = False) -> str:
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        path = Path(tmp.name) / name
        data = body.encode("utf-8")
        if bom:
            data = b"\xef\xbb\xbf" + data
        path.write_bytes(data)
        return str(path)


class TestBootstrap(_EnvTestBase):
    def test_01_基本加载与格式(self):
        path = self._write_env(
            "# 注释行\n"
            "\n"
            "W20_PLAIN=hello\n"
            "export W20_EXPORT=exported\n"
            'W20_DQUOTE="带空格的值"\n'
            "W20_SQUOTE='单引号 # 不是注释'\n"
            "W20_TRAILING=value  # 行尾注释\n"
            "W20_EMPTY=\n"
            "W20_WITHEQ=a=b=c\n"
        )
        loaded = C.bootstrap(path=path)

        self.assertEqual(loaded.get("W20_PLAIN"), "hello")
        self.assertEqual(loaded.get("W20_EXPORT"), "exported")
        self.assertEqual(loaded.get("W20_DQUOTE"), "带空格的值")  # 引号被剥掉
        self.assertEqual(loaded.get("W20_SQUOTE"), "单引号 # 不是注释")
        self.assertEqual(loaded.get("W20_TRAILING"), "value")
        self.assertEqual(loaded.get("W20_EMPTY"), "")
        self.assertEqual(loaded.get("W20_WITHEQ"), "a=b=c")
        # 返回的就是本次真正写入环境的值
        for key, value in loaded.items():
            self.assertEqual(os.environ[key], value)
        self.assertNotIn("# 注释行", loaded)

    def test_02_支持UTF8_BOM(self):
        path = self._write_env("W20_BOM=1\nW20_BOM2=2\n", bom=True)
        loaded = C.bootstrap(path=path)
        self.assertEqual(loaded.get("W20_BOM"), "1", "带 BOM 时首行必须仍能解析")
        self.assertEqual(loaded.get("W20_BOM2"), "2")

    def test_03_不覆盖已存在的环境变量(self):
        os.environ["W20_KEEP"] = "from_env"
        os.environ.pop("W20_ADD", None)
        path = self._write_env("W20_KEEP=from_file\nW20_ADD=from_file\n")

        loaded = C.bootstrap(path=path)

        self.assertEqual(os.environ["W20_KEEP"], "from_env")
        self.assertEqual(os.environ["W20_ADD"], "from_file")
        self.assertNotIn("W20_KEEP", loaded, "被跳过的键不应出现在返回值里")
        self.assertEqual(loaded.get("W20_ADD"), "from_file")

    def test_04_幂等(self):
        path = self._write_env("W20_IDEMPOTENT=1\n")
        self.assertEqual(C.bootstrap(path=path).get("W20_IDEMPOTENT"), "1")

        # 同一路径第二次调用：不再加载
        os.environ.pop("W20_IDEMPOTENT", None)
        self.assertEqual(C.bootstrap(path=path), {})
        self.assertNotIn("W20_IDEMPOTENT", os.environ)

        # reset_for_tests 后可以重新加载
        C.reset_for_tests()
        self.assertEqual(C.bootstrap(path=path).get("W20_IDEMPOTENT"), "1")

    def test_05_文件不存在时静默返回空(self):
        with TemporaryDirectory() as tmp:
            missing = str(Path(tmp) / "不存在.env")
            self.assertEqual(C.bootstrap(path=missing), {})

    def test_06_幂等路径不因不同写法重复加载(self):
        path = self._write_env("W20_PATH=1\n")
        C.bootstrap(path=path)
        os.environ.pop("W20_PATH", None)
        # 同一文件用相对/绝对等不同写法时也应按"已加载"处理
        self.assertEqual(C.bootstrap(path=str(Path(path))), {})

    def test_07_import时不自动加载(self):
        """硬约束：import src.config 绝不能触发 bootstrap。

        否则 `.env` 里的真实 API key 会被注入测试进程，把"应跳过"的
        真实 LLM 实测套件唤醒并发起网络请求。
        """
        os.environ.pop("DEEPSEEK_API_KEY", None)
        reloaded = importlib.reload(C)
        self.assertEqual(reloaded._bootstrapped_paths, set(),
                         "src.config 在 import 时自动加载了 .env")
        self.assertNotIn("DEEPSEEK_API_KEY", os.environ)


class TestEnvReaders(_EnvTestBase):
    def test_01_env_str(self):
        self.assertEqual(C.env_str("W20_NOPE_X", "dft"), "dft")
        os.environ["W20_STR"] = "x"
        self.assertEqual(C.env_str("W20_STR", "dft"), "x")
        os.environ["W20_STR"] = "   "
        self.assertEqual(C.env_str("W20_STR", "dft"), "dft", "空白视为未配置")

    def test_02_env_bool真值(self):
        for value in ("1", "true", "TRUE", "yes", "on", "y", "是"):
            os.environ["W20_BOOL"] = value
            self.assertTrue(C.env_bool("W20_BOOL"), f"{value!r} 应为真")

    def test_03_env_bool假值(self):
        for value in ("0", "false", "no", "off", "n", "否", ""):
            os.environ["W20_BOOL"] = value
            self.assertFalse(C.env_bool("W20_BOOL", True),
                             f"{value!r} 应为假（显式配置优先于默认值）")

    def test_04_env_bool未配置用默认值(self):
        os.environ.pop("W20_BOOL_MISSING", None)
        self.assertFalse(C.env_bool("W20_BOOL_MISSING"))
        self.assertTrue(C.env_bool("W20_BOOL_MISSING", True))

    def test_05_env_int(self):
        os.environ["W20_INT"] = "42"
        self.assertEqual(C.env_int("W20_INT", 7), 42)
        os.environ["W20_INT"] = "abc"
        self.assertEqual(C.env_int("W20_INT", 7), 7, "非法整数回落默认值，不抛异常")
        os.environ["W20_INT"] = "  "
        self.assertEqual(C.env_int("W20_INT", 7), 7)

    def test_06_业务开关默认值(self):
        for key in ("LLM_ENABLED", "LLM_AUDIT_LOG", "PERSISTENCE_BACKEND",
                    "WEB_AUTH_PASSWORD", "WEB_SECRET_KEY", "MAX_UPLOAD_MB"):
            os.environ.pop(key, None)
        self.assertFalse(C.llm_enabled(), "外部模型必须默认关闭")
        self.assertTrue(C.llm_audit_enabled(), "调用审计默认开启（留痕优先）")
        self.assertEqual(C.persistence_backend(), "sqlite")
        self.assertEqual(C.web_auth_password(), "")
        self.assertEqual(C.web_secret_key(), "")
        self.assertEqual(C.web_host(), "127.0.0.1")
        self.assertEqual(C.web_port(), 8501)
        self.assertEqual(C.max_upload_bytes(), 32 * 1024 * 1024)
        self.assertEqual(C.llm_model_name(), "")

    def test_07_业务开关显式覆盖(self):
        os.environ["LLM_ENABLED"] = "1"
        os.environ["LLM_AUDIT_LOG"] = "0"
        os.environ["WEB_AUTH_PASSWORD"] = "pw"
        os.environ["HOST"] = "0.0.0.0"
        os.environ["PORT"] = "9001"
        os.environ["MAX_UPLOAD_MB"] = "5"
        os.environ["DEEPSEEK_MODEL"] = "deepseek-flash"
        self.assertTrue(C.llm_enabled())
        self.assertFalse(C.llm_audit_enabled())
        self.assertEqual(C.web_auth_password(), "pw")
        self.assertEqual(C.web_host(), "0.0.0.0")
        self.assertEqual(C.web_port(), 9001)
        self.assertEqual(C.max_upload_bytes(), 5 * 1024 * 1024)
        self.assertEqual(C.llm_model_name(), "deepseek-flash")

    def test_08_非法上传额度回落默认(self):
        os.environ["MAX_UPLOAD_MB"] = "0"
        self.assertEqual(C.max_upload_bytes(), 32 * 1024 * 1024)
        os.environ["MAX_UPLOAD_MB"] = "-3"
        self.assertEqual(C.max_upload_bytes(), 32 * 1024 * 1024)

    def test_09_is_loopback(self):
        for host in ("127.0.0.1", "localhost", "LOCALHOST", "::1", "[::1]"):
            self.assertTrue(C.is_loopback(host), f"{host} 应视为本机回环")
        for host in ("0.0.0.0", "10.0.0.5", "example.com", ""):
            self.assertFalse(C.is_loopback(host), f"{host} 不应视为本机回环")

    def test_10_版本号(self):
        # W1 的验收口径是"APP_VERSION 存在且 >= 2.1.0"；W2 起版本会继续上调，
        # 因此这里断言下界而不是钉死某个值（钉死会让每次发版都误报）。
        parts = tuple(int(x) for x in C.APP_VERSION.split("."))
        self.assertGreaterEqual(parts, (2, 1, 0),
                                f"APP_VERSION={C.APP_VERSION} 低于 2.1.0")


class TestPersistenceBackendSelection(_EnvTestBase):
    """持久化默认 sqlite：显式配置才上云。"""

    def test_01_默认sqlite_即使存在SUPABASE配置(self):
        os.environ.pop("PERSISTENCE_BACKEND", None)
        os.environ["SUPABASE_URL"] = "http://127.0.0.1:9"
        os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "dummy-key"
        self.assertEqual(C.persistence_backend(), "sqlite")
        store = get_store()
        self.assertIsInstance(store, SQLiteStore,
                              "默认后端必须是 SQLiteStore，不能因为环境里有 SUPABASE_* 就上云")

    def test_02_合法取值(self):
        for value in ("sqlite", "supabase", "auto", "SQLITE", " Auto "):
            os.environ["PERSISTENCE_BACKEND"] = value
            self.assertEqual(C.persistence_backend(), value.strip().lower())

    def test_03_非法值回落sqlite并告警(self):
        os.environ["PERSISTENCE_BACKEND"] = "postgres"
        with self.assertLogs("src.config", level="WARNING") as logs:
            backend = C.persistence_backend()
        self.assertEqual(backend, "sqlite")
        self.assertTrue(any("PERSISTENCE_BACKEND" in line for line in logs.output))

    def test_04_supabase未配置时回落SQLite并记error(self):
        os.environ["PERSISTENCE_BACKEND"] = "supabase"
        for key in ("SUPABASE_URL", "SUPABASE_SERVICE_ROLE_KEY", "SUPABASE_DB_URL"):
            os.environ.pop(key, None)
        with self.assertLogs("src.persistence", level="ERROR"):
            store = get_store()
        self.assertIsInstance(store, SQLiteStore)

    def test_05_Store兼容别名保留(self):
        from src.persistence import Store
        self.assertTrue(callable(Store))
        self.assertIsInstance(Store(), SQLiteStore)


if __name__ == "__main__":
    unittest.main()
