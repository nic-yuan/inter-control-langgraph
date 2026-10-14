"""两期检查对比（整改跟踪）（W9）

一次检查的价值有限，真正体现内控闭环的是"上期缺陷这期是否还在"。
本模块把两期结果做差集，产出：
  - 已整改（上期有、本期无）
  - 新增缺陷（上期无、本期有）
  - 持续存在（两期都有，含等级变化）
  - 等级恶化 / 改善

匹配口径（按优先级）：
  1. 缺陷 `key`（插件规则键）—— 稳定，不受文案微调影响
  2. 缺陷 `description` 全文 —— 兜底，用于无 key 的历史数据

**重要**："本期未出现"不等于"已整改"。若本期检查范围（check_domains）
小于上期，或本期问卷作答更少，该项应标记为"未复测"而非"已整改"。
把"没查"当成"改好了"是内控跟踪里最危险的误判，这里显式区分。
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

SEVERITY_RANK = {"重大缺陷": 3, "重要缺陷": 2, "一般缺陷": 1, "": 0}


def _defect_key(d: Dict[str, Any]) -> str:
    """缺陷的 stable 匹配键。"""
    k = d.get("key")
    if k:
        return f"key:{k}"
    return f"desc:{(d.get('description') or '').strip()}"


def _index(defects: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for d in defects or []:
        if not isinstance(d, dict):
            continue
        out.setdefault(_defect_key(d), d)
    return out


def _coverage_of(result: Dict[str, Any]) -> Dict[str, Any]:
    """取一期的覆盖面信息，用于判断"未复测"。"""
    suff = result.get("input_sufficiency") or {}
    cov = result.get("questionnaire_coverage") or {}
    return {
        "domains": list(result.get("check_domains") or []),
        "answered": suff.get("answered_count")
        or len(cov.get("recognized_keys") or [])
        or 0,
        "known": suff.get("known_key_count") or cov.get("known_key_count") or 0,
    }


def _not_retested(prev: Dict[str, Any], curr: Dict[str, Any]) -> bool:
    """本期是否可能根本没查到该项（范围缩小或作答变少）。"""
    p, c = _coverage_of(prev), _coverage_of(curr)
    if p["domains"] and c["domains"]:
        # 上期查过的域本期不在范围内 → 该域内的缺陷属"未复测"
        if set(p["domains"]) - set(c["domains"]):
            return True
    if p["answered"] and c["answered"] < p["answered"]:
        return True
    return False


def compare_results(prev: Dict[str, Any],
                    curr: Dict[str, Any],
                    prev_label: str = "上期",
                    curr_label: str = "本期") -> Dict[str, Any]:
    """对比两期检查结果。输入为 run_specialist_graph / get_case 的 result。"""
    p_def = prev.get("defect_table") or prev.get("defects") or []
    c_def = curr.get("defect_table") or curr.get("defects") or []
    pi, ci = _index(p_def), _index(c_def)

    resolved: List[Dict[str, Any]] = []
    not_retested: List[Dict[str, Any]] = []
    new: List[Dict[str, Any]] = []
    persistent: List[Dict[str, Any]] = []
    improved: List[Dict[str, Any]] = []
    worsened: List[Dict[str, Any]] = []

    for k, d in pi.items():
        if k not in ci:
            item = {"id": d.get("id"), "area": d.get("area"),
                    "description": d.get("description"),
                    "severity": d.get("severity")}
            if _not_retested(prev, curr):
                item["note"] = "本期检查范围或作答少于上期，属「未复测」，不得认定为已整改"
                not_retested.append(item)
            else:
                resolved.append(item)
            continue
        c = ci[k]
        ps, cs = d.get("severity", ""), c.get("severity", "")
        item = {"id": c.get("id"), "area": c.get("area"),
                "description": c.get("description"),
                "prev_severity": ps, "severity": cs}
        persistent.append(item)
        if SEVERITY_RANK.get(cs, 0) > SEVERITY_RANK.get(ps, 0):
            worsened.append(item)
        elif SEVERITY_RANK.get(cs, 0) < SEVERITY_RANK.get(ps, 0):
            improved.append(item)

    for k, d in ci.items():
        if k not in pi:
            new.append({"id": d.get("id"), "area": d.get("area"),
                        "description": d.get("description"),
                        "severity": d.get("severity")})

    def _cnt(x: Dict[str, Any], s: str) -> int:
        return (x.get("defect_summary") or {}).get(s, 0)

    return {
        "prev_label": prev_label,
        "curr_label": curr_label,
        "prev_total": len(p_def),
        "curr_total": len(c_def),
        "prev_severity": {"重大缺陷": _cnt(prev, "重大缺陷"),
                          "重要缺陷": _cnt(prev, "重要缺陷"),
                          "一般缺陷": _cnt(prev, "一般缺陷")},
        "curr_severity": {"重大缺陷": _cnt(curr, "重大缺陷"),
                          "重要缺陷": _cnt(curr, "重要缺陷"),
                          "一般缺陷": _cnt(curr, "一般缺陷")},
        "resolved": resolved,
        "not_retested": not_retested,
        "new": new,
        "persistent": persistent,
        "improved": improved,
        "worsened": worsened,
        "prev_rating": prev.get("effectiveness_rating", ""),
        "curr_rating": curr.get("effectiveness_rating", ""),
    }


def render_compare_markdown(cmp: Dict[str, Any]) -> str:
    """把对比结果渲染为《整改跟踪对比表》。"""
    pl, cl = cmp.get("prev_label", "上期"), cmp.get("curr_label", "本期")
    ps, cs = cmp["prev_severity"], cmp["curr_severity"]
    lines = [
        f"# 内控整改跟踪对比（{pl} → {cl}）",
        "",
        f"| 项目 | {pl} | {cl} | 变化 |",
        "|---|---|---|---|",
        f"| 缺陷总数 | {cmp['prev_total']} | {cmp['curr_total']} | "
        f"{cmp['curr_total'] - cmp['prev_total']:+d} |",
    ]
    for s in ("重大缺陷", "重要缺陷", "一般缺陷"):
        lines.append(f"| {s} | {ps[s]} | {cs[s]} | {cs[s] - ps[s]:+d} |")
    lines.append(f"| 有效性结论 | {cmp.get('prev_rating') or '—'} | "
                 f"{cmp.get('curr_rating') or '—'} | — |")
    lines.append("")

    def _block(title: str, items: List[Dict[str, Any]], note: str = "") -> None:
        lines.append(f"## {title}（{len(items)} 项）")
        lines.append("")
        if note:
            lines.append(f"> {note}")
            lines.append("")
        if not items:
            lines.append("- （无）")
            lines.append("")
            return
        for it in items:
            sev = it.get("severity", "")
            extra = ""
            if it.get("prev_severity") and it.get("prev_severity") != sev:
                extra = f"（{it['prev_severity']} → {sev}）"
            tail = it.get("note") or ""
            lines.append(f"- 【{it.get('id') or '—'}｜{sev}】{it.get('area', '')}："
                         f"{it.get('description', '')}{extra}{tail}")
        lines.append("")

    _block("已整改", cmp["resolved"])
    _block("未复测（不得视为已整改）", cmp["not_retested"],
           "本期检查范围或输入少于上期，这些缺陷只是本次没查到，不能认定已消除。")
    _block("持续存在", cmp["persistent"])
    _block("等级恶化", cmp["worsened"])
    _block("等级改善", cmp["improved"])
    _block("本期新增", cmp["new"])

    lines += [
        "---",
        "> 对比按缺陷规则键与描述匹配；范围不一致时以「未复测」披露，"
        "不以『没查到』代替『已整改』。",
        "",
    ]
    return "\n".join(lines)


__all__ = ["compare_results", "render_compare_markdown"]
