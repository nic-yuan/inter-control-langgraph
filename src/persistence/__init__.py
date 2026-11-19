"""
数据持久化层 — 后端按配置选择

2.1.0 起后端由 `PERSISTENCE_BACKEND` 显式决定（见 src/config.py）：

- ``sqlite``（默认）：SQLiteStore，零依赖，本地开发 / 离线测试；
- ``supabase``：SupabaseStore（Postgres，容器重建后数据不丢失）— 用于 Meoo 部署，
  未配置连接信息时记 error 并回落 SQLite；
- ``auto``：保留旧行为——检测到 Supabase 连接信息
  （SUPABASE_DB_URL 或 SUPABASE_URL+SERVICE_ROLE_KEY）才用 Supabase，
  否则 SQLite。

为什么默认从"自动检测"改成 sqlite：机器/容器里只要恰好存在 SUPABASE_*，
旧逻辑就会把本地数据写到云端，而且表面上看不出后端变了。默认必须是确定的。

用法：
  from src.persistence import get_store
  store = get_store()
  case_id = store.save_case(case_dict, result_dict, docs_dict)
"""

import os

from .store import Store as SQLiteStore
from src import config
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _supabase_configured() -> bool:
    """是否具备 Supabase 连接信息（沿用旧逻辑的判定口径）。"""
    return bool(
        os.getenv("SUPABASE_DB_URL")
        or (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
    )


def _make_supabase_store():
    """构造 SupabaseStore（延迟导入，未配置时不会触发依赖加载）。"""
    from .supabase_store import SupabaseStore

    return SupabaseStore()


def get_store():
    """按配置返回合适的存储后端（默认 SQLiteStore）。"""
    backend = config.persistence_backend()

    if backend == "sqlite":
        return SQLiteStore()

    if backend == "supabase":
        if not _supabase_configured():
            logger.error(
                "PERSISTENCE_BACKEND=supabase 但缺少连接信息"
                "（SUPABASE_DB_URL 或 SUPABASE_URL+SERVICE_ROLE_KEY），回落本地 SQLite"
            )
            return SQLiteStore()
        try:
            return _make_supabase_store()
        except Exception as e:  # 连接失败则优雅降级到本地 SQLite
            logger.error("Supabase 存储初始化失败，回退到本地 SQLite: %s", e)
            return SQLiteStore()

    # auto：保留 2.1.0 之前的自动检测行为
    if _supabase_configured():
        try:
            return _make_supabase_store()
        except Exception as e:  # 连接失败则优雅降级到本地 SQLite
            logger.error("Supabase 存储初始化失败，回退到本地 SQLite: %s", e)
    return SQLiteStore()


# 向后兼容：Store() 等价于 get_store()（返回存储实例）
Store = get_store
