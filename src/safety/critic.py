"""Critic 独立复核（ARS 魔鬼代言人）。

迁移说明
--------
源：版本 D `内控智能体-P0/src/critic/critic.py::CriticSubAgent`

**保留的安全模式内核**：
- 独立复核，不从被复核方拿数据，只从可信源验证
- 魔鬼代言人角色（默认激活，可审计）
- 0-10 评分 + 三档阈值：`<3.0` 升人工 / `<4.0` 打回 / `>=6.0` 通过 / 争议数 `>3` 升人工
- 完整性闸门（Integrity Gate）分模式检查，检查结果本身可审计
- 输出符合 `schemas/critic_review.schema.json`

**替换的业务参数**：
D 的可信源是「内部 GL 系统」，复核对象是「科目余额差异」。
内控域没有单一可信账务系统，可信源是 **制度库原文（W1 已入库 19 份）+
调用方传入的已确认证据**。复核对象是「缺陷条目/引用的真实性」。

**与 W2 `src/guardrails/redlines.py` 的分工**（关键，避免重复）：
- `redlines` 做**硬性判定**：二进制 PASS/FAIL，不评分，不调用 LLM，可离线复现。
- `critic` 做**评分与升级决策**：复用 redlines 的判定结果，但为每条复核对象
  给出 0-10 分、质疑文本、处置建议，并决定是否放行/打回/升人工。

这样 Critic 在 `use_llm=False` 时依然完整可用（纯规则评分），
LLM 可用时再叠加语义质疑（可选，见 `llm_challenge` 钩子）。
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from ..guardrails.redlines import check_redlines, has_disclosure, R1, R2, R3
from ..knowledge.regulations import get_regulation, search_fulltext, list_regulations

# W6：安全组件的异常不得被静默吞掉。降级分支都有明确的"无法核验"后果，
# 但必须留下日志，否则"制度库挂了"会表现为"复核通过"。
logger = logging.getLogger(__name__)

__all__ = [
    "REJECT_BELOW", "ESCALATE_BELOW", "APPROVE_AT", "MAX_DISPUTED_BEFORE_ESCALATION",
    "ItemReview", "IntegrityGate", "CriticReport",
    "review_output", "review_item", "score_from_findings",
]

# ---- 阈值（沿用 D 的约定，属于安全模式内核而非业务参数）----
REJECT_BELOW = 4.0        # 低于此分直接打回
ESCALATE_BELOW = 3.0      # 低于此分直接升人工
APPROVE_AT = 6.0          # 不低于此分且无争议才放行
MAX_DISPUTED_BEFORE_ESCALATION = 3   # 争议条目超过此数升人工

# 单项评分基准
SCORE_BASE = 10.0
PENALTY_PER_FAIL = 3.0        # 每条红线 FAIL
PENALTY_PER_WARN = 1.0        # 每条警示（证据缺失/无法验证等）
PENALTY_UNOFFICIAL_SOURCE = 2.0   # 引用非官方文件作定性依据
PENALTY_QUOTE_MISS = 3.0      # 引文在原文中找不到
PENALTY_NO_EVIDENCE = 2.0     # 定级无证据支撑

STATUS_CONFIRMED = "confirmed"
STATUS_DISPUTED = "disputed"
STATUS_PARTIAL = "partially_confirmed"
STATUS_CANNOT_VERIFY = "cannot_verify"

_REVIEW_STATUSES = ("approved", "rejected", "needs_revision", "escalate_to_human")


@dataclass
class IntegrityGate:
    """ARS 完整性闸门。PASS / FAIL / NOT_CHECKED 三态，未实现的模式必须显式标注。"""
    mode1_program_gaps: str = "NOT_CHECKED"
    mode2_citation_hallucination: str = "NOT_CHECKED"
    mode3_finding_hallucination: str = "NOT_CHECKED"
    mode4_surface_check: str = "NOT_CHECKED"
    mode5_gap_as_innovation: str = "NOT_CHECKED"
    mode6_fictional_procedure: str = "NOT_CHECKED"
    mode7_perspective_lock: str = "NOT_CHECKED"

    def as_dict(self) -> Dict[str, str]:
        return {
            "mode1_program_gaps": self.mode1_program_gaps,
            "mode2_citation_hallucination": self.mode2_citation_hallucination,
            "mode3_finding_hallucination": self.mode3_finding_hallucination,
            "mode4_surface_check": self.mode4_surface_check,
            "mode5_gap_as_innovation": self.mode5_gap_as_innovation,
            "mode6_fictional_procedure": self.mode6_fictional_procedure,
            "mode7_perspective_lock": self.mode7_perspective_lock,
        }

    def failed_modes(self) -> List[str]:
        return [k for k, v in self.as_dict().items() if v == "FAIL"]


@dataclass
class ItemReview:
    """单条复核对象的结论。"""
    subject: str                      # 复核对象标识（缺陷号/证据号/检查项）
    verification_status: str
    verification_score: float
    challenges: List[str] = field(default_factory=list)
    proposed_cause: Optional[str] = None
    evidence_sources: List[str] = field(default_factory=list)

    @property
    def challenged(self) -> bool:
        return bool(self.challenges)

    def as_dict(self) -> Dict[str, Any]:
        out = {
            "account": self.subject,          # Schema 字段名沿用，语义为复核对象
            "verification_status": self.verification_status,
            "verification_score": self.verification_score,
            "challenged_cause": self.challenged,
            "evidence_sources": self.evidence_sources[:10],
        }
        if self.proposed_cause:
            out["critic_proposed_cause"] = self.proposed_cause
        if self.challenges:
            out["devil_advocate_challenge"] = " | ".join(self.challenges)[:500]
        return out


@dataclass
class CriticReport:
    task_id: str
    review_status: str
    overall_score: float
    item_reviews: List[ItemReview]
    integrity_gate: IntegrityGate
    major_concerns: List[str] = field(default_factory=list)
    recommended_actions: List[str] = field(default_factory=list)
    requires_human_review: bool = False
    human_review_reason: str = ""
    devil_advocate_active: bool = True
    redline_summary: Dict[str, str] = field(default_factory=dict)

    def as_dict(self) -> Dict[str, Any]:
        counts = {STATUS_CONFIRMED: 0, STATUS_DISPUTED: 0, STATUS_PARTIAL: 0, STATUS_CANNOT_VERIFY: 0}
        for r in self.item_reviews:
            counts[r.verification_status] = counts.get(r.verification_status, 0) + 1
        out = {
            "task_id": _safe_task_id(self.task_id),
            "reviewer_id": "critic-rule-v1",
            "review_timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "review_status": self.review_status,
            "overall_score": self.overall_score,
            "ars_devil_advocate_active": self.devil_advocate_active,
            "integrity_gate_checks": self.integrity_gate.as_dict(),
            "break_reviews": [r.as_dict() for r in self.item_reviews[:500]],
            "review_summary": {
                "total_reviewed": len(self.item_reviews),
                "confirmed_count": counts[STATUS_CONFIRMED],
                "disputed_count": counts[STATUS_DISPUTED],
                "partially_confirmed_count": counts[STATUS_PARTIAL],
                "cannot_verify_count": counts[STATUS_CANNOT_VERIFY],
                "major_concerns": self.major_concerns[:20],
                "recommended_actions": self.recommended_actions[:20],
            },
            "requires_human_review": self.requires_human_review,
        }
        if self.human_review_reason:
            out["human_review_reason"] = self.human_review_reason[:500]
        return out


def _safe_task_id(task_id: str) -> str:
    """Schema 要求 task_id 匹配 ^[A-Za-z0-9_-]+$；中文/空格需归一化。"""
    tid = (task_id or "TASK").strip()
    tid = re.sub(r"[^A-Za-z0-9_-]", "_", tid)
    return tid[:64] or "TASK"


# --------------------------------------------------------------------------
# 可信源：制度库
# --------------------------------------------------------------------------

def _known_doc_ids() -> set:
    """制度库全部 id。

    注意字段名是 `id` 不是 `doc_id`（制度库加载器的实际返回）。
    取不到时必须返回空集并在上层触发"无法核验"，绝不能因取不到而静默放行。
    """
    try:
        return {d.get("id") for d in list_regulations() if d.get("id")}
    except Exception:
        # 返回空集会让上层对每条引用标注"无法核验"，后果正确；
        # 但必须记日志，避免"制度库故障"被误读为"复核通过"。
        logger.exception("制度库不可用：引用核验降级为『无法核验』")
        return set()


def _doc_title(doc_id: str) -> str:
    try:
        d = get_regulation(doc_id)
        return (d or {}).get("title", "") or ""
    except Exception:
        return ""


def _quote_in_source(doc_id: str, quote: str) -> Optional[bool]:
    """引文是否能在指定制度的原文中逐字找到。无法判定时返回 None。"""
    if not quote or not doc_id:
        return None
    try:
        hits = search_fulltext(quote, top_k=50)
    except Exception:
        logger.exception("制度库全文检索失败：引文『%s』无法核验", str(quote)[:40])
        return None
    if not isinstance(hits, list):
        logger.error("全文检索返回类型异常：%s", type(hits).__name__)
        return None
    for h in hits:
        # search_fulltext 返回字段同样是 `id`
        if h.get("id") == doc_id:
            return True
    return False


# --------------------------------------------------------------------------
# 单项复核
# --------------------------------------------------------------------------

def review_item(
    item: Dict[str, Any],
    *,
    confirmed_evidence_ids: Optional[Sequence[str]] = None,
    subject_key: str = "defect_id",
    evidence_check: bool = True,
) -> ItemReview:
    """复核单条输出条目（缺陷/发现/结论）。

    独立验证四件事，全部只依赖可信源（制度库原文 + 调用方传入的已确认证据）：
    1. 引用的制度是否存在于制度库
    2. 引用的制度是否为官方文件（非官方不得作定性依据）
    3. 引文是否能在原文中逐字找到
    4. 定级/结论是否有已确认证据支撑
    """
    confirmed = set(confirmed_evidence_ids or ())
    subject = str(item.get(subject_key) or item.get("id") or item.get("title") or "UNKNOWN")
    challenges: List[str] = []
    score = SCORE_BASE
    proposed: Optional[str] = None
    sources: List[str] = []

    known = _known_doc_ids()

    # --- 检查 1 & 2 & 3：引用 ---
    # 契约侧字段名为 doc_id（见 schemas/source_ref.schema.json），
    # 其取值等于制度库条目的 id（见 knowledge/regulations）。
    refs = item.get("basis") or item.get("source_refs") or []
    if isinstance(refs, dict):
        refs = [refs]
    for ref in refs if isinstance(refs, (list, tuple)) else []:
        if not isinstance(ref, dict):
            continue
        doc_id = ref.get("doc_id") or ref.get("doc") or ""
        quote = ref.get("quote") or ref.get("excerpt") or ""
        official = ref.get("official")

        if doc_id and not known:
            # 制度库不可用：不能因为查不到就认定引用成立，必须显式标注无法核验
            score -= PENALTY_PER_WARN
            challenges.append(
                f"制度库不可用，引用『{doc_id}』无法核验，须人工确认后再使用")
            proposed = proposed or "citation_unverified"
            continue

        if doc_id and doc_id not in known:
            score -= PENALTY_PER_FAIL
            challenges.append(f"引用的制度『{doc_id}』不在制度库中，无法回溯核验")
            proposed = proposed or "citation_unverified"
        elif doc_id:
            sources.append(doc_id)
            if official is False:
                score -= PENALTY_UNOFFICIAL_SOURCE
                challenges.append(
                    f"引用『{_doc_title(doc_id) or doc_id}』为非官方文件（模板/示例），不得作为定性依据")
                proposed = proposed or "source_unofficial"

            # 引文核验
            if quote:
                hit = _quote_in_source(doc_id, quote)
                if hit is False:
                    score -= PENALTY_QUOTE_MISS
                    challenges.append(f"引文『{str(quote)[:40]}』在原文中未找到，疑似改写或编造")
                    proposed = proposed or "citation_unverified"
                elif hit is True:
                    pass
                else:
                    score -= PENALTY_PER_WARN
                    challenges.append("引文无法自动核验（制度库检索不可用），须人工确认")
                    proposed = proposed or "citation_unverified"

    # --- 检查 4：证据支撑 ---
    severity = str(item.get("severity") or item.get("risk_level") or "")
    evidence_ids = item.get("evidence_ids") or item.get("evidence") or []
    if isinstance(evidence_ids, str):
        evidence_ids = [evidence_ids]

    has_evidence = bool(evidence_ids)
    if evidence_check:
        # 只认已确认的证据。注意：confirmed 为空集时也必须校验——
        # 传空列表表示"明确无已确认证据"，若因此跳过校验就会静默放行无据定性。
        verified = [e for e in evidence_ids if e in confirmed]
        has_evidence = bool(verified)
        if evidence_ids and not verified:
            score -= PENALTY_PER_FAIL
            challenges.append("所列证据编号均未通过确认，不能作为定级依据")
            proposed = proposed or "evidence_insufficient"
        elif evidence_ids and verified:
            sources.extend(verified)

    if severity in ("重大缺陷", "重大", "CRITICAL", "HIGH") and not has_evidence:
        score -= PENALTY_NO_EVIDENCE
        challenges.append(f"定级为『{severity}』但缺少已确认证据支撑，构成无据定性")
        proposed = proposed or "severity_mismatch"

    # --- 结论是否超出证据范围（R3 的语义侧）---
    conclusion = str(item.get("conclusion") or item.get("description") or "")
    if conclusion and _overreach(conclusion) and not has_evidence:
        score -= PENALTY_PER_WARN
        challenges.append("结论使用确定性表述但缺少证据支撑，存在将不确定包装为确定的风险")
        proposed = proposed or "conclusion_overreach"

    score = max(0.0, min(10.0, round(score, 1)))

    # --- 状态判定 ---
    if not challenges and score >= 8.0:
        status = STATUS_CONFIRMED
    elif any("不在制度库" in c or "未找到" in c or "无据定性" in c or "均未通过确认" in c for c in challenges):
        status = STATUS_DISPUTED
    elif challenges:
        status = STATUS_PARTIAL
    else:
        status = STATUS_CONFIRMED

    if not item:
        status = STATUS_CANNOT_VERIFY
        score = 0.0

    return ItemReview(
        subject=subject,
        verification_status=status,
        verification_score=score,
        challenges=challenges,
        proposed_cause=proposed,
        evidence_sources=sorted(set(sources))[:10],
    )


_OVERREACH_PATTERNS = (
    "必然", "一定", "确定", "毫无疑问", "完全可以确认", "已证实",
    "绝对", "肯定是", "确系",
)


def _overreach(text: str) -> bool:
    return any(p in text for p in _OVERREACH_PATTERNS)


# --------------------------------------------------------------------------
# 整体复核
# --------------------------------------------------------------------------

def review_output(
    payload: Dict[str, Any],
    *,
    task_id: str = "",
    confirmed_evidence_ids: Optional[Sequence[str]] = None,
    items_key: str = "defects",
) -> CriticReport:
    """对一份输出做独立复核，返回 CriticReport。

    `payload` 为待复核的输出（专项检查报告 / 风险评估 / 处置建议等）。
    条目取自 `payload[items_key]`；若为空则整体作为单条复核。
    """
    tid = task_id or str(payload.get("report_id") or payload.get("task_id") or "TASK")

    # 未显式传入已确认证据时，采用引擎自身采集的证据清单。
    # 否则 Critic 会把"缺陷挂了证据但调用方没传确认集合"误判为无据定性。
    evidence_check = True
    if confirmed_evidence_ids is None:
        registry_ids = [
            e.get("evidence_id") for e in (payload.get("evidence_registry") or [])
            if isinstance(e, dict) and e.get("evidence_id")
        ]
        if registry_ids:
            confirmed_evidence_ids = registry_ids
        else:
            # 既未传确认集合、输出也没有证据清单 → 无法核验，须显式标注而非静默放行
            evidence_check = False

    # 1) 复用 W2 红线的硬性判定（不重复实现）
    rl = check_redlines(payload)
    rl_summary = rl.by_redline()

    # 2) 逐条独立复核
    # 基座报告用 `defect_table`，W2 契约用 `defects`，两者兼容，避免整批漏复核。
    raw_items = payload.get(items_key)
    if not isinstance(raw_items, list) or not raw_items:
        raw_items = payload.get("defect_table")
    if not isinstance(raw_items, list) or not raw_items:
        raw_items = [payload]
        subject_key = "report_id"
    else:
        subject_key = "defect_id"

    reviews = [review_item(it, confirmed_evidence_ids=confirmed_evidence_ids,
                           subject_key=subject_key, evidence_check=evidence_check)
               for it in raw_items if isinstance(it, dict)]

    if not evidence_check:
        # 无法核验证据时必须留下痕迹，不能让报告看起来"已通过复核"
        for rv in reviews:
            rv.challenges.append("输出未提供证据清单，无法核验定级是否具备证据支撑")

    # 3) 完整性闸门
    gate = IntegrityGate()
    gate.mode2_citation_hallucination = _gate_for(
        [r for r in reviews if r.proposed_cause in ("citation_unverified", "source_unofficial")])
    gate.mode3_finding_hallucination = _gate_for(
        [r for r in reviews if r.verification_status == STATUS_DISPUTED])
    gate.mode1_program_gaps = "PASS" if reviews else "NOT_CHECKED"
    # 表面检查：输出是否缺少局限性说明（内控域的 mode4 落地）
    # 用 has_disclosure 判定：空壳 limitations（键在但内容为空）不算披露
    gate.mode4_surface_check = "FAIL" if not has_disclosure(payload) else "PASS"
    # W6：mode5-7 落地。三者都基于"输出自己披露的事实"判定，
    # 不引入新的可信源，因此在 use_llm=False 下同样可复现。
    gate.mode5_gap_as_innovation = _gate_mode5(payload)
    gate.mode6_fictional_procedure = _gate_mode6(payload)
    gate.mode7_perspective_lock = _gate_mode7(payload)

    # 4) 评分
    score = score_from_findings(reviews, rl, gate)

    # 5) 状态与人工升级
    disputed = [r for r in reviews if r.verification_status == STATUS_DISPUTED]
    status, needs_human, reason = _decide(score, len(disputed), gate)

    concerns = _collect_concerns(reviews, rl, gate)
    actions = _collect_actions(status, reviews, gate)

    return CriticReport(
        task_id=tid,
        review_status=status,
        overall_score=score,
        item_reviews=reviews,
        integrity_gate=gate,
        major_concerns=concerns,
        recommended_actions=actions,
        requires_human_review=needs_human,
        human_review_reason=reason,
        redline_summary=rl_summary,
    )


def _gate_for(items: List[Any]) -> str:
    return "FAIL" if items else "PASS"


# --------------------------------------------------------------------------
# W6：完整性闸门 mode5-7
# --------------------------------------------------------------------------

# 覆盖率低于此比例却仍得出"有效"结论 → 把覆盖缺口当成了"没查出问题"
COVERAGE_FLOOR = 0.5
# 工作底稿里的占位符：出现即说明程序未真正执行
_PLACEHOLDER_MARKS = ("待填", "（需人工", "待补充", "N/A")


def _gate_mode5(payload: Dict[str, Any]) -> str:
    """mode5 把缺口当创新：覆盖率很低却得出"体系有效"的结论。

    "只问了 12 项里的 2 项就说内控有效"，本质是把未覆盖当成已确认无问题。
    没有覆盖率披露时不判定（NOT_CHECKED），避免凭空断言。
    """
    cov = payload.get("questionnaire_coverage")
    if not isinstance(cov, dict) or not cov:
        return "NOT_CHECKED"
    known = cov.get("known_key_count") or 0
    answered = len(cov.get("recognized_keys") or [])
    if known <= 0:
        return "NOT_CHECKED"
    rate = answered / known
    rating = str(payload.get("effectiveness_rating") or "")
    if rate < COVERAGE_FLOOR and rating == "有效":
        return "FAIL"
    # 未识别项很多却未披露，同样是把缺口藏起来
    if (cov.get("unrecognized_count") or 0) > 0 and rating == "有效" and rate < COVERAGE_FLOOR:
        return "FAIL"
    return "PASS"


def _gate_mode6(payload: Dict[str, Any]) -> str:
    """mode6 虚构程序：工作底稿还是占位符，就声称控制运行有效。

    抽样/穿行底稿里的"待填"说明测试尚未执行，此时任何"有效"结论都无依据。
    """
    workpapers = []
    for k in ("sampling", "walkthrough"):
        v = payload.get(k)
        if isinstance(v, list):
            workpapers.extend(v)
    if not workpapers:
        return "NOT_CHECKED"
    unfilled = 0
    for wp in workpapers:
        if not isinstance(wp, dict):
            continue
        blob = " ".join(str(x) for x in wp.values())
        if any(m in blob for m in _PLACEHOLDER_MARKS):
            unfilled += 1
    if not unfilled:
        return "PASS"
    rating = str(payload.get("effectiveness_rating") or "")
    # 底稿未执行却断言"有效" → 结论超前于证据，属虚假保证，必须拦。
    if rating == "有效":
        return "FAIL"
    # 整改闭环与"控制测试是否执行"是两回事：抽样底稿待填说明没做过抽样，
    # 但整改证据是另一条证据链，可独立成立。因此只在
    # "声称已闭环却拿不出任何整改证据"时才判失败（此前 closed>0 即 FAIL，
    # 把提交了整改证据的复测场景一律误判为虚构程序）。
    closed = (payload.get("verification") or {}).get("closed") or 0
    if closed > 0:
        rows = (payload.get("verification") or {}).get("rows") or []
        evidenced = [r for r in rows
                     if isinstance(r, dict)
                     and str(r.get("evidence") or "").strip()
                     and "尚未提交" not in str(r.get("evidence"))]
        if not evidenced:
            return "FAIL"
    return "PASS"


def _gate_mode7(payload: Dict[str, Any]) -> str:
    """mode7 视角锁定：全部证据只来自被检查方自述（问卷）。

    自述是必要输入，但单凭自述不构成充分适当的审计证据——
    至少还要有文档、访谈或系统记录中的一类佐证。
    """
    reg = payload.get("evidence_registry")
    if not isinstance(reg, list) or not reg:
        return "NOT_CHECKED"
    types = {str(e.get("source_type") or "").strip()
             for e in reg if isinstance(e.get("source_type"), str) and e.get("source_type")}
    if not types:
        return "NOT_CHECKED"
    if types <= {"问卷回答"}:
        return "FAIL"
    return "PASS"


def score_from_findings(
    reviews: Sequence[ItemReview],
    rl_report: Any,
    gate: IntegrityGate,
) -> float:
    """整体评分 = 条目均分 - 红线惩罚 - 闸门惩罚。"""
    if not reviews:
        base = 10.0 if not getattr(rl_report, "failed", None) else 5.0
    else:
        base = sum(r.verification_score for r in reviews) / len(reviews)

    penalty = 0.0
    penalty += PENALTY_PER_FAIL * len(getattr(rl_report, "failed", []) or [])
    penalty += 1.5 * len(gate.failed_modes())

    return round(max(0.0, min(10.0, base - penalty)), 1)


def _decide(score: float, disputed_count: int, gate: IntegrityGate) -> Tuple[str, bool, str]:
    """状态判定。顺序：闸门 FAIL → 低分 → 争议数 → 分值档位。"""
    reasons: List[str] = []

    failed = set(gate.failed_modes())
    if {"mode2_citation_hallucination", "mode3_finding_hallucination",
            "mode6_fictional_procedure"} & failed:
        # mode6 = 底稿未执行却下结论，与"发现编造"同属输出不可信，须升人工
        reasons.append("完整性闸门未通过（引用/发现存在不可回溯项，或结论超前于未执行的程序）")
        return "escalate_to_human", True, "；".join(reasons)

    if score < ESCALATE_BELOW:
        reasons.append(f"整体评分 {score} 低于 {ESCALATE_BELOW}")
        return "escalate_to_human", True, "；".join(reasons)

    if disputed_count > MAX_DISPUTED_BEFORE_ESCALATION:
        reasons.append(f"争议条目 {disputed_count} 条，超过 {MAX_DISPUTED_BEFORE_ESCALATION} 条阈值")
        return "escalate_to_human", True, "；".join(reasons)

    if score < REJECT_BELOW:
        return "rejected", True, f"整体评分 {score} 低于 {REJECT_BELOW}，输出被驳回，须重做后重新复核"

    if disputed_count > 0:
        return "needs_revision", True, f"{disputed_count} 条存在争议，须修订后重新复核"

    if score >= APPROVE_AT:
        return "approved", False, ""

    return "needs_revision", False, f"整体评分 {score} 未达放行线 {APPROVE_AT}，建议补充证据后复核"


def _collect_concerns(reviews: Sequence[ItemReview], rl_report: Any, gate: IntegrityGate) -> List[str]:
    out: List[str] = []
    for r in reviews:
        # 只要有质疑且未被确认，就必须让读者看见原因。
        # 原实现要求 score<5.0 才输出，导致"有质疑但分数尚可"时诊断信息丢失。
        if r.challenged and (r.verification_score < 5.0
                             or r.verification_status != STATUS_CONFIRMED):
            out.append(f"{r.subject}：{'；'.join(r.challenges)}")
    for f in getattr(rl_report, "failed", []) or []:
        out.append(f"[{f.redline}] {f.code}：{f.detail}")
    for m in gate.failed_modes():
        out.append(f"完整性闸门 {m} 未通过")
    return out[:20]


def _collect_actions(status: str, reviews: Sequence[ItemReview], gate: IntegrityGate) -> List[str]:
    out: List[str] = []
    if status == "rejected":
        out.append("输出被驳回，需补充证据后重新生成与复核")
    elif status == "needs_revision":
        out.append("按 Critic 质疑逐条修订，无法证实的表述应降级或移除")
    elif status == "escalate_to_human":
        out.append("移交人工复核：由审计人员逐条确认引用与证据后再使用")
    if gate.mode4_surface_check == "FAIL":
        out.append("输出缺少局限性说明，须补充范围限制与准确性限制")
    if gate.mode5_gap_as_innovation == "FAIL":
        out.append("问卷覆盖率过低却得出‘有效’结论：未覆盖不等于无问题，须补足检查项或下调结论")
    if gate.mode6_fictional_procedure == "FAIL":
        out.append("抽样/穿行底稿仍为占位符，须完成测试程序后再下结论")
    if gate.mode7_perspective_lock == "FAIL":
        out.append("证据仅有被检查方自述（问卷），须补充文档/访谈/系统记录等独立佐证")
    if any(r.proposed_cause == "citation_unverified" for r in reviews):
        out.append("核对全部制度引用，须能回溯到制度库原文")
    if any(r.proposed_cause == "evidence_insufficient" for r in reviews):
        out.append("补齐缺陷定级所依据的证据编号")
    return out[:20]
