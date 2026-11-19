"""LLM 调用审计（2.1.0 · A3 后端）。

目的：企业材料一旦发给外部模型，就必须能回答"**什么时候、哪个节点、
把多少字、发给了哪个模型、成功还是失败**"——这是数据出境的留痕底线，
也是排查"报告某段是模型写的还是引擎写的"的依据。

设计约束：

1. **审计失败绝不影响主流程**：写盘异常一律吞掉（日志组件坏掉不能把检查搞挂）。
2. **默认写 `logs/llm_calls.jsonl`**（UTF-8、每行一条 JSON、追加）。
   单文件超过 10MB 轮转为 `llm_calls.jsonl.1`（只保留一代，防止无限膨胀）。
3. **`LLM_AUDIT_LOG=0` 时整体跳过**（含上下文管理器，不产生任何 I/O）。
4. 节点名通过 `contextvars.ContextVar` 传递，`llm_node()` 可嵌套；
   线程池里的调用点需要各自 `with llm_node(...)`（contextvars 不会自动
   传播进新建线程）。

用法::

    from src.llm.audit import llm_node, audit_llm_call, current_node

    with llm_node("S4 风险评估"):
        audit_llm_call("deepseek-v3.2", prompt_chars=1234, ok=True, elapsed_ms=880)
"""

from __future__ import annotations

import contextlib
import contextvars
import json
import os
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, Iterator, Optional

from src import config

# 单个日志文件的大小上限，超过即轮转为 `.1`
MAX_LOG_BYTES = 10 * 1024 * 1024

# 当前 LLM 节点名（默认空串 = 不在任何具名节点内）
_current_node: contextvars.ContextVar[str] = contextvars.ContextVar(
    "llm_current_node", default=""
)

# 多线程同时写同一个文件时保证行不交错
_WRITE_LOCK = threading.Lock()


def current_node() -> str:
    """返回当前上下文的 LLM 节点名（不在节点内时为空串）。"""
    return _current_node.get() or ""


@contextlib.contextmanager
def llm_node(name: str) -> Iterator[None]:
    """把一组 LLM 调用标记为同一个业务节点（可嵌套，退出时恢复外层）。"""
    token = _current_node.set(str(name or ""))
    try:
        yield
    finally:
        _current_node.reset(token)


def log_path() -> Path:
    """审计日志路径。

    默认 `<repo>/logs/llm_calls.jsonl`；测试可用环境变量
    `LLM_AUDIT_LOG_PATH` 重定向到临时目录（避免污染仓库）。
    """
    override = os.getenv("LLM_AUDIT_LOG_PATH")
    if override:
        return Path(override)
    return Path(__file__).resolve().parent.parent.parent / "logs" / "llm_calls.jsonl"


def _rotate_if_needed(path: Path) -> None:
    """单文件超过 MAX_LOG_BYTES 时轮转为 `.1`（覆盖旧 `.1`）。"""
    try:
        if path.is_file() and path.stat().st_size > MAX_LOG_BYTES:
            os.replace(str(path), str(path) + ".1")
    except OSError:
        # 轮转失败不阻断写入：继续往原文件追加即可
        pass


def audit_llm_call(
    model: str,
    prompt_chars: int,
    ok: bool,
    elapsed_ms: int,
    error: str = "",
) -> None:
    """记录一次 LLM 调用（追加一行 JSON）。

    Args:
        model: 实际调用的模型名。
        prompt_chars: 送入模型的提示词字符数（衡量数据出境规模）。
        ok: 调用是否成功（成功指拿到可用输出）。
        elapsed_ms: 耗时（毫秒）。
        error: 失败原因摘要（成功时为空）。

    Note:
        本函数**保证不抛异常**：审计是旁路，不允许让主流程失败。
    """
    try:
        if not config.llm_audit_enabled():
            return
        record: Dict[str, object] = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "node": current_node(),
            "model": str(model or ""),
            "prompt_chars": int(prompt_chars or 0),
            "ok": bool(ok),
            "elapsed_ms": int(elapsed_ms or 0),
            "error": str(error or "")[:500],
        }
        line = json.dumps(record, ensure_ascii=False)
        path = log_path()
        with _WRITE_LOCK:
            path.parent.mkdir(parents=True, exist_ok=True)
            _rotate_if_needed(path)
            with path.open("a", encoding="utf-8") as f:
                f.write(line + "\n")
    except Exception:
        # 审计写盘失败必须静默：日志坏了不能连带把检查/报告流程搞挂
        return


__all__ = [
    "MAX_LOG_BYTES",
    "current_node",
    "llm_node",
    "log_path",
    "audit_llm_call",
]
