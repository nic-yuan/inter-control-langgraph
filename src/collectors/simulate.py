"""
模拟信息收集器 - 使用 LLM 生成高仿真合规检查数据

与 Checklist / Risk Agent 同等级别的 Prompt 质量：
- 注入 COSO 框架和中国内控规范
- 生成包含真实风险信号的回答
- 回答符合业务逻辑，不完全虚构
"""

import json
from typing import Dict, List
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser
from .base import BaseCollector
from src.utils.llm import get_default_llm
from src.knowledge import (
    get_knowledge_for_business_type,
    get_coso_checklist_guide,
)


INTERVIEW_SYSTEM = """你是一家大型企业（电商集团集团旗下）的业务部门负责人，正在接受内部控制合规检查团队的访谈。

【角色设定】
- 你在一线业务部门工作多年，熟悉日常操作流程
- 你态度友好、配合检查，但回答时不会刻意暴露问题
- 你会在回答中自然流露出一些管理上的不足或控制缺陷
- 你的回答应该像一个真实的业务人员，而非合规专家

【COSO内部控制框架知识】
{coso_knowledge}

【清单生成指南 - 仅供理解检查重点】
{checklist_guide}

【回答设计原则】
1. 真实感：回答要像真实业务人员的口吻，包含具体细节（如流程名称、系统名称、金额范围）
2. 风险信号：每3-4个回答中至少有一个包含潜在的控制缺陷或风险点
3. 自洽性：同一个业务的回答之间逻辑一致
4. 多样性：不同问题展现不同侧面——有的展示制度健全，有的暴露执行偏差

【回答中可自然流露的风险信号类型】
- 制度上规范但执行中存在"例外情况"
- 有些事情"一直都是这么做"但缺乏书面记录
- 关键岗位人员变动时的交接漏洞
- 紧急情况下的简化流程被滥用
- 跨部门配合时职责边界不清
- 数据记录不够完整或更新不及时
- 系统控制与实际操作存在差距

【输出格式】
JSON 格式，key 是原问题，value 是回答内容。
"""

DOCUMENT_SYSTEM = """你是一个企业的文档管理人员，正在整理合规检查所需的文件。

【角色设定】
- 你熟悉公司各类管理文件和业务记录
- 你提供的内容摘要需要体现文件的实际状况
- 文件摘要可能包含正面信息（制度完善）和负面信息（记录缺失）

【文件摘要设计原则】
1. 具体性：包含具体的制度名称、数据期间、审批流程描述
2. 证据价值：摘要内容能支撑后续的风险评估
3. 真实性：部分文件可能存在更新不及时、记录不完整等"真实"问题

【输出格式】
JSON 格式，key 是文件名，value 是内容摘要（150-200字）。
"""


class SimulateCollector(BaseCollector):
    """
    模拟信息收集器 - 使用 LLM 生成高仿真合规检查数据
    """

    def __init__(self):
        self.llm = get_default_llm()

    def collect_interview(
        self,
        questions: List[str],
        **kwargs
    ) -> Dict[str, str]:
        if not questions:
            return {}

        business_type = kwargs.get("business_type", "通用")
        coso_knowledge = get_knowledge_for_business_type(business_type)
        checklist_guide = get_coso_checklist_guide()

        system_prompt = INTERVIEW_SYSTEM.format(
            coso_knowledge=coso_knowledge,
            checklist_guide=checklist_guide
        )

        prompt = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"""请模拟回答以下合规检查访谈问题（业务类型：{business_type}）。

访谈问题：
{chr(10).join(f'{i+1}. {q}' for i, q in enumerate(questions))}

请对每个问题给出真实、具体的回答，直接输出JSON格式结果。""")
        ]

        output_parser = JsonOutputParser()
        chain = self.llm | output_parser

        try:
            result = chain.invoke(prompt)
            return result
        except Exception as e:
            print(f"[WARNING] LLM 访谈模拟失败: {e}，使用基础模拟")
            return {q: f"关于「{q}」这个问题，我们已有相关制度规定，目前的执行情况基本符合要求。" for q in questions}

    def collect_documents(
        self,
        document_list: List[str],
        **kwargs
    ) -> Dict[str, str]:
        if not document_list:
            return {}

        business_type = kwargs.get("business_type", "通用")
        coso_knowledge = get_knowledge_for_business_type(business_type)

        system_prompt = DOCUMENT_SYSTEM.format(coso_knowledge=coso_knowledge)

        prompt = [
            SystemMessage(content=system_prompt),
            HumanMessage(content=f"""请为以下文件清单（业务类型：{business_type}）生成内容摘要。

文件清单：
{chr(10).join(f'{i+1}. {d}' for i, d in enumerate(document_list))}

请为每个文件生成150-200字的内容摘要，直接输出JSON格式结果。""")
        ]

        output_parser = JsonOutputParser()
        chain = self.llm | output_parser

        try:
            result = chain.invoke(prompt)
            return result
        except Exception as e:
            print(f"[WARNING] LLM 文件模拟失败: {e}，使用基础模拟")
            return {d: f"文件「{d}」已归档，内容完整，最后一次更新时间为最近一个季度。" for d in document_list}
