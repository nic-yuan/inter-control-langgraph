"""
LLM 模块：封装 DeepSeek API 调用，提供文档分析、访谈提纲生成、访谈记录分析等能力。
"""

from src.llm.deepseek_client import (
    chat,
    chat_json,
    analyze_documents,
    generate_interview_outline,
    analyze_interview_records,
    extract_control_evidence,
)

__all__ = [
    "chat",
    "chat_json",
    "analyze_documents",
    "generate_interview_outline",
    "analyze_interview_records",
    "extract_control_evidence",
]
