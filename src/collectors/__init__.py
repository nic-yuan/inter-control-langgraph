"""
信息收集器模块 - 支持多种收集方式
"""
from .base import BaseCollector
from .simulate import SimulateCollector
from .cli import CLICollector
from .registry import CollectorRegistry, get_collector

__all__ = [
    'BaseCollector',
    'SimulateCollector',
    'CLICollector',
    'CollectorRegistry',
    'get_collector'
]
