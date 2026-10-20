"""
信息收集器注册表
"""
from typing import Dict, Type, Optional
from .base import BaseCollector
from .simulate import SimulateCollector
from .cli import CLICollector
from .web import WebCollector


class CollectorRegistry:
    """
    信息收集器注册表
    """
    _collectors: Dict[str, Type[BaseCollector]] = {}

    @classmethod
    def register(cls, name: str, collector_class: Type[BaseCollector]):
        """
        注册收集器
        """
        cls._collectors[name] = collector_class

    @classmethod
    def get(cls, name: str) -> Optional[Type[BaseCollector]]:
        """
        获取收集器类
        """
        return cls._collectors.get(name)

    @classmethod
    def create(cls, name: str, **kwargs) -> Optional[BaseCollector]:
        """
        创建收集器实例
        """
        collector_class = cls.get(name)
        if collector_class:
            return collector_class(**kwargs)
        return None

    @classmethod
    def list(cls) -> Dict[str, Type[BaseCollector]]:
        """
        列出所有已注册的收集器
        """
        return cls._collectors.copy()


# 注册默认收集器
CollectorRegistry.register('simulate', SimulateCollector)
CollectorRegistry.register('cli', CLICollector)
CollectorRegistry.register('web', WebCollector)


def get_collector(name: str = 'simulate', **kwargs) -> BaseCollector:
    """
    获取收集器实例的便捷函数

    Args:
        name: 收集器名称 ('simulate' 或 'cli')
        **kwargs: 传递给收集器构造函数的参数

    Returns:
        BaseCollector: 收集器实例
    """
    collector = CollectorRegistry.create(name, **kwargs)
    if collector is None:
        raise ValueError(f"未知的收集器: {name}，可用的收集器: {list(CollectorRegistry.list().keys())}")
    return collector
