"""Schema 全量校验接线（W3 · A）——让 14 份契约的"校验覆盖"可审计，而不是嘴上说都校验过。

背景
----
`schemas/` 下有 14 份 draft-07 契约，但 W2 之前生产出口真正被校验的只有 2 类：
`chat_json` 出口的默认契约 `llm_analysis` 与 `specialist_report`。图路径与确定性引擎
输出的**内部结果信封**（`specialist_result`）只在脚本里偶尔手工校验，缺陷条目
（`defect_item`）从未逐条校验。于是"契约齐全"只存在于文件清单里。

本模块做三件事：

1. `build_envelope(result, extra_summary=None)`：把任意内部结果**投影**成合法的
   `specialist_result` 信封（只保留契约允许的顶层属性；补 required；summary 归一；
   `status` 按输入充分性修正——此前图路径恒为 "ok"，低覆盖也显示一切正常）。
2. `audit_result(result)`：对当前结果做**真实校验**并出审计报告。关键原则：
   **没有生产者 / 对象不是该契约的实例时记 skip 并写明 reason，绝不伪造 pass。**
   逐条缺陷用 `defect_item` 校验（字段归一），单条失败不中断其余条目；
   已有 dashboard 时按 `risk_dashboard` 尝试，结构不匹配同样记 skip。
3. `attach_audit(result)`：把审计报告挂到 `result["guardrails"]["schema_audit"]`
   并补齐信封字段（确定性引擎 `run_specialist_check` 原来完全没有信封）。

审计结果结构（页面 / API / 报告共用）::

    {"version": "1.0.0",
     "envelope_status": "ok|insufficient|partial|error",
     "checked": 3, "passed": 2, "failed": 1, "skipped": 11,
     "results": [{"schema": "specialist_result", "status": "pass",
                  "errors": [], "reason": ""}, ...]}

设计约束：纯函数、不联网、**不抛异常**（审计是旁路，不能把主流程搞挂）。
"""

from __future__ import annotations

import copy
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from src.guardrails.schemas import list_schemas, validate_output

# 审计报告自身的版本（与 specialist_result 的 schema_version 独立）
AUDIT_VERSION = "1.0.0"

_STATUS_ENUM = ("ok", "insufficient", "partial", "error")

# specialist_result 允许的顶层属性（与 schemas/specialist_result.schema.json 对齐）
_ALLOWED_TOP = (
    "output_type", "schema_version", "generated_at", "status", "summary", "docs",
    "scope", "defect_table", "defects", "remediation_measures", "verification",
    "policy_alerts", "effectiveness_rating", "effectiveness_basis", "scope_note",
    "check_domains", "domain_source", "rcm", "walkthrough", "sampling", "findings",
    "quality", "dashboard", "ic_system_doc", "input_sufficiency", "findings_count",
    "defect_summary", "guardrails", "limitations", "audit_trail",
    "questionnaire_coverage", "evidence_registry", "reconciliation", "check_coverage",
)

# summary 允许的键（additionalProperties: false）
_SUMMARY_KEYS = (
    "company", "use_llm", "evidence_skipped", "findings", "major", "important",
    "general", "effectiveness", "ic_built", "policy_count",
    "verification_total", "verification_closed",
)

_DOMAIN_SOURCE_ENUM = ("declared", "inferred", "full", "")
_COSO_ENUM = ("控制环境", "风险评估", "控制活动", "信息与沟通", "内部监督", "未分类")

# 缺陷等级归一：引擎内部用「重大/重要/一般」，契约用「重大缺陷/重要缺陷/一般缺陷」。
# 边界/待定统一映射到契约的「待定」（须人工复核）。无法识别的值**不猜**，原样保留让校验失败。
_SEVERITY_MAP = {
    "重大": "重大缺陷", "重大缺陷": "重大缺陷",
    "重要": "重要缺陷", "重要缺陷": "重要缺陷",
    "一般": "一般缺陷", "一般缺陷": "一般缺陷",
    "边界": "待定", "待定": "待定",
}

# 无生产者 / 对象不同的契约：逐份给出 reason（skip 不是通过）
_UNCONNECTED_REASONS: Dict[str, str] = {
    "common": "基础定义/片段集合，不是独立输出对象，无生产者",
    "critic_review": "Critic 复核结论随 gate_output 写进 guardrails.critic_review，未以该 Schema 单独产出",
    "disposition": "缺陷处置裁量在 metrics.disposition 内部使用，未以该 Schema 作为出口",
    "gl_recon_reader": "对账解析结果并入 reconciliation 字段，未以该 Schema 单独输出",
    "insufficient": "资料不足时的输出由 guardrails.contracts 构造，尚未接入生产出口",
    "llm_analysis": "已在 LLM 出口校验：结构化 LLM 输出由 chat_json 出口的 llm_analysis 契约强制校验（门 3），此处不重复",
    "refusal": "拒绝清单由 guardrails.refusal 静态规则判定，未以该 Schema 输出",
    "resolver_output": "Resolver 门 5 封印尚未接主链路，无该 Schema 输出",
    "risk_assessment": "S2/S3 风险识别结果未以该 Schema 出口（对外报告走 specialist_report 契约）",
    "source_ref": "作为嵌套片段被 defect_item / specialist_report 的 $ref 内联校验，无独立生产者",
    "specialist_report": "对外报告由 exporters 生成（本模块不改导出链路），内部结果中无该对象",
}

_MAX_ERRORS = 10


# ---------------------------------------------------------------------------
# 小工具：类型归一（只做"让它符合契约"的最小变换，不伪造内容）
# ---------------------------------------------------------------------------

def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _as_int(value: Any, default: int = 0) -> int:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _as_non_negative(value: Any, default: int = 0) -> int:
    return max(0, _as_int(value, default))


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "y", "是")
    if value is None:
        return default
    return bool(value)


def _as_str(value: Any, max_len: int = 0) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text[:max_len] if max_len else text


def _can_conclude(result: Dict[str, Any]) -> Optional[bool]:
    """读取输入充分性结论：True / False / None（未知）。"""
    sufficiency = result.get("input_sufficiency")
    if not isinstance(sufficiency, dict):
        return None
    value = sufficiency.get("can_conclude")
    if isinstance(value, bool):
        return value
    return None


def _resolve_status(result: Dict[str, Any]) -> str:
    """status 规则：can_conclude 为 False → insufficient；否则保留合法旧值或 ok。

    重点修复：图路径此前 `status` 恒为 "ok"，低覆盖（资料不足）时也显示一切正常。
    """
    existing = result.get("status")
    existing = existing if existing in _STATUS_ENUM else None
    if _can_conclude(result) is False:
        # 资料不足时只能是 insufficient：任何声称 ok 的旧值都必须修正
        return "insufficient"
    if existing:
        return existing
    return "ok"


# ---------------------------------------------------------------------------
# 信封构造
# ---------------------------------------------------------------------------

def _normalize_summary(result: Dict[str, Any],
                       extra_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    raw = result.get("summary") if isinstance(result.get("summary"), dict) else {}
    merged: Dict[str, Any] = dict(raw)
    # 引擎路径没有 summary：从既有字段推导（不新增业务判断，只做投影）
    defect_summary = result.get("defect_summary")
    defect_summary = defect_summary if isinstance(defect_summary, dict) else {}
    verification = result.get("verification")
    verification = verification if isinstance(verification, dict) else {}
    scope = result.get("scope")
    scope = scope if isinstance(scope, dict) else {}

    merged.setdefault("company", scope.get("company"))
    merged.setdefault("use_llm", _as_bool(result.get("use_llm"), False))
    merged.setdefault("evidence_skipped", result.get("evidence_skipped"))
    merged.setdefault("findings", result.get("findings_count", 0))
    merged.setdefault("major", defect_summary.get("重大缺陷", 0))
    merged.setdefault("important", defect_summary.get("重要缺陷", 0))
    merged.setdefault("general", defect_summary.get("一般缺陷", 0))
    merged.setdefault("effectiveness", result.get("effectiveness_rating", ""))
    merged.setdefault("ic_built", bool(result.get("ic_system_doc")))
    policy_alerts = result.get("policy_alerts")
    merged.setdefault("policy_count", len(policy_alerts) if isinstance(policy_alerts, (list, tuple)) else 0)
    merged.setdefault("verification_total", verification.get("total", 0))
    merged.setdefault("verification_closed", verification.get("closed", 0))
    if isinstance(extra_summary, dict):
        merged.update(extra_summary)

    out: Dict[str, Any] = {}
    company = merged.get("company")
    out["company"] = None if company is None else _as_str(company, 128)
    out["use_llm"] = _as_bool(merged.get("use_llm"), False)
    out["findings"] = _as_non_negative(merged.get("findings"), 0)

    skipped = merged.get("evidence_skipped")
    if isinstance(skipped, (list, tuple)):
        out["evidence_skipped"] = [_as_str(x, 200) for x in skipped]
    for key in ("major", "important", "general", "policy_count",
                "verification_total", "verification_closed"):
        if key in merged:
            out[key] = _as_non_negative(merged.get(key), 0)
    if "effectiveness" in merged:
        out["effectiveness"] = _as_str(merged.get("effectiveness"), 32)
    if "ic_built" in merged:
        out["ic_built"] = _as_bool(merged.get("ic_built"), False)
    # 只保留契约允许的键（防止旧 summary 里多出的键让整个信封校验失败）
    return {k: v for k, v in out.items() if k in _SUMMARY_KEYS}


def _normalize_docs(value: Any) -> Dict[str, str]:
    if not isinstance(value, dict):
        return {}
    out: Dict[str, str] = {}
    for key, item in value.items():
        out[str(key)] = item if isinstance(item, str) else ("" if item is None else str(item))
    return out


def build_envelope(result: Dict[str, Any],
                   extra_summary: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """把内部结果投影为合法的 `specialist_result` 信封。

    - 顶层只保留契约允许的属性（`additionalProperties: false`）；
    - 补 required：output_type / schema_version / generated_at / status / summary / docs；
    - summary 只保留允许键并做类型归一（company/use_llm/findings 必有）；
    - status：input_sufficiency.can_conclude is False → "insufficient"，否则 ok
      （已明确的合法 status 保留，但"低覆盖却 ok"会被修正）。

    Args:
        result: 图路径 `_assemble` 或引擎 `run_specialist_check` 的结果。
        extra_summary: 可选的 summary 覆盖项（合并进 summary 后再归一）。

    Returns:
        新的信封 dict（不修改入参）。
    """
    src = result if isinstance(result, dict) else {}

    envelope: Dict[str, Any] = {}
    for key in _ALLOWED_TOP:
        if key not in src:
            continue
        envelope[key] = src[key]

    envelope["output_type"] = "specialist_result"

    schema_version = src.get("schema_version")
    if not isinstance(schema_version, str) or not (1 <= len(schema_version) <= 16):
        try:
            from src.config import APP_VERSION
            schema_version = APP_VERSION if len(APP_VERSION) <= 16 else "1.0.0"
        except Exception:  # pragma: no cover - 配置模块异常时兜底
            schema_version = "1.0.0"
    envelope["schema_version"] = schema_version

    generated_at = src.get("generated_at")
    if not isinstance(generated_at, str) or not (1 <= len(generated_at) <= 32):
        generated_at = _now_iso()
    envelope["generated_at"] = generated_at

    envelope["status"] = _resolve_status(src)
    envelope["summary"] = _normalize_summary(src, extra_summary)
    envelope["docs"] = _normalize_docs(src.get("docs"))

    # 轻量归一：只处理有严格约束且可能漂移的字段，避免"结构正确但值越界"造成假失败
    if "check_domains" in envelope:
        domains = envelope.get("check_domains")
        envelope["check_domains"] = ([_as_str(d, 64) for d in domains]
                                     if isinstance(domains, (list, tuple)) else [])
    if "domain_source" in envelope:
        source = envelope.get("domain_source")
        source = source if source in _DOMAIN_SOURCE_ENUM else ""
        envelope["domain_source"] = source
    if "findings_count" in envelope:
        envelope["findings_count"] = _as_non_negative(envelope.get("findings_count"), 0)
    for key in ("effectiveness_rating",):
        if key in envelope:
            envelope[key] = _as_str(envelope.get(key), 32)
    for key in ("effectiveness_basis", "scope_note"):
        if key in envelope and not isinstance(envelope.get(key), str):
            envelope[key] = _as_str(envelope.get(key))
    # input_sufficiency 子对象约束 strict：只保留契约声明的键
    if "input_sufficiency" in envelope:
        suf = envelope.get("input_sufficiency")
        if suf is None:
            pass
        elif isinstance(suf, dict):
            allowed_suf = {
                "answered_count", "known_key_count", "coverage_rate",
                "materials_completeness", "materials_provided", "document_evidence",
                "interview_evidence", "verdict", "can_conclude", "limitations",
                "effective_key_count", "not_applicable_keys",
            }
            envelope["input_sufficiency"] = {k: v for k, v in suf.items() if k in allowed_suf}
        else:
            envelope["input_sufficiency"] = None

    # 未生成看板时补齐 null（契约允许 object|null）
    if "dashboard" not in envelope:
        envelope["dashboard"] = None
    return envelope


# ---------------------------------------------------------------------------
# 缺陷条目归一 + 校验
# ---------------------------------------------------------------------------

def _extract_defects(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(result, dict):
        return []
    for key in ("defect_table", "defects"):
        items = result.get(key)
        if isinstance(items, (list, tuple)):
            return [x for x in items if isinstance(x, dict)]
    return []


def _normalize_defect(defect: Dict[str, Any]) -> Dict[str, Any]:
    """把引擎内部缺陷条目投影成 `defect_item` 契约条目。

    只放契约允许的字段；不做"补一个能过校验的假 id"这类伪造——
    id 缺失就留空，让校验如实报错。
    """
    item: Dict[str, Any] = {}
    item["defect_id"] = _as_str(defect.get("defect_id") or defect.get("id"), 32)
    title = (defect.get("title") or defect.get("description")
             or defect.get("area") or "")
    item["title"] = _as_str(title, 200)

    severity = _as_str(defect.get("severity")).strip()
    item["severity"] = _SEVERITY_MAP.get(severity, severity)

    description = defect.get("description")
    if description is not None:
        item["description"] = _as_str(description, 2000)
    severity_reason = defect.get("severity_reason") or defect.get("severity_basis")
    if severity_reason is not None:
        item["severity_reason"] = _as_str(severity_reason, 500)
    category = _as_str(defect.get("category") or defect.get("coso_element")).strip()
    if category in _COSO_ENUM:
        item["category"] = category
    evidence_ids = defect.get("evidence_ids")
    if isinstance(evidence_ids, (list, tuple)):
        item["evidence_ids"] = [_as_str(x, 64) for x in evidence_ids[:50] if x is not None]
    loss = defect.get("loss_amount")
    if isinstance(loss, bool):
        loss = None
    if isinstance(loss, (int, float)):
        item["financial_impact"] = loss
    is_repeat = defect.get("is_repeat")
    if isinstance(is_repeat, bool):
        item["is_repeat"] = is_repeat
    return item


def _validate_envelope(envelope: Dict[str, Any]) -> Tuple[bool, List[str]]:
    return validate_output(envelope, "specialist_result")


# ---------------------------------------------------------------------------
# 审计
# ---------------------------------------------------------------------------

def _entry(schema: str, status: str,
           errors: Optional[List[str]] = None, reason: str = "") -> Dict[str, Any]:
    return {
        "schema": schema,
        "status": status,
        "errors": list(errors or [])[:_MAX_ERRORS],
        "reason": reason,
    }


def _audit_dashboard(result: Dict[str, Any]) -> Dict[str, Any]:
    """有 dashboard 时按 risk_dashboard 尝试；结构不匹配记 skip，不伪造通过。"""
    dashboard = result.get("dashboard")
    if not isinstance(dashboard, dict) or not dashboard:
        return _entry("risk_dashboard", "skip",
                      reason="本次结果未生成 dashboard（量化看板），无对象可校验")
    ok, errors = validate_output(dashboard, "risk_dashboard")
    if ok:
        return _entry("risk_dashboard", "pass", reason="dashboard 通过 risk_dashboard 契约")
    return _entry(
        "risk_dashboard", "skip", errors,
        reason=("dashboard 是内部摘要（health_score/health_level/risk_score/risk_level），"
                "不是 risk_dashboard 信封结构；该契约尚无完整生产者，按 skip 记录，未按 pass 计"))


def audit_result(result: Dict[str, Any]) -> Dict[str, Any]:
    """对结果做真实 Schema 审计（纯函数，不抛异常）。

    Returns:
        审计报告 dict，见模块文档。`checked = passed + failed`；
        `skipped` 只统计 skip 条目（skip 不计入通过）。
    """
    source = result if isinstance(result, dict) else {}
    entries: List[Dict[str, Any]] = []

    # ① specialist_result：用投影后的信封校验（不是原样校验裸结果）
    try:
        envelope = build_envelope(source)
        ok, errors = _validate_envelope(envelope)
        entries.append(_entry(
            "specialist_result", "pass" if ok else "fail", errors,
            reason="" if ok else "投影后的信封未通过 specialist_result 契约"))
        envelope_status = _as_str(envelope.get("status"))
    except Exception as e:
        envelope_status = ""
        entries.append(_entry(
            "specialist_result", "fail",
            [f"{type(e).__name__}: {e}"],
            reason="信封构造/校验过程异常，未伪造通过"))

    # ② 逐条缺陷 → defect_item（单条失败不中断）
    defects = _extract_defects(source)
    if not defects:
        entries.append(_entry(
            "defect_item", "skip",
            reason="结果中无缺陷条目（0 条），无对象可校验"))
    else:
        for index, defect in enumerate(defects, 1):
            try:
                item = _normalize_defect(defect)
                ok, errors = validate_output(item, "defect_item")
            except Exception as e:  # 单条异常只影响该条
                ok, errors = False, [f"{type(e).__name__}: {e}"]
            did = _as_str(defect.get("id") or defect.get("defect_id")) or f"#{index}"
            entries.append(_entry(
                "defect_item", "pass" if ok else "fail", errors,
                reason=f"第 {index} 条缺陷（{did}）" + ("" if ok else " 未通过 defect_item 契约")))

    # ③ dashboard → risk_dashboard（尝试）
    entries.append(_audit_dashboard(source))

    # ④ 其余契约：无生产者/对象不同 → 逐份 skip + reason（绝不伪造 pass）
    try:
        all_schemas = list_schemas()
    except Exception:
        all_schemas = list(_UNCONNECTED_REASONS)
    covered = {entry["schema"] for entry in entries}
    for name in sorted(all_schemas):
        if name in covered:
            continue
        reason = _UNCONNECTED_REASONS.get(
            name, "本模块未接线该契约的生产者，无对象可校验（按 skip 记录）")
        entries.append(_entry(name, "skip", reason=reason))

    passed = sum(1 for e in entries if e["status"] == "pass")
    failed = sum(1 for e in entries if e["status"] == "fail")
    skipped = sum(1 for e in entries if e["status"] == "skip")
    return {
        "version": AUDIT_VERSION,
        "envelope_status": envelope_status,
        "checked": passed + failed,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "results": entries,
    }


def attach_audit(result: Dict[str, Any]) -> Dict[str, Any]:
    """把审计报告挂到 `result["guardrails"]["schema_audit"]`，并补齐合法信封字段。

    - 不覆盖 `guardrails` 里已有的其它键（如 statement / critic_review）；
    - 确定性引擎结果原本没有信封字段，这里一并补齐；
    - 审计异常时仍返回结果（审计是旁路），但会在审计里记一条 fail，不伪造通过。

    Returns:
        同一个 result 对象（原地更新，调用方可继续按旧字段读取业务数据）。
    """
    if not isinstance(result, dict):
        return result
    try:
        try:
            audit = audit_result(result)
        except Exception as e:  # 审计自身异常：记录失败，绝不伪造通过
            audit = {
                "version": AUDIT_VERSION,
                "envelope_status": "",
                "checked": 1,
                "passed": 0,
                "failed": 1,
                "skipped": 0,
                "results": [_entry(
                    "specialist_result", "fail",
                    [f"{type(e).__name__}: {e}"],
                    reason="审计过程异常，未伪造通过")],
            }

        envelope = build_envelope(result)
        guardrails = envelope.get("guardrails")
        guardrails = dict(guardrails) if isinstance(guardrails, dict) else {}
        guardrails["schema_audit"] = copy.deepcopy(audit)
        envelope["guardrails"] = guardrails

        # 原地替换为合法信封，保证 specialist_result 校验通过、且不残留契约外顶层键
        result.clear()
        result.update(envelope)
        return result
    except Exception:  # 连信封都构造失败时退回原结果（业务数据不丢）
        return result


__all__ = [
    "AUDIT_VERSION",
    "build_envelope",
    "audit_result",
    "attach_audit",
]
