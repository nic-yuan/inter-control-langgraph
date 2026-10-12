"""
LangGraph工作流定义

支持：
- Promp Chaining: 线性执行
- Routing: 按检查策略选择路径
- Parallelization: 并行风险评估
- Evaluator-Optimizer: Review循环
"""

import os
import uuid
from langgraph.graph import StateGraph, END
from src.state import ComplianceCheckState
from src.agents.orchestrator import orchestrator_node
from src.agents.checklist_agent import checklist_node
from src.agents.collection_agent import collection_node
from src.agents.risk_agent import risk_node, parallel_risk_node
from src.agents.rectification_agent import rectification_node
from src.agents.followup_agent import followup_node
from src.agents.review_agent import review_node
from src.utils.logger import get_logger

logger = get_logger(__name__)


def _wrap_collection(collector_name):
    if collector_name:
        def wrapper(state):
            return collection_node(state, collector_name=collector_name)
        return wrapper
    return collection_node


def _select_risk_node(state: ComplianceCheckState) -> str:
    strategy = state.get("check_strategy", "standard")
    if strategy == "comprehensive":
        return "risk_assessment_parallel"
    return "risk_assessment"


def create_workflow(collector_name=None, use_parallel=False):
    workflow = StateGraph(ComplianceCheckState)

    final_collection_node = _wrap_collection(collector_name)

    workflow.add_node("orchestrator", orchestrator_node)
    workflow.add_node("checklist", checklist_node)
    workflow.add_node("collection", final_collection_node)
    workflow.add_node("risk_assessment", risk_node)
    workflow.add_node("risk_assessment_parallel", parallel_risk_node if use_parallel else risk_node)
    workflow.add_node("rectification", rectification_node)
    workflow.add_node("followup", followup_node)
    workflow.add_node("review", review_node)

    workflow.set_entry_point("orchestrator")

    workflow.add_edge("orchestrator", "checklist")
    workflow.add_edge("checklist", "collection")

    workflow.add_conditional_edges(
        "collection",
        _select_risk_node,
        {
            "risk_assessment": "risk_assessment",
            "risk_assessment_parallel": "risk_assessment_parallel"
        }
    )

    workflow.add_edge("risk_assessment", "rectification")
    workflow.add_edge("risk_assessment_parallel", "rectification")
    workflow.add_edge("rectification", "followup")
    workflow.add_edge("followup", "review")

    def should_revise_simple(state: ComplianceCheckState) -> str:
        if state.get("needs_revision", False):
            return "followup"
        return "__end__"

    workflow.add_conditional_edges(
        "review",
        should_revise_simple,
        {
            "followup": "followup",
            "__end__": END
        }
    )

    compiled_workflow = workflow.compile()
    return compiled_workflow


def create_conditional_workflow(collector_name=None, use_parallel=False):
    workflow = StateGraph(ComplianceCheckState)

    final_collection_node = _wrap_collection(collector_name)

    workflow.add_node("orchestrator", orchestrator_node)
    workflow.add_node("checklist", checklist_node)
    workflow.add_node("collection", final_collection_node)
    workflow.add_node("risk_assessment", risk_node)
    workflow.add_node("risk_assessment_parallel", parallel_risk_node if use_parallel else risk_node)
    workflow.add_node("rectification", rectification_node)
    workflow.add_node("followup", followup_node)
    workflow.add_node("review", review_node)

    workflow.set_entry_point("orchestrator")

    workflow.add_edge("orchestrator", "checklist")
    workflow.add_edge("checklist", "collection")

    def select_route(state: ComplianceCheckState) -> str:
        strategy = state.get("check_strategy", "standard")
        if strategy == "comprehensive":
            return "risk_assessment_parallel"
        return "risk_assessment"

    workflow.add_conditional_edges(
        "collection",
        select_route,
        {
            "risk_assessment": "risk_assessment",
            "risk_assessment_parallel": "risk_assessment_parallel"
        }
    )

    def should_rectify(state: ComplianceCheckState) -> str:
        risk_assessment = state.get("risk_assessment")
        if not risk_assessment:
            return "followup"
        risk_level = risk_assessment.get("risk_level", "中")
        if risk_level in ["高", "中"]:
            return "rectification"
        return "followup"

    workflow.add_conditional_edges(
        "risk_assessment",
        should_rectify,
        {
            "rectification": "rectification",
            "followup": "followup"
        }
    )

    workflow.add_conditional_edges(
        "risk_assessment_parallel",
        should_rectify,
        {
            "rectification": "rectification",
            "followup": "followup"
        }
    )

    workflow.add_edge("rectification", "followup")
    workflow.add_edge("followup", "review")

    def should_revise(state: ComplianceCheckState) -> str:
        if state.get("needs_revision", False):
            return "followup"
        return "__end__"

    workflow.add_conditional_edges(
        "review",
        should_revise,
        {
            "followup": "followup",
            "__end__": END
        }
    )

    compiled_workflow = workflow.compile()
    return compiled_workflow


def run_compliance_check(
    business_type: str,
    check_id: str = None,
    use_conditional: bool = True,
    collector_name: str = None,
    save_to_db: bool = True,
    business_mode: str = "default",
    check_strategy: str = "standard",
    use_parallel: bool = False
):
    if not check_id:
        check_id = f"CHECK_{uuid.uuid4().hex[:8].upper()}"

    initial_state = ComplianceCheckState(
        business_mode=business_mode,
        business_type=business_type,
        check_id=check_id,
        interview_checklist=[],
        document_checklist=[],
        interview_records=[],
        collected_documents={},
        risk_assessment=None,
        rectification_measures=[],
        rectification_status="待整改",
        rectification_timeline="",
        rectification_priority="中",
        rectification_tracking=None,
        review_result=None,
        needs_revision=False,
        revision_count=0,
        check_strategy=check_strategy,
        key_areas=[],
        final_report=None
    )

    print("\n" + "="*70)
    print("合规检查系统")
    print("="*70)
    logger.info("检查ID: %s, 业务类型: %s, 业务模式: %s, 检查策略: %s, 并行评估: %s",
                check_id, business_type, business_mode, check_strategy, '开启' if use_parallel else '关闭')

    if use_conditional:
        workflow = create_conditional_workflow(collector_name, use_parallel)
    else:
        workflow = create_workflow(collector_name, use_parallel)

    from src.utils.llm import get_cost_summary

    try:
        result = workflow.invoke(initial_state)
    except Exception as e:
        logger.error("工作流执行失败: %s", e)
        result = dict(initial_state)
        result["final_report"] = f"合规检查执行失败: {str(e)}"
        return result

    print("\n" + "="*70)
    print("合规检查完成！")
    print("="*70)

    cost_info = get_cost_summary()
    if cost_info:
        print(cost_info)

    if save_to_db:
        try:
            from src.database import init_db, get_session, CRUDOperations
            init_db()
            with get_session() as session:
                CRUDOperations.save_workflow_result(session, check_id, result)
                logger.info("已保存到数据库")
        except Exception as e:
            logger.warning("保存到数据库失败: %s", e)

    return result
