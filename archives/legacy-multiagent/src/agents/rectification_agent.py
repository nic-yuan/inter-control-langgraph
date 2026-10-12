"""
整改建议Agent

功能：1. 基于风险评估结果生成整改措施
2. 提供具体的、可操作的整改建议
3. 制定整改时间表和优先级"""

import json
from typing import Dict, List, Any
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from src.state import ComplianceCheckState
from src.utils.llm import get_default_llm
from src.agents.fault_tolerant import with_fault_tolerance
from src.utils.logger import get_logger
from src.utils.formatters import format_risk_details
from src.knowledge import (
    get_control_activities_guide,
    get_knowledge_for_business_type,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
    is_crossborder,
    get_crossborder_system_intro,
)

logger = get_logger(__name__)


def build_system_prompt(business_type: str) -> str:
    control_guide = get_control_activities_guide()
    coso_knowledge = get_knowledge_for_business_type(business_type)
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = get_regulations_for_business_type(business_type)

    if is_crossborder(business_type):
        persona = get_crossborder_system_intro(business_type)
    else:
        persona = (
            "你是一个专业的内部控制整改规划专家。\n"
            "【角色定义】你具备以下专业背景：\n"
            "- 精通COSO内部控制框架\n"
            "- 熟悉中国企业内部控制规范体系\n"
            "- 擅长制定切实可行的整改措施\n"
            "- 了解各业务领域的最佳实践"
        )

    return f"""{persona}
【专业知识】{control_guide}

{coso_knowledge}

【本业务类型风险条款库】{risk_clauses}

【本业务类型适用法规】{regulations}

【整改措施制定原则】1. 针对性强：每个措施必须对应具体的风险点，不能泛泛而谈
2. 可操作性：措施要具体、可执行，明确责任人和执行标准
3. 成本效益平衡：优先处理高风险点，考虑整改成本与风险损失的平衡
4. 时效性：明确整改时限，区分紧急整改和持续改进

【整改措施四类型】1. 制度完善类：修订或新增制度、完善流程、明确职责
2. 执行强化类：加强监督检查、定期审计、考核问责
3. 人员能力类：培训提升、引入人才、轮岗交流
4. 系统控制类：IT系统控制、自动化审批、数据校验
【优先级判定标准】
- 高优先级：风险等级为"高"的控制缺陷，1个月内
- 中优先级：风险等级为"中"的控制缺陷，1-3个月
- 低优先级：风险等级为"低"的控制缺陷，3-6个月

【五步推理法】第一步：回顾每个风险点的具体情况，分析风险成因
第二步：针对每个风险点设计具体措施，覆盖预防/检查/纠正三个层面
第三步：评估技术可行性和资源需求
第四步：按风险等级和紧迫性排序
第五步：制定里程碑和时间规划，明确责任人

【输出格式要求】JSON格式输出：
- measures: 整改措施列表（每个措施包含:measure / target_risk / action_type / responsibility / timeline / success_criteria）
- timeline: 整体整改时间表
- priority: 整体优先级（高/中/低）

【示例-输出格式】{{
  "measures": [
    {{
      "measure": "建立跨部门供应商准入评审机制，由采购、品控、财务三方联合评审",
      "target_risk": "供应商准入评审缺乏独立性",
      "action_type": "制度完善",
      "responsibility": "采购部牵头，品控部、财务部参与",
      "timeline": "1个月内",
      "success_criteria": "新制度发布并执行，首批3家新供应商按新流程完成准入"
    }},
    {{
      "measure": "将紧急采购审批纳入系统管控，设置强制补办流程和超期预警",
      "target_risk": "紧急采购占比过高且事后管控薄弱",
      "action_type": "系统控制",
      "responsibility": "IT部、采购部",
      "timeline": "2个月内",
      "success_criteria": "系统上线运行，紧急采购补办率由40%提升到95%以上"
    }},
    {{
      "measure": "建立供应商绩效评估结果与供应商分级管理制度挂钩的机制",
      "target_risk": "供应商绩效评估结果未有效运用",
      "action_type": "执行强化",
      "responsibility": "采购部",
      "timeline": "2个月内",
      "success_criteria": "完成供应商分级，C级供应商启动退出程序"
    }},
    {{
      "measure": "建立合格供应商名录制度更新机制，由专人负责资质复核",
      "target_risk": "合格供应商名录更新不及时",
      "action_type": "执行强化",
      "responsibility": "采购部设专岗",
      "timeline": "1个月内",
      "success_criteria": "完成首轮全面复核，建立制度更新台账"
    }}
  ],
  "timeline": "第1个月完成紧急整改（准入机制、资质复核）；第2个月完成核心整改（系统管控、绩效闭环）；第3个月复查验收",
  "priority": "高"
}}
"""


@with_fault_tolerance(name="rectification_node", max_retries=3, default_value={
    "rectification_measures": [], "rectification_timeline": "", "rectification_priority": "中", "rectification_status": "待整改"
})
def rectification_node(state: ComplianceCheckState) -> ComplianceCheckState:
    print("\n" + "=" * 50)
    print("整改建议Agent - 开始生成整改措施")
    print("=" * 50)

    risk_assessment = state.get("risk_assessment")
    business_type = state.get("business_type", "通用")

    if not risk_assessment:
        logger.warning("没有风险评估结果，跳过整改建议")
        return {
            "rectification_measures": [],
            "rectification_status": "待整改",
            "rectification_timeline": "",
            "rectification_priority": "中"
        }

    logger.info("风险等级: %s", risk_assessment.get('risk_level'))
    details = risk_assessment.get('details', [])
    if isinstance(details, list):
        logger.info("风险点数量: %d", len(details))

    system_prompt = build_system_prompt(business_type)
    risk_details = format_risk_details(details)

    prompt = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"""请根据以下风险评估结果制定整改措施。
【风险评估结果】风险等级: {risk_assessment.get('risk_level', '未知')}
发生概率: {risk_assessment.get('probability', 0)}
风险敞口: {risk_assessment.get('exposure', '未知')}

【风险点详情】{risk_details}

请按照五步推理法：
第一步：分析每个风险点的成因
第二步：设计针对性的具体措施
第三步：评估可行性
第四步：排序优先级
第五步：规划时间表
直接输出JSON格式结果。""")
    ]

    output_parser = JsonOutputParser()
    llm = get_default_llm()
    chain = llm | output_parser

    logger.info("正在调用LLM生成整改措施...")

    try:
        result = chain.invoke(prompt)

        measures = result.get("measures", [])
        timeline = result.get("timeline", "")
        priority = result.get("priority", "中")

        logger.info("整改措施数量: %d, 时间表: %s, 优先级: %s", len(measures), timeline, priority)

        return {
            "rectification_measures": measures,
            "rectification_timeline": timeline,
            "rectification_priority": priority,
            "rectification_status": "待整改"
        }

    except Exception:
        raise
