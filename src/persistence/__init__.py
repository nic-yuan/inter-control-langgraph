"""
数据持久化层 — 后端自动选择

- 检测到 Supabase 连接信息（SUPABASE_DB_URL 或 SUPABASE_URL+SERVICE_ROLE_KEY）
  时，使用 SupabaseStore（Postgres，容器重建后数据不丢失）— 用于 Meoo 部署。
- 否则回退到 SQLite（零依赖，本地开发 / 离线测试）。

用法：
  from src.persistence import get_store
  store = get_store()
  case_id = store.save_case(case_dict, result_dict, docs_dict)
"""

import os

from .store import Store as SQLiteStore
from src.utils.logger import get_logger

logger = get_logger(__name__)


def get_store():
    """根据运行环境返回合适的存储后端。"""
    supabase_configured = bool(
        os.getenv("SUPABASE_DB_URL")
        or (os.getenv("SUPABASE_URL") and os.getenv("SUPABASE_SERVICE_ROLE_KEY"))
    )
    if supabase_configured:
        try:
            from .supabase_store import SupabaseStore

            return SupabaseStore()
        except Exception as e:  # 连接失败则优雅降级到本地 SQLite
            logger.error("Supabase 存储初始化失败，回退到本地 SQLite: %s", e)
    return SQLiteStore()


# 向后兼容：Store() 等价于 get_store()（返回存储实例）
Store = get_store
