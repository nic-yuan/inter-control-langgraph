"""
数据库模块
简化版 - 只有单表CheckReport
"""
from .database import init_db, get_session, engine
from .models import Base, CheckReport
from .crud import CRUDOperations

__all__ = [
    'init_db',
    'get_session',
    'engine',
    'Base',
    'CheckReport',
    'CRUDOperations'
]
