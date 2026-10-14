"""
内控检查质量评估（W7）

此前"测试全过"并不等于"结论成立"——测的是代码按设计跑通，不测产出质量。
本模块把产出质量本身变成可计算的分数，用于：
  1. 交付前自检：分数不达标就不该把报告交给客户；
  2. 回归看护：改动引擎后质量分不得下降；
  3. 横向对比：不同案例/不同版本的产出可比较。

评分是确定性的（不调 LLM），因此可离线复现、可写进 CI。

用法::

    from src.metrics.quality import assess
    report = assess(result, docs=docs)
    print(report["total"], report["verdict"])
    for g in report["gaps"]:
        print(g)
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

# 权重合计 1.0
WEIGHTS = {
    "coverage": 0.25,     # 检查覆盖面
    "basis": 0.25,        # 依据可回溯（制度库原文可核验）
    "evidence": 0.20,     # 证据链（缺陷是否挂在真实证据上）
    "grading": 0.15,      # 定级口径（是否凭空定级）
    "report": 0.15,       # 报告完整性（必备章节 + 无占位符）
}

# 交付门槛
DELIVERABLE_AT = 80.0
NEEDS_WORK_AT = 60.0

# 报告必备章节（缺任一项即视为不完整）
REQUIRED_DOC_KEYS = (
    "scope",            # 检查范围
    "defect_table",     # 缺陷清单
    "remediation",      # 整改建议
    "report",           # 专项检查报告
)
OPTIONAL_DOC_KEYS = ("rcm", "walkthrough", "sampling", "verification", "policy")

# 工作底稿类文档：本就留待现场补充（如抽样"待填"），占位符属预期，
# 不算交付瑕疵。只有对外的交付文档出现占位符才扣分。
# 工作底稿与待对方填写的函件模板：占位符属预期。
# rcm/walkthrough/sampling 留待现场补充；mgmt_response 是交给被检查方签回的模板。
WORKPAPER_KEYS = {"rcm", "walkthrough", "sampling", "mgmt_response"}

# 未填占位符：出现在最终报告里等于把工作底稿草稿当交付物。
# 只匹配"括号包裹的待填/需人工补充"这类结构，避免把正文里
# "已标注为待补充"这类正常表述误判为占位符。
PLACEHOLDER_MARKS = ("（待填", "(待填", "【待填", "（需人工补充", "（待人工", "TODO", "XXX")


def _pct(numer: int, denom: int) -> float:
    if not denom:
        return 0.0
    return round(100.0 * numer / denom, 1)


def _clamp(x: float) -> float:
    return round(max(0.0, min(100.0, x)), 1)


# ---------------------------------------------------------------------------
# 分项评分
# ---------------------------------------------------------------------------

def score_coverage(result: Dict[str, Any]) -> Dict[str, Any]:
    """检查覆盖面：范围内的问卷回答率 + 域覆盖。"""
    suf = result.get("input_sufficiency") or {}
    rate = float(suf.get("coverage_rate") or 0.0)
    answered = int(suf.get("answered_count") or 0)
    known = int(suf.get("known_key_count") or 0)
    # 回答率按 0-60% 线性映射到 0-100 分（60% 以上视为满分）
    base = min(100.0, rate / 0.6 * 100.0) if rate else 0.0
    gaps = []
    if answered == 0:
        gaps.append("问卷零作答：本次检查未取得任何控制现状信息")
    elif rate < 0.3:
        gaps.append(f"范围内覆盖率仅 {rate:.0%}（{answered}/{known}），不足以支撑整体结论")
    return {"score": _clamp(base), "coverage_rate": rate,
            "answered": answered, "known": known, "gaps": gaps}


def score_basis(result: Dict[str, Any]) -> Dict[str, Any]:
    """依据可回溯率：每条缺陷的依据能否回溯到制度库原文。"""
    defects = result.get("defect_table") or result.get("defects") or []
    if not defects:
        return {"score": 100.0, "total": 0, "verified": 0, "gaps": []}
    verified = 0
    unverified: List[str] = []
    for d in defects:
        ref = (d.get("basis_ref") or {}) if isinstance(d, dict) else {}
        if ref.get("verified") and ref.get("doc_id"):
            verified += 1
        else:
            unverified.append(str(d.get("basis") or d.get("description") or "")[:40])
    gaps = []
    if unverified:
        gaps.append(f"{len(unverified)} 条缺陷依据无法回溯制度库原文，须人工核对："
                    + "、".join(unverified[:3]))
    return {"score": _pct(verified, len(defects)), "total": len(defects),
            "verified": verified, "gaps": gaps}


def score_evidence(result: Dict[str, Any]) -> Dict[str, Any]:
    """证据链：缺陷是否挂在本次实际采集到的证据上。"""
    defects = result.get("defect_table") or result.get("defects") or []
    if not defects:
        return {"score": 100.0, "total": 0, "linked": 0, "gaps": []}
    registry = result.get("evidence_registry") or []
    confirmed = {str(e.get("evidence_id")) for e in registry
                 if isinstance(e, dict) and e.get("evidence_id")}
    linked = 0
    orphan: List[str] = []
    for d in defects:
        ids = d.get("evidence_ids") or []
        if isinstance(ids, str):
            ids = [ids]
        hit = [i for i in ids if i in confirmed]
        if hit:
            linked += 1
        else:
            orphan.append(str(d.get("description") or "")[:40])
    gaps = []
    if orphan:
        gaps.append(f"{len(orphan)} 条缺陷未挂接到已采集证据，构成无据定性："
                    + "、".join(orphan[:3]))
    if not confirmed:
        gaps.append("无任何已确认证据，缺陷定级缺乏支撑")
    return {"score": _pct(linked, len(defects)), "total": len(defects),
            "linked": linked, "gaps": gaps}


def score_grading(result: Dict[str, Any]) -> Dict[str, Any]:
    """定级口径：是否凭空定级（无量化依据却用金额定级 / 无口径说明）。"""
    defects = result.get("defect_table") or result.get("defects") or []
    if not defects:
        return {"score": 100.0, "total": 0, "ok": 0, "gaps": []}
    ok = 0
    bad: List[str] = []
    for d in defects:
        quantified = bool(d.get("loss_quantified"))
        has_basis_text = bool(d.get("severity_basis"))
        # 未量化时必须显式披露"定性"口径；有量化时必须能给出来源
        if has_basis_text and (not quantified or d.get("loss_source") == "input"):
            ok += 1
        else:
            bad.append(str(d.get("description") or "")[:40])
    gaps = []
    if bad:
        gaps.append(f"{len(bad)} 条缺陷定级口径缺失或来源存疑："
                    + "、".join(bad[:3]))
    return {"score": _pct(ok, len(defects)), "total": len(defects),
            "ok": ok, "gaps": gaps}


def score_report(docs: Optional[Dict[str, str]]) -> Dict[str, Any]:
    """报告完整性：必备章节齐全 + 无未填占位符 + 篇幅合理。"""
    docs = docs or {}
    gaps: List[str] = []
    missing = [k for k in REQUIRED_DOC_KEYS if not (docs.get(k) or "").strip()]
    if missing:
        gaps.append("缺少必备章节：" + "、".join(missing))
    placeholders: List[str] = []
    for k, v in docs.items():
        if not isinstance(v, str) or k in WORKPAPER_KEYS:
            continue
        for m in PLACEHOLDER_MARKS:
            if m in v:
                placeholders.append(k)
                break
    if placeholders:
        gaps.append("以下文档仍含未填占位符，属工作底稿草稿而非交付物："
                    + "、".join(sorted(set(placeholders))[:5]))
    present = len([k for k in REQUIRED_DOC_KEYS if (docs.get(k) or "").strip()])
    base = _pct(present, len(REQUIRED_DOC_KEYS))
    optional_present = len([k for k in OPTIONAL_DOC_KEYS if (docs.get(k) or "").strip()])
    bonus = min(10.0, optional_present * 2.5)
    penalty = 25.0 if placeholders else 0.0
    return {"score": _clamp(base * 0.9 + bonus - penalty),
            "missing": missing, "placeholders": sorted(set(placeholders)), "gaps": gaps}


# ---------------------------------------------------------------------------
# 总评
# ---------------------------------------------------------------------------

def assess(result: Dict[str, Any], docs: Optional[Dict[str, str]] = None) -> Dict[str, Any]:
    """对一次检查的产出做质量评分。"""
    parts = {
        "coverage": score_coverage(result),
        "basis": score_basis(result),
        "evidence": score_evidence(result),
        "grading": score_grading(result),
        "report": score_report(docs),
    }
    total = round(sum(parts[k]["score"] * w for k, w in WEIGHTS.items()), 1)
    gaps: List[str] = []
    for k in WEIGHTS:
        gaps.extend(parts[k].get("gaps") or [])

    if total >= DELIVERABLE_AT:
        verdict = "可交付"
    elif total >= NEEDS_WORK_AT:
        verdict = "需补充后交付"
    else:
        verdict = "不可交付"

    # 结论不可下时不得盖"可交付"章：报告写得再规范，结论写的是"无法评定"，
    # 交付出去只会让接收方误以为这是一份有结论的检查成果。
    if verdict == "可交付" and not (result.get("input_sufficiency") or {}).get(
            "can_conclude", True):
        verdict = "需补充后交付"

    # 一票否决项：与分数无关，命中即不可交付
    blockers: List[str] = []
    if (result.get("input_sufficiency") or {}).get("answered_count") == 0:
        blockers.append("零作答：未取得任何控制现状输入")
    if parts["evidence"]["total"] and parts["evidence"]["score"] == 0:
        blockers.append("全部缺陷均未挂接证据，属无据定性")
    if blockers:
        verdict = "不可交付"

    return {
        "total": total,
        "verdict": verdict,
        "weights": WEIGHTS,
        "parts": {k: {"score": v["score"]} for k, v in parts.items()},
        "detail": parts,
        "gaps": gaps,
        "blockers": blockers,
        "thresholds": {"deliverable_at": DELIVERABLE_AT, "needs_work_at": NEEDS_WORK_AT},
    }


def render_markdown(report: Dict[str, Any]) -> str:
    """把质量评分渲染为 Markdown（可附在交付包里）。"""
    lines = [
        "## 产出质量评分",
        "",
        f"**总分 {report['total']} / 100 —— {report['verdict']}**",
        "",
        "| 维度 | 权重 | 得分 |",
        "|---|---|---|",
    ]
    labels = {"coverage": "检查覆盖面", "basis": "依据可回溯", "evidence": "证据链",
              "grading": "定级口径", "report": "报告完整性"}
    for k, w in report["weights"].items():
        lines.append(f"| {labels.get(k, k)} | {w:.0%} | {report['parts'][k]['score']} |")
    if report["blockers"]:
        lines += ["", "### 一票否决项", ""] + [f"- {b}" for b in report["blockers"]]
    if report["gaps"]:
        lines += ["", "### 待改进项", ""] + [f"- {g}" for g in report["gaps"]]
    return "\n".join(lines)


__all__ = ["WEIGHTS", "assess", "render_markdown",
           "score_coverage", "score_basis", "score_evidence",
           "score_grading", "score_report"]
