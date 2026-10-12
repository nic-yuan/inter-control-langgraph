"""
跟进Agent - 生成最终合规检查报告 + 整改跟踪计划

功能：1. 整合所有检查结果，生成专业合规检查报告
2. 制定整改跟踪计划（跟踪节点、复查方式、预警机制）
3. 建立整改闭环的初始状态"""

import json
from typing import Any
from datetime import datetime, timedelta
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import StrOutputParser

from src.state import ComplianceCheckState
from src.utils.llm import get_default_llm
from src.agents.fault_tolerant import with_fault_tolerance
from src.utils.logger import get_logger
from src.utils.formatters import format_risk_assessment, format_rectification_measures
from src.knowledge import (
    get_knowledge_for_business_type,
    get_regulations_for_business_type,
    is_crossborder,
    get_crossborder_system_intro,
)

logger = get_logger(__name__)


SYSTEM_PROMPT = """你是一个专业的内部控制合规检查报告撰写专家。
【角色定义】你具备以下专业背景：
- 精通COSO内部控制框架（2013年版）
- 熟悉中国企业内部控制规范体系
- 擅长撰写专业的合规检查报告
- 了解各类业务的风险特征
【专业知识】{coso_knowledge}

【报告撰写原则】1. 客观公正：基于访谈记录和文件证据，避免主观臆断，如实反映发现
2. 结构清晰：按照标准报告结构组织内容，使用层级标题，逻辑连贯
3. 专业规范：使用专业术语，引用内控标准，符合行业惯例
4. 实用导向：明确指出风险，提供可操作建议，便于跟踪整改

【报告结构要求】请按照以下结构撰写报告：

1. 执行摘要
   - 报告背景（1-2句）
   - 主要发现（2-3个关键结论）
   - 风险等级总评

2. 检查概况
   - 业务类型、检查范围、检查方法、检查时间
3. 控制环境评估
   - 组织架构、职责分工、人员能力方面的评价

4. 风险评估结果
   - 风险等级、发生概率、风险敞口
   - 主要风险点（按COSO五要素分类呈现）

5. 风险分析详情
   - 每个风险点的详细描述
   - 原因分析
   - 影响评估

6. 整改建议
   - 针对每个风险点的具体措施
   - 优先级排序
   - 时间表和责任人
7. 结论与建议
   - 整体评价
   - 后续跟踪建议

【四步推理法】第一步：信息整合 - 整理风险评估结果、风险点清单、整改措施
第二步：结构规划 - 确定报告框架，分配各部分篇幅
第三步：内容撰写 - 从执行摘要开始，按照结构依次撰写
第四步：质量检查 - 检查事实准确性，确保表述专业

【输出格式】使用Markdown格式输出报告。适当的标题层级（#, ##, ###）。关键数据使用表格或列表呈现。"""


def build_system_prompt(business_type: str) -> str:
    coso_knowledge = get_knowledge_for_business_type(business_type)
    regulations = get_regulations_for_business_type(business_type)
    if is_crossborder(business_type):
        return (
            get_crossborder_system_intro(business_type)
            + "\n\n【专业知识】\n" + coso_knowledge + "\n\n" + regulations
            + "\n\n【报告原则（跨境商家版）】\n"
            "1. 用大白话写，别堆术语\n"
            "2. 报告 = 风险点 + 今天要做的动作 + 截止日 + 去哪办\n"
            "3. 高风险项（封店/扣货/罚款）置顶，标注紧迫度\n"
            "4. 结尾给一张'本周待办清单'\n"
            "【输出格式】使用 Markdown，标题层级清晰，关键动作列表化。"
        )
    return SYSTEM_PROMPT.format(
        coso_knowledge=coso_knowledge + "\n\n" + regulations
    )


@with_fault_tolerance(name="followup_node", max_retries=2, default_value={
    "final_report": "报告生成失败", "rectification_status": "待整改", "rectification_tracking": []
})
def followup_node(state: ComplianceCheckState) -> ComplianceCheckState:
    print("\n" + "=" * 50)
    print("跟进Agent - 生成最终报告")
    print("=" * 50)

    business_type = state.get("business_type", "通用")
    business_mode = state.get("business_mode", "default")
    check_id = state.get("check_id")
    risk_assessment = state.get("risk_assessment")
    rectification_measures = state.get("rectification_measures", [])
    rectification_timeline = state.get("rectification_timeline", "")
    rectification_priority = state.get("rectification_priority", "中")

    logger.info("业务类型: %s, 业务模式: %s, 检查ID: %s", business_type, business_mode, check_id)

    if risk_assessment:
        logger.info("风险等级: %s, 风险敞口: %s",
                   risk_assessment.get('risk_level', '未知'), risk_assessment.get('exposure', '未知'))

    if rectification_measures:
        logger.info("整改措施数量: %d", len(rectification_measures))

    system_prompt = build_system_prompt(business_type)

    risk_text = format_risk_assessment(risk_assessment)
    measures_text = format_rectification_measures(rectification_measures)

    prompt = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"""请根据以下信息生成完整的合规检查报告。
【基本信息】业务模式: {business_mode}
业务类型: {business_type}
检查ID: {check_id}
生成时间: {datetime.now().strftime('%Y年%m月%d日')}

【风险评估结果】{risk_text}

【整改措施】{measures_text}

【整改时间表】{rectification_timeline}

【整改优先级】{rectification_priority}

请按照四步推理法撰写报告，使用Markdown格式输出。""")
    ]

    output_parser = StrOutputParser()
    llm = get_default_llm()
    chain = llm | output_parser

    logger.info("正在调用LLM生成报告...")

    try:
        final_report = chain.invoke(prompt)

        logger.info("报告长度: %d 字符", len(final_report))

        tracking_plan = _build_rectification_tracking(rectification_measures, risk_assessment)

        return {
            "final_report": final_report,
            "rectification_status": "待整改",
            "rectification_tracking": tracking_plan
        }

    except Exception as e:
        logger.error("生成报告失败: %s", e)
        tracking_plan = _build_rectification_tracking(rectification_measures, risk_assessment)
        return {
            "final_report": f"报告生成失败: {str(e)}",
            "rectification_status": "待整改",
            "rectification_tracking": tracking_plan
        }


def _build_rectification_tracking(measures: Any, risk_assessment: Any) -> list:
    """构建整改跟踪计划"""
    if not measures:
        return []

    today = datetime.now()
    tracking = []

    if isinstance(measures, list):
        for i, m in enumerate(measures):
            if isinstance(m, dict):
                measure_text = m.get('measure', str(m))
                timeline = m.get('timeline', '')
                target_risk = m.get('target_risk', '')

                days = 30
                if "1个月" in timeline or "一个月" in timeline:
                    days = 30
                elif "2个月" in timeline or "两个月" in timeline:
                    days = 60
                elif "3个月" in timeline or "三个月" in timeline:
                    days = 90
                elif "周" in timeline:
                    days = 14
                elif "6个月" in timeline:
                    days = 180

                tracking.append({
                    "measure_index": i,
                    "measure": measure_text,
                    "target_risk": target_risk,
                    "deadline": (today + timedelta(days=days)).strftime("%Y-%m-%d"),
                    "status": "待执行",
                    "progress": 0,
                    "checkpoints": [
                        {"date": (today + timedelta(days=days//3)).strftime("%Y-%m-%d"), "milestone": "中期检查"},
                        {"date": (today + timedelta(days=days)).strftime("%Y-%m-%d"), "milestone": "完成复查"}
                    ]
                })

    risk_level = risk_assessment.get('risk_level', '中') if risk_assessment else '中'
    return tracking
