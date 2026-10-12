"""
文档解析器 — PDF / Excel / Word / TXT → 文本 → 智能匹配输入材料字段
"""

from .doc_parser import parse_file, _match_input_materials

__all__ = ["parse_file"]
