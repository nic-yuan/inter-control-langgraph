"""
内控专项检查 LangGraph 编排（标准 agent 构建方法）

将确定性引擎（src.ic_specialist.director）的能力拆解为 S0–S8 的节点，
在 LangGraph StateGraph 中按真实专项检查工作流编排，并在关键点嵌入人工确认(HITL)。

节点与流程（v3 合并版：确定性引擎 + LLM 增强层）：
  specialist_scope              S0 立项与范围 + S1 了解与资料
  → [llm_checklist]             S0 后：LLM 补充检查项（可选）
  specialist_file_analysis      上传文件 LLM 分析（文档 → 控制证据/缺口/风险信号）
  specialist_interview_analysis 访谈记录 LLM 分析（问答 → 控制发现）
  specialist_assess             S2 风险识别 + S3 控制测试（合并 LLM 证据 + 确定性规则）
  specialist_grade              S4 缺陷认定（调用缺陷分级引擎）
  → [llm_risk]                  S4 后：LLM 白话风险解读（双 LLM 并行：保守×务实）
  ├─ 有现成制度 → specialist_remediate(S5)
  │   → [llm_rectification]     S5 后：LLM 增强整改措施（成功标准+降级方案）
  │   → specialist_verify(S6) → report
  └─ 无现成制度 → specialist_build_system(S8 从零建制度) → report
  specialist_report             S7 专项检查报告（含政策雷达主动提示）
  → [llm_followup]              S7 后：LLM 白话报告润色（可选，失败回退确定性模板）

LLM 增强层通过 create_specialist_workflow(use_llm=True) 启用；
默认 use_llm=False（纯确定性引擎，无需 API key 即可运行）。

HITL：在 S2/S3 控制发现确认、S4 缺陷分级确认、S5 整改方案确认三处可插入人工确认；
      通过 create_specialist_workflow(hitl=True) 启用（自动配置 MemorySaver 检查点）。
"""

import json
import os
import uuid
from typing import Optional, Dict, Any, List, Tuple

from langgraph.graph import StateGraph, END
from langgraph.types import interrupt

try:
    from langgraph.checkpoint.memory import MemorySaver
except Exception:  # pragma: no cover - 依赖缺失时降级
    MemorySaver = None

# ── HITL 持久化检查点（W0-R2 修复）──────────────────────────────────
# 原先 HITL 只用 MemorySaver：中断现场驻留内存，进程重启即丢失，多实例无法共享，
# 三处人工确认在产品端实际不可达。改为 SQLite 持久化，并附带"运行元数据"用于恢复。
_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "data")
CHECKPOINT_DB = os.environ.get("HITL_CHECKPOINT_DB", os.path.join(_DATA_DIR, "hitl_checkpoints.sqlite"))
RUN_META_FILE = os.environ.get("HITL_RUN_META", os.path.join(_DATA_DIR, "hitl_runs.json"))

from src.state import ComplianceCheckState
from src.ic_specialist.director import (
    build_scope,
    resolve_scope,
    assess_controls,
    build_rcm,
    build_walkthrough,
    build_sampling,
    grade_findings,
    build_remediation,
    build_verification,
    unrecognized_question_keys,
    build_evidence_registry,
    QUESTIONNAIRE_KEYS,
    build_ic_system,
    assess_input_sufficiency,
    decide_effectiveness,
)
from src.ic_specialist.templates import (
    render_scope_markdown,
    render_defect_table_markdown,
    render_remediation_markdown,
    render_verification_markdown,
    render_ic_system_markdown,
    render_report_markdown,
    render_rcm_markdown,
    render_walkthrough_markdown,
    render_sampling_markdown,
    render_management_response_markdown,
    render_remediation_tracker_markdown,
)
from src.policy_radar import match_policy_alerts, format_alerts
from src.metrics.quality import assess as quality_assess, \
    render_markdown as quality_render
from src.utils.logger import get_logger

# LLM 模块（可选，懒加载避免触发 collectors 全量导入链）
_LLM_AVAILABLE = None  # None = 未检测; True/False 首次使用时赋值

# LLM 增强节点（可选，懒加载避免依赖污染）
_LLM_NODES_AVAILABLE = None


def _ensure_llm_nodes():
    """懒加载 LLM 增强节点。"""
    global _LLM_NODES_AVAILABLE
    if _LLM_NODES_AVAILABLE is None:
        try:
            from src.graph.specialist_llm_nodes import (
                llm_checklist_node, llm_risk_node,
                llm_rectification_node, llm_followup_node,
            )
            globals()["_llm_checklist_node"] = llm_checklist_node
            globals()["_llm_risk_node"] = llm_risk_node
            globals()["_llm_rectification_node"] = llm_rectification_node
            globals()["_llm_followup_node"] = llm_followup_node
            _LLM_NODES_AVAILABLE = True
        except Exception as e:
            logger.warning("LLM 增强节点不可用: %s", e)
            _LLM_NODES_AVAILABLE = False
    return _LLM_NODES_AVAILABLE

logger = get_logger(__name__)


# ----------------------------------------------------------------------------
# 状态 <-> 案例（case）转换
# case 是统一的双通道输入契约：Web 工作台表单与 CLI/脚本均产出同一结构。
# ----------------------------------------------------------------------------

def _state_to_case(state: ComplianceCheckState) -> Dict[str, Any]:
    scope = state.get("scope") or {}
    return {
        "company": state.get("company"),
        "business_type": state.get("business_type"),
        "industry": scope.get("industry"),
        "platforms": state.get("platforms", []),
        "markets": state.get("markets", []),
        "has_existing_system": state.get("has_existing_system", True),
        "questionnaire": state.get("questionnaire", {}),
        # 检查域：丢失会让图链路按"全部 69 项"算覆盖率，
        # 与引擎链路（按声明域算）得出不同结论。
        "check_domains": state.get("check_domains") or [],
        "remediation_evidence": state.get("remediation_evidence", {}),
        "as_of": state.get("as_of"),
        "applicable_standards": state.get("applicable_standards"),
        "scope_areas": state.get("scope_areas"),
        # 第一层基础信息
        "employee_count": state.get("employee_count", ""),
        "annual_revenue": state.get("annual_revenue", ""),
        "main_business": state.get("main_business", ""),
        "org_structure": state.get("org_structure", ""),
        "input_materials": state.get("input_materials", {}),
    }


def _case_to_state(case: Dict[str, Any], hitl: bool, use_llm: bool = False) -> Dict[str, Any]:
    return {
        "business_type": case.get("business_type", "通用"),
        "company": case.get("company", "标的公司"),
        "use_llm": use_llm,
        "has_existing_system": case.get("has_existing_system", True),
        "questionnaire": case.get("questionnaire", {}),
        "check_domains": case.get("check_domains") or [],
        "platforms": case.get("platforms", []),
        "markets": case.get("markets", []),
        "remediation_evidence": case.get("remediation_evidence", {}),
        "as_of": case.get("as_of"),
        "applicable_standards": case.get("applicable_standards"),
        "scope_areas": case.get("scope_areas"),
        "hitl": hitl,
        # 逐项决策历史：跨断点累积（S2/S3 → S4 → S5），最终进 guardrails.hitl_decisions
        "hitl_decisions": [],
        # 第一层基础信息
        "employee_count": case.get("employee_count", ""),
        "annual_revenue": case.get("annual_revenue", ""),
        "main_business": case.get("main_business", ""),
        "org_structure": case.get("org_structure", ""),
        "input_materials": case.get("input_materials", {}),
        # 文件上传
        "uploaded_files": case.get("uploaded_files", {}),
        "uploaded_interviews": case.get("uploaded_interviews", []),
    }


def _summarize(defects: List[Dict[str, Any]]) -> Dict[str, int]:
    from src.knowledge.defect_grading import summarize_defects
    return summarize_defects(defects)


# ----------------------------------------------------------------------------
# HITL 逐项决策（W5-A）
#
# 三处 interrupt 此前返回的值被丢弃：前端只能"整体通过 + 一句话意见"，
# 人工改的结论不会影响引擎产出。这里把 resume 决策规范化后真正应用：
#   - 兼容旧格式："approved" / "rejected" / {"action":"approved","comment":...}
#   - 新格式：{"action":"items","comment":"...","items":[
#                {"index":0,"action":"approve|reject","severity":"重大|重要|一般"}]}
#     index 从 0 起，也接受 id（缺陷 D-01 / 措施 M01 / 发现的 key）匹配。
#   - 解析异常不抛错：按"整体通过 + parse_error"处理，检查继续。
# ----------------------------------------------------------------------------
_HITL_APPROVE = ("approved", "approve", "ok", "yes", "y", "通过", "同意", "1")
_HITL_REJECT = ("rejected", "reject", "no", "n", "驳回", "拒绝", "0")
# 对外/对内等级别名 → 引擎内部值（grade_findings 产出「重大缺陷/重要缺陷/一般缺陷」）
_HITL_SEVERITY_MAP = {
    "重大": "重大缺陷", "重大缺陷": "重大缺陷",
    "重要": "重要缺陷", "重要缺陷": "重要缺陷",
    "一般": "一般缺陷", "一般缺陷": "一般缺陷",
    "待定": "待定", "边界": "待定",
}
# 候选条目上可用于 id 匹配的字段名
_HITL_ID_FIELDS = ("id", "key", "finding_id", "defect_id", "measure_id")


def _hitl_map_severity(value: Any) -> str:
    """把人工填的等级映射成引擎内部值；无法识别返回空串（不猜）。"""
    text = str(value or "").strip()
    return _HITL_SEVERITY_MAP.get(text, "")


def _hitl_match_id(value: Any, candidates: List[Any]) -> Optional[int]:
    """按 id 在候选列表里找下标（支持 id/key 等字段）。"""
    target = str(value).strip()
    if not target:
        return None
    for index, candidate in enumerate(candidates):
        if not isinstance(candidate, dict):
            continue
        for field in _HITL_ID_FIELDS:
            if candidate.get(field) is not None and str(candidate.get(field)).strip() == target:
                return index
    return None


def _hitl_parse(decision: Any,
                candidates: List[Any]) -> Tuple[str, List[Dict[str, Any]], str, str]:
    """把 resume 决策规范化为 (action, items, comment, parse_error)。

    action: "approved" | "rejected" | "items"
    items:  [{index, action: approve|reject, id?, severity?}]（已解析出下标）
    parse_error: 非空表示有无法解析的部分（此时按整体通过处理，不中断检查）
    """
    try:
        if decision is None:
            return "approved", [], "", ""
        if isinstance(decision, str):
            token = decision.strip().lower()
            if token in _HITL_APPROVE:
                return "approved", [], "", ""
            if token in _HITL_REJECT:
                return "rejected", [], "", ""
            return ("approved", [], "",
                    f"无法识别的字符串决策 {decision!r}，按整体通过处理")
        if not isinstance(decision, dict):
            return ("approved", [], "",
                    f"无法识别的决策类型 {type(decision).__name__}，按整体通过处理")

        comment = str(decision.get("comment") or decision.get("note") or "")
        raw_action = str(decision.get("action") or "").strip().lower()
        raw_items = decision.get("items")

        if raw_items is None:
            if raw_action in _HITL_REJECT:
                return "rejected", [], comment, ""
            if raw_action in _HITL_APPROVE:
                return "approved", [], comment, ""
            return ("approved", [], comment,
                    f"决策缺少 items 且 action={raw_action!r} 无法识别，按整体通过处理")
        if not isinstance(raw_items, (list, tuple)):
            return ("approved", [], comment,
                    f"items 不是数组（{type(raw_items).__name__}），按整体通过处理")

        items: List[Dict[str, Any]] = []
        errors: List[str] = []
        for pos, entry in enumerate(raw_items):
            if not isinstance(entry, dict):
                errors.append(f"items[{pos}] 不是对象，已忽略")
                continue
            index: Optional[int] = None
            raw_index = entry.get("index")
            if isinstance(raw_index, bool):
                raw_index = None
            if isinstance(raw_index, int):
                index = raw_index
            elif isinstance(raw_index, str) and raw_index.strip().lstrip("-").isdigit():
                index = int(raw_index.strip())
            item_id = next((entry.get(f) for f in _HITL_ID_FIELDS
                            if entry.get(f) is not None), None)
            if index is None and item_id is not None:
                index = _hitl_match_id(item_id, candidates)
            if index is None or not (0 <= index < len(candidates)):
                errors.append(f"items[{pos}] 无法匹配条目（index={raw_index!r}, id={item_id!r}），已忽略")
                continue

            raw_item_action = str(entry.get("action") or "approve").strip().lower()
            if raw_item_action in _HITL_REJECT:
                item_action = "reject"
            elif raw_item_action in _HITL_APPROVE:
                item_action = "approve"
            else:
                item_action = "approve"
                errors.append(f"items[{pos}] action={raw_item_action!r} 非法，按通过处理")

            item: Dict[str, Any] = {"index": index, "action": item_action}
            if item_id is not None:
                item["id"] = str(item_id)
            severity = entry.get("severity")
            if severity is not None:
                mapped = _hitl_map_severity(severity)
                if mapped:
                    item["severity"] = mapped
                else:
                    errors.append(f"items[{pos}] severity={severity!r} 非法，忽略改级")
            items.append(item)

        # 只有真正解析出至少一个可执行条目时才是"逐项"决策；
        # 空/全部解析失败 → 按整体通过处理（parse_error 已记录，不伪造驳回）。
        action = "items" if items else "approved"
        return action, items, comment, "; ".join(errors)
    except Exception as e:  # 决策解析异常绝不能把检查搞挂
        return "approved", [], "", f"决策解析异常：{type(e).__name__}: {e}"


def _hitl_operator(decision: Any) -> Tuple[str, bool]:
    """从 resume 决策里取操作人标记：(operator, auto_approved)。

    - 人工决策可带 `"operator": "张三"` → 记录操作人；没有则记 "unknown"；
    - 库 API 的演示自动确认会带 `"operator": "auto", "auto_approved": True`，
      决策记录必须能区分"人审过"与"程序自己点的通过"（审计场景的假门）。
    """
    if not isinstance(decision, dict):
        return "unknown", False
    raw_operator = decision.get("operator")
    operator = (raw_operator.strip() if isinstance(raw_operator, str) else "") or "unknown"
    auto_approved = bool(decision.get("auto_approved")) or operator == "auto"
    return operator, auto_approved


def _hitl_record(stage: str, action: str, items: List[Dict[str, Any]],
                 comment: str, parse_error: str,
                 removed: int = 0, changed: int = 0,
                 operator: str = "unknown",
                 auto_approved: bool = False) -> Dict[str, Any]:
    """单阶段决策记录（最终会进 guardrails.hitl_decisions，供归档/追溯）。"""
    record: Dict[str, Any] = {
        "stage": stage,
        "action": action or "approved",
        "items": items,
        "comment": comment,
        "decided_at": _now_iso(),
        "removed": int(removed),
        "changed": int(changed),
        # 谁做的决定：人工（operator=姓名/工号，缺省 unknown）或程序自动确认（auto）
        "operator": operator or "unknown",
        "auto_approved": bool(auto_approved),
    }
    if parse_error:
        record["parse_error"] = parse_error
    return record


def _append_hitl_decision(state: ComplianceCheckState,
                          record: Dict[str, Any]) -> List[Dict[str, Any]]:
    """把本阶段决策追加到历史记录（跨断点累积）。"""
    history = [dict(x) for x in (state.get("hitl_decisions") or []) if isinstance(x, dict)]
    history.append(record)
    return history


def _hitl_apply_rejections(candidates: List[Any], decision: Any,
                           stage: str) -> Tuple[List[Any], Dict[str, Any]]:
    """S2/S3 与 S5 共用：只支持通过/驳回（无等级覆盖）。返回 (保留项, 决策记录)。"""
    action, items, comment, parse_error = _hitl_parse(decision, candidates)
    rejected = set(range(len(candidates))) if action == "rejected" else set()
    enriched: List[Dict[str, Any]] = []
    for item in items:
        index = item["index"]
        if item["action"] == "reject":
            rejected.add(index)
        merged = dict(item)
        candidate = candidates[index]
        if isinstance(candidate, dict) and not merged.get("id"):
            for field in _HITL_ID_FIELDS:
                if candidate.get(field):
                    merged["id"] = str(candidate[field])
                    break
        enriched.append(merged)
    kept = [c for i, c in enumerate(candidates) if i not in rejected]
    operator, auto_approved = _hitl_operator(decision)
    record = _hitl_record(stage, action, enriched, comment, parse_error,
                          removed=len(rejected), operator=operator,
                          auto_approved=auto_approved)
    return kept, record


def _hitl_apply_defects(defects: List[Dict[str, Any]],
                        decision: Any) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """S4：驳回缺陷 + 覆盖等级（不改证据/依据字段），并用 summarize_defects 重算 summary。"""
    action, items, comment, parse_error = _hitl_parse(decision, defects)
    rejected = set(range(len(defects))) if action == "rejected" else set()
    severity_changes: Dict[int, str] = {}
    enriched: List[Dict[str, Any]] = []
    for item in items:
        index = item["index"]
        merged = dict(item)
        candidate = defects[index]
        if isinstance(candidate, dict) and not merged.get("id") and candidate.get("id"):
            merged["id"] = str(candidate["id"])
        if item["action"] == "reject":
            rejected.add(index)
        elif "severity" in item and isinstance(candidate, dict):
            if item["severity"] != candidate.get("severity"):
                severity_changes[index] = item["severity"]
        enriched.append(merged)

    kept: List[Dict[str, Any]] = []
    for index, defect in enumerate(defects):
        if index in rejected:
            continue
        if index in severity_changes and isinstance(defect, dict):
            defect = dict(defect)          # 不改原对象；只改等级字段
            defect["severity"] = severity_changes[index]
        kept.append(defect)
    operator, auto_approved = _hitl_operator(decision)
    record = _hitl_record("S4", action, enriched, comment, parse_error,
                          removed=len(rejected), changed=len(severity_changes),
                          operator=operator, auto_approved=auto_approved)
    return kept, record


# ----------------------------------------------------------------------------
# 节点
# ----------------------------------------------------------------------------

def _ensure_llm():
    """懒加载 LLM 模块，避免触发 collectors 全量导入链（sqlalchemy 等）。"""
    global _LLM_AVAILABLE
    if _LLM_AVAILABLE is None:
        try:
            from src.llm.deepseek_client import analyze_documents as _ad
            from src.llm.deepseek_client import extract_control_evidence as _ece
            globals()["_ad"] = _ad
            globals()["_ece"] = _ece
            _LLM_AVAILABLE = True
        except Exception as e:
            logger.warning("LLM 模块不可用: %s", e)
            _LLM_AVAILABLE = False
    return _LLM_AVAILABLE


def _llm_gate(state: ComplianceCheckState) -> bool:
    """LLM 总闸：只有 use_llm=True 且 LLM 模块可用时才放行。

    背景（W0-R1 修复）：此前证据链三节点（文件分析/访谈分析/证据合并）只判断
    "LLM 模块是否可导入"，不看 use_llm 开关。导致 use_llm=False 的确定性模式下，
    只要上传了材料仍会调用 LLM 并把结果并入 S2/S3 findings，破坏"确定性可复现"
    这一验收硬门槛。现统一由本函数把关。
    """
    if not state.get("use_llm", False):
        return False
    return bool(_ensure_llm())


def _skip_reason(state: ComplianceCheckState) -> str:
    """返回跳过 LLM 的原因（供日志与 evidence_skipped 记录）。"""
    if not state.get("use_llm", False):
        return "use_llm=False（确定性模式，全链路不调用 LLM）"
    return "LLM 模块不可用（缺少依赖或 API key）"


def _get_llm_process_interview():
    """懒加载访谈处理模块。"""
    try:
        # 绕过 collectors/__init__.py 的链条导入
        import importlib
        mod = importlib.import_module("src.collectors.interview")
        return mod.process_interview
    except Exception as e:
        logger.warning("访谈模块不可用: %s", e)
        return None


def specialist_scope(state: ComplianceCheckState) -> Dict[str, Any]:
    """S0 立项与范围 + S1 了解与资料"""
    case = _state_to_case(state)
    # 与确定性引擎共用同一套范围解析，避免两条链路对"查了什么"给出不同答案
    case = resolve_scope(case)
    scope = build_scope(case)
    # 检查域与范围说明在 S0 就落 state：后续 S2 求值、S7 结论、最终信封都要读，
    # 此前只在 S7 局部变量里算，导致最终产出里 check_domains/scope_note 丢失。
    domains = list(case.get("check_domains") or [])
    logger.info("S0 立项与范围完成：%s / %s", scope.get("company"), scope.get("industry"))
    return {
        "company": scope.get("company"),
        "scope": scope,
        "check_domains": domains,
        "domain_source": case.get("domain_source") or ("declared" if domains else "full"),
        "scope_note": _scope_note(domains, case.get("domain_source")),
    }


def _scope_note(domains: List[str], source: str = "declared") -> str:
    """专项检查的范围声明。全量检查时不产生限制说明。

    `source="inferred"` 表示范围不是使用者声明的，而是由作答反推的 ——
    必须写明，否则读者会以为这是经确认的检查范围。
    """
    if not domains:
        return ""
    from src import plugins as _plugins
    try:
        names = [p.name for p in _plugins.resolve_domains(domains)]
        keys = _plugins.known_question_keys(domains)
    except Exception:
        names, keys = list(domains), ()
    head = ("本次检查范围**未按使用者声明确定**，而是由本次实际作答反推得出："
            if source == "inferred" else "本次为专项检查，范围为：")
    note = (head + "、".join(names)
            + f"（共 {len(keys)} 项检查点）。结论仅对该范围有效，"
              "未纳入范围的领域未作检查，不构成对其有效性的结论。")
    if source == "inferred":
        note += "**该范围须由检查负责人确认后方可据此出具正式报告。**"
    return note


def specialist_file_analysis(state: ComplianceCheckState) -> Dict[str, Any]:
    """上传文件 LLM 分析：从文档中提取控制证据、缺口、风险信号。"""
    uploaded = state.get("uploaded_files") or {}
    if not uploaded:
        logger.info("无上传文件，跳过文档分析")
        return {"doc_analysis": None}

    if not _llm_gate(state):
        reason = _skip_reason(state)
        skipped = list(state.get("evidence_skipped") or [])
        skipped.append(f"上传文件 {len(uploaded)} 个未做 LLM 文档分析：{reason}")
        logger.warning("跳过文档分析：%s", reason)
        return {"doc_analysis": None, "evidence_skipped": skipped}

    logger.info("开始 LLM 文档分析：%d 个文件", len(uploaded))
    result = _ad(uploaded)  # _ad = analyze_documents
    return {"doc_analysis": result}


def specialist_interview_analysis(state: ComplianceCheckState) -> Dict[str, Any]:
    """访谈记录 LLM 分析：从问答中提取控制发现。"""
    interview_records = state.get("uploaded_interviews") or []
    if not interview_records:
        logger.info("无访谈记录，跳过访谈分析")
        return {"interview_analysis": None}

    if not _llm_gate(state):
        reason = _skip_reason(state)
        skipped = list(state.get("evidence_skipped") or [])
        skipped.append(f"访谈记录 {len(interview_records)} 条未做 LLM 分析：{reason}")
        logger.warning("跳过访谈分析：%s", reason)
        return {"interview_analysis": None, "evidence_skipped": skipped}

    pi = _get_llm_process_interview()
    if pi is None:
        logger.warning("访谈模块不可用，跳过访谈分析")
        return {"interview_analysis": None}

    logger.info("开始 LLM 访谈分析：%d 条记录", len(interview_records))
    result = pi(records=interview_records)
    return {"interview_analysis": result}


def specialist_assess(state: ComplianceCheckState) -> Dict[str, Any]:
    """S2 风险识别 + S3 控制测试（合并 LLM 证据 + 确定性规则）。"""
    case = _state_to_case(state)

    # 1. 确定性引擎：问卷 → findings
    det_findings = assess_controls(case)

    # 2. LLM 证据：文档分析 + 访谈分析 → findings
    llm_findings: List[Dict[str, Any]] = []
    if _llm_gate(state):
        evidence = _ece(  # _ece = extract_control_evidence
            doc_analysis=state.get("doc_analysis"),
            interview_analysis=state.get("interview_analysis"),
            questionnaire=state.get("questionnaire"),
        )
        llm_findings = evidence.get("findings", [])
        logger.info("LLM 证据提取完成：%d 项发现", len(llm_findings))
        # 保存综合证据到状态
        state["llm_evidence"] = evidence
    else:
        state["llm_evidence"] = None
        if state.get("uploaded_files") or state.get("uploaded_interviews"):
            skipped_notes = list(state.get("evidence_skipped") or [])
            skipped_notes.append(f"LLM 控制证据提取未执行：{_skip_reason(state)}")
            state["evidence_skipped"] = skipped_notes

    # 3. 合并去重（确定性 + LLM）
    all_findings = list(det_findings)
    seen_keys = {(f["area"], f["description"][:60]) for f in det_findings}
    for lf in llm_findings:
        key = (lf.get("area", ""), lf.get("description", "")[:60])
        if key not in seen_keys:
            seen_keys.add(key)
            all_findings.append(lf)

    logger.info("S2/S3 合并完成：确定性 %d + LLM %d → 合并后 %d 项",
                len(det_findings), len(llm_findings), len(all_findings))

    hitl_record: Optional[Dict[str, Any]] = None
    if state.get("hitl"):
        decision = interrupt({
            "decision_point": "S2/S3 控制发现确认",
            "findings": all_findings,
            "note": "请确认上述控制发现（含 LLM 分析结果）是否准确，可逐项通过/驳回后继续。",
        })
        all_findings, hitl_record = _hitl_apply_rejections(
            all_findings, decision, "S2/S3")
        logger.info("S2/S3 人工确认：驳回 %d 项，保留 %d 项",
                    hitl_record.get("removed", 0), len(all_findings))
    # 构建风险控制矩阵 (RCM)
    rcm = build_rcm(all_findings, case)
    # 构建穿行测试底稿 + 抽样测试记录
    walkthrough = build_walkthrough(all_findings, case)
    sampling = build_sampling(all_findings, case)
    logger.info("S3 工作底稿构建完成：RCM %d 行 / 穿行 %d 项 / 抽样 %d 项", len(rcm), len(walkthrough), len(sampling))
    result = {
        "findings": all_findings, "findings_count": len(all_findings),
        "rcm": rcm, "walkthrough": walkthrough, "sampling": sampling,
        "evidence_skipped": state.get("evidence_skipped"),
        "questionnaire_coverage": _questionnaire_coverage(state),
    }
    if hitl_record is not None:
        result["hitl_decisions"] = _append_hitl_decision(state, hitl_record)
    return result


def specialist_grade(state: ComplianceCheckState) -> Dict[str, Any]:
    """S4 缺陷认定（缺陷分级引擎）"""
    findings = state.get("findings") or []
    defects = grade_findings(findings)
    summary = _summarize(defects)
    hitl_record: Optional[Dict[str, Any]] = None
    if state.get("hitl"):
        decision = interrupt({
            "decision_point": "S4 缺陷分级确认",
            "defect_table": defects,
            "summary": summary,
            "note": "请确认缺陷等级（重大/重要/一般）与依据是否准确：可逐项通过/驳回，也可改等级后继续。",
        })
        defects, hitl_record = _hitl_apply_defects(defects, decision)
        # 等级可能被人工覆盖/条目被驳回：用同一 summarize_defects 重算，不得各算一套
        summary = _summarize(defects)
        logger.info("S4 人工确认：驳回 %d 项、改级 %d 项，重算后 重大 %d / 重要 %d / 一般 %d",
                    hitl_record.get("removed", 0), hitl_record.get("changed", 0),
                    summary.get("重大缺陷", 0), summary.get("重要缺陷", 0),
                    summary.get("一般缺陷", 0))
    logger.info("S4 缺陷认定完成：重大 %d / 重要 %d / 一般 %d",
                summary.get("重大缺陷", 0), summary.get("重要缺陷", 0), summary.get("一般缺陷", 0))
    # S3 底稿建在 S4 之前，当时还没有缺陷编号；此处回填，
    # 否则底稿里的"缺陷关联"列填的是风险编号 R-xx，读者以为是缺陷号，对不上台账。
    rcm = _link_defect_refs(state.get("rcm"), defects)
    result = {"defect_table": defects, "defect_summary": summary, "rcm": rcm}
    if hitl_record is not None:
        result["hitl_decisions"] = _append_hitl_decision(state, hitl_record)
    return result


def _link_defect_refs(rcm: Any, defects: List[Dict[str, Any]]) -> Any:
    """把 RCM 的「缺陷关联」从风险编号回填为真正的缺陷编号 D-xx。"""
    if not isinstance(rcm, list) or not rcm:
        return rcm
    by_desc = {d.get("description"): d.get("id") for d in defects if d.get("id")}
    if not by_desc:
        return rcm
    for row in rcm:
        if not isinstance(row, dict):
            continue
        risk = row.get("risk_description") or row.get("description")
        did = by_desc.get(risk)
        if did:
            row["defect_ref"] = did
    return rcm


def specialist_remediate(state: ComplianceCheckState) -> Dict[str, Any]:
    """S5 整改建议"""
    case = _state_to_case(state)
    defects = state.get("defect_table") or []
    measures = build_remediation(defects, case)
    hitl_record: Optional[Dict[str, Any]] = None
    if state.get("hitl"):
        decision = interrupt({
            "decision_point": "S5 整改方案确认",
            "measures": measures,
            "note": "请确认整改责任、时限与控制目标是否可行：可逐项通过/驳回后继续。",
        })
        measures, hitl_record = _hitl_apply_rejections(measures, decision, "S5")
        logger.info("S5 人工确认：驳回 %d 条，保留 %d 条",
                    hitl_record.get("removed", 0), len(measures))
    logger.info("S5 整改建议完成，生成整改项 %d 条", len(measures))
    result = {"remediation_measures": measures}
    if hitl_record is not None:
        result["hitl_decisions"] = _append_hitl_decision(state, hitl_record)
    return result


def specialist_verify(state: ComplianceCheckState) -> Dict[str, Any]:
    """S6 整改验证"""
    case = _state_to_case(state)
    measures = state.get("remediation_measures") or []
    verification = build_verification(measures, case)
    logger.info("S6 整改验证完成：已闭环 %d / 共 %d", verification.get("closed", 0), verification.get("total", 0))
    return {"verification": verification}


def specialist_build_system(state: ComplianceCheckState) -> Dict[str, Any]:
    """S8 从零新建内控制度（仅当无现成制度）"""
    case = _state_to_case(state)
    ic_doc = build_ic_system(case)
    logger.info("S8 从零新建内控制度完成，共 %d 章", len(ic_doc))
    return {"ic_system_doc": ic_doc}


def specialist_report(state: ComplianceCheckState) -> Dict[str, Any]:
    """S7 专项检查报告（含政策雷达主动提示 + 有效性总体结论）"""
    policy_alerts = match_policy_alerts({
        "industry": (state.get("scope") or {}).get("industry", ""),
        "platforms": state.get("platforms", []),
        "markets": state.get("markets", []),
        "business_type": state.get("business_type", ""),
    })
    # 内控有效性总体结论
    summary = state.get("defect_summary") or {}
    major = summary.get("重大缺陷", 0)
    important = summary.get("重要缺陷", 0)
    # 结论判定唯一入口在 director.decide_effectiveness：
    # 此前本节点另写一套逻辑，导致同一输入在图与确定性引擎上结论不一致
    # （零输入时引擎判"无法评定"、图判"有效"）。
    sufficiency = state.get("input_sufficiency") or assess_input_sufficiency(
        _state_to_case(state), state.get("scope") or {})
    rating, rating_basis = decide_effectiveness(
        summary, sufficiency, state.get("scope_note") or "")

    result = {
        "input_sufficiency": sufficiency,
        "scope_note": state.get("scope_note") or "",
        "check_domains": state.get("check_domains") or [],
        "scope": state.get("scope"),
        # 检查覆盖面：报告"一、检查概况"要披露查了哪些域、依据哪些文件
        "check_coverage": _check_coverage(state.get("check_domains") or None),
        "findings_count": state.get("findings_count", 0),
        "defect_table": state.get("defect_table", []),
        "defect_summary": summary,
        "effectiveness_rating": rating,
        "effectiveness_basis": rating_basis,
        "remediation_measures": state.get("remediation_measures", []),
        "verification": state.get("verification", {}),
        "policy_alerts": policy_alerts,
        "rcm": state.get("rcm", []),
        # 问卷覆盖率在 S2/S3 已算好并存入 state；S7 渲染须能读到，否则报告缺该节
        "questionnaire_coverage": state.get("questionnaire_coverage")
                                  or _questionnaire_coverage(state),
    }
    if state.get("ic_system_doc"):
        result["ic_system_doc"] = state["ic_system_doc"]
    # 量化看板：健全度 / 风险指数 / 重大缺陷处置建议（W2 建好但一直没接上）。
    # 必须在报告渲染前算好，否则报告里看不到看板章节。
    dash_md, dash_summary = "", None
    try:
        from src.metrics.dashboard import (build_dashboard,
                                           render_dashboard_markdown)
        dash = build_dashboard({**state,
                                "input_sufficiency": sufficiency,
                                "defect_table": state.get("defect_table") or [],
                                "remediation_measures": state.get("remediation_measures") or [],
                                "verification": state.get("verification") or {},
                                "check_coverage": _check_coverage(state.get("check_domains") or None)})
        dash_md = render_dashboard_markdown(dash)
        result["dashboard"] = {
            "health_score": (dash["health"] or {}).get("overall_score"),
            "health_level": (dash["health"] or {}).get("risk_level"),
            "risk_score": ((dash["risk"] or {}).get("composite_index") or {}).get("value"),
            "risk_level": ((dash["risk"] or {}).get("composite_index") or {}).get("level"),
        }
        dash_summary = result["dashboard"]
    except Exception as e:      # 看板失败不得拖垮主流程
        logger.warning("量化看板生成失败：%s", e)
    # 报告里必须披露"本次是否调用外部模型"：材料可能已发送至外部 API，
    # 这是合规交付件的基本告知义务（W1-A3）。
    result["use_llm"] = bool(state.get("use_llm"))
    report_md = render_report_markdown(result)
    # 构建管理层回复函 + 整改跟踪台账
    defects = state.get("defect_table", [])
    measures = state.get("remediation_measures", [])
    verification = state.get("verification", {})
    mgmt_response = render_management_response_markdown(defects, measures)
    tracker = render_remediation_tracker_markdown(measures, verification)
    logger.info("S7 专项检查报告完成，政策雷达匹配 %d 条", len(policy_alerts))
    return {"policy_alerts": policy_alerts, "specialist_report": report_md,
            "management_response": mgmt_response, "remediation_tracker": tracker,
            "effectiveness_rating": rating,
            "dashboard_md": dash_md, "dashboard": dash_summary,
            # 结论依据必须随图结果一起出，否则最终信封里充分性为 null，
            # 质量评分会因读不到覆盖率判 0 分，报告也失去"结论仅对范围有效"声明
            "input_sufficiency": sufficiency,
            "scope_note": state.get("scope_note") or "",
            "check_domains": state.get("check_domains") or [],
            "effectiveness_basis": rating_basis}


# ----------------------------------------------------------------------------
# 路由
# ----------------------------------------------------------------------------

def _route_after_grade(state: ComplianceCheckState) -> str:
    """有现成制度 → 走整改验证主线；无现成制度 → 直接建制度(S8)。"""
    return "build_system" if not state.get("has_existing_system", True) else "remediate"


# ----------------------------------------------------------------------------
# 图构建
# ----------------------------------------------------------------------------

def create_checkpointer() -> Any:
    """创建 HITL 检查点：优先 SQLite（可跨进程/跨重启恢复），不可用时回退内存。"""
    try:
        import sqlite3
        from langgraph.checkpoint.sqlite import SqliteSaver
        os.makedirs(os.path.dirname(CHECKPOINT_DB), exist_ok=True)
        # 注意：SqliteSaver.from_conn_string(...) 返回的是上下文管理器，不能直接交给
        # compile()；这里显式持有连接，保证整个进程生命周期内 checkpointer 可用。
        conn = sqlite3.connect(CHECKPOINT_DB, check_same_thread=False)
        return SqliteSaver(conn)
    except Exception as e:  # pragma: no cover - 依赖缺失时降级
        logger.warning("SQLite 检查点不可用（%s），回退 MemorySaver：中断现场将在进程重启后丢失。", e)
        if MemorySaver is None:
            raise RuntimeError("启用 HITL 需要 langgraph-checkpoint（SqliteSaver 或 MemorySaver）。")
        return MemorySaver()


# ----------------------------------------------------------------------------
# HITL 运行元数据（用于跨进程恢复：记住该 thread 的初始 case 与 use_llm 开关）
# ----------------------------------------------------------------------------

def _now_iso() -> str:
    from datetime import datetime
    return datetime.now().isoformat(timespec="seconds")


def _load_run_meta() -> Dict[str, Any]:
    try:
        with open(RUN_META_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _save_run_meta(meta: Dict[str, Any]) -> None:
    try:
        os.makedirs(os.path.dirname(RUN_META_FILE), exist_ok=True)
        with open(RUN_META_FILE, "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=2)
    except Exception as e:  # pragma: no cover
        logger.warning("运行元数据写入失败：%s", e)


def _collect_interrupts(snap: Any) -> List[Dict[str, Any]]:
    """从状态快照中收集 interrupt 载荷（兼容不同 langgraph 版本的字段位置）。"""
    payloads: List[Dict[str, Any]] = []
    for task in getattr(snap, "tasks", None) or []:
        for it in getattr(task, "interrupts", None) or []:
            payloads.append(getattr(it, "value", it))
    if not payloads:
        for it in getattr(snap, "interrupts", None) or []:
            payloads.append(getattr(it, "value", it))
    return payloads


def start_specialist_run(case: Dict[str, Any], use_llm: bool = False,
                         thread_id: Optional[str] = None) -> Dict[str, Any]:
    """启动一次带人工确认的专项检查，推进到第一个中断点后返回。

    Returns:
        {
          "thread_id": str,            # 恢复用句柄
          "status": "interrupted" | "completed",
          "interrupts": [载荷...],      # 待人工确认的内容
          "result": {...} | None        # completed 时为 _assemble 产出
        }
    """
    thread_id = thread_id or f"sp-{uuid.uuid4().hex[:8]}"
    wf = create_specialist_workflow(hitl=True, use_llm=use_llm)
    config = {"configurable": {"thread_id": thread_id}}
    initial = _case_to_state(case, hitl=True, use_llm=use_llm)

    meta = _load_run_meta()
    meta[thread_id] = {"case": case, "use_llm": use_llm,
                       "company": case.get("company", ""), "created_at": _now_iso(),
                       "status": "running"}
    _save_run_meta(meta)

    for _ in wf.stream(initial, config):
        pass

    snap = wf.get_state(config)
    if not snap.next:
        meta = _load_run_meta()
        if thread_id in meta:
            meta[thread_id]["status"] = "completed"
            _save_run_meta(meta)
        return {"thread_id": thread_id, "status": "completed", "interrupts": [],
                "result": _assemble(dict(snap.values))}
    meta = _load_run_meta()
    if thread_id in meta:
        meta[thread_id]["status"] = "interrupted"
        _save_run_meta(meta)
    return {"thread_id": thread_id, "status": "interrupted",
            "interrupts": _collect_interrupts(snap), "result": None}


def resume_specialist_run(thread_id: str, decision: Any = "approved") -> Dict[str, Any]:
    """对中断的运行注入人工决策并继续推进到下一个中断点或结束。

    Args:
        thread_id: start_specialist_run 返回的句柄
        decision: 人工决策。支持 "approved"/"rejected" 字符串、
            {"action":"approved","comment":...} 旧格式，以及
            {"action":"items","items":[{"index":0,"action":"approve|reject",
            "severity":"重大|重要|一般"}],"comment":"..."} 逐项格式。
            可携带 `"operator": "张三"` 记录操作人；不带则记为 "unknown"。
            可携带 `"auto_approved": true`（仅测试/演示）标记自动确认。
    """
    from langgraph.types import Command

    meta = _load_run_meta()
    if thread_id not in meta:
        raise KeyError(f"未找到 thread_id={thread_id} 的运行元数据，无法恢复（检查点库：{CHECKPOINT_DB}）")
    use_llm = bool(meta[thread_id].get("use_llm", False))

    wf = create_specialist_workflow(hitl=True, use_llm=use_llm)
    config = {"configurable": {"thread_id": thread_id}}

    for _ in wf.stream(Command(resume=decision), config):
        pass

    snap = wf.get_state(config)
    if not snap.next:
        meta = _load_run_meta()
        if thread_id in meta:
            meta[thread_id]["status"] = "completed"
            _save_run_meta(meta)
        return {"thread_id": thread_id, "status": "completed", "interrupts": [],
                "result": _assemble(dict(snap.values))}
    meta = _load_run_meta()
    if thread_id in meta:
        meta[thread_id]["status"] = "interrupted"
        _save_run_meta(meta)
    return {"thread_id": thread_id, "status": "interrupted",
            "interrupts": _collect_interrupts(snap), "result": None}


def list_pending_runs() -> List[Dict[str, Any]]:
    """列出所有处于"待人工确认"状态的运行（供工作台展示待办）。"""
    meta = _load_run_meta()
    return [
        {"thread_id": tid, "company": v.get("company", ""),
         "created_at": v.get("created_at"), "use_llm": v.get("use_llm", False)}
        for tid, v in meta.items() if v.get("status") == "interrupted"
    ]


def get_pending_run(thread_id: str) -> Optional[Dict[str, Any]]:
    """读取一个待确认运行的中断载荷（供工作台"继续确认"直接展示内容）。

    没有它，"继续确认"只能盲批 —— 用户看不到自己在确认什么。
    """
    meta = _load_run_meta()
    if thread_id not in meta:
        return None
    item = meta[thread_id]
    out: Dict[str, Any] = {
        "thread_id": thread_id,
        "company": item.get("company", ""),
        "created_at": item.get("created_at"),
        "status": item.get("status"),
        "interrupts": [],
    }
    if item.get("status") != "interrupted":
        return out
    try:
        wf = create_specialist_workflow(hitl=True,
                                        use_llm=bool(item.get("use_llm", False)))
        snap = wf.get_state({"configurable": {"thread_id": thread_id}})
        out["interrupts"] = _collect_interrupts(snap)
    except Exception as e:  # 读取中断现场失败不得让待办列表崩掉
        logger.warning("读取待确认现场失败（%s）：%s", thread_id, e)
    return out


def cancel_specialist_run(thread_id: str) -> bool:
    """放弃一次待确认的运行：把元数据标记为 abandoned。

    工作台"放弃本次"必须调用它，否则 pending 列表永远清不掉。
    只标记状态、不删除 thread 的 checkpoint（保留可追溯，容量清理另做）。
    """
    meta = _load_run_meta()
    if thread_id not in meta:
        return False
    if meta[thread_id].get("status") != "interrupted":
        return False
    meta[thread_id]["status"] = "abandoned"
    meta[thread_id]["closed_at"] = _now_iso()
    _save_run_meta(meta)
    logger.info("HITL 运行已放弃：%s", thread_id)
    return True


def create_specialist_workflow(hitl: bool = False, use_llm: bool = False,
                               on_node=None) -> Any:
    """构建专项检查 StateGraph。

    Args:
        hitl: 是否启用 HITL 人工确认（使用持久化检查点）
        use_llm: 是否启用 LLM 增强节点（白话解读/建议增强/报告润色）
        on_node: 可选进度回调 on_node(node_name, phase)，phase 为 "start"/"done"。
                 只包裹节点函数、不改变图结构与节点返回，用于工作台展示 S0–S8 实时进度。
    """
    wf = StateGraph(ComplianceCheckState)

    def _wrap(name, fn):
        """给节点函数套一层进度回调（异常绝不影响主流程）。"""
        if on_node is None:
            return fn

        def _wrapped(state):
            try:
                on_node(name, "start")
            except Exception:  # pragma: no cover - 进度回调失败不得影响检查
                pass
            out = fn(state)
            try:
                on_node(name, "done")
            except Exception:  # pragma: no cover
                pass
            return out

        return _wrapped

    # 确定性引擎节点
    wf.add_node("specialist_scope", _wrap("specialist_scope", specialist_scope))
    wf.add_node("specialist_file_analysis",
                _wrap("specialist_file_analysis", specialist_file_analysis))
    wf.add_node("specialist_interview_analysis",
                _wrap("specialist_interview_analysis", specialist_interview_analysis))
    wf.add_node("specialist_assess", _wrap("specialist_assess", specialist_assess))
    wf.add_node("specialist_grade", _wrap("specialist_grade", specialist_grade))
    wf.add_node("specialist_remediate", _wrap("specialist_remediate", specialist_remediate))
    wf.add_node("specialist_verify", _wrap("specialist_verify", specialist_verify))
    wf.add_node("specialist_build_system",
                _wrap("specialist_build_system", specialist_build_system))
    wf.add_node("specialist_report", _wrap("specialist_report", specialist_report))

    wf.set_entry_point("specialist_scope")

    # LLM 增强节点（可选）
    llm_ok = use_llm and _ensure_llm_nodes()
    if llm_ok:
        wf.add_node("llm_checklist", _wrap("llm_checklist", _llm_checklist_node))
        wf.add_node("llm_risk", _wrap("llm_risk", _llm_risk_node))
        wf.add_node("llm_rectification", _wrap("llm_rectification", _llm_rectification_node))
        wf.add_node("llm_followup", _wrap("llm_followup", _llm_followup_node))

    # ---- 边：LLM 增强模式 ----
    if llm_ok:
        # S0 scope → llm_checklist → S1 file → S1 interview → S2/S3 assess
        wf.add_edge("specialist_scope", "llm_checklist")
        wf.add_edge("llm_checklist", "specialist_file_analysis")
        wf.add_edge("specialist_file_analysis", "specialist_interview_analysis")
        wf.add_edge("specialist_interview_analysis", "specialist_assess")
        wf.add_edge("specialist_assess", "specialist_grade")

        # S4 grade → llm_risk → route to remediate or build_system
        wf.add_edge("specialist_grade", "llm_risk")
        wf.add_conditional_edges(
            "llm_risk",
            _route_after_grade,
            {"remediate": "specialist_remediate", "build_system": "specialist_build_system"},
        )

        # S5 remediate → llm_rectification → S6 verify → report
        wf.add_edge("specialist_remediate", "llm_rectification")
        wf.add_edge("llm_rectification", "specialist_verify")
        wf.add_edge("specialist_verify", "specialist_report")
        # S8 建制度后仍须走整改主线：
        # 此前 build_system 直接接 report，导致"无现成内控"的被检查方
        # 拿到缺陷清单却拿不到任何整改建议与验证计划 —— 缺陷无人认领。
        wf.add_edge("specialist_build_system", "specialist_remediate")

        # S7 report → llm_followup → END
        wf.add_edge("specialist_report", "llm_followup")
        wf.add_edge("llm_followup", END)
    else:
        # ---- 边：纯确定性模式（原有逻辑） ----
        wf.add_edge("specialist_scope", "specialist_file_analysis")
        wf.add_edge("specialist_file_analysis", "specialist_interview_analysis")
        wf.add_edge("specialist_interview_analysis", "specialist_assess")
        wf.add_edge("specialist_assess", "specialist_grade")
        wf.add_conditional_edges(
            "specialist_grade",
            _route_after_grade,
            {"remediate": "specialist_remediate", "build_system": "specialist_build_system"},
        )
        wf.add_edge("specialist_remediate", "specialist_verify")
        wf.add_edge("specialist_verify", "specialist_report")
        # 同上：建完制度继续出整改建议与验证计划
        wf.add_edge("specialist_build_system", "specialist_remediate")
        wf.add_edge("specialist_report", END)

    if hitl:
        return wf.compile(checkpointer=create_checkpointer())
    return wf.compile()


# ----------------------------------------------------------------------------
# 运行入口
# ----------------------------------------------------------------------------

def _assemble(state: Dict[str, Any]) -> Dict[str, Any]:
    """将最终状态渲染为正式产出物（与 run_specialist_check 输出结构对齐）。"""
    docs: Dict[str, str] = {}
    if state.get("scope"):
        docs["scope"] = render_scope_markdown(state["scope"])
    if state.get("defect_table"):
        docs["defect_table"] = render_defect_table_markdown(state["defect_table"])
    if state.get("remediation_measures"):
        docs["remediation"] = render_remediation_markdown(state["remediation_measures"])
    if state.get("verification"):
        docs["verification"] = render_verification_markdown(state["verification"])
    if state.get("ic_system_doc"):
        docs["ic_system"] = render_ic_system_markdown(state["ic_system_doc"])
    if state.get("rcm"):
        docs["rcm"] = render_rcm_markdown(state["rcm"])
    if state.get("walkthrough"):
        docs["walkthrough"] = render_walkthrough_markdown(state["walkthrough"])
    if state.get("sampling"):
        docs["sampling"] = render_sampling_markdown(state["sampling"])
    docs["report"] = state.get("specialist_report", "")
    if state.get("management_response"):
        docs["mgmt_response"] = state["management_response"]
    if state.get("remediation_tracker"):
        docs["tracker"] = state["remediation_tracker"]
    docs["policy"] = format_alerts(state.get("policy_alerts", []))

    # 产出质量评分随交付包一起出：让使用者看到"这份报告能信到什么程度"，
    # 而不是拿到一份看不出可信边界的成品。评分是确定性的，不调 LLM。
    dash_md = state.get("dashboard_md") or ""
    if dash_md:
        docs["dashboard"] = dash_md
    state_summary = state.get("dashboard") or None

    quality = quality_assess({
        "input_sufficiency": state.get("input_sufficiency"),
        "defect_table": state.get("defect_table") or [],
        "evidence_registry": _evidence_registry(state),
        "questionnaire_coverage": _questionnaire_coverage(state),
    }, docs)
    docs["quality"] = quality_render(quality)

    summary = {
        "company": (state.get("scope") or {}).get("company"),
        "use_llm": bool(state.get("use_llm", False)),
        "evidence_skipped": state.get("evidence_skipped") or [],
        "findings": state.get("findings_count", 0),
        "major": (state.get("defect_summary") or {}).get("重大缺陷", 0),
        "important": (state.get("defect_summary") or {}).get("重要缺陷", 0),
        "general": (state.get("defect_summary") or {}).get("一般缺陷", 0),
        "effectiveness": state.get("effectiveness_rating", ""),
        "ic_built": bool(state.get("ic_system_doc")),
        "policy_count": len(state.get("policy_alerts", [])),
        "verification_total": (state.get("verification") or {}).get("total", 0),
        "verification_closed": (state.get("verification") or {}).get("closed", 0),
    }
    # 信封字段：让结果自描述，供安全层自动匹配 Schema（specialist_result）。
    # 附加 defect_table / scope 等明细是为了让 Critic 与人工审批清单能读到缺陷，
    # 原先只回 summary+docs 时安全层无法逐条复核。
    # 纯增量，现有调用方读 result["summary"] / result["docs"] 不受影响。
    result = {
        "output_type": "specialist_result",
        "schema_version": "1.0.0",
        "generated_at": _now_iso(),
        "status": "ok",
        "summary": summary,
        "docs": docs,
        "scope": state.get("scope") or {},
        "defect_table": state.get("defect_table") or [],
        "defects": state.get("defect_table") or [],
        # 工作底稿是内控审计的核心交付物，此前只进 docs 不进信封，
        # 调用方（导出/存档/复核）拿不到结构化的 RCM、穿行、抽样记录。
        "rcm": state.get("rcm") or [],
        "walkthrough": state.get("walkthrough") or [],
        "sampling": state.get("sampling") or [],
        "findings": state.get("findings") or [],
        "remediation_measures": state.get("remediation_measures") or [],
        "verification": state.get("verification") or {},
        "policy_alerts": state.get("policy_alerts") or [],
        "effectiveness_rating": state.get("effectiveness_rating", ""),
        "effectiveness_basis": state.get("effectiveness_basis", ""),
        "input_sufficiency": state.get("input_sufficiency"),
        "scope_note": state.get("scope_note") or "",
        "check_domains": state.get("check_domains") or [],
        "domain_source": state.get("domain_source") or "",
        # S8 建制度成果必须进信封：此前只在 docs 里渲染，调用方读不到结构化制度
        "ic_system_doc": state.get("ic_system_doc") or [],
        "findings_count": state.get("findings_count", 0),
        "defect_summary": state.get("defect_summary") or {},
        "questionnaire_coverage": _questionnaire_coverage(state),
        # 证据清单：供 Critic 校验"缺陷是否挂在真实证据上"
        "evidence_registry": _evidence_registry(state),
        # 检查覆盖面：生效的检查域插件与所依据的权威文件
        "check_coverage": _check_coverage(state.get("check_domains") or None),
        "quality": quality,
        "dashboard": state_summary,
    }
    # W4-A：门 4（Critic 复核）+ 门 5（封印）接入主链路。
    # 报告里的「独立复核结论」章节只有在 is_sealed(result) 时才渲染，
    # 因此必须"先封印、再重渲染报告"，否则永远缺这一章节。
    gated = False
    try:
        from src.guardrails.policy import (redline_checks_payload, screen,
                                           with_guardrails)
        from src.safety.gate import GatePolicy, gate_output
        gate = gate_output(result, schema_name="specialist_result",
                           policy=GatePolicy(fail_mode="annotate"),
                           items_key="defects",
                           use_llm=bool(state.get("use_llm")))
        result = gate.payload or result
        with_guardrails(result)
        rep = screen(result)
        gr = result.setdefault("guardrails", {})
        gr["redline_checks"] = redline_checks_payload(result)
        gr["gate"] = {"passed": gate.passed,
                      "blocked_by": list(gate.blocked_by),
                      "schema_ok": gate.schema_ok,
                      "sealed": gate.sealed}
        gr["policy"] = {"passed": rep.get("passed"),
                        "blocking": list(rep.get("blocking") or [])}
        gated = True
    except Exception as e:  # 安全层故障不得拖垮报告，但必须留痕
        logger.warning("安全层（门4/门5）接线失败，降级为未封印输出：%s", e)

    # W5-A：HITL 逐项决策必须可归档/可追溯。specialist_result 顶层
    # additionalProperties:false 不允许任意字段，guardrails 是允许的 object，
    # 因此决策记录放 guardrails.hitl_decisions（与 schema_audit / gate 同处）。
    hitl_decisions = [d for d in (state.get("hitl_decisions") or []) if isinstance(d, dict)]
    if hitl_decisions:
        guardrails = result.get("guardrails")
        guardrails = dict(guardrails) if isinstance(guardrails, dict) else {}
        guardrails["hitl_decisions"] = hitl_decisions
        result["guardrails"] = guardrails

    # W3-A：Schema 全量校验接线。出信封前挂审计，并按 input_sufficiency.can_conclude
    # 修正 status（此前恒为 "ok"，资料不足的结果也显示一切正常）。
    from src.guardrails.schema_audit import attach_audit
    result = attach_audit(result)

    # 封印后的报告需要重渲染：独立复核结论 / 红线检查 / 契约校验都在 guardrails 里，
    # 而报告初版在 S7 节点、封印之前就已渲染。
    if gated:
        try:
            docs["report"] = render_report_markdown(result)
            result["docs"] = docs
        except Exception as e:
            logger.warning("封印后重渲染报告失败：%s", e)
    return result


def _check_coverage(domains: Optional[List[str]] = None) -> Dict[str, Any]:
    """本次检查实际覆盖的检查域（插件）与权威依据。

    只披露覆盖面而不声称"已按18项应用指引全面检查"——覆盖面由实际生效的规则决定。
    专项检查时依据清单须按范围内检查域收敛，否则属于夸大。
    """
    try:
        from src import plugins as _plugins
        return {
            "plugin_stats": _plugins.coverage_stats(),
            "standards_covered": _plugins.standards_covered(domains or None),
        }
    except Exception:
        return {}


def _evidence_registry(state: Dict[str, Any]) -> List[Dict[str, Any]]:
    """图运行时的证据清单（与 director.build_evidence_registry 口径一致）。"""
    try:
        case = _state_to_case(state)
    except Exception:
        case = {}
    reg = build_evidence_registry(case)
    # 图内 findings 可能来自 LLM 分析（文档/访谈），补进证据清单
    for f in state.get("findings") or []:
        if not isinstance(f, dict):
            continue
        for eid in f.get("evidence_ids") or []:
            if not any(e.get("evidence_id") == eid for e in reg):
                reg.append({"evidence_id": eid, "source_type": "分析产出",
                            "content": str(f.get("description", ""))[:80],
                            "confirmed": True})
    return reg


def _questionnaire_coverage(state: Dict[str, Any]) -> Dict[str, Any]:
    """问卷覆盖率披露（与 director.run_specialist_check 口径一致）。

    未识别项必须暴露：静默丢弃会让使用者误以为"填了就等于查了"。
    """
    # 动态取键：插件注册后新增的检查项必须计入"已知"，否则会被误报为未识别
    try:
        from src import plugins as _plugins
        known = tuple(_plugins.known_question_keys())
    except Exception:
        known = tuple(QUESTIONNAIRE_KEYS)
    q = state.get("questionnaire") or {}
    if not isinstance(q, dict):
        return {"recognized_keys": [], "unrecognized_keys": [],
                "known_key_count": len(known), "unrecognized_count": 0}
    recognized = sorted(k for k in q if k in known)
    unrecognized = sorted(k for k in q if k not in known)
    return {
        "recognized_keys": recognized,
        "unrecognized_keys": unrecognized,
        "known_key_count": len(known),
        "unrecognized_count": len(unrecognized),
    }


# 节点 → 工作台步骤（S0–S8 索引）映射。
# 中栏"检查进度"此前只在结束后一次性点亮全部圆点（装饰），
# 有了这张映射，进度回调才能真正把当前节点翻译成"正走到哪一步"。
NODE_TO_STEP: Dict[str, int] = {
    "specialist_scope": 0,             # S0 立项与范围
    "specialist_file_analysis": 1,     # S1 了解与资料
    "specialist_interview_analysis": 1,
    "llm_checklist": 1,
    "specialist_assess": 3,            # S2 风险识别 / S3 控制测试
    "specialist_grade": 4,             # S4 缺陷认定
    "specialist_remediate": 5,         # S5 整改建议
    "llm_rectification": 5,
    "specialist_verify": 6,            # S6 整改验证
    "specialist_report": 7,            # S7 检查报告
    "llm_followup": 7,
    "specialist_build_system": 8,      # S8 从零建制度
}


def run_specialist_graph_stream(case: Dict[str, Any], use_llm: bool = False,
                                on_node=None) -> Dict[str, Any]:
    """与 `run_specialist_graph` 等价，但带逐节点进度回调（工作台实时进度用）。

    回调 on_node(node_name, "start"|"done") 只做展示，任何异常都被吞掉，
    不影响确定性结论（与 use_llm=False 时零 LLM 调用的约束不冲突）。
    """
    initial = _case_to_state(case, False, use_llm=use_llm)
    wf = create_specialist_workflow(hitl=False, use_llm=use_llm, on_node=on_node)
    result = wf.invoke(initial)
    return _assemble(dict(result))


def run_specialist_graph(case: Dict[str, Any], hitl: bool = False,
                         use_llm: bool = False,
                         auto_approve: bool = False) -> Dict[str, Any]:
    """运行专项检查 LangGraph。

    Args:
        case: 案例字典（company, business_type, questionnaire, uploaded_files 等）
        hitl: 是否启用 HITL 人工确认。
            **注意：hitl=True 时本函数不再自动批准**——必须改用
            `start_specialist_run()` / `resume_specialist_run()` 注入真实人工决策；
            仅测试/演示可显式传 `auto_approve=True`。
        use_llm: 是否启用 LLM 增强节点（白话解读/建议增强/报告润色，需要 API key）
        auto_approve: 仅测试/演示用：允许用程序自动"通过"走完 HITL 断点。
            **不得用于真实审计交付**——自动确认会在决策记录里标记
            operator="auto" / auto_approved=True，报告不能据此声称"已人工复核"。
    Returns:
        {"summary": {...}, "docs": {...}}
    Raises:
        ValueError: hitl=True 且未传 auto_approve=True（避免自问自答的"假人工确认"）。
    """
    if hitl and not auto_approve:
        raise ValueError(
            "hitl=True 需要真实的人工确认，不支持自动通过。请改用 "
            "start_specialist_run() 拿到中断载荷、由人工确认后调用 "
            "resume_specialist_run(thread_id, decision) 注入逐项决策；"
            "仅测试/演示需要走通断点时，请显式传 auto_approve=True。"
            "（旧实现内部用 Command(resume='approved') 自问自答跑完，"
            "调用方会误以为'有人审过'——这在审计场景是假门，已禁用。）"
        )
    initial = _case_to_state(case, hitl, use_llm=use_llm)
    wf = create_specialist_workflow(hitl=hitl, use_llm=use_llm)

    if not hitl:
        result = wf.invoke(initial)
        return _assemble(dict(result))

    # HITL 模式 + 显式 auto_approve（仅测试/演示）：在中断点暂停后由程序自动"通过"。
    # 自动决策必须带 operator=auto / auto_approved=True，决策记录里可一眼区分。
    from langgraph.types import Command
    auto_decision = {"action": "approved",
                     "comment": "自动确认（仅测试/演示，未经人工复核）",
                     "operator": "auto",
                     "auto_approved": True}
    config = {"configurable": {"thread_id": f"sp-{uuid.uuid4().hex[:8]}"}}
    interrupts_seen = 0
    # 首次推进（在第一个中断处暂停）
    for _ in wf.stream(initial, config):
        pass
    while True:
        snap = wf.get_state(config)
        if not snap.next:  # 无挂起任务 → 图已结束
            break
        interrupts_seen += 1
        for _ in wf.stream(Command(resume=auto_decision), config):
            pass
    logger.warning("HITL 共触发 %d 处决策点，全部由程序自动确认（operator=auto，"
                   "仅测试/演示；正式报告不得据此声称已人工复核）", interrupts_seen)
    result = dict(wf.get_state(config).values)
    return _assemble(result)


__all__ = ["create_specialist_workflow", "run_specialist_graph"]
