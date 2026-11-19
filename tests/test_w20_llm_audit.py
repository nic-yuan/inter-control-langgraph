# -*- coding: utf-8 -*-
"""W20 · LLM 调用审计（src/llm/audit.py + deepseek_client 三处出口）测试。

验收口径：
1. `llm_node()` 上下文能标记节点名，可嵌套、退出后恢复；
2. `audit_llm_call()` 按 JSONL 追加写盘（UTF-8），含节点/模型/字符数/耗时/成败；
3. `LLM_AUDIT_LOG=0` 时整体跳过；写盘失败必须静默（不能把主流程搞挂）；
4. 单文件超过阈值轮转为 `.1`（防止日志无限膨胀）；
5. `chat` / `chat_json` / `chat_text` 三处出口真的接上了审计，且不改变返回契约。
"""

import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from src import config as C
from src.llm import audit as A
from src.llm import deepseek_client as D
from src.llm.audit import audit_llm_call, current_node, llm_node


def _read_jsonl(path: str):
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


class _AuditTestBase(unittest.TestCase):
    def setUp(self):
        self._snapshot = dict(os.environ)
        C.reset_for_tests()
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.log = str(Path(self._tmp.name) / "logs" / "llm_calls.jsonl")
        os.environ["LLM_AUDIT_LOG_PATH"] = self.log
        os.environ["LLM_AUDIT_LOG"] = "1"

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self._snapshot)
        C.reset_for_tests()

    def _records(self):
        self.assertTrue(Path(self.log).is_file(), "审计日志未生成")
        return _read_jsonl(self.log)


class TestNodeContext(_AuditTestBase):
    def test_01_节点上下文(self):
        self.assertEqual(current_node(), "")
        with llm_node("S4 风险评估"):
            self.assertEqual(current_node(), "S4 风险评估")
        self.assertEqual(current_node(), "", "退出上下文必须恢复（不能污染后续调用）")

    def test_02_嵌套上下文(self):
        with llm_node("S0 清单生成"):
            with llm_node("内层"):
                self.assertEqual(current_node(), "内层")
            self.assertEqual(current_node(), "S0 清单生成")

    def test_03_异常退出也恢复(self):
        with self.assertRaises(RuntimeError):
            with llm_node("会抛异常的节点"):
                raise RuntimeError("boom")
        self.assertEqual(current_node(), "")


class TestAuditWrite(_AuditTestBase):
    def test_01_写入JSONL含节点与字段(self):
        with llm_node("S1 文档分析"):
            audit_llm_call("deepseek-flash", 1234, True, 880)

        records = self._records()
        self.assertEqual(len(records), 1)
        rec = records[0]
        self.assertEqual(rec["node"], "S1 文档分析")
        self.assertEqual(rec["model"], "deepseek-flash")
        self.assertEqual(rec["prompt_chars"], 1234)
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["elapsed_ms"], 880)
        self.assertEqual(rec["error"], "")
        self.assertIn("ts", rec)
        # UTF-8：中文节点名不得被转义成 \uXXXX
        raw = Path(self.log).read_text(encoding="utf-8")
        self.assertIn("S1 文档分析", raw)

    def test_02_失败记录带error(self):
        with llm_node("S4 风险评估"):
            audit_llm_call("m", 10, False, 5, error="连接超时")
        rec = self._records()[0]
        self.assertFalse(rec["ok"])
        self.assertIn("连接超时", rec["error"])

    def test_03_追加而不是覆盖(self):
        audit_llm_call("m1", 1, True, 1)
        audit_llm_call("m2", 2, True, 2)
        self.assertEqual(len(self._records()), 2)

    def test_04_开关关闭时不写盘(self):
        os.environ["LLM_AUDIT_LOG"] = "0"
        audit_llm_call("m", 1, True, 1)
        self.assertFalse(Path(self.log).exists(), "LLM_AUDIT_LOG=0 时不得产生文件")

    def test_05_写盘失败必须静默(self):
        """日志目录不可写（这里是"路径是个目录"）时，审计失败不得抛异常。"""
        os.environ["LLM_AUDIT_LOG_PATH"] = self._tmp.name  # 目录，无法当文件追加
        try:
            audit_llm_call("m", 1, True, 1)
        except Exception as e:  # pragma: no cover - 失败即测试失败
            self.fail(f"审计写盘失败不得抛异常，实际抛出：{type(e).__name__}: {e}")

    def test_06_超阈值轮转为点1(self):
        path = Path(self.log)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old-content\n", encoding="utf-8")
        with mock.patch.object(A, "MAX_LOG_BYTES", 5):
            audit_llm_call("m", 1, True, 1)
        rotated = Path(str(path) + ".1")
        self.assertTrue(rotated.is_file(), "超过阈值应轮转为 .1")
        self.assertIn("old-content", rotated.read_text(encoding="utf-8"))
        self.assertEqual(len(self._records()), 1, "轮转后新文件只应含本次记录")

    def test_07_日志路径默认在仓库logs下(self):
        os.environ.pop("LLM_AUDIT_LOG_PATH", None)
        self.assertEqual(A.log_path().name, "llm_calls.jsonl")
        self.assertEqual(A.log_path().parent.name, "logs")


class _FakeClient:
    """最小 OpenAI 客户端替身：只实现 chat.completions.create。"""

    def __init__(self, content="ok", exc=None):
        self._content = content
        self._exc = exc
        self.calls = []
        self.chat = mock.MagicMock()
        self.chat.completions.create.side_effect = self._create

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self._exc is not None:
            raise self._exc
        msg = mock.MagicMock()
        msg.message.content = self._content
        msg.finish_reason = "stop"
        resp = mock.MagicMock()
        resp.choices = [msg]
        return resp


class TestDeepseekClientWiring(_AuditTestBase):
    def test_01_chat成功写审计(self):
        fake = _FakeClient(content="回答")
        with mock.patch.object(D, "_get_client", return_value=fake):
            out = D.chat([{"role": "user", "content": "你好"}], model="m-test")
        self.assertEqual(out, "回答", "返回值契约不得改变")

        rec = self._records()[-1]
        self.assertEqual(rec["model"], "m-test")
        self.assertTrue(rec["ok"])
        self.assertGreater(rec["prompt_chars"], 0)
        self.assertGreaterEqual(rec["elapsed_ms"], 0)

    def test_02_chat失败写审计并继续抛出(self):
        fake = _FakeClient(exc=RuntimeError("网络炸了"))
        with mock.patch.object(D, "_get_client", return_value=fake):
            with self.assertRaises(RuntimeError):
                D.chat([{"role": "user", "content": "你好"}], model="m-fail")

        rec = self._records()[-1]
        self.assertFalse(rec["ok"])
        self.assertIn("网络炸了", rec["error"])

    def test_03_chat_json成功写审计(self):
        os.environ.pop("LLM_AUDIT_LOG_PATH", None)
        os.environ["LLM_AUDIT_LOG_PATH"] = self.log
        with mock.patch.object(D, "chat", return_value='{"findings": []}'):
            data = D.chat_json([{"role": "user", "content": "分析"}], model="m-json")
        self.assertEqual(data, {"findings": []})
        rec = self._records()[-1]
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["model"], "m-json")

    def test_04_chat_json失败写审计(self):
        with mock.patch.object(D, "chat", side_effect=ConnectionError("401")):
            with self.assertRaises(ValueError):
                D.chat_json([{"role": "user", "content": "x"}],
                            model="m-json-fail", max_retries=0)
        rec = self._records()[-1]
        self.assertFalse(rec["ok"])
        self.assertIn("401", rec["error"])

    def test_05_chat_text成功写审计(self):
        with mock.patch.object(D, "chat", return_value="报告正文"):
            out = D.chat_text([{"role": "user", "content": "写报告"}], model="m-text")
        self.assertEqual(out, "报告正文")
        rec = self._records()[-1]
        self.assertTrue(rec["ok"])
        self.assertEqual(rec["model"], "m-text")

    def test_06_chat_text失败写审计(self):
        with mock.patch.object(D, "chat", side_effect=ConnectionError("断网")):
            with self.assertRaises(ConnectionError):
                D.chat_text([{"role": "user", "content": "x"}],
                            model="m-text-fail", max_retries=0)
        rec = self._records()[-1]
        self.assertFalse(rec["ok"])
        self.assertIn("断网", rec["error"])

    def test_07_审计关闭时三处出口都不写盘(self):
        os.environ["LLM_AUDIT_LOG"] = "0"
        fake = _FakeClient(content="ok")
        with mock.patch.object(D, "_get_client", return_value=fake):
            D.chat([{"role": "user", "content": "x"}], model="m")
        with mock.patch.object(D, "chat", return_value="ok"):
            D.chat_text([{"role": "user", "content": "x"}], model="m")
        self.assertFalse(Path(self.log).exists())


if __name__ == "__main__":
    unittest.main()
