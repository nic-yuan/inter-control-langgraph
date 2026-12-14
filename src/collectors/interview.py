"""
访谈模块

提供：
- 生成访谈提纲（基于 COSO 五要素 + 公司信息）
- 分析访谈记录（上传的问答文本 → 控制发现）
- 提供访谈作业指导（怎么问、问谁、怎么记，见 get_technique_guide）
"""

from typing import Dict, List, Any, Optional

from src.llm.deepseek_client import (
    generate_interview_outline,
    analyze_interview_records,
)
from src.knowledge import get_interview_technique_guide
from src.utils.logger import get_logger

logger = get_logger(__name__)


def get_technique_guide() -> str:
    """返回内控访谈作业指导全文。

    供访谈提纲生成、底稿导出、报告附录等环节引用，作为"访谈方法"的权威说明。
    内容涵盖：访谈证据定位、访谈前准备、按对象分关注点、提问技术、
    可信度信号识别、记录规范、常见误区。
    """
    return get_interview_technique_guide()


def build_outline(company_info: Dict[str, Any]) -> Dict[str, Any]:
    """生成访谈提纲。

    Args:
        company_info: {
            company, business_type, main_business, employee_count,
            annual_revenue, org_structure, platforms, markets
        }
    Returns:
        LLM 生成的访谈提纲 JSON
    """
    logger.info("开始为 %s 生成访谈提纲", company_info.get("company"))
    return generate_interview_outline(company_info)


def parse_interview_text(text: str) -> List[Dict[str, str]]:
    """将自由格式的访谈文本解析为结构化 Q&A 记录。

    支持格式：
        Q: ... / A: ... （中英文）
        问：... / 答：...
        Q1: ... / A1: ...
        1. 问题文本\n   答：回答文本

    Returns:
        [{"question": "...", "answer": "...", "respondent": "未知"}, ...]
    """
    import re

    records = []
    # 尝试 Q/A 格式
    qa_pairs = re.findall(
        r'(?:Q\d*[:：]|问\d*[:：])\s*(.+?)\s*(?:A\d*[:：]|答\d*[:：])\s*(.+?)(?=(?:Q\d*[:：]|问\d*[:：]|\Z))',
        text, re.DOTALL | re.IGNORECASE
    )
    if qa_pairs:
        for q, a in qa_pairs:
            records.append({"question": q.strip(), "answer": a.strip(), "respondent": "未知"})
        return records

    # 尝试编号格式
    numbered = re.findall(
        r'\d+[\.\、\)]\s*(.+?)\n\s*(?:答|A)[:：]?\s*(.+?)(?=\n\s*\d+[\.\、\)]|\Z)',
        text, re.DOTALL
    )
    if numbered:
        for q, a in numbered:
            records.append({"question": q.strip(), "answer": a.strip(), "respondent": "未知"})
        return records

    # 回退：整段作为一条
    if text.strip():
        records.append({"question": "访谈记录", "answer": text.strip(), "respondent": "未知"})

    return records


def analyze_records(records: List[Dict[str, str]]) -> Dict[str, Any]:
    """分析访谈记录，提取控制发现。

    Args:
        records: [{"question": "...", "answer": "...", "respondent": "..."}, ...]
    Returns:
        LLM 分析结果 JSON
    """
    logger.info("开始分析 %d 条访谈记录", len(records))
    return analyze_interview_records(records)


def process_interview(
    raw_text: Optional[str] = None,
    records: Optional[List[Dict[str, str]]] = None,
) -> Dict[str, Any]:
    """访谈处理入口：解析文本 → LLM 分析。

    Args:
        raw_text: 自由格式的访谈文本（如果提供，自动解析为 Q&A）
        records: 已结构化的 Q&A 记录（如果已构造好）
    Returns:
        LLM 分析结果 JSON
    """
    if records is None and raw_text:
        records = parse_interview_text(raw_text)

    if not records:
        return {"control_evidence": [], "findings": [], "overall_assessment": "未提供访谈记录。"}

    return analyze_records(records)
