"""
清单生成Agent

功能：
1. 根据业务类型生成访谈清单
2. 根据业务类型生成文件清单
3. 基于COSO框架和中国企业内控规范进行设计
"""

import json
from typing import Dict, List
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from src.state import ComplianceCheckState
from src.utils.llm import get_default_llm
from src.utils.logger import get_logger
from src.agents.fault_tolerant import with_fault_tolerance
from src.knowledge import (
    get_knowledge_for_business_type,
    get_coso_checklist_guide,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
    is_crossborder,
    get_crossborder_system_intro,
)

logger = get_logger(__name__)


def build_system_prompt(business_type: str) -> str:
    knowledge = get_knowledge_for_business_type(business_type)
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = get_regulations_for_business_type(business_type)

    if is_crossborder(business_type):
        persona = get_crossborder_system_intro(business_type)
        checklist_guide = (
            "【清单生成原则（跨境商家版）】\n"
            "1. 按'上架前 / 发货前 / 对账前'三个节点生成自检清单\n"
            "2. 每条都给'动作 + 去哪办 + 最晚何时'，不要只列风险\n"
            "3. 标注风险等级（高=封店/扣货/罚款，中=下架/扣分，低=体验问题）\n"
            "4. 涉及平台新规时，提示'对你有无影响、影响哪批 SKU'"
        )
        interview_label = "每日合规自检清单"
        document_label = "需补齐的资质 / 单据清单"
    else:
        persona = (
            "你是一个专业的内部控制合规检查专家。\n\n"
            "【角色定义】你具备以下专业背景：\n"
            "- 精通COSO内部控制框架（2013年版）\n"
            "- 熟悉中国企业内部控制规范体系\n"
            "- 了解《企业内部控制基本规范》(2008)\n"
            "- 熟悉《企业内部控制应用指引》(2010)\n\n"
            "【核心能力】\n"
            "1. 能够根据业务类型设计全面的合规检查清单\n"
            "2. 访谈问题覆盖COSO五要素（控制环境、风险评估、控制活动、信息与沟通、监控）\n"
            "3. 文件清单包含业务关键控制点所需的支持性文件\n"
            "4. 问题设计遵循重要性原则和制衡性原则"
        )
        checklist_guide = get_coso_checklist_guide()
        interview_label = "访谈问题清单"
        document_label = "文件清单"

    return f"""{persona}

【专业知识】
{knowledge}

【清单生成指南】
{checklist_guide}

【本业务类型风险条款库】
{risk_clauses}

【本业务类型适用法规】
{regulations}

【输出格式要求】
请以JSON格式输出，包含以下字段：
- interview_checklist: {interview_label}（数组格式，每个问题为字符串）
- document_checklist: {document_label}（数组格式，每个文件为字符串）

【访谈问题设计原则】
1. 覆盖COSO五要素：
   - 控制环境：询问组织架构、职责分工、人员能力
   - 风险评估：询问风险识别、分析、应对
   - 控制活动：询问审批流程、职责分离、实物控制
   - 信息与沟通：询问信息质量、上下沟通
   - 监控：询问检查监督、问题整改

2. 问题类型分布：
   - 制度流程类（30%）
   - 执行情况类（40%）
   - 证据支持类（30%）

【两步推理法】
第一步：分析该业务类型的核心流程和关键控制点
第二步：基于控制点逐一设计针对性的访谈问题和文件清单

【示例一 - 采购管理】
输入：业务类型 = 采购管理
输出：
{{
  "interview_checklist": [
    "采购部门的组织架构和职责分工是如何设置的？采购与验收、付款的职责是否分离？",
    "供应商准入标准包括哪些维度？准入评审由哪个部门牵头？",
    "请描述询价、比价到确定供应商的完整流程。",
    "采购合同的审批权限如何划分？超过多少金额需要总经理审批？",
    "紧急采购的触发条件和事后补办流程是什么？上一年度紧急采购占比多少？",
    "验收环节如何确保数量和质量符合要求？验收与采购的职责是否分离？",
    "付款审批的流程和权限设置是怎样的？预付款和到货付款的处理有何不同？",
    "供应商绩效评估的频率和维度是什么？评估结果如何影响后续合作？",
    "采购数据（价格台账、供应商档案）由谁维护？数据修改是否有审批记录？",
    "上一年度是否进行过采购专项审计？发现了哪些问题？整改情况如何？"
  ],
  "document_checklist": [
    "采购管理制度及流程图",
    "合格供应商名录及准入评审记录",
    "上一年度采购计划及审批文件",
    "近三个月采购合同样本（含审批记录）",
    "供应商绩效评估报告",
    "紧急采购台账及事后补办记录",
    "验收单据样本（入库单、验收报告）",
    "付款审批单及付款凭证样本",
    "采购价格台账",
    "采购专项审计报告"
  ]
}}

【示例二 - 仓储管理】
输入：业务类型 = 仓储管理
输出：
{{
  "interview_checklist": [
    "仓库的组织架构和岗位设置是怎样的？保管员与记账员的职责是否分离？",
    "入库流程中验收和登记是如何进行的？发现差异如何处理？",
    "出库流程的审批权限和凭证要求是什么？",
    "库存盘点的频率和方法是什么？盘点差异如何处理和审批？",
    "库存报废的审批流程和处置方式是什么？",
    "仓库安全管理制度包括哪些内容？上次安全检查和整改情况如何？",
    "库存预警机制是如何设置的？低于安全库存如何触发补货？",
    "库存数据的记录和保存由哪个系统管理？数据修改是否有留痕？",
    "退货和调拨的流程是怎样的？相关单据如何流转？",
    "仓库人员的培训内容和频率是什么？有无外包人员管理规范？"
  ],
  "document_checklist": [
    "仓储管理制度及操作手册",
    "近三个月入库单和出库单样本",
    "上一年度库存盘点报告及差异处理记录",
    "库存报废审批单及处置记录",
    "仓库安全检查记录及整改报告",
    "库存预警设置及触发记录",
    "仓库存货台账",
    "仓库人员培训记录",
    "退货和调拨单据样本",
    "仓库设施维护保养记录"
  ]
}}
"""


@with_fault_tolerance(name="checklist_node", max_retries=3, default_value={"interview_checklist": [], "document_checklist": []})
def checklist_node(state: ComplianceCheckState) -> ComplianceCheckState:
    print("\n" + "=" * 50)
    print("清单生成Agent - 开始生成检查清单")
    print("=" * 50)

    business_type = state.get("business_type")
    if not business_type:
        raise ValueError("业务类型不能为空")

    logger.info("业务类型: %s", business_type)

    system_prompt = build_system_prompt(business_type)

    prompt = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"""
请为以下业务类型生成合规检查清单。

业务类型：{business_type}

请按照两步推理法思考：
第一步：分析该业务类型的核心流程和关键控制点
第二步：基于控制点逐一设计针对性的访谈问题和文件清单

直接输出JSON格式结果。""")
    ]

    output_parser = JsonOutputParser()

    llm = get_default_llm()
    chain = llm | output_parser

    logger.info("正在调用LLM生成检查清单...")

    try:
        result = chain.invoke(prompt)

        interview_checklist = result.get("interview_checklist", [])
        document_checklist = result.get("document_checklist", [])

        if isinstance(interview_checklist, list) and isinstance(document_checklist, list) and len(interview_checklist) > 0:
            logger.info("生成的访谈问题数量: %d, 文件清单数量: %d", len(interview_checklist), len(document_checklist))

            return {
                "interview_checklist": interview_checklist,
                "document_checklist": document_checklist
            }
        else:
            logger.warning("LLM返回格式不正确，使用空默认值")
            raise ValueError("LLM返回格式不正确")

    except json.JSONDecodeError as e:
        logger.warning("JSON解析失败: %s", e)
        raise
    except Exception as e:
        logger.error("调用LLM失败: %s", e)
        raise
