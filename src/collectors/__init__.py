"""
信息收集器模块 - 支持多种收集方式

**重要约束**：本包会被 `src.specialist_web` 懒加载
（`importlib.import_module("src.collectors.file_upload")`），而该调用被
`try/except` 包裹 —— 一旦 `__init__` 导入了任何不存在的模块，整个包导入失败，
异常会被静默吞掉，表现为「Web 端上传按钮没反应」，极难排查。

历史上 `__init__` 曾导入已删除的 `.simulate`，正是这样把上传功能变成了死功能。
因此这里**只导入确实存在、且依赖已安装的模块**。新增导出前先确认模块存在。
"""
from .base import BaseCollector
from .cli import CLICollector
from .file_upload import extract_text, process_uploads
from .interview import (
    build_outline,
    parse_interview_text,
    analyze_records,
    process_interview,
)

__all__ = [
    'BaseCollector',
    'CLICollector',
    'extract_text',
    'process_uploads',
    'build_outline',
    'parse_interview_text',
    'analyze_records',
    'process_interview',
]
