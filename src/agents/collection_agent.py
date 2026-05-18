"""
信息收集Agent

LangGraph学习：
- 这个Agent负责执行访谈和收集文件
- 通过多种收集方式：模拟/CLI/Web等
"""

import os
from typing import Dict, List
from src.state import ComplianceCheckState
from src.collectors import get_collector
from src.utils.logger import get_logger

logger = get_logger(__name__)


def collection_node(
    state: ComplianceCheckState,
    collector_name: str = None
) -> ComplianceCheckState:
    """
    信息收集节点

    LangGraph核心概念：Node（节点）
    - 接收访谈清单和文件清单
    - 通过收集信息（支持多种收集模式）
    - 更新State中的interview_records和collected_documents字段

    Args:
        state: 工作流状态
        collector_name: 收集器名称 ('simulate' 或 'cli'，默认从环境变量读取)
    """
    print("\n" + "="*50)
    print("信息收集Agent - 开始收集信息")
    print("="*50)

    interview_checklist = state.get("interview_checklist", [])
    document_checklist = state.get("document_checklist", [])
    check_id = state.get("check_id")
    business_type = state.get("business_type", "通用")

    logger.info("需要访谈的问题数量: %d, 需要收集的文件数量: %d", len(interview_checklist), len(document_checklist))

    if not interview_checklist and not document_checklist:
        logger.warning("清单为空，跳过信息收集")
        return {
            "interview_records": [],
            "collected_documents": {}
        }

    # 确定使用哪个收集器
    if collector_name is None:
        collector_name = os.getenv("COLLECTOR_TYPE", "simulate")

    logger.info("使用收集模式: %s", collector_name)

    try:
        kwargs = {}
        if collector_name == "web" and check_id:
            kwargs["check_id"] = check_id
        
        collector = get_collector(collector_name, **kwargs)
    except ValueError as e:
        logger.warning("%s，使用默认的 simulate 收集器", e)
        collector = get_collector("simulate")

    result = collector.collect(
        questions=interview_checklist,
        document_list=document_checklist,
        business_type=business_type
    )

    interview_records = result.get("interview_records", {})
    collected_documents = result.get("collected_documents", {})

    logger.info("收集的访谈记录数量: %d, 文件摘要数量: %d", len(interview_records), len(collected_documents))

    return {
        "interview_records": interview_records,
        "collected_documents": collected_documents
    }
