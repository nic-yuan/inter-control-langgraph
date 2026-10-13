"""内控健全度多维评分（W2）——纯计算，无 LLM、无 IO。

规则内核迁移自版本 C Skill 02《供应商风险评分》，业务参数整体替换：

| 原（电商供应商域）        | 现（内控审计域）          |
|------------------------|------------------------|
| 履约质量 / 服务品质       | 控制设计 / 执行有效性     |
| 合规性 / 财务健康 / 趋势  | 合规符合性 / 监督整改 / 趋势 |
| 大促/季节性阈值调整       | 重大变动期/行业基准调整   |
| 新入网数据不足            | 新设主体/资料不全         |

**方向约定（勿搞反）**：本模块输出的是**健全度分**，0-100，**分数越高内控越好、风险越低**。
`risk_index.py` 输出的是**风险指数**，0-100，**分数越高风险越大**。两者方向相反，勿混用。

三条硬规则：
  1. 数据不足的维度**不参与加权**，也不得用默认值凑数（红线 R1）
  2. 覆盖率 < 0.6 时结论只具参考性；< 0.4 时直接不出分，等级为「无法评定」（红线 R2）
  3. 场景化调整系数必须逐条披露，禁止静默应用（边界案例 EC-14/16/20/23 内核）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

SCHEMA_VERSION = "1.0.0"
CST = timezone(timedelta(hours=8))


def _now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()

# 默认维度与权重（合计 1.0）
DEFAULT_WEIGHTS: Dict[str, float] = {
    "控制设计": 0.30,
    "执行有效性": 0.30,
    "合规符合性": 0.20,
    "监督整改": 0.12,
    "趋势": 0.08,
}

# 等级阈值（作用于健全度分）
THRESHOLD_LOW_RISK = 80.0     # >= 80 低风险
THRESHOLD_MEDIUM_RISK = 60.0  # >= 60 中风险，否则高风险

# 覆盖率门槛
MIN_COVERAGE_RATIO = 0.6      # 低于此值：结论仅具参考性
UNSCORABLE_COVERAGE = 0.4     # 低于此值：不出分，等级=无法评定

# 评估周期基准（天）；不足则标注 short_period
BASE_PERIOD_DAYS = 90

# 场景化调整（下调等级阈值 = 判定更宽松，用于行业性/周期性普遍下滑）
ADJUSTMENTS: Dict[str, Dict[str, Any]] = {
    "重大变动期调整": {
        "threshold_shift": -5.0,
        "desc": "并购重组、系统切换、组织调整期间指标普遍下滑，阈值下调 5 分",
    },
    "行业基准调整": {
        "threshold_shift": -3.0,
        "desc": "对标行业基准后按行业通行水平校准，阈值下调 3 分",
    },
    "新设主体调整": {
        "threshold_shift": -8.0,
        "desc": "成立或纳入检查范围不足一个完整周期，阈值下调 8 分并按短期评估标注",
    },
}


@dataclass
class DimensionInput:
    """单个维度的输入。score 为 None 或 data_sufficient=False 均视为数据不足。"""
    name: str
    score: Optional[float] = None
    data_sufficient: bool = True
    note: str = ""


@dataclass
class Adjustment:
    name: str
    reason: str = ""

    def shift(self) -> float:
        return float(ADJUSTMENTS.get(self.name, {}).get("threshold_shift", 0.0))

    def describe(self) -> str:
        return ADJUSTMENTS.get(self.name, {}).get("desc", "自定义调整")


def drop_outliers(values: Sequence[float], k: float = 1.5) -> Tuple[List[float], List[float]]:
    """IQR 法剔除异常值（边界案例 EC-15 内核：系统故障导致的失真点不参与评分）。

    Returns:
        (保留值, 被剔除值)
    """
    xs = sorted(v for v in values if isinstance(v, (int, float)))
    if len(xs) < 4:
        return list(xs), []
    mid = len(xs) // 2
    lower_half, upper_half = xs[:mid], xs[len(xs) - mid:]
    q1 = (lower_half[mid // 2] if mid % 2 else
          (lower_half[mid // 2 - 1] + lower_half[mid // 2]) / 2)
    q3 = (upper_half[mid // 2] if mid % 2 else
          (upper_half[mid // 2 - 1] + upper_half[mid // 2]) / 2)
    iqr = q3 - q1
    lo, hi = q1 - k * iqr, q3 + k * iqr
    kept = [v for v in xs if lo <= v <= hi]
    dropped = [v for v in xs if v < lo or v > hi]
    return kept, dropped


def _level(score: float, low_th: float, med_th: float) -> str:
    if score >= low_th:
        return "低风险"
    if score >= med_th:
        return "中风险"
    return "高风险"


def assess(entity: str,
           dimensions: Iterable[DimensionInput],
           *, weights: Optional[Dict[str, float]] = None,
           adjustments: Optional[Iterable[Adjustment]] = None,
           period_days: Optional[int] = None,
           entity_id: str = "", entity_type: str = "",
           assessment_period: str = "") -> Dict[str, Any]:
    """计算内控健全度综合评分。

    Args:
        entity: 被评估主体名称
        dimensions: 各维度输入
        weights: 维度权重，缺省用 DEFAULT_WEIGHTS
        adjustments: 场景化调整，逐条披露
        period_days: 评估周期天数，不足 BASE_PERIOD_DAYS 时标注短期评估
    """
    w = dict(weights or DEFAULT_WEIGHTS)
    dims = list(dimensions)
    adjs = list(adjustments or [])

    dim_out: Dict[str, Dict[str, Any]] = {}
    effective = 0.0
    weighted = 0.0
    insufficient: List[str] = []
    alerts: List[Dict[str, Any]] = []

    for d in dims:
        weight = float(w.get(d.name, 0.0))
        usable = d.data_sufficient and isinstance(d.score, (int, float))
        if usable:
            score = max(0.0, min(100.0, float(d.score)))
            effective += weight
            weighted += score * weight
            data_ok = True
        else:
            score = None
            data_ok = False
            insufficient.append(d.name)
            alerts.append({"level": "warning", "type": "data_missing",
                           "dimension": d.name,
                           "message": f"{d.name} 维度数据不足，未参与评分"})
        dim_out[d.name] = {"score": score, "weight": weight,
                           "data_sufficient": data_ok, "note": d.note or None}

    total_weight = sum(float(w.get(d.name, 0.0)) for d in dims) or sum(w.values())
    coverage = (effective / total_weight) if total_weight else 0.0

    threshold_shift = sum(a.shift() for a in adjs)
    low_th = max(0.0, THRESHOLD_LOW_RISK + threshold_shift)
    med_th = max(0.0, THRESHOLD_MEDIUM_RISK + threshold_shift)

    caveats: List[str] = []
    short_period = isinstance(period_days, int) and 0 < period_days < BASE_PERIOD_DAYS
    if short_period:
        caveats.append(f"评估周期 {period_days} 天，不足基准 {BASE_PERIOD_DAYS} 天，结果为短期评估")

    if coverage < UNSCORABLE_COVERAGE:
        overall: Optional[float] = None
        level = "无法评定"
        caveats.append(f"有效权重覆盖率 {coverage:.2f} < {UNSCORABLE_COVERAGE}，"
                       f"信息不足不出具评分（红线 R2）")
        alerts.append({"level": "critical", "type": "data_missing", "dimension": None,
                       "message": "有效维度权重不足，无法出具综合评分"})
    else:
        overall = round(weighted / effective, 1) if effective else None
        level = _level(overall, low_th, med_th) if overall is not None else "无法评定"
        if coverage < MIN_COVERAGE_RATIO:
            caveats.append(f"有效权重覆盖率 {coverage:.2f} < {MIN_COVERAGE_RATIO}，"
                           f"结论仅具参考性")

    if adjs:
        caveats.append("已应用场景化阈值调整：" +
                       "；".join(f"{a.name}（阈值{a.shift():+.0f}分）" for a in adjs))

    return {
        "output_type": "risk_assessment",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        # 存在数据不足维度即有部分结果属性，供红线 R2 收紧置信度
        "status": "partial" if (insufficient or coverage < MIN_COVERAGE_RATIO) else "ok",
        "entity": {
            "id": entity_id or None,
            "name": entity,
            "type": entity_type or None,
            "assessment_period": assessment_period or None,
            "period_days": period_days if isinstance(period_days, int) else None,
        },
        "overall_score": overall,
        "risk_level": level,
        "risk_trend": "",
        "dimension_scores": dim_out,
        "completeness": {
            "effective_weight": round(effective, 4),
            "total_weight": round(total_weight, 4),
            "coverage_ratio": round(coverage, 4),
            "insufficient_dimensions": insufficient,
            "is_complete": coverage >= MIN_COVERAGE_RATIO and not insufficient,
        },
        "alerts": alerts,
        "recommendations": [],
        "adjustments_applied": [
            {"name": a.name, "factor": a.shift(), "reason": a.reason or a.describe()}
            for a in adjs
        ],
        "caveats": caveats,
        # 置信度自动收紧，避免调用方忘记设置而越过红线 R2
        "confidence": confidence_from_coverage(coverage, bool(insufficient)),
    }


def confidence_from_coverage(coverage: float, has_insufficient_dims: bool = False) -> float:
    """按覆盖率与缺维情况给出置信度（红线 R2 配套）。

    - 覆盖率 < 0.4 → 0.5（信息严重不足）
    - 存在数据不足维度 → 0.8（部分结果，取上限值本身不越界）
    - 否则 → 0.9
    """
    cov = coverage or 0.0
    if cov < UNSCORABLE_COVERAGE:
        return 0.5
    if has_insufficient_dims or cov < MIN_COVERAGE_RATIO:
        return 0.8
    return 0.9


def confidence_ceiling(result: Dict[str, Any]) -> float:
    """按评分结果给出置信度上限，供调用方自行设置 confidence（红线 R2 配套）。"""
    comp = result.get("completeness") or {}
    return confidence_from_coverage(comp.get("coverage_ratio", 0.0) or 0.0,
                                    bool(comp.get("insufficient_dimensions")))
