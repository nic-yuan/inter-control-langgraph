"""Resolver —— 唯一可信输出源，负责"封印"后放行。

迁移说明
--------
源：版本 D `内控智能体-P0/src/resolver/resolver.py::ResolverSubAgent`

**保留的安全模式内核**：
- 职责分离：Resolver 是唯一能产出最终交付物的环节，绝不直接读不可信源
- 护栏声明固定不可改写（W2 已在 `guardrails/policy.py` 定义，此处复用同一常量）
- Schema 校验失败时**仍必须带护栏声明**（D 的实现，防止"裸奔输出"）
- 审计追踪：记录每一道门的进出时间、版本、结论

**替换的业务参数**：
D 的 Resolver 生成 GL 对账报告（科目差异、调账分录、Controller 审批）。
内控域对应的是「专项检查报告 / 风险评估 / 处置建议」，因此：
- 审批项按 `critical_review.py` 与 `metrics.disposition` 的 `requires_human_review` 收集
- 局限性从被复核 payload 的 `limitations` / `caveats` 继承，缺失时**强制补默认声明**
  （不允许空着——这是 D 的设计，值得保留）

**C 三条红线的落地位置**：R2/R3 的判定在 `guardrails/redlines.py`，
本模块只负责把判定结果**写进输出**，让使用者看得见，而不是静默通过。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Sequence

from ..guardrails.policy import GUARDRAILS_STATEMENT
from ..guardrails.schemas import validate_output

__all__ = [
    "DEFAULT_SCOPE_LIMITATIONS",
    "DEFAULT_ACCURACY_LIMITATIONS",
    "seal", "build_audit_trail", "collect_human_approval_items",
    "is_sealed", "SCHEMA_VERSION",
]

SCHEMA_VERSION = "1.0.0"

# 兜底局限性声明。payload 自带时优先用自带的，没有时强制补齐。
DEFAULT_SCOPE_LIMITATIONS = [
    "检查范围以本次约定的业务循环与控制点为限，未纳入范围的领域不视为无缺陷。",
    "结论基于已获取资料与抽样结果，抽样风险未消除。",
]

DEFAULT_ACCURACY_LIMITATIONS = [
    "资料由被检查单位提供，智能体未对其原始真实性做独立鉴证。",
    "缺陷等级判定依据已获取证据，证据不足的部分已标注为待补充，不作为最终定性。",
]


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def build_audit_trail(
    *,
    input_sanitized: Optional[Dict[str, Any]] = None,
    schema_valid: Optional[bool] = None,
    schema_errors: Optional[Sequence[str]] = None,
    critic: Optional[Dict[str, Any]] = None,
    use_llm: bool = False,
) -> Dict[str, Any]:
    """审计追踪：记录每一道门的结论，供人工复核回溯。"""
    trail: Dict[str, Any] = {
        "resolver_sealed_at": _now(),
        "schema_version": SCHEMA_VERSION,
        "llm_used": bool(use_llm),
    }
    if input_sanitized is not None:
        trail["input_sanitization"] = input_sanitized
    if schema_valid is not None:
        trail["schema_validation"] = {
            "passed": bool(schema_valid),
            "errors": list(schema_errors or [])[:10],
        }
    if critic is not None:
        trail["critic_review"] = {
            "review_status": critic.get("review_status"),
            "overall_score": critic.get("overall_score"),
            "requires_human_review": critic.get("requires_human_review"),
            "integrity_gate_checks": critic.get("integrity_gate_checks", {}),
            "disputed_count": (critic.get("review_summary") or {}).get("disputed_count"),
        }
    return trail


def collect_human_approval_items(
    payload: Dict[str, Any],
    critic: Optional[Dict[str, Any]] = None,
) -> List[Dict[str, Any]]:
    """收集须人工确认的事项。内控域的审批角色沿用被检查单位的治理角色。"""
    items: List[Dict[str, Any]] = []
    n = 0

    def _add(item_type: str, desc: str, role: str) -> None:
        nonlocal n
        n += 1
        items.append({
            "item_id": f"APPR-{n:04d}",
            "item_type": item_type,
            "description": desc[:300],
            "approval_role": role,
        })

    # 1) 重大/重要缺陷定性。
    # 基座报告用 `defect_table`，W2 契约用 `defects`，两者字段名不同但语义一致，
    # 此处同时兼容——否则基座实际输出会整批漏收审批项。
    items_src = payload.get("defects") or payload.get("defect_table") or []
    for idx, d in enumerate(items_src, 1):
        if not isinstance(d, dict):
            continue
        sev = str(d.get("severity") or "")
        if sev in ("重大缺陷", "重要缺陷"):
            did = d.get("defect_id") or d.get("id") or f"#{idx}"
            title = d.get("title") or d.get("description") or d.get("area") or ""
            _add("缺陷定性",
                 f"缺陷 {did}『{str(title)[:80]}』定性为{sev}，须人工确认",
                 "审计负责人")

    # 2) Critic 争议项（复核不通过的定性/定级，归入等级判定）
    for r in (critic or {}).get("break_reviews") or []:
        if r.get("verification_status") == "disputed":
            _add("等级判定",
                 f"复核对象 {r.get('account', '?')} 存在争议：{str(r.get('devil_advocate_challenge') or '')[:200]}",
                 "审计负责人")

    # 3) 处置决定（问责/上报一律人工）
    disp = payload.get("disposition") or {}
    if isinstance(disp, dict):
        if disp.get("requires_human_review") or disp.get("level") in ("问责处理", "移送上报"):
            _add("责任追究",
                 f"处置决定『{disp.get('level', '')}』涉及问责或上报，须经审批",
                 "被检查单位负责人")

    # 4) 数据不足/部分完成
    status = str(payload.get("status") or "")
    if status in ("insufficient", "partial"):
        _add("资料补充",
             f"输出状态为 {status}，结论不完整，须补充资料后重新评估",
             "审计负责人")

    return items[:100]


def is_sealed(payload: Any) -> bool:
    """判断一份输出是否已封印（含护栏声明 + 审计追踪）。"""
    if not isinstance(payload, dict):
        return False
    gr = payload.get("guardrails")
    if not isinstance(gr, dict):
        return False
    return bool(gr.get("statement")) and bool(payload.get("audit_trail"))


def seal(
    payload: Dict[str, Any],
    *,
    critic: Optional[Dict[str, Any]] = None,
    input_sanitized: Optional[Dict[str, Any]] = None,
    use_llm: bool = False,
    schema_name: Optional[str] = None,
    validate: bool = True,
) -> Dict[str, Any]:
    """封印输出：补齐护栏声明、局限性、人工审批清单、审计追踪。

    **Schema 校验失败时仍会返回带护栏声明的输出**（沿用 D 的设计），
    但会把错误写进 `guardrails.schema_errors`，绝不静默放行。

    用法：所有对外交付（导出 Markdown / Word / HTTP 响应）之前必须过这一道。
    """
    out = dict(payload or {})

    # --- 1) 护栏声明（固定，不可被 payload 覆盖）---
    gr = out.get("guardrails")
    gr = dict(gr) if isinstance(gr, dict) else {}
    gr["statement"] = GUARDRAILS_STATEMENT
    gr["human_approval_required_items"] = collect_human_approval_items(out, critic)

    # --- 2) Schema 校验 ---
    schema_errors: List[str] = []
    schema_ok: Optional[bool] = None
    if validate:
        ok, errors = validate_output(out, schema_name) if schema_name else validate_output(out)
        schema_ok = ok
        schema_errors = list(errors or [])
        gr["schema_validation"] = {
            "passed": ok,
            "schema": schema_name or out.get("output_type") or "auto",
            "errors": schema_errors[:10],
        }

    # --- 3) Critic 结论 ---
    if critic:
        gr["critic_review"] = {
            "review_status": critic.get("review_status"),
            "overall_score": critic.get("overall_score"),
            "requires_human_review": critic.get("requires_human_review"),
            "human_review_reason": critic.get("human_review_reason", ""),
        }

    out["guardrails"] = gr

    # --- 4) 局限性兜底 ---
    lim = out.get("limitations")
    lim = dict(lim) if isinstance(lim, dict) else {}
    lim.setdefault("scope_limitations", list(DEFAULT_SCOPE_LIMITATIONS))
    lim.setdefault("accuracy_limitations", list(DEFAULT_ACCURACY_LIMITATIONS))
    out["limitations"] = lim

    # --- 5) 审计追踪 ---
    trail = out.get("audit_trail")
    trail = dict(trail) if isinstance(trail, dict) else {}
    trail.update(build_audit_trail(
        input_sanitized=input_sanitized,
        schema_valid=schema_ok,
        schema_errors=schema_errors,
        critic=critic,
        use_llm=use_llm,
    ))
    out["audit_trail"] = trail

    return out
