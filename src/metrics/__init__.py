"""量化公式（W2）——纯 Python 计算，无 LLM、无 IO，为 W4 插件机制打底。

规则内核迁移自版本 C 的 Skill 02/06/07，业务参数整体替换为内控审计域。

方向约定（两者相反，勿混用）：
  - `risk_scoring.assess()`   → 健全度分，0-100，**高 = 内控越好**
  - `risk_index.compose()`    → 风险指数，0-100，**高 = 风险越大**
"""
from .risk_scoring import (
    DEFAULT_WEIGHTS, ADJUSTMENTS,
    THRESHOLD_LOW_RISK, THRESHOLD_MEDIUM_RISK,
    MIN_COVERAGE_RATIO, UNSCORABLE_COVERAGE, BASE_PERIOD_DAYS,
    DimensionInput, Adjustment,
    drop_outliers, assess, confidence_ceiling, confidence_from_coverage,
)
from .disposition import (
    SUBJECTIVE_FAULT, IMPACT_SCOPE, LEVEL_THRESHOLDS, PRIMARY_ACTION,
    HISTORY_MAX, HISTORY_STEP, RECTIFICATION_RELIEF,
    Violation, history_coefficient, decide,
)
from .risk_index import (
    DEFAULT_SUB_WEIGHTS, DEFAULT_WINDOW_DAYS,
    THRESHOLD_HIGH, THRESHOLD_WARNING, THRESHOLD_ATTENTION,
    STALENESS_LIMIT_HOURS, OVERLAY_MIN_COUNT,
    SubIndex, smooth, compose, severity_index, remediation_lag_index,
)

__all__ = [
    "DEFAULT_WEIGHTS", "ADJUSTMENTS",
    "THRESHOLD_LOW_RISK", "THRESHOLD_MEDIUM_RISK",
    "MIN_COVERAGE_RATIO", "UNSCORABLE_COVERAGE", "BASE_PERIOD_DAYS",
    "DimensionInput", "Adjustment", "drop_outliers", "assess",
    "confidence_ceiling", "confidence_from_coverage",
    "SUBJECTIVE_FAULT", "IMPACT_SCOPE", "LEVEL_THRESHOLDS", "PRIMARY_ACTION",
    "HISTORY_MAX", "HISTORY_STEP", "RECTIFICATION_RELIEF",
    "Violation", "history_coefficient", "decide",
    "DEFAULT_SUB_WEIGHTS", "DEFAULT_WINDOW_DAYS",
    "THRESHOLD_HIGH", "THRESHOLD_WARNING", "THRESHOLD_ATTENTION",
    "STALENESS_LIMIT_HOURS", "OVERLAY_MIN_COUNT",
    "SubIndex", "smooth", "compose", "severity_index", "remediation_lag_index",
]
