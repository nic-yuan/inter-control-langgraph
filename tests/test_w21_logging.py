# -*- coding: utf-8 -*-
"""W21 · 日志配置（src/utils/logger.py `setup_logging_from_env()`）测试。

验收口径（W2-B）：
1. 落盘：默认生成 `logs/app.log` 同级的文件，UTF-8，实际写进去；
2. 轮转参数：`LOG_ROTATE_MB` / `LOG_BACKUPS` 作用于 RotatingFileHandler；
3. 幂等：重复调用不重复添加 handler；
4. `LOG_TO_FILE=0` 不落盘（只剩 stdout）；
5. `LOG_LEVEL` 生效；
6. 写盘不可用时**静默回退 stdout**，不抛异常；
7. 老接口 `setup_logging` / `get_logger` 语义不变。

注意：这些测试会临时改写 root logger 的 handler，setUp/tearDown 负责快照恢复，
不污染其它测试（也避免把 pytest 自己的日志捕获 handler 弄丢）。
"""

import logging
import logging.handlers
import os
import tempfile
import unittest
from pathlib import Path

from src.utils import logger as L

_ENV_KEYS = ("LOG_LEVEL", "LOG_FILE", "LOG_DIR",
             "LOG_ROTATE_MB", "LOG_BACKUPS", "LOG_TO_FILE")


class _LoggingTestBase(unittest.TestCase):
    def setUp(self):
        self._env_snapshot = dict(os.environ)
        self._root = logging.getLogger()
        self._handler_snapshot = list(self._root.handlers)
        self._level_snapshot = self._root.level
        for key in _ENV_KEYS:
            os.environ.pop(key, None)
        L._reset_for_tests()
        self._tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp_dir.cleanup)
        self.tmp = Path(self._tmp_dir.name)
        os.environ["LOG_DIR"] = str(self.tmp)
        os.environ["LOG_FILE"] = "app.log"

    def tearDown(self):
        for handler in list(self._root.handlers):
            if handler not in self._handler_snapshot:
                self._root.removeHandler(handler)
                try:
                    handler.close()
                except Exception:
                    pass
        self._root.setLevel(self._level_snapshot)
        # 恢复 snapshot 中的 handler（setup 里可能被移除/关闭，重新挂回即可）
        for handler in self._handler_snapshot:
            if handler not in self._root.handlers:
                self._root.addHandler(handler)
        L._reset_for_tests()
        os.environ.clear()
        os.environ.update(self._env_snapshot)

    # -- 工具 -------------------------------------------------------------
    def _root_file_handlers(self):
        return [h for h in self._root.handlers
                if isinstance(h, logging.FileHandler)]

    def _root_stream_handlers(self):
        return [h for h in self._root.handlers
                if isinstance(h, logging.StreamHandler)
                and not isinstance(h, logging.FileHandler)]

    def _flush_all(self):
        for handler in self._root.handlers:
            try:
                handler.flush()
            except Exception:
                pass

    def _log(self, message: str, level: int = logging.INFO):
        L.get_logger("w21_logging_test").log(level, message)
        self._flush_all()


class TestSetupLoggingFromEnv(_LoggingTestBase):
    def test_01_默认落盘并实际写入(self):
        path = L.setup_logging_from_env()

        self.assertIsNotNone(path, "默认应落盘")
        expected = self.tmp / "app.log"
        self.assertEqual(Path(path), expected)
        self.assertTrue(expected.is_file(), "日志文件未创建")

        # 轮转参数默认：10MB / 3 份，UTF-8
        files = self._root_file_handlers()
        self.assertEqual(len(files), 1)
        handler = files[0]
        self.assertIsInstance(handler, logging.handlers.RotatingFileHandler)
        self.assertEqual(handler.maxBytes, 10 * 1024 * 1024)
        self.assertEqual(handler.backupCount, 3)
        self.assertEqual(str(handler.encoding).lower(), "utf-8")

        # stdout 仍在
        self.assertGreaterEqual(len(self._root_stream_handlers()), 1)

        self._log("写盘验证-中文")
        content = expected.read_text(encoding="utf-8")
        self.assertIn("写盘验证-中文", content)

    def test_02_轮转参数生效(self):
        os.environ["LOG_ROTATE_MB"] = "1"
        os.environ["LOG_BACKUPS"] = "2"
        L.setup_logging_from_env()

        handler = self._root_file_handlers()[0]
        self.assertEqual(handler.maxBytes, 1 * 1024 * 1024)
        self.assertEqual(handler.backupCount, 2)

    def test_03_实际触发轮转(self):
        os.environ["LOG_ROTATE_MB"] = "0.001"  # ≈1KB，便于在小文件上触发
        os.environ["LOG_BACKUPS"] = "1"
        path = L.setup_logging_from_env()
        log_file = Path(path)

        self._log("A" * 2048)
        self._log("B" * 2048)

        rotated = Path(str(log_file) + ".1")
        self.assertTrue(rotated.is_file(),
                        f"超过阈值应轮转为 {rotated.name}；目录：{list(self.tmp.iterdir())}")

    def test_04_幂等_重复调用不重复加handler(self):
        L.setup_logging_from_env()
        count_first = len(self._root.handlers)
        file_count_first = len(self._root_file_handlers())

        L.setup_logging_from_env()
        L.setup_logging_from_env()

        self.assertEqual(len(self._root.handlers), count_first)
        self.assertEqual(len(self._root_file_handlers()), file_count_first)

    def test_05_LOG_TO_FILE_0不落盘(self):
        os.environ["LOG_TO_FILE"] = "0"
        path = L.setup_logging_from_env()

        self.assertIsNone(path)
        self.assertEqual(self._root_file_handlers(), [])
        self.assertGreaterEqual(len(self._root_stream_handlers()), 1)
        self.assertFalse((self.tmp / "app.log").exists(), "关闭落盘后不应创建文件")
        # 仍然可以正常打日志（走 stdout）
        self._log("仅 stdout")

    def test_06_LOG_LEVEL生效(self):
        os.environ["LOG_LEVEL"] = "DEBUG"
        L.setup_logging_from_env()
        self.assertEqual(self._root.level, logging.DEBUG)

    def test_07_非法LOG_LEVEL回落INFO(self):
        os.environ["LOG_LEVEL"] = "LOUD"
        L.setup_logging_from_env()
        self.assertEqual(self._root.level, logging.INFO)

    def test_08_写盘不可用时静默回退stdout(self):
        blocker = self.tmp / "blocker"
        blocker.write_text("我是文件，不是目录", encoding="utf-8")
        os.environ["LOG_DIR"] = str(blocker)  # 无法在其下建目录

        try:
            path = L.setup_logging_from_env()
        except Exception as e:  # pragma: no cover
            self.fail(f"写盘失败不得抛异常，实际：{type(e).__name__}: {e}")

        self.assertIsNone(path, "写盘失败应返回 None 并回退 stdout")
        self.assertEqual(self._root_file_handlers(), [])
        self.assertGreaterEqual(len(self._root_stream_handlers()), 1)
        self._log("回退后仍应能打日志")

    def test_09_LOG_FILE绝对路径(self):
        absolute = self.tmp / "sub" / "abs.log"
        os.environ["LOG_FILE"] = str(absolute)
        path = L.setup_logging_from_env()
        self.assertEqual(Path(path), absolute)
        self.assertTrue(absolute.is_file(), "绝对路径的父目录应自动创建")

    def test_10_同一路径只加载一次环境变量(self):
        """幂等不仅是 handler 数不变：二次调用也不应读取新的 env 值。"""
        L.setup_logging_from_env()
        first = self._root_file_handlers()[0]
        os.environ["LOG_ROTATE_MB"] = "1"
        L.setup_logging_from_env()
        self.assertIs(self._root_file_handlers()[0], first)
        self.assertEqual(self._root_file_handlers()[0].maxBytes, 10 * 1024 * 1024)


class TestLegacyApiUnchanged(_LoggingTestBase):
    """老接口语义不变（既有代码与测试依赖）。"""

    def test_01_get_logger未初始化时自动初始化(self):
        L._reset_for_tests()
        logger = L.get_logger("w21_legacy")
        self.assertIsInstance(logger, logging.Logger)
        self.assertTrue(L._initialized)

    def test_02_setup_logging保留文件参数(self):
        L._reset_for_tests()
        log_file = self.tmp / "legacy.log"
        L.setup_logging("DEBUG", str(log_file))
        self.assertEqual(self._root.level, logging.DEBUG)

        L.get_logger("w21_legacy").info("老接口写盘")
        for handler in self._root.handlers:
            try:
                handler.flush()
            except Exception:
                pass
        self.assertTrue(log_file.is_file())
        self.assertIn("老接口写盘", log_file.read_text(encoding="utf-8"))

    def test_03_setup_logging幂等(self):
        L._reset_for_tests()
        L.setup_logging()
        first = list(self._root.handlers)
        L.setup_logging()
        self.assertEqual(self._root.handlers, first)


if __name__ == "__main__":
    unittest.main()
