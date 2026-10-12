"""
风险评估Agent

功能：1. 基于COSO框架和中国企业内控规范进行风险评估
2. 评估风险等级、概率和敞口
3. 识别具体风险点"""

import json
import concurrent.futures
import copy
from typing import Dict, List, Any, Optional
from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from src.state import ComplianceCheckState
from src.utils.llm import get_default_llm
from src.utils.logger import get_logger
from src.agents.fault_tolerant import with_fault_tolerance
from src.utils.formatters import format_interview_records, format_collected_documents
from src.knowledge import (
    get_risk_assessment_guide,
    get_knowledge_for_business_type,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
    is_crossborder,
    get_crossborder_system_intro,
)

logger = get_logger(__name__)


def build_system_prompt(business_type: str) -> str:
    risk_guide = get_risk_assessment_guide()
    coso_knowledge = get_knowledge_for_business_type(business_type)
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = get_regulations_for_business_type(business_type)

    if is_crossborder(business_type):
        persona = get_crossborder_system_intro(business_type)
    else:
        persona = (
            "你是一个专业的内部控制风险评估专家。\n"
            "【角色定义】你具备以下专业背景：\n"
            "- 精通COSO内部控制框架和风险管理理论\n"
            "- 熟悉中国企业内部控制规范体系\n"
            "- 擅长识别和分析业务流程中的风险点\n"
            "- 能够客观公正地进行风险评级"
        )

    return f"""{persona}
【专业知识】{risk_guide}

{coso_knowledge}

【本业务类型风险条款库】{risk_clauses}

【本业务类型适用法规】{regulations}

【风险评估三维度】1. 发生可能性：
   - 高：频繁发生或有充分证据表明很可能发生（概率 > 60%）
   - 中：偶尔发生或有一定可能性（概率 20%-60%）
   - 低：罕见发生或不太可能发生（概率 < 20%）
2. 影响程度：
   - 严重：导致重大损失（>500万）或严重违规
   - 较大：导致较大损失（100-500万）或明显违规
   - 一般：导致一定损失（10-100万）或部分影响
   - 轻微：影响较小（<10万）或可忽略

3. 可控程度：
   - 可控：有明确措施可以预防或发现
   - 部分可控：有一定措施但不能完全避免
   - 不可控：超出企业控制范围

【综合风险等级判定矩阵】              影响严重    影响较大    影响一般    影响轻微
可能性高        高          高          中          中
可能性中        高          中          中          低
可能性低        中          中          低          低
【五步推理法】第一步：通读访谈记录和文件，提取关键控制描述
第二步：识别控制缺陷和执行偏差的证据
第三步：逐条评估每个风险点的可能性、影响和可控程度
第四步：综合计算整体风险等级
第五步：量化风险敞口并输出评估理由
【输出格式要求】输出JSON格式，包含：
- risk_level: 整体风险等级（高/中/低）
- probability: 风险发生概率（0-1之间的小数）
- exposure: 风险敞口描述
- details: 风险点列表，每个风险点包含: risk_point / coso_element / probability / impact / reasoning
- reasoning: 整体评估理由

【示例-采购管理风险评估】输入：访谈记录：
Q: 采购部门的组织架构和职责分工是如何设置的？
A: 采购部共5人，采购经理负责审批，2名采购员分工负责不同品类。验收入库负责，付款由财务负责。流程基本分离。
Q: 供应商准入标准包括哪些维度？准入评审由哪个部门牵头？
A: 准入标准包括资质、价格、服务三个维度。由采购部自行评审，没有跨部门评审机制。去年新增供应商12家，全部由采购经理批准。
Q: 紧急采购的触发条件和事后补办流程是什么？
A: 紧急采购由业务部门提出，采购口头确认后执行。事后补办审批单由采购经理签字即可，不需要额外审批。
Q: 去年紧急采购占比多少？
A: 约占总采购额的15%，共42笔。
Q: 供应商绩效评估的频率和维度是什么？
A: 每季度评估一次，由采购部打分，维度包括交货及时率、质量合格率、价格竞争力。近一年未因绩效问题淘汰任何供应商。
文件摘要：
- 采购管理制度：制度规定了询价比价要求（至少3家）、合同审批权限（50万以上总经理审批）
- 合格供应商名录：共48家，最近一次更新时间为8个月前
- 紧急采购台账：记录显示42笔紧急采购中，有15笔未在3个工作日内补办审批
输出：{{
  "risk_level": "中",
  "probability": 0.45,
  "exposure": "潜在财务损失80-200万元，合规风险中等",
  "details": [
    {{
      "risk_point": "供应商准入评审缺乏独立性，采购部既当运动员又当裁判员",
      "coso_element": "控制环境",
      "probability": "高",
      "impact": "较大",
      "reasoning": "准入评审由采购部自行完成，没有品控、财务等跨部门参与。去年新增12家供应商均仅由采购经理批准，存在围标串标的潜在空间"
    }},
    {{
      "risk_point": "紧急采购占比过高且事后管控薄弱",
      "coso_element": "控制活动",
      "probability": "高",
      "impact": "一般",
      "reasoning": "紧急采购占总量的15%（42笔），显著高于行业正常水平（5%以下）。15笔未按时补办审批，口头确认即执行，失去事后监督效力"
    }},
    {{
      "risk_point": "供应商绩效评估结果未有效运用，缺乏退出机制",
      "coso_element": "监控",
      "probability": "中",
      "impact": "一般",
      "reasoning": "虽每季度评估，但近一年未淘汰任何供应商，说明评估结果未与供应商管理闭环。评估由采购部单方打分，客观性存疑"
    }},
    {{
      "risk_point": "合格供应商名录更新不及时，可能使用过期资质信息",
      "coso_element": "信息与沟通",
      "probability": "中",
      "impact": "轻微",
      "reasoning": "名录8个月未更新，供应商的资质证书、财务状况可能已发生变化，影响采购决策的准确性"
    }}
  ],
  "reasoning": "综合评估为中等风险。主要风险集中在供应商准入缺乏独立性（高可能性/较大影响）和紧急采购管控薄弱（高占比/事后补办不完整）。控制环境维度存在结构性缺陷，直接影响采购合规性。风险敞口估算为80-200万元，主要考虑紧急采购可能的价格溢价和供应商合规风险。"
}}
"""


@with_fault_tolerance(name="risk_node", max_retries=3, default_value={
    "risk_assessment": {"risk_level": "未知", "probability": 0, "exposure": "评估失败", "details": [], "reasoning": "风险评估过程出现错误"}
})
def risk_node(state: ComplianceCheckState) -> ComplianceCheckState:
    print("\n" + "=" * 50)
    print("风险评估Agent - 开始风险评估")
    print("=" * 50)

    interview_records = state.get("interview_records", {})
    collected_documents = state.get("collected_documents", {})
    business_type = state.get("business_type", "通用")

    logger.info("访谈记录数量: %d, 收集的文件数量: %d", len(interview_records), len(collected_documents))

    if not interview_records and not collected_documents:
        logger.warning("信息收集为空，无法进行风险评估")
        return {"risk_assessment": None}

    interview_text = format_interview_records(interview_records)
    document_text = format_collected_documents(collected_documents)

    system_prompt = build_system_prompt(business_type)

    prompt = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=f"""请基于以下访谈记录和文件内容进行风险评估。
【访谈记录】{interview_text}

【收集的文件】{document_text}

请按照五步推理法：
第一步：提取关键控制描述
第二步：识别控制缺陷和偏差证据
第三步：逐项评估风险点
第四步：综合计算风险等级
第五步：量化敞口

直接输出JSON格式结果。""")
    ]

    output_parser = JsonOutputParser()
    llm = get_default_llm()
    chain = llm | output_parser

    logger.info("正在调用LLM进行风险评估...")

    try:
        result = chain.invoke(prompt)

        logger.info("风险评估结果 - 风险等级: %s, 发生概率: %s, 风险敞口: %s",
                   result.get('risk_level'), result.get('probability'), result.get('exposure'))

        details = result.get('details', [])
        if isinstance(details, list):
            logger.info("风险点数量: %d", len(details))

        return {"risk_assessment": result}

    except Exception as e:
        logger.error("调用LLM失败: %s", e)
        raise


def _call_llm_eval(system_prompt: str, interview_text: str, document_text: str,
                   perspective: str, index: int) -> Optional[Dict]:
    """单次LLM风险评估调用（用于并行）"""
    additional = ""
    if perspective == "conservative":
        additional = "\n\n【特别注意】请以保守审慎的态度进行评估。宁可高估风险，不可低估。对于任何有疑问的控制点，都倾向于认定为风险点。"
    elif perspective == "aggressive":
        additional = "\n\n【特别注意】请以务实的态度进行评估。只关注真正有实际影响的风险点，不要过度放大轻微问题。"

    prompt = [
        SystemMessage(content=system_prompt + additional),
        HumanMessage(content=f"""请基于以下信息进行第{index+1}轮风险评估。
【访谈记录】{interview_text}

【收集的文件】{document_text}

直接输出JSON格式结果。""")
    ]

    output_parser = JsonOutputParser()
    llm = get_default_llm()
    chain = llm | output_parser

    try:
        return chain.invoke(prompt)
    except Exception as e:
        logger.warning("第%d次并行评估失败: %s", index + 1, e)
        return None


def _merge_risk_results(results: list) -> Dict:
    """合并多个并行风险评估结果（保守合并策略）"""
    valid = [r for r in results if r is not None]
    if not valid:
        return {"risk_level": "未知", "probability": 0, "exposure": "评估失败", "details": [], "reasoning": "所有并行评估均失败"}

    if len(valid) == 1:
        return valid[0]

    risk_order = {"高": 3, "中": 2, "低": 1, "未知": 0}
    risk_levels = [r.get("risk_level", "未知") for r in valid]
    merged_level = max(risk_levels, key=lambda x: risk_order.get(x, 0))

    probs = [r.get("probability", 0) for r in valid if r.get("probability")]
    merged_prob = sum(probs) / len(probs) if probs else 0

    all_details = []
    seen_risks = set()
    for r in valid:
        details = r.get("details", [])
        if isinstance(details, list):
            for d in details:
                risk_text = ""
                if isinstance(d, dict):
                    risk_text = d.get("risk_point", d.get("risk", ""))
                elif isinstance(d, str):
                    risk_text = d
                if risk_text and risk_text not in seen_risks:
                    seen_risks.add(risk_text)
                    all_details.append(d)
                elif not risk_text:
                    all_details.append(d)

    exposures = [r.get("exposure", "") for r in valid if r.get("exposure")]
    merged_exposure = exposures[0] if exposures else "未知"

    reasonings = [r.get("reasoning", "") for r in valid if r.get("reasoning")]
    merged_reasoning = "; ".join(reasonings) if reasonings else ""

    return {
        "risk_level": merged_level,
        "probability": round(merged_prob, 2),
        "exposure": merged_exposure,
        "details": all_details,
        "reasoning": f"[并行合并评估] 综合{len(valid)}轮评估结果\n{merged_reasoning}"
    }


@with_fault_tolerance(name="parallel_risk_node", max_retries=3, default_value={
    "risk_assessment": {"risk_level": "未知", "probability": 0, "exposure": "评估失败", "details": [], "reasoning": "并行风险评估过程出现错误"}
})
def parallel_risk_node(state: ComplianceCheckState) -> ComplianceCheckState:
    """并行风险评估节点 - 2个LLM同时评估后合并"""
    print("\n" + "=" * 50)
    print("风险评估Agent - 并行评估模式")
    print("=" * 50)

    interview_records = state.get("interview_records", {})
    collected_documents = state.get("collected_documents", {})
    business_type = state.get("business_type", "通用")

    logger.info("访谈记录数量: %d, 收集的文件数量: %d", len(interview_records), len(collected_documents))

    if not interview_records and not collected_documents:
        logger.warning("信息收集为空，无法进行风险评估")
        return {"risk_assessment": None}

    interview_text = format_interview_records(interview_records)
    document_text = format_collected_documents(collected_documents)
    system_prompt = build_system_prompt(business_type)

    logger.info("启动2个LLM并行评估（保守 + 务实双视角）...")

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_call_llm_eval, system_prompt, interview_text,
                          document_text, "conservative", 0),
            executor.submit(_call_llm_eval, system_prompt, interview_text,
                          document_text, "aggressive", 1),
        ]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    merged = _merge_risk_results(results)

    logger.info("并行评估合并结果 - 风险等级: %s, 发生概率: %s",
               merged.get('risk_level'), merged.get('probability'))
    details = merged.get('details', [])
    if isinstance(details, list):
        logger.info("风险点数量: %d（合并去重后）", len(details))

    return {"risk_assessment": merged}
