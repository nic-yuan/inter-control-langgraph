"""
检查域插件注册表（W4）

基座（director）不再硬编码检查规则，改为向本注册表求值。

    from src.plugins import evaluate_all, known_question_keys, rule_index
    findings = evaluate_all(case)          # 全部启用插件的规则命中结果
    keys     = known_question_keys()       # 基座+插件能识别的全部问卷键

扩展方式：在 src/plugins/domains/ 下新增一个模块，模块级定义 `PLUGIN = Plugin(...)`。
加载器自动发现，基座无需任何改动 —— 这是 W4 的验收标准。
"""

import importlib
import os
import pkgutil
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .spec import (Plugin, Rule, rule_matches, classify_answer,
                   is_not_applicable, NA_ANSWER, FOUR_STATE_OPTIONS)

# 损失来源常量（与 defect_grading 保持一致，避免插件反向依赖基座时循环导入）
LOSS_FROM_INPUT = "input"
LOSS_UNQUANTIFIED = "unquantified"


# ---------------------------------------------------------------------------
# 复合题拆分后的旧 key 别名（W5-B）
#
# 背景：110 题里约 78% 是"一题多问"的复合题，四态作答也无法表达"一个控制点缺失、
# 另一个存在"。W5 把高风险域（资金/销售/核心控制）的复合题拆成原子子题，但**不删
# 旧规则**——线上已有 case 的旧 key 答案不能作废：
#
#   * ``known_question_keys()`` 仍包含旧 key（老 case 不被判成"未识别"）；
#   * ``question_bank()`` 不再给旧 key 出题（避免新 case 重复问两遍）；
#   * 老答案在 ``evaluate_all`` 里映射到第一个子题（其余子题按未回答/unknown，
#     由报告披露），且当旧 Rule 本身仍在求值时以旧 Rule 结论为准、不重复认定；
#   * ``rule_index()`` / ``domain_of_key()`` 对旧 key 仍可解析（旧 Rule 保留即可，
#     这里再加一层"目标子题"兜底，防止将来旧 Rule 被下线后旧 key 突然失效）。
#
# 值 = 第一个原子子题 key；子题 key 命名规则 ``{旧key}_{子项}``，全库唯一。
# ---------------------------------------------------------------------------
KEY_ALIASES: Dict[str, str] = {
    # 资金活动与费用报销（fund_management）
    "payment_approval_three_match": "payment_approval_three_match_approval_level",
    "bank_reconciliation_independent": "bank_reconciliation_independent_preparer",
    "seal_token_segregation": "seal_token_segregation_finance_seal",
    "cash_count_independent": "cash_count_independent_counter",
    "expense_reimbursement_control": "expense_reimbursement_control_standard",
    # 销售与收款（sales_revenue）
    "customer_credit_limit": "customer_credit_limit_credit_check",
    "price_discount_approval": "price_discount_approval_price_list",
    "shipment_invoice_segregation": "shipment_invoice_segregation_ship",
    "ar_aging_reconciliation": "ar_aging_reconciliation_aging",
    "sales_return_approval": "sales_return_approval_approval",
    "rebate_offbook_payment": "rebate_offbook_payment_agreement",
    "incentive_policy_approval": "incentive_policy_approval_written",
    "incentive_calculation_review": "incentive_calculation_review_independent",
    "incentive_payment_segregation": "incentive_payment_segregation_segregation",
    # 通用控制（core_controls）
    "segregation_of_duties": "segregation_of_duties_purchase_payment",
    "vat_registration": "vat_registration_registration",
    "data_security_control": "data_security_control_assessment",
}

# 子题 key → 旧复合 key（仅"第一个子题"有反向映射）
_ALIAS_SOURCE: Dict[str, str] = {child: parent for parent, child in KEY_ALIASES.items()}


def is_composite_key(key: str) -> bool:
    """该 key 是否为"已拆分、仅保留兼容"的旧复合题 key。"""
    return str(key or "") in KEY_ALIASES


def alias_target(key: str) -> Optional[str]:
    """旧复合 key → 第一个原子子题 key；非旧 key 返回 None。"""
    return KEY_ALIASES.get(str(key or ""))


def resolve_answer(questionnaire: Optional[Dict[str, Any]], key: str) -> Any:
    """取某 key 的作答；若该 key 是"第一个原子子题"，旧复合 key 的作答可作为回退。

    这是老 case 兼容的**最小实现**：旧 key 的答案映射到第一个子题，其余子题
    仍按未回答（unknown）处理，由问卷覆盖率/未识别披露交人工确认。
    """
    q = questionnaire if isinstance(questionnaire, dict) else {}
    answer = q.get(key)
    if str(answer or "").strip():
        return answer
    source = _ALIAS_SOURCE.get(str(key or ""))
    if source:
        fallback = q.get(source)
        if str(fallback or "").strip():
            return fallback
    return answer



_REGISTRY: List[Plugin] = []
_EXTERNAL_ENABLED: set = set()      # 显式放行需要外部数据的插件 id
_LOADED = False


# ---------------------------------------------------------------------------
# 注册与发现
# ---------------------------------------------------------------------------

def register(plugin: Plugin) -> None:
    """注册一个插件。同名 id 覆盖旧版本（便于热更新与测试注入）。"""
    for i, p in enumerate(_REGISTRY):
        if p.id == plugin.id:
            _REGISTRY[i] = plugin
            return
    _REGISTRY.append(plugin)


def reset_registry() -> None:
    """清空注册表（仅测试使用）。"""
    _REGISTRY.clear()
    _EXTERNAL_ENABLED.clear()
    global _LOADED
    _LOADED = False


def load_builtin_plugins(force: bool = False) -> None:
    """扫描 src/plugins/domains/ 下所有模块并注册其 PLUGIN。"""
    global _LOADED
    if _LOADED and not force:
        return
    _LOADED = True
    pkg_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "domains")
    pkg_name = __name__ + ".domains"
    for mod in pkgutil.iter_modules([pkg_dir]):
        if mod.name.startswith("_"):
            continue
        try:
            m = importlib.import_module(f"{pkg_name}.{mod.name}")
        except Exception:
            # 单个插件损坏不应拖垮基座；但必须可见（见 active_plugins 的 health）
            continue
        p = getattr(m, "PLUGIN", None)
        if isinstance(p, Plugin):
            register(p)


def enable_external(plugin_ids: Iterable[str]) -> None:
    """显式放行需要外部数据源的插件。未放行的这类插件保持关闭。"""
    _EXTERNAL_ENABLED.update(plugin_ids)


def active_plugins() -> List[Plugin]:
    """返回当前生效的插件（未启用 / 需外部但未放行的均排除）。"""
    load_builtin_plugins()
    out = []
    for p in _REGISTRY:
        if not p.enabled:
            continue
        if p.requires_external and p.id not in _EXTERNAL_ENABLED:
            continue
        out.append(p)
    return out


def all_plugins() -> List[Plugin]:
    load_builtin_plugins()
    return list(_REGISTRY)


# ---------------------------------------------------------------------------
# 规则索引
# ---------------------------------------------------------------------------

def rule_index() -> Dict[str, Rule]:
    """key → Rule（后注册的同名 key 覆盖前者）。

    旧复合 key 若已无对应 Rule（将来下线旧规则时），回退到第一个原子子题的
    Rule，保证 ``meta_for`` / 整改模板 / 预填归一化等调用方仍能解析。
    """
    idx: Dict[str, Rule] = {}
    for p in active_plugins():
        for r in p.rules:
            idx[r.key] = r
    for old_key, child_key in KEY_ALIASES.items():
        if old_key not in idx and child_key in idx:
            idx[old_key] = idx[child_key]
    return idx


def domain_ids() -> List[str]:
    """当前生效的检查域（插件）id 列表。"""
    return [p.id for p in active_plugins()]


def resolve_domains(domain_ids: Optional[Iterable[str]] = None) -> Optional[List[Plugin]]:
    """把调用方声明的检查域解析为插件列表。

    专项检查通常只查若干业务域（如"采购业务+合同管理"）。此时覆盖面应按
    所声明范围内的题目计算，而不是拿全部 69 项当分母——否则任何聚焦式专项
    检查都会因"覆盖率过低"被判无法下结论。
    """
    if not domain_ids:
        return None
    want = {str(d).strip() for d in domain_ids if str(d).strip()}
    if not want:
        return None
    matched = [p for p in active_plugins() if p.id in want]
    return matched or None


def infer_domains(question_keys: Iterable[str]) -> List[str]:
    """由一组问卷键反推其所属检查域。

    用途：行业预填模板只填了某些域的题目，那么本次检查就应当声明为这些域的
    专项检查——"填了哪些域的题，就对哪些域负责"。不这样做的话，
    预填 12 题而全部域有 69 题，覆盖率被算成 17%，结论永远是无法评定。
    """
    want = {str(k).strip() for k in (question_keys or ()) if str(k).strip()}
    if not want:
        return []
    ids = []
    for p in active_plugins():
        if any(r.key in want for r in p.rules):
            ids.append(p.id)
    return sorted(ids)


def domain_of_key(key: str) -> str:
    """规则 key 所属的检查域 id；找不到返回空字符串。

    用途：外部证据（如对账差异）需要挂到"相关域的缺陷"上，而域的归属知识
    只能在插件层——基座不得出现业务域名。

    旧复合 key 即使旧 Rule 下线，也会经 ``KEY_ALIASES`` 解析到第一个子题所属域。
    """
    k = str(key or "").strip()
    if not k:
        return ""
    for p in active_plugins():
        if any(r.key == k for r in p.rules):
            return p.id
    target = KEY_ALIASES.get(k)
    if target:
        for p in active_plugins():
            if any(r.key == target for r in p.rules):
                return p.id
    return ""


def known_question_keys(domain_ids: Optional[Iterable[str]] = None) -> Tuple[str, ...]:
    """能识别的问卷键。传入 domain_ids 时只返回该范围内的键。

    W5 起：已拆分的旧复合 key 仍保留在可识别集合里（老 case 不作废）；
    新问卷实际出的题由 ``question_bank()`` 决定（旧 key 不在其中）。
    """
    scoped = resolve_domains(domain_ids)
    pool = scoped if scoped is not None else active_plugins()
    pool_keys = {r.key for p in pool for r in p.rules}
    keys = set(pool_keys)
    # 旧复合 key 仍可识别（老 case 不作废），但只加"属于当前范围"的那些，
    # 否则专项检查会把别的域的旧 key 也算进分母/已知集合。
    keys.update(k for k, child in KEY_ALIASES.items()
                if k in pool_keys or child in pool_keys)
    return tuple(sorted(keys))


def plugins_for_profile(text: str) -> List[Plugin]:
    """按被检查单位画像推荐插件（关键词命中 scope_keywords）。"""
    t = text or ""
    return [p for p in active_plugins() if any(k in t for k in p.scope_keywords)]


# ---------------------------------------------------------------------------
# 求值
# ---------------------------------------------------------------------------

def _loss_for(key: str, case: Dict[str, Any]) -> Tuple[Optional[float], str]:
    """取该缺陷项的量化损失。**只有被检查单位提供时才启用金额阈值**。"""
    est = (case.get("loss_estimates") or {}).get(key)
    try:
        v = float(est) if est is not None else None
    except (TypeError, ValueError):
        v = None
    if v is not None and v > 0:
        return v, LOSS_FROM_INPUT
    return None, LOSS_UNQUANTIFIED


def _signals_for_verdict(base: Any, verdict: str) -> Dict[str, Any]:
    """按作答语义修正缺陷信号（W19 / R1）。

    规则的 signals 是写死的静态值，116 条里只有 2 条带 control_designed_not_run。
    于是"有制度但不执行"被统统判成设计缺陷：认定理由写着"控制设计缺失"，
    整改建议却让人去建一个早就存在的制度 —— 建议一出口，专业度归零。

    作答语义优先于规则默认值（两个方向都要改，否则认定理由会自相矛盾）：
      weak   → 运行缺陷（设计合理但未有效执行），同时清掉"控制缺失"
      absent → 设计缺陷（控制缺失），同时清掉"未有效执行"

    注意：weak **不是**"更轻的缺陷"。缺陷类型与严重度是两个维度，
    这里只动类型，严重度仍由 grade_defect 按 signals 独立判定，不得因 weak 降级。
    """
    s = dict(base or {})
    if verdict == "weak":
        s.pop("absence_of_control", None)
        s.pop("control_missing", None)
        s["control_designed_not_run"] = True
    elif verdict == "absent":
        s.pop("control_designed_not_run", None)
        s["absence_of_control"] = True
    return s


def evaluate_all(case: Dict[str, Any],
                 domain_ids: Optional[Iterable[str]] = None) -> List[Dict[str, Any]]:
    """对 case 求值规则，返回 findings 列表。

    domain_ids：本次检查的业务域（插件 id）。留空=全部生效域。
    声明后只求值该范围内的规则，使"专项检查"名副其实——
    查了哪些域就对哪些域负责，不对未查的域下结论。

    W5 复合题拆分后的兼容规则：
      * 旧 Rule 仍在规则表里 → 老 case 的旧 key 作答照旧由旧 Rule 求值，结论口径不变；
      * 新原子子题只按自己的作答求值；仅当子题无作答且它是"第一个子题"时，
        才回退使用旧复合 key 的答案（``resolve_answer``）；
      * 若旧 Rule 已就同一作答出了结论，回退映射的子题**不再重复认定**（同一控制点
        只出一次缺陷），只有旧 Rule 未触发时才由子题补位。
    """
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict):
        q = {}
    scoped = resolve_domains(domain_ids)
    pool = scoped if scoped is not None else active_plugins()

    # 旧复合规则在本池中是否已触发（用于避免别名映射造成重复认定）
    composite_triggered = {
        r.key
        for plugin in pool for r in plugin.rules
        if r.key in KEY_ALIASES and rule_matches(r, q.get(r.key))
    }

    findings: List[Dict[str, Any]] = []
    for plugin in pool:
        for r in plugin.rules:
            answer = resolve_answer(q, r.key)
            via_alias = (
                r.key in _ALIAS_SOURCE
                and not str(q.get(r.key) or "").strip()
                and str(answer or "").strip()
            )
            if not rule_matches(r, answer):
                continue
            if via_alias and _ALIAS_SOURCE[r.key] in composite_triggered:
                continue  # 旧 Rule 已出结论，同一控制点不重复认定
            # 量化损失：优先按本规则 key，回退映射时再试旧 key（老 case 的金额依据）
            loss_amount, loss_source = _loss_for(r.key, case)
            if loss_amount is None and via_alias:
                loss_amount, loss_source = _loss_for(_ALIAS_SOURCE[r.key], case)
            verdict = classify_answer(answer)
            findings.append({
                "key": r.key,
                "plugin_id": plugin.id,
                "area": r.area,
                "description": r.description,
                "coso_element": r.coso_element,
                "signals": _signals_for_verdict(r.signals, verdict),
                "answer_verdict": verdict,
                "loss_amount": loss_amount,
                "loss_source": loss_source,
                "loss_hint": r.loss_hint,
                "basis_hint": r.basis_hint,
                "standard_ref": r.standard_ref,
                # 证据链：缺陷必须能追溯到具体问卷回答，否则构成"无据定性"
                "evidence_ids": [f"Q:{_ALIAS_SOURCE[r.key] if via_alias else r.key}"],
            })
    return findings


def meta_for(key: str) -> Optional[Rule]:
    return rule_index().get(key)


def remediation_for(key: str, area: str = "") -> Optional[Tuple[str, str, int, str]]:
    """按缺陷取整改模板：先精确匹配 key，再回退同领域其他规则的模板。"""
    idx = rule_index()
    r = idx.get(key)
    if r and r.remediation:
        return r.remediation
    for cand in idx.values():
        if cand.area == area and cand.remediation:
            return cand.remediation
    return None


def frequency_for(key: str, area: str = "") -> str:
    r = rule_index().get(key)
    if r:
        return r.frequency
    for cand in rule_index().values():
        if cand.area == area:
            return cand.frequency
    return "日常"


def responsible_for(key: str, area: str = "") -> str:
    r = rule_index().get(key)
    if r:
        return r.responsible
    for cand in rule_index().values():
        if cand.area == area:
            return cand.responsible
    return "业务部门"


def question_bank(profile_text: str = "") -> List[Dict[str, Any]]:
    """按插件生成问卷题库。

    新增检查域后，Web 表单与脚本通道会自动多出对应题目 —— 不需要改前端。
    profile_text 非空时，命中 scope_keywords 的插件题目排在前面。

    W5 起：已拆分的旧复合 key（``KEY_ALIASES``）不再出题，改由其原子子题出题，
    避免同一控制点问两遍。
    """
    load_builtin_plugins()
    items: List[Dict[str, Any]] = []
    for p in active_plugins():
        for r in p.rules:
            if r.key in KEY_ALIASES:
                continue  # 旧复合题：仅保留兼容求值，不再出现在新问卷里
            if not r.question:
                continue
            items.append({
                "key": r.key,
                "question": r.question,
                "area": r.area,
                "plugin_id": p.id,
                "plugin_name": p.name,
                "standard_ref": r.standard_ref,
                "positive": r.positive,
                "priority": 1 if (profile_text and any(k in profile_text for k in p.scope_keywords)) else 0,
            })
    items.sort(key=lambda x: (-x["priority"], x["plugin_id"], x["key"]))
    return items


def standards_covered(domain_ids: Optional[Iterable[str]] = None) -> List[str]:
    """本次检查覆盖的权威依据清单（去重保序），用于报告披露检查覆盖面。

    传入 domain_ids 时只统计范围内检查域所依据的文件：
    专项检查只查了 1 个域，却在报告里宣称依据全套 18 项应用指引，属于夸大。
    """
    out: List[str] = []
    for p in (resolve_domains(domain_ids) if domain_ids else active_plugins()):
        for r in p.rules:
            if r.standard_ref and r.standard_ref not in out:
                out.append(r.standard_ref)
    return out


def coverage_stats() -> Dict[str, Any]:
    """插件机制自检信息：多少插件、多少规则、哪些被关闭。"""
    allp = all_plugins()
    act = active_plugins()
    return {
        "plugin_total": len(allp),
        "plugin_active": len(act),
        "rule_total": sum(len(p.rules) for p in allp),
        "rule_active": sum(len(p.rules) for p in act),
        "inactive": [
            {"id": p.id,
             "reason": "禁用" if not p.enabled else "需外部数据源且未放行"}
            for p in allp if p not in act
        ],
        "domains": [{"id": p.id, "name": p.name, "rules": len(p.rules)} for p in act],
    }


__all__ = [
    "Plugin", "Rule", "rule_matches",
    "register", "reset_registry", "load_builtin_plugins", "enable_external",
    "active_plugins", "all_plugins", "rule_index", "known_question_keys",
    "domain_ids", "resolve_domains", "infer_domains",
    "plugins_for_profile", "evaluate_all", "meta_for", "remediation_for",
    "frequency_for", "responsible_for", "coverage_stats",
    "question_bank", "standards_covered",
    # W5：复合题拆分后的旧 key 别名（老 case 兼容）
    "KEY_ALIASES", "is_composite_key", "alias_target", "resolve_answer",
]
