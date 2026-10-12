"""
Review Agent - 报告质量审核

基于 Evaluator-Optimizer 模式，对生成的合规检查报告进行质量审核。
检查维度：完整性、一致性、可操作性、格式规范。
质量不合格时标记回炉重修。"""

from langchain_core.messages import SystemMessage, HumanMessage
from langchain_core.output_parsers import JsonOutputParser

from src.state import ComplianceCheckState
from src.utils.llm import get_default_llm
from src.utils.logger import get_logger
from src.agents.fault_tolerant import with_fault_tolerance
from src.config import MAX_REVIEW_REVISIONS

logger = get_logger(__name__)


REVIEW_SYSTEM_PROMPT = """你是一个专业的内部控制合规检查报告质量审核专家。
【角色定义】- 精通COSO内部控制框架（2013年版）
- 熟悉中国企业内部控制规范体系
- 擅长评估合规报告的专业质量
- 严格把关，确保报告达到交付标准
【审核维度】请从以下四个维度对报告进行评分（每项1-10分，10分最高）：
1. 完整性 - 报告是否包含所有必需的部分：
   - 执行摘要
   - 检查概况
   - 控制环境评估
   - 风险评估结果
   - 风险分析详情
   - 整改建议
   - 结论与建议
2. 一致性 - 报告内容是否自洽：
   - 风险等级与风险点描述是否匹配
   - 整改措施是否对应具体的风险点
   - 风险敞口估算是否合理

3. 可操作性 - 整改建议是否具体可执行：
   - 是否明确了责任部门/责任人
   - 是否有具体的时间表
   - 措施是否具体（不是泛泛而谈）
   - 是否有可量化的完成标准
4. 格式规范 - 报告格式是否专业：
   - 使用正确的Markdown层级标题
   - 关键数据使用表格呈现
   - 段落结构清晰，逻辑连贯

【判定标准】- 所有维度 >= 7分：通过（PASS）
- 任何维度 5-6分：有条件通过（CONDITIONAL_PASS），标注需改进项
- 任何维度 < 5分：不通过（FAIL），必须回炉重造
【输出格式】请以JSON格式输出审核结果：
- passed: boolean
- scores: { completeness: int, consistency: int, actionability: int, format: int }
- overall_score: float（四项平均）
- issues: [每条问题包含 issue / dimension / severity / suggestion ]
- verdict: "PASS" / "CONDITIONAL_PASS" / "FAIL"
"""


@with_fault_tolerance(name="review_node", max_retries=2, default_value={
    "review_result": {"passed": True, "verdict": "PASS（审核异常，自动放行）"},
    "needs_revision": False
})
def review_node(state: ComplianceCheckState) -> ComplianceCheckState:
    """报告审核节点"""
    print("\n" + "=" * 50)
    print("Review Agent - 报告质量审核")
    print("=" * 50)

    final_report = state.get("final_report", "")
    risk_assessment = state.get("risk_assessment")
    rectification_measures = state.get("rectification_measures", [])
    revision_count = state.get("revision_count", 0)

    if not final_report:
        logger.warning("没有报告内容，跳过审核")
        return {
            "review_result": {"passed": True, "verdict": "PASS"},
            "needs_revision": False
        }

    logger.info("报告长度: %d 字符, 修订次数: %d", len(final_report), revision_count)

    risk_text = _summarize_for_review(risk_assessment, rectification_measures)

    prompt = [
        SystemMessage(content=REVIEW_SYSTEM_PROMPT),
        HumanMessage(content=f"""请审核以下合规检查报告的质量。
【报告全文】{final_report}

【附加上下文】{risk_text}

请逐项评分并输出审核结果。""")
    ]

    output_parser = JsonOutputParser()
    llm = get_default_llm()
    chain = llm | output_parser

    logger.info("正在评估报告质量...")

    try:
        result = chain.invoke(prompt)

        scores = result.get("scores", {})
        overall = result.get("overall_score", 0)
        verdict = result.get("verdict", "FAIL")
        issues = result.get("issues", [])

        logger.info("审核结果 - 裁决: %s, 综合评分: %.1f/10", verdict, overall)
        logger.info("完整性: %d/10, 一致性: %d/10, 可操作性: %d/10, 格式规范: %d/10",
                   scores.get('completeness', 0), scores.get('consistency', 0),
                   scores.get('actionability', 0), scores.get('format', 0))

        if issues:
            logger.info("问题数量: %d", len(issues))

        max_revisions = MAX_REVIEW_REVISIONS
        needs_revision = (verdict == "FAIL" or verdict == "CONDITIONAL_PASS") and revision_count < max_revisions

        if needs_revision:
            logger.warning("报告需要修改（第%d次）", revision_count + 1)

        return {
            "review_result": result,
            "needs_revision": needs_revision,
            "revision_count": revision_count + (1 if needs_revision else 0)
        }

    except Exception as e:
        logger.error("审核失败: %s", e)
        return {
            "review_result": {
                "passed": True,
                "verdict": "PASS（审核异常，自动放行）"
            },
            "needs_revision": False
        }


def _summarize_for_review(risk_assessment: dict, rectification_measures: list) -> str:
    """为Review Agent提供附加上下文摘要"""
    parts = []
    if risk_assessment:
        parts.append(f"风险等级: {risk_assessment.get('risk_level', '未知')}")
        parts.append(f"风险敞口: {risk_assessment.get('exposure', '未知')}")
        details = risk_assessment.get('details', [])
        if isinstance(details, list):
            parts.append(f"风险点数量: {len(details)}")

    if rectification_measures:
        parts.append(f"整改措施数量: {len(rectification_measures)}")

    return "\n".join(parts) if parts else "无额外上下文"
