"""内控风险综合指数（W2）——纯计算，无 LLM、无 IO。

规则内核迁移自版本 C Skill 07《风险大盘》，业务参数整体替换：

| 原（电商风险域）   | 现（内控审计域）         |
|------------------|----------------------|
| CRI 投诉风险      | 缺陷严重度指数         |
| SRI 供应商风险    | 控制失效指数           |
| LAI 物流异常      | 整改滞后指数           |
| PCI 商品合规      | 合规风险指数           |
| PEI 处罚风险      | 监督覆盖缺口指数       |

**方向约定（勿搞反）**：本模块输出**风险指数**，0-100，**分数越高风险越大**。
与 `risk_scoring.py` 的健全度分方向相反。

三条硬规则（边界案例内核）：
  - EC-39 单点异常不得拉高指数：时间窗内取中位数（抗单点尖峰）
  - EC-40 多维度中等风险叠加应告警：≥3 个子指数落在关注区间即触发叠加告警
  - EC-41 数据延迟须披露：staleness_hours > 4 标记"数据可能不准确"
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

SCHEMA_VERSION = "1.0.0"
CST = timezone(timedelta(hours=8))


def _now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()

DEFAULT_SUB_WEIGHTS: Dict[str, float] = {
    "缺陷严重度": 0.30,
    "控制失效": 0.25,
    "整改滞后": 0.20,
    "合规风险": 0.15,
    "监督覆盖缺口": 0.10,
}

# 等级阈值（作用于风险指数，高=坏）
THRESHOLD_HIGH = 70.0
THRESHOLD_WARNING = 50.0
THRESHOLD_ATTENTION = 30.0

# 关注区间：多子指数同时落在此区间触发叠加告警（EC-40）
OVERLAY_LOW, OVERLAY_HIGH = 40.0, 60.0
OVERLAY_MIN_COUNT = 3

# 数据延迟阈值（小时）
STALENESS_LIMIT_HOURS = 4.0

DEFAULT_WINDOW_DAYS = 7


@dataclass
class SubIndex:
    """子指数输入。values 按时间由旧到新排列。"""
    name: str
    values: Sequence[float]
    weight: float = 0.0
    updated_at: str = ""
    staleness_hours: float = 0.0


def smooth(values: Sequence[float], window: int = DEFAULT_WINDOW_DAYS,
           method: str = "median") -> Optional[float]:
    """时间窗平滑，抑制单点异常（EC-39 内核）。

    Args:
        values: 按时间由旧到新排列的序列
        window: 取最近 N 个点
        method: median（抗单点尖峰，默认） / mean（窗口均值）
    Returns:
        平滑后的值；无有效数据时返回 None
    """
    xs = [float(v) for v in values if isinstance(v, (int, float))]
    if not xs:
        return None
    recent = xs[-window:] if window > 0 else xs
    if method == "mean":
        return round(sum(recent) / len(recent), 1)
    s = sorted(recent)
    n = len(s)
    mid = n // 2
    val = s[mid] if n % 2 else (s[mid - 1] + s[mid]) / 2
    return round(val, 1)


def _level(v: float) -> str:
    if v >= THRESHOLD_HIGH:
        return "高"
    if v >= THRESHOLD_WARNING:
        return "预警"
    if v >= THRESHOLD_ATTENTION:
        return "关注"
    return "低"


def compose(sub_indices: Sequence[SubIndex], *,
            weights: Optional[Dict[str, float]] = None,
            window: int = DEFAULT_WINDOW_DAYS,
            smoothing: bool = True,
            as_of: str = "") -> Dict[str, Any]:
    """合成内控风险综合指数。

    Args:
        sub_indices: 各子指数输入
        weights: 子指数权重，缺省用 DEFAULT_SUB_WEIGHTS
        window: 时间窗长度（点个数）
        smoothing: 是否做时间窗平滑
        as_of: 数据基准时刻
    """
    w = dict(weights or DEFAULT_SUB_WEIGHTS)
    out: Dict[str, Dict[str, Any]] = {}
    weighted = 0.0
    effective = 0.0
    stale_sources: List[str] = []
    in_overlay: List[str] = []

    for s in sub_indices:
        weight = float(w.get(s.name, s.weight or 0.0))
        raw = list(s.values)
        val = smooth(raw, window) if smoothing else (
            float(raw[-1]) if raw and isinstance(raw[-1], (int, float)) else None)
        data_ok = val is not None
        if data_ok:
            weighted += val * weight
            effective += weight
            if OVERLAY_LOW <= val < OVERLAY_HIGH:
                in_overlay.append(s.name)
        if s.staleness_hours > STALENESS_LIMIT_HOURS:
            stale_sources.append(f"{s.name} 延迟 {s.staleness_hours:g} 小时")
        out[s.name] = {
            "value": val,
            "weight": weight,
            "data_sufficient": data_ok,
            "updated_at": s.updated_at or None,
            "staleness_hours": s.staleness_hours or None,
        }

    total = sum(float(w.get(s.name, s.weight or 0.0)) for s in sub_indices) or sum(w.values())
    coverage = (effective / total) if total else 0.0

    value: Optional[float] = None
    level = "无法评定"
    if effective > 0:
        value = round(weighted / effective, 1)
        level = _level(value)

    caveats: List[str] = []
    if stale_sources:
        caveats.append("数据延迟超过 "
                       f"{STALENESS_LIMIT_HOURS:g} 小时：{'; '.join(stale_sources)}，"
                       "相关子指数可能不准确（EC-41）")
    if coverage < 1.0:
        caveats.append(f"有效子指数权重占比 {coverage:.2f}，综合指数未覆盖全部维度")

    hot: List[str] = []
    if len(in_overlay) >= OVERLAY_MIN_COUNT:
        hot.append(f"{len(in_overlay)} 个子指数同时处于关注区间"
                   f"[{OVERLAY_LOW:g}, {OVERLAY_HIGH:g})：{'、'.join(in_overlay)}，"
                   f"多维度中等风险叠加值得关注（EC-40）")
    if value is not None and value >= THRESHOLD_HIGH:
        hot.append(f"综合风险指数 {value} 已达高风险阈值 {THRESHOLD_HIGH:g}")

    return {
        "output_type": "risk_dashboard",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "status": "partial" if (coverage < 1.0 or stale_sources) else "ok",
        "composite_index": {
            "value": value,
            "level": level,
            "smoothing_window_days": window if smoothing else 0,
            "is_smoothed": bool(smoothing),
            "sub_indices": out,
        },
        "hot_issues": hot,
        "caveats": caveats,
        "data_freshness": {
            "as_of": as_of or datetime.now(CST).replace(microsecond=0).isoformat(),
            "stale_sources": stale_sources,
            "caliber_notes": [],
            "comparability": {"mom_available": False, "yoy_available": False,
                              "note": "需提供历史同期数据方可计算环比/同比（EC-33）"},
        },
    }


def severity_index(defects: Sequence[Dict[str, Any]]) -> float:
    """由缺陷清单计算「缺陷严重度」子指数（0-100，高=坏）。

    重大缺陷权重 10、重要 4、一般 1；指数 = min(100, 加权和 × 5)。
    """
    wsum = 0.0
    for d in defects or []:
        sev = (d or {}).get("severity")
        wsum += {"重大缺陷": 10.0, "重要缺陷": 4.0, "一般缺陷": 1.0}.get(sev, 0.0)
    return min(100.0, round(wsum * 5, 1))


def remediation_lag_index(tracker: Sequence[Dict[str, Any]], *,
                          as_of: Optional[str] = None) -> float:
    """由整改台账计算「整改滞后」子指数（0-100，高=坏）。

    计分：逾期项 × 10 + 未启动项 × 5 + 整改中项 × 2，上限 100。
    """
    score = 0.0
    for t in tracker or []:
        t = t or {}
        status = t.get("status")
        if status == "整改中" and _overdue(t.get("deadline"), as_of):
            score += 10.0
        elif status == "未启动":
            score += 5.0
        elif status == "整改中":
            score += 2.0
    return min(100.0, round(score, 1))


def _overdue(deadline: Optional[str], as_of: Optional[str]) -> bool:
    if not deadline:
        return False
    try:
        dl = datetime.strptime(deadline[:10], "%Y-%m-%d")
        ref = datetime.strptime(as_of[:10], "%Y-%m-%d") if as_of else datetime.now(CST)
        return dl.date() < ref.date()
    except (ValueError, TypeError):
        return False
