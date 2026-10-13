"""语料执行器（W2）——把 deterministic.jsonl 的声明式用例跑成实际观测值。

设计：runner 只负责"执行并返回观测值"，断言交给 pytest。这样同一份语料既能进 CI，
也能被 W3 前后对比脚本复用（基线分数落档）。
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
DETERMINISTIC = os.path.join(HERE, "deterministic.jsonl")
SEMANTIC = os.path.join(HERE, "semantic.jsonl")


def load_cases(path: str = DETERMINISTIC) -> List[Dict[str, Any]]:
    """读取 JSONL 语料，每行一个用例。"""
    if not os.path.isfile(path):
        return []
    cases = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                cases.append(json.loads(line))
    return cases


def _dims(raw: Dict[str, Any]):
    from src.metrics import DimensionInput, Adjustment
    dims = []
    for name, score in (raw.get("dims") or {}).items():
        dims.append(DimensionInput(name=name, score=score,
                                   data_sufficient=score is not None))
    return dims, [Adjustment(a) for a in (raw.get("adjustments") or [])]


def _subs(raw: List[Dict[str, Any]]):
    from src.metrics import SubIndex
    return [SubIndex(name=s["name"], values=s.get("values", []),
                     staleness_hours=s.get("staleness_hours", 0.0),
                     updated_at=s.get("updated_at", "")) for s in raw]


def run_case(case: Dict[str, Any]) -> Dict[str, Any]:
    """执行单个用例，返回观测值字典（结构随 group 不同）。"""
    group = case["group"]
    args = case.get("args") or {}

    if group == "redline":
        from src.guardrails import screen
        rep = screen(case["payload"])
        codes = sorted({f["code"] for f in rep["findings"] if f["result"] == "FAIL"})
        return {"passed": rep["passed"], "codes": codes,
                "redlines": rep["redlines"], "blocking": rep["blocking"]}

    if group == "score":
        from src.metrics import assess, drop_outliers
        fn = args.get("fn")
        if fn == "drop_outliers":
            kept, dropped = drop_outliers(args["values"])
            return {"kept": kept, "dropped": dropped}
        dims, adjs = _dims(args)
        r = assess(args.get("entity", "测试主体"), dims, adjustments=adjs,
                   period_days=args.get("period_days"))
        return {
            "score": r["overall_score"], "level": r["risk_level"],
            "status": r["status"], "confidence": r["confidence"],
            "caveats": r["caveats"], "coverage": r["completeness"]["coverage_ratio"],
            "insufficient_dims": sorted(r["completeness"]["insufficient_dimensions"]),
            "adjustments_count": len(r["adjustments_applied"]),
        }

    if group == "disposition":
        from src.metrics import decide, Violation
        d = decide(
            violations=[Violation(name=v["name"], severity_hint=v.get("severity_hint", ""))
                        for v in args.get("violations", [])],
            subjective_fault=args.get("subjective_fault", "一般过错"),
            history_count=args.get("history_count", 0),
            impact_scope=args.get("impact_scope", "中等"),
            rectified=args.get("rectified"),
            entity_name=args.get("entity_name", ""),
            description=args.get("description", ""),
        )
        return {
            "level": d["disposition"]["level"],
            "primary_action": d["disposition"]["primary_action"],
            "requires_human_review": d["requires_human_review"],
            "subjective_coefficient": d["assessment"]["subjective_coefficient"],
            "history_coefficient": d["assessment"]["history_coefficient"],
            "rectification_coefficient": d["assessment"]["rectification_coefficient"],
            "aggravating_count": len(d["assessment"]["aggravating_factors"]),
            "escalation_path": d["escalation"]["path"],
        }

    if group == "index":
        from src.metrics import compose, severity_index, remediation_lag_index
        fn = args.get("fn")
        if fn == "severity_index":
            return {"value": severity_index(args.get("defects", []))}
        if fn == "remediation_lag_index":
            return {"value": remediation_lag_index(args.get("tracker", []),
                                                   as_of=args.get("as_of"))}
        r = compose(_subs(args.get("subs", [])))
        ci = r["composite_index"]
        return {
            "value": ci["value"], "level": ci["level"],
            "smoothed": ci["is_smoothed"],
            "defect_severity_value": (ci["sub_indices"].get("缺陷严重度") or {}).get("value"),
            "hot": r["hot_issues"], "caveats": r["caveats"],
            "stale_count": len(r["data_freshness"]["stale_sources"]),
        }

    if group == "refusal":
        from src.guardrails import detect_refusal, detect_uncertainty
        if case.get("use_uncertainty"):
            hit = detect_uncertainty(case["text"])
        else:
            hit = detect_refusal(case["text"])
        return {"code": (hit or {}).get("reason_code"),
                "kind": (hit or {}).get("kind"),
                "status": (hit or {}).get("status")}

    if group == "contract":
        from src.guardrails import insufficient, partial, validate_contract
        try:
            if args["kind"] == "insufficient":
                payload = insufficient(args["required_fields"], confidence=args.get("confidence"))
            else:
                payload = partial(args["completed"], args["skipped"])
        except ValueError as e:
            return {"raises": "ValueError", "detail": str(e)}
        ok, errors = validate_contract(payload)
        return {"raises": None, "valid": ok, "errors": errors,
                "status": payload["status"], "confidence": payload["confidence"],
                "has_ask": bool(payload.get("ask_user")),
                "requires_human_review": payload.get("requires_human_review", False)}

    raise ValueError(f"未知 group：{group}")


def run_all(path: str = DETERMINISTIC) -> List[Dict[str, Any]]:
    """跑完全部用例，返回 [{case, observed}]，供基线落档与前后对比。"""
    return [{"case": c, "observed": run_case(c)} for c in load_cases(path)]
