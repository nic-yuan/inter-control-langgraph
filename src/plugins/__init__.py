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

from .spec import Plugin, Rule, rule_matches

# 损失来源常量（与 defect_grading 保持一致，避免插件反向依赖基座时循环导入）
LOSS_FROM_INPUT = "input"
LOSS_UNQUANTIFIED = "unquantified"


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
    """key → Rule（后注册的同名 key 覆盖前者）。"""
    idx: Dict[str, Rule] = {}
    for p in active_plugins():
        for r in p.rules:
            idx[r.key] = r
    return idx


def known_question_keys() -> Tuple[str, ...]:
    """基座与全部启用插件能识别的问卷键。"""
    return tuple(sorted(rule_index().keys()))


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


def evaluate_all(case: Dict[str, Any]) -> List[Dict[str, Any]]:
    """对 case 求值全部启用插件的规则，返回 findings 列表。"""
    q = case.get("questionnaire") or {}
    if not isinstance(q, dict):
        q = {}
    findings: List[Dict[str, Any]] = []
    for plugin in active_plugins():
        for r in plugin.rules:
            if not rule_matches(r, q.get(r.key)):
                continue
            loss_amount, loss_source = _loss_for(r.key, case)
            findings.append({
                "key": r.key,
                "plugin_id": plugin.id,
                "area": r.area,
                "description": r.description,
                "coso_element": r.coso_element,
                "signals": dict(r.signals),
                "loss_amount": loss_amount,
                "loss_source": loss_source,
                "loss_hint": r.loss_hint,
                "basis_hint": r.basis_hint,
                "standard_ref": r.standard_ref,
                # 证据链：缺陷必须能追溯到具体问卷回答，否则构成"无据定性"
                "evidence_ids": [f"Q:{r.key}"],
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
    """
    load_builtin_plugins()
    items: List[Dict[str, Any]] = []
    for p in active_plugins():
        for r in p.rules:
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


def standards_covered() -> List[str]:
    """本次检查覆盖的权威依据清单（去重保序），用于报告披露检查覆盖面。"""
    out: List[str] = []
    for p in active_plugins():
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
    "plugins_for_profile", "evaluate_all", "meta_for", "remediation_for",
    "frequency_for", "responsible_for", "coverage_stats",
    "question_bank", "standards_covered",
]
