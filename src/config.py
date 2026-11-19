"""集中配置层 —— 唯一的"读环境变量"入口（2.1.0 起）。

为什么要单独一个模块：

1. **.env 从"摆设"变成真的会加载**。此前文档让用户 `cp .env.example .env`，
   但代码里没有任何地方读取 `.env`，配了等于没配（最坏的一类静默失效）。
   现在由脚本 / 服务入口显式调用 `bootstrap()` 加载，且**不覆盖已存在的
   环境变量**——容器/CI 注入的变量优先级永远高于文件。
2. **默认值必须是安全的**。持久化默认 SQLite（不会因为机器上恰好有
   SUPABASE_* 就偷偷上云）、外部模型默认关闭（不配置就等于不用）、
   上传限额默认 32MB。这些默认值散落在各文件里时无法审计，收敛到这里。
3. **import 时必须零副作用**。这一点是硬约束：测试进程里可能带着真实
   API key，若 `import src.config` 就自动加载 `.env`，会把"本应跳过"的
   真实 LLM 实测套件唤醒并发起网络请求。所以 `bootstrap()` 只能被入口显式调用。

用法::

    from src import config

    config.bootstrap()          # 入口处调用一次（幂等）
    port = config.web_port()
"""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Dict, Optional

# 应用版本号：W1 起对外统一的版本口径（RUN.md / /api/status / CHANGELOG 都用它）
# 2.1.0 = W1 安全止血；2.2.0 = W2 数据治理 + 部署形态 + 填写向导；
# 2.3.0 = W3 Schema 全量校验 + 结果区重构；2.4.0 = W4 安全层接线（门4/门5）；
# 2.5.0 = W5 HITL 逐项决策 + 拆题；2.6.0 = W6 四能力入口 + 草稿 + 签署页；
# 2.7.0 = W7 响应式/可访问性 + 交付包 core/full + Excel 台账；
# 2.8.0 = W8 便携安装包 + 交付文档四件套；2.9.0 = W9 许可/CI/最终验收（交付版）
APP_VERSION = "2.9.0"

logger = logging.getLogger(__name__)

# 视为"真"的取值（大小写不敏感）
_TRUE_VALUES = frozenset({"1", "true", "yes", "on", "y", "是"})
# 视为"假"的取值；未识别且非空的值按"假"处理（安全侧默认关闭）
_FALSE_VALUES = frozenset({"0", "false", "no", "off", "n", "否", ""})

_VALID_BACKENDS = ("sqlite", "supabase", "auto")

# bootstrap() 已加载过的 .env 路径（幂等用）。reset_for_tests() 会清空。
_bootstrapped_paths: set = set()
# 已从文件加载过的键（仅用于诊断，不参与判断）
_loaded_keys: Dict[str, str] = {}


# ---------------------------------------------------------------------------
# .env 加载
# ---------------------------------------------------------------------------

def _default_env_path() -> Path:
    """默认 .env 位置：仓库根目录下的 `.env`（src/config.py 的上一级上一级）。"""
    return Path(__file__).resolve().parent.parent / ".env"


def _strip_inline_comment(value: str) -> str:
    """保守地剥掉行尾注释。

    只把"空白之后的 `#`"当作注释起点，避免误伤密码/URL 里的 `#`
    （保守的含义：宁可留下半截注释，也不要把真实值截断）。
    """
    for i, ch in enumerate(value):
        if ch == "#" and (i == 0 or value[i - 1].isspace()):
            return value[:i]
    return value


def parse_env_text(text: str) -> Dict[str, str]:
    """解析 .env 文本为键值对（纯函数，便于测试）。

    支持：
    - UTF-8 BOM（调用方解码用 utf-8-sig）
    - 空行、`#` 注释行
    - 行首 `export ` / `set ` 前缀
    - `KEY=value`（值为空也保留）
    - 单/双引号包裹（引号内不剥注释、不 strip）
    - 未加引号时的行尾注释：仅 ` #...` 形式
    """
    out: Dict[str, str] = {}
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        # 行首 export 前缀（`export KEY=value`），也容忍 `set KEY=value`
        for prefix in ("export ", "set "):
            if line.startswith(prefix):
                line = line[len(prefix):].lstrip()
                break
        if "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if not key or any(c.isspace() for c in key):
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] in ("'", '"') and value[-1] == value[0]:
            # 引号包裹：去掉引号，内容原样保留（\n 不转义，避免把路径改写）
            value = value[1:-1]
        elif value:
            value = _strip_inline_comment(value).strip()
        out[key] = value
    return out


def bootstrap(path: Optional[str] = None) -> Dict[str, str]:
    """把 .env 加载进 `os.environ`（**不覆盖已存在的环境变量**）。

    Args:
        path: .env 文件路径；None 表示仓库根目录的 `.env`。

    Returns:
        本次真正写入 `os.environ` 的键值（文件不存在 / 键已存在 / 重复调用
        时为 `{}`）。注意是"本次生效"的值，不是文件全部内容。

    Note:
        幂等：同一路径只会加载一次。**绝不能在 import 时调用**，理由见模块
        开头第 3 条（会把真实 key 注入测试进程并触发真实网络请求）。
    """
    env_path = Path(path).expanduser() if path else _default_env_path()
    try:
        resolved = env_path.resolve()
    except OSError:  # 极端路径异常时按原样字符串当键
        resolved = env_path
    if resolved in _bootstrapped_paths:
        return {}

    if not env_path.is_file():
        # 没有 .env 是正常状态（环境变量由容器/CI 注入），不告警
        _bootstrapped_paths.add(resolved)
        return {}

    try:
        # utf-8-sig：Windows 记事本可能写 BOM，带 BOM 时首行 `#` 注释不会被识别
        text = env_path.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError) as e:
        logger.warning("读取 .env 失败（%s）：%s，改用进程环境变量", env_path, e)
        _bootstrapped_paths.add(resolved)
        return {}

    loaded: Dict[str, str] = {}
    for key, value in parse_env_text(text).items():
        if key in os.environ:
            # 已存在（包括空字符串）一律不覆盖：容器/CI 优先级高于文件
            continue
        os.environ[key] = value
        loaded[key] = value
    _loaded_keys.update(loaded)
    _bootstrapped_paths.add(resolved)
    if loaded:
        logger.info("已从 %s 加载 %d 项配置（不覆盖已有环境变量）", env_path, len(loaded))
    return loaded


def reset_for_tests() -> None:
    """清空 bootstrap 的幂等缓存（仅测试用；不修改 os.environ）。"""
    _bootstrapped_paths.clear()
    _loaded_keys.clear()


# ---------------------------------------------------------------------------
# 基础读取器
# ---------------------------------------------------------------------------

def env_str(name: str, default: str = "") -> str:
    """读字符串环境变量：未设置或为空白时返回 default。"""
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw if raw.strip() else default


def env_bool(name: str, default: bool = False) -> bool:
    """读布尔环境变量：1/true/yes/on/y/是 为真，0/false/no/off/n/否/空 为假。

    未识别的非空取值按"假"处理 —— 配置写错时宁可关闭功能，不要误开启。
    """
    raw = os.getenv(name)
    if raw is None:
        return bool(default)
    s = raw.strip().lower()
    if s in _TRUE_VALUES:
        return True
    if s in _FALSE_VALUES:
        return False
    logger.warning("环境变量 %s=%r 不是可识别的布尔值，按 False 处理", name, raw)
    return False


def env_int(name: str, default: int = 0) -> int:
    """读整数环境变量：缺失/非法时返回 default 并告警（不抛异常）。"""
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except (TypeError, ValueError):
        logger.warning("环境变量 %s=%r 不是合法整数，改用默认值 %r", name, raw, default)
        return default


# ---------------------------------------------------------------------------
# 业务配置项
# ---------------------------------------------------------------------------

def persistence_backend() -> str:
    """持久化后端：sqlite | supabase | auto，默认 sqlite。

    非法值记 warning 并回落 sqlite —— 拼错 `PERSISTENCE_BACKEND` 时不能
    悄悄按 auto 上云（那正是 2.1.0 要修的"库里有没有 SUPABASE_* 就换后端"）。
    """
    raw = os.getenv("PERSISTENCE_BACKEND")
    if raw is None or not raw.strip():
        return "sqlite"
    backend = raw.strip().lower()
    if backend in _VALID_BACKENDS:
        return backend
    logger.warning("PERSISTENCE_BACKEND=%r 非法（仅支持 %s），回落 sqlite",
                   raw, "/".join(_VALID_BACKENDS))
    return "sqlite"


def llm_enabled() -> bool:
    """是否允许调用外部大模型。默认 False（不配置 = 不用，材料不出本机）。"""
    return env_bool("LLM_ENABLED", False)


def llm_audit_enabled() -> bool:
    """是否把 LLM 调用写入 logs/llm_calls.jsonl。默认 True（留痕优先）。"""
    return env_bool("LLM_AUDIT_LOG", True)


def web_auth_password() -> str:
    """Web 登录口令；空字符串表示不启用登录（仅限本机监听）。"""
    return env_str("WEB_AUTH_PASSWORD", "")


def web_secret_key() -> str:
    """Flask session 密钥；空字符串表示由调用方生成进程内随机值。"""
    return env_str("WEB_SECRET_KEY", "")


def web_host() -> str:
    """Web 监听地址，默认 127.0.0.1（只监听本机）。"""
    return env_str("HOST", "127.0.0.1")


def web_port() -> int:
    """Web 监听端口，默认 8501（与 Dockerfile / nginx.conf / compose 一致）。"""
    return env_int("PORT", 8501)


def max_upload_bytes() -> int:
    """单次上传上限（字节）。由 MAX_UPLOAD_MB（默认 32）换算。"""
    mb = env_int("MAX_UPLOAD_MB", 32)
    if mb <= 0:  # 0/负数会让所有上传被拒，按默认值兜底
        logger.warning("MAX_UPLOAD_MB=%r 非法（必须 > 0），改用默认 32", mb)
        mb = 32
    return mb * 1024 * 1024


def llm_model_name() -> str:
    """显式配置的模型名；未配置返回空串，由 deepseek_client 决定默认模型。"""
    return env_str("DEEPSEEK_MODEL", "")


def is_loopback(host: str) -> bool:
    """判断监听地址是否为本机回环（127.0.0.1 / localhost / ::1）。"""
    h = (host or "").strip().lower()
    if h.startswith("[") and h.endswith("]"):  # IPv6 带方括号形式
        h = h[1:-1]
    if h in ("127.0.0.1", "localhost", "::1", "0:0:0:0:0:0:0:1"):
        return True
    return h.startswith("127.")


__all__ = [
    "APP_VERSION",
    "bootstrap",
    "reset_for_tests",
    "parse_env_text",
    "env_str",
    "env_bool",
    "env_int",
    "persistence_backend",
    "llm_enabled",
    "llm_audit_enabled",
    "web_auth_password",
    "web_secret_key",
    "web_host",
    "web_port",
    "max_upload_bytes",
    "llm_model_name",
    "is_loopback",
]
