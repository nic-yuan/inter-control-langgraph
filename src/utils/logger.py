"""日志配置（2.2.0 起支持"按环境变量配置 + 文件轮转"）。

两层语义：

- `setup_logging(level, log_file=None)`：原有接口，保留给脚本/库按需调用；
  输出 stdout，可选一个**不轮转**的文件。
- `setup_logging_from_env()`：服务入口（Web）用，从环境变量读取级别与轮转参数，
  同时输出 stdout 与**按大小轮转**的 UTF-8 文件；**幂等**；`logs/` 自动创建；
  文件不可写时**静默回退 stdout**，绝不让日志组件把服务搞崩。

环境变量（括号内为默认值）：

===============  ==========  ====================================================
LOG_LEVEL        INFO        日志级别（DEBUG/INFO/WARNING/ERROR/CRITICAL）
LOG_DIR          logs        日志目录，相对路径按仓库根目录解析
LOG_FILE         logs/app.log 日志文件路径：绝对路径直接用；带目录的相对路径按仓库
                             根目录解析；只给文件名时落在 LOG_DIR 下
LOG_ROTATE_MB    10          单文件轮转阈值（MB，可用小数）；<=0 表示不轮转
LOG_BACKUPS      3           轮转保留的历史文件个数
LOG_TO_FILE      1           是否落盘；0 = 只输出 stdout
===============  ==========  ====================================================

为什么默认写文件：生产用 waitress 后没有 Flask dev server 的彩色控制台输出，
`docker compose logs` 也会随容器重建丢失；留一份轮转文件才能事后排查
"为什么这次检查失败了"。轮转上限（10MB × 3 份）保证长期运行不会把磁盘写满。
"""

import logging
import logging.handlers
import os
import sys
from pathlib import Path
from typing import Optional

_LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
_DATE_FORMAT = "%H:%M:%S"

# 仓库根目录（src/utils/logger.py → src/utils → src → 仓库根）
_REPO_ROOT = Path(__file__).resolve().parent.parent.parent

_initialized = False

# 是否已由 setup_logging_from_env() 配置过（幂等标记，与 _initialized 分开：
# 老接口 setup_logging() 也算已初始化，但不代表环境变量配置已生效）
_log_env_configured = False
# setup_logging_from_env() 实际使用的日志文件（未落盘时为 None）
_configured_log_path: Optional[str] = None


# ---------------------------------------------------------------------------
# 环境变量读取（本模块不依赖 src/config.py：日志是更底层的设施，
# 且这两个模块互相独立可以避免"配置坏了导致日志也起不来"）
# ---------------------------------------------------------------------------

_TRUE_VALUES = frozenset({"1", "true", "yes", "on", "y", "是"})
_FALSE_VALUES = frozenset({"0", "false", "no", "off", "n", "否", ""})


def _env_str(name: str, default: str) -> str:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip()
    return value if value else default


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return float(raw.strip())
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in _TRUE_VALUES:
        return True
    if value in _FALSE_VALUES:
        return False
    return default


# ---------------------------------------------------------------------------
# Handler
# ---------------------------------------------------------------------------

class _SilentRotatingFileHandler(logging.handlers.RotatingFileHandler):
    """写盘失败（磁盘满 / 权限变化）时不把异常抛给业务代码。

    logging 默认把 handler 异常打印到 stderr，虽不至于崩服务，但会污染输出；
    这里直接静默——stdout handler 仍在，日志不会完全丢。
    """

    def handleError(self, record):  # noqa: N802 (logging 约定的方法名)
        pass


def _resolve_log_path(log_dir: str, log_file: str) -> Path:
    """把 LOG_DIR / LOG_FILE 解析成最终文件路径。

    - `LOG_FILE` 是绝对路径 → 直接用；
    - 是带目录的相对路径（如默认 `logs/app.log`）→ 按仓库根目录解析；
    - 只有文件名（如 `app.log`）→ 落在 `LOG_DIR` 下。
    """
    path = Path(log_file).expanduser()
    if path.is_absolute():
        return path
    if path.parent != Path("."):
        return _REPO_ROOT / path
    log_dir_path = Path(log_dir).expanduser()
    base = log_dir_path if log_dir_path.is_absolute() else _REPO_ROOT / log_dir_path
    return base / path


def _clear_root_handlers(root: logging.Logger) -> None:
    """移除并关闭 root 上已有 handler（避免重复输出）。"""
    for handler in list(root.handlers):
        root.removeHandler(handler)
        try:
            handler.close()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 公开接口
# ---------------------------------------------------------------------------

def setup_logging(level: str = "INFO", log_file: Optional[str] = None):
    """原有接口：stdout +（可选）简单文件，不轮转。

    保留原语义与签名；重复调用不重复配置。
    """
    global _initialized
    if _initialized:
        return

    handlers = [logging.StreamHandler(sys.stdout)]
    if log_file:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))

    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format=_LOG_FORMAT,
        datefmt=_DATE_FORMAT,
        handlers=handlers,
        force=True,
    )
    _initialized = True


def setup_logging_from_env() -> Optional[str]:
    """按环境变量配置日志：stdout + UTF-8 轮转文件（幂等）。

    Returns:
        实际使用的日志文件路径字符串；未落盘（LOG_TO_FILE=0 或写盘失败回退
        stdout）时返回 None。

    Note:
        写盘失败（目录不可建 / 无权限等）时静默回退 stdout，不抛异常。
        重复调用不会重复添加 handler，也不会重新读取环境变量。
    """
    global _initialized, _log_env_configured, _configured_log_path
    if _log_env_configured:
        return _configured_log_path

    level_name = _env_str("LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        level = logging.INFO

    root = logging.getLogger()
    _clear_root_handlers(root)

    formatter = logging.Formatter(_LOG_FORMAT, _DATE_FORMAT)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    handlers = [stream_handler]

    log_path: Optional[Path] = None
    if _env_bool("LOG_TO_FILE", True):
        try:
            log_path = _resolve_log_path(
                _env_str("LOG_DIR", "logs"),
                _env_str("LOG_FILE", "logs/app.log"),
            )
            log_path.parent.mkdir(parents=True, exist_ok=True)

            rotate_mb = _env_float("LOG_ROTATE_MB", 10.0)
            max_bytes = int(rotate_mb * 1024 * 1024) if rotate_mb > 0 else 0
            backups = _env_int("LOG_BACKUPS", 3)
            if backups < 0:
                backups = 0
            file_handler = _SilentRotatingFileHandler(
                str(log_path),
                maxBytes=max_bytes,
                backupCount=backups,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            handlers.append(file_handler)
        except Exception:
            # 写盘失败静默回退：仍然保留 stdout handler，不阻断主流程
            log_path = None

    for handler in handlers:
        root.addHandler(handler)
    root.setLevel(level)

    _initialized = True
    _log_env_configured = True
    _configured_log_path = str(log_path) if log_path else None
    return _configured_log_path


def get_logger(name: str) -> logging.Logger:
    """取 logger；若尚未初始化则按原逻辑做一次 stdout 配置。"""
    if not _initialized:
        setup_logging()
    return logging.getLogger(name)


def _reset_for_tests() -> None:
    """仅重置本模块的幂等标记（测试用；不改动 root logger 的 handler）。"""
    global _initialized, _log_env_configured, _configured_log_path
    _initialized = False
    _log_env_configured = False
    _configured_log_path = None
