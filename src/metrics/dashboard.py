"""内控量化看板（W10）——把 W2 建好的三个量化模块真正用起来。

此前 `risk_scoring`（健全度）、`risk_index`（风险指数）、`disposition`（处置建议）
三个模块已实现但从未被调用，等于写了没用。本模块把它们接到真实检查结果上。

**口径必须公开**：量化分只有公式透明、覆盖不足就不出分，才不构成"用数字包装判断"。
本看板的每一维都写明算法，并沿用 risk_scoring 的硬规则：
覆盖率 < 0.4 不出分（等级"无法评定"）；< 0.6 结论仅具参考性。

方向约定（两个分数方向相反，勿混用）：
  - 健全度分：0-100，越高越好
  - 风险指数：0-100，越高越差
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from . import risk_scoring, risk_index, disposition

# 缺陷等级 → 严重度基准分（用于处置裁量）
_SEV_BASE = {"重大缺陷": 3.0, "重要缺陷": 2.0, "一般缺陷": 1.0}


def _in_scope_count(result: Dict[str, Any]) -> int:
    """范围内检查点数：专项检查按声明域，全量按生效规则数。"""
    cov = result.get("check_coverage") or {}
    stats = cov.get("plugin_stats") or {}
    domains = result.get("check_domains") or []
    if domains:
        meta = {d.get("id"): d for d in (stats.get("domains") or [])}
        return sum(int((meta.get(d) or {}).get("rules") or 0) for d in domains)
    return int(stats.get("rule_active") or 0)


def _defects(result: Dict[str, Any]) -> List[Dict[str, Any]]:
    d = result.get("defect_table") or result.get("defects") or []
    return [x for x in d if isinstance(x, dict)]


def build_dashboard(result: Dict[str, Any]) -> Dict[str, Any]:
    """由一次检查结果生成量化看板。纯计算，不调 LLM。"""
    defects = _defects(result)
    scope_n = _in_scope_count(result) or max(len(defects), 1)
    suff = result.get("input_sufficiency") or {}
    cov_rate = float(suff.get("coverage_rate") or 0.0)
    if not cov_rate:
        qcov = result.get("questionnaire_coverage") or {}
        known = qcov.get("known_key_count") or 0
        cov_rate = (len(qcov.get("recognized_keys") or []) / known) if known else 0.0

    design = sum(1 for d in defects if "设计" in str(d.get("defect_type") or ""))
    operating = sum(1 for d in defects if "运行" in str(d.get("defect_type") or ""))
    major = sum(1 for d in defects if d.get("severity") == "重大缺陷")
    important = sum(1 for d in defects if d.get("severity") == "重要缺陷")
    general = sum(1 for d in defects if d.get("severity") == "一般缺陷")
    unverified_basis = sum(
        1 for d in defects
        if not ((d.get("basis_ref") or {}).get("verified")))

    measures = result.get("remediation_measures") or []
    verif = result.get("verification") or {}
    closed = int(verif.get("closed") or 0)
    total_m = int(verif.get("total") or len(measures))

    def _ratio_score(bad: int) -> float:
        return round(100.0 * max(0.0, 1.0 - bad / scope_n), 1)

    # ---- 健全度（risk_scoring）----
    dims = [
        risk_scoring.DimensionInput(
            name="控制设计", score=_ratio_score(design),
            data_sufficient=True, note=f"范围内 {scope_n} 个检查点中 {design} 项设计缺陷"),
        risk_scoring.DimensionInput(
            name="执行有效性", score=_ratio_score(operating),
            data_sufficient=bool(measures) or operating > 0,
            note=f"范围内 {scope_n} 个检查点中 {operating} 项运行缺陷"),
        risk_scoring.DimensionInput(
            name="合规符合性", score=_ratio_score(major + important),
            data_sufficient=True,
            note=f"重大 {major} 项 / 重要 {important} 项"),
        risk_scoring.DimensionInput(
            name="监督整改",
            score=(round(100.0 * closed / total_m, 1) if total_m else None),
            data_sufficient=bool(total_m),
            note=f"整改项 {total_m} 条，已闭环 {closed} 条" if total_m else "无整改事项"),
        # 趋势需要历史期数据，单次检查不可得 —— 留空，不得用默认值凑数（红线 R1）
        risk_scoring.DimensionInput(
            name="趋势", score=None, data_sufficient=False,
            note="需两期以上对比数据，本次未参与评分"),
    ]
    health = risk_scoring.assess(
        entity=(result.get("scope") or {}).get("company", "标的公司"),
        dimensions=dims,
    )

    # ---- 风险指数（risk_index）----
    subs = [
        risk_index.SubIndex(name="缺陷严重度",
                            values=[min(100.0, (major * 3 + important * 2 + general)
                                        / max(scope_n, 1) * 100.0)]),
        risk_index.SubIndex(name="控制失效",
                            values=[min(100.0, len(defects) / max(scope_n, 1) * 100.0)]),
        risk_index.SubIndex(name="整改滞后",
                            values=[0.0 if not total_m
                                    else min(100.0, (total_m - closed) / total_m * 100.0)]),
        risk_index.SubIndex(name="合规风险",
                            values=[min(100.0, (major + unverified_basis)
                                        / max(len(defects), 1) * 50.0)]),
        risk_index.SubIndex(name="监督覆盖缺口",
                            values=[round(100.0 * (1.0 - cov_rate), 1)]),
    ]
    risk = risk_index.compose(subs, smoothing=False)

    # ---- 处置建议（disposition）：只针对重大缺陷，且一律标人工复核 ----
    dispositions: List[Dict[str, Any]] = []
    for d in defects:
        if d.get("severity") != "重大缺陷":
            continue
        dec = disposition.decide(
            violations=[disposition.Violation(
                name=str(d.get("area") or "缺陷"),
                severity_hint="重大",
                description=str(d.get("description") or ""))],
            base_score=_SEV_BASE.get(d.get("severity"), 1.0),
            impact_scope="广泛" if d.get("severity") == "重大缺陷" else "中等",
            related_defect_ids=[d.get("id")] if d.get("id") else None,
            description=str(d.get("description") or ""),
        )
        dec["defect_id"] = d.get("id")
        dec["defect_desc"] = d.get("description")
        dispositions.append(dec)

    dash = {
        "health": health,
        "risk": risk,
        "dispositions": dispositions,
        "scope_checkpoints": scope_n,
        "defect_counts": {"重大缺陷": major, "重要缺陷": important, "一般缺陷": general,
                          "设计缺陷": design, "运行缺陷": operating},
        "coverage_rate": round(cov_rate, 3),
        "formulas": {
            "控制设计": "100 × (1 − 设计缺陷数 / 范围内检查点数)",
            "执行有效性": "100 × (1 − 运行缺陷数 / 范围内检查点数)",
            "合规符合性": "100 × (1 − (重大+重要)缺陷数 / 范围内检查点数)",
            "监督整改": "100 × 已闭环整改项 / 整改项总数",
            "缺陷严重度": "(重大×3 + 重要×2 + 一般×1) / 范围内检查点数 × 100",
            "控制失效": "缺陷数 / 范围内检查点数 × 100",
            "整改滞后": "未闭环整改项 / 整改项总数 × 100",
            "合规风险": "(重大缺陷数 + 依据未回溯数) / 缺陷总数 × 50",
            "监督覆盖缺口": "100 × (1 − 问卷覆盖率)",
        },
    }
    _apply_coverage_gate(dash, cov_rate, suff)
    return dash


# 覆盖率门槛：低于此值不出分（沿用 risk_scoring 的硬规则）
COVERAGE_MIN_FOR_SCORE = 0.4


def _apply_coverage_gate(dash: Dict[str, Any], cov_rate: float,
                         suff: Dict[str, Any]) -> None:
    """覆盖率不足 / 输入不足以支撑结论时，把分数撤掉。

    **为什么必须在建板时就做，而不是只在渲染时做**：此前门槛只写在
    `render_dashboard_markdown` 里，`build_dashboard` 仍返回 100 分。
    于是零输入的检查在界面上显示"内控健全度 100 分、低风险"——
    这正是本产品全力防范的"没查 = 没问题"。任何消费方（Web 摘要、
    交付包、API）拿到的都必须是撤分后的结果。
    """
    dim_cov = ((dash.get("health") or {}).get("completeness") or {}).get("coverage_ratio", 1.0)
    reasons: List[str] = []
    if cov_rate < COVERAGE_MIN_FOR_SCORE:
        reasons.append(f"问卷覆盖率 {cov_rate:.0%} < {COVERAGE_MIN_FOR_SCORE:.0%}")
    if dim_cov is not None and dim_cov < COVERAGE_MIN_FOR_SCORE:
        reasons.append(f"维度有效权重覆盖率 {dim_cov:.0%} < {COVERAGE_MIN_FOR_SCORE:.0%}")
    if suff and not suff.get("can_conclude", True):
        reasons.append("输入不足以支撑结论")
    if not reasons:
        return

    reason = "；".join(reasons)
    h = dash.get("health") or {}
    h["overall_score"] = None
    h["risk_level"] = f"无法评定（{reason}）"
    h["caveats"] = list(h.get("caveats") or []) + [
        f"未出分原因：{reason}。此时不得依据本看板认定内控健全或风险低。"]
    r = dash.get("risk") or {}
    comp = r.get("composite_index") or {}
    comp["value"] = None
    comp["level"] = f"无法评定（{reason}）"
    r["caveats"] = list(r.get("caveats") or []) + [
        f"未出分原因：{reason}。检查未覆盖的领域风险未纳入计算。"]
    dash["score_suppressed"] = True
    dash["suppress_reason"] = reason


def render_dashboard_markdown(dash: Dict[str, Any]) -> str:
    """把看板渲染为 Markdown。不出分时明确写"无法评定"，不得给数字。"""
    h = dash.get("health") or {}
    r = dash.get("risk") or {}
    lines = ["# 内控量化看板", ""]

    hscore = h.get("overall_score")
    hlevel = h.get("risk_level") or ""
    comp = (r.get("composite_index") or {}) if isinstance(r, dict) else {}
    rscore = comp.get("value")
    rlevel = comp.get("level") or ""
    # 不出分时显示"—"与原因（撤分已在 build_dashboard 统一处理，此处只做兜底）
    if dash.get("score_suppressed"):
        hscore, hlevel = None, h.get("risk_level") or "无法评定"
        rscore, rlevel = None, (comp.get("level") or "无法评定")

    lines += [
        "| 指标 | 数值 | 等级 | 方向 |", "|---|---|---|---|",
        f"| 内控健全度分 | {hscore if hscore is not None else '—'} | {hlevel or '—'} | 越高越好 |",
        f"| 内控风险指数 | {rscore if rscore is not None else '—'} | {rlevel or '—'} | 越高越差 |",
        f"| 问卷覆盖率 | {dash.get('coverage_rate', 0):.0%} | — | 越高越好 |",
        f"| 范围内检查点 | {dash.get('scope_checkpoints', 0)} | — | — |",
        "",
    ]

    dc = dash.get("defect_counts") or {}
    lines += ["**缺陷构成**："
              f"重大 {dc.get('重大缺陷', 0)} / 重要 {dc.get('重要缺陷', 0)} "
              f"/ 一般 {dc.get('一般缺陷', 0)}"
              f"（设计缺陷 {dc.get('设计缺陷', 0)}、运行缺陷 {dc.get('运行缺陷', 0)}）", ""]

    # 分维度明细
    if h.get("dimension_scores"):
        lines += ["| 健全度维度 | 得分 | 权重 | 口径 |", "|---|---|---|---|"]
        for name, d in h["dimension_scores"].items():
            sc = d.get("score")
            lines.append(f"| {name} | {sc if sc is not None else '数据不足（不参与评分）'} "
                         f"| {d.get('weight', 0):.0%} | {d.get('note') or ''} |")
        lines.append("")
    if comp.get("sub_indices"):
        lines += ["| 风险子指数 | 数值 | 权重 |", "|---|---|---|"]
        for name, d in comp["sub_indices"].items():
            v = d.get("value")
            v = round(v, 1) if isinstance(v, (int, float)) else "—"
            lines.append(f"| {name} | {v} | {d.get('weight', 0):.0%} |")
        lines.append("")

    # 处置建议：涉及问责/上报的一律标记须人工确认
    if dash.get("dispositions"):
        lines += ["## 重大缺陷处置建议", ""]
        for d in dash["dispositions"]:
            disp = d.get("disposition") or {}
            esc = d.get("escalation") or {}
            lines.append(f"- 【{d.get('defect_id') or '—'}】{d.get('defect_desc', '')}")
            lines.append(f"  - 定级：{disp.get('level_name') or disp.get('level', '')}"
                         f"　主处置：{disp.get('primary_action', '')}"
                         f"　升级：{esc.get('path', '')}")
            if d.get("requires_human_review"):
                lines.append(f"  - **须人工审批**：{d.get('human_review_reason', '')}")
        lines.append("")

    # 公式与局限必须公开：不公开公式的量化分等于用数字包装判断
    lines += ["## 计算口径", ""]
    for k, v in (dash.get("formulas") or {}).items():
        lines.append(f"- {k}：{v}")
    lines.append("")
    for a in (h.get("alerts") or []):
        msg = a.get("message") if isinstance(a, dict) else str(a)
        lines.append(f"> 数据提示：{msg}")
    for c in (h.get("caveats") or []):
        lines.append(f"> {c}")
    for c in (r.get("caveats") or []):
        lines.append(f"> {c}")
    for hi in (r.get("hot_issues") or []):
        lines.append(f"> 风险提示：{hi if isinstance(hi, str) else hi}")
    lines += ["", "> 量化分基于本次已取得的输入与范围内检查点计算，"
                  "覆盖率不足时不出分或仅具参考性；不得替代专业判断。", ""]
    return "\n".join(lines)


__all__ = ["build_dashboard", "render_dashboard_markdown"]
