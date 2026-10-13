"""缺陷定级与处置建议（W2）——纯计算，无 LLM、无 IO。

规则内核迁移自版本 C Skill 06《处罚裁量器》，业务参数整体替换：

| 原（供应商处罚域）      | 现（内控审计域）                    |
|----------------------|----------------------------------|
| 罚款 20000-50000     | 问责/整改/移交等处置措施（不设金额）   |
| 违规等级 A/B/C/D     | 重大 / 重要 / 一般 / 提示           |
| 主观过错系数          | 保留（故意/重大过失/一般过错/不可抗力）|
| 历史系数（屡犯1.5）   | 保留（往期未整改次数累加）           |
| 影响范围系数          | 保留（局部/中等/广泛/系统性）        |
| 整改减轻              | 保留（复查通过后减轻）               |

关键差异：内控审计**不出具罚款金额**，输出的是处置与问责建议，且涉及问责/移交的一律
标记 requires_human_review=True（版本 D 项目问答 Q1：所有审批节点必须人工确认）。

三条硬规则（边界案例内核）：
  - EC-36 不可抗力：主观过错系数 0.5，减轻或免除
  - EC-35 屡犯：历史系数累加，上限 1.5，按上限从重
  - EC-37 多违规并存：**按最严重定级**，其余列为从重情节，不做系数叠乘
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence

SCHEMA_VERSION = "1.0.0"
CST = timezone(timedelta(hours=8))


def _now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()

# 主观过错系数
SUBJECTIVE_FAULT: Dict[str, float] = {
    "故意": 1.5,
    "重大过失": 1.2,
    "一般过错": 1.0,
    "无过错": 0.6,
    "不可抗力": 0.5,     # EC-36
    "无法判断": 1.0,
}

# 影响范围系数
IMPACT_SCOPE: Dict[str, float] = {
    "局部": 0.8,
    "中等": 1.0,
    "广泛": 1.3,
    "系统性": 1.5,
    "无法判断": 1.0,
}

# 历史系数：往期同类问题未整改次数 → 系数（EC-35）
HISTORY_STEP = 0.15
HISTORY_MAX = 1.5
# 整改减轻系数（EC-38）
RECTIFICATION_RELIEF = 0.8

# 定级阈值（作用于综合分值）
LEVEL_THRESHOLDS = [
    (2.0, "重大"),
    (1.3, "重要"),
    (0.9, "一般"),
    (0.0, "提示"),
]

# 等级 → 主处置建议
PRIMARY_ACTION: Dict[str, str] = {
    "重大": "立即整改并上报",
    "重要": "限期整改",
    "一般": "限期整改",
    "提示": "纳入持续监控",
    "待定": "待人工判定",
}

# 需人工审批的处置类型
HUMAN_APPROVAL_ACTIONS = {"问责处理", "移交纪检监察", "移交司法机关", "立即整改并上报"}

# 升级路径
ESCALATION_PATH: Dict[str, str] = {
    "重大": "升级至董事会/审计委员会",
    "重要": "升级至管理层",
    "一般": "升级至审计负责人",
    "提示": "无",
    "待定": "升级至审计负责人",
}


@dataclass
class Violation:
    """单个违规/缺陷事项。severity_hint 用于多违规并存时取最严重。"""
    name: str
    severity_hint: str = ""      # 重大 / 重要 / 一般
    description: str = ""


def history_coefficient(count: int) -> float:
    """往期同类问题次数 → 历史系数。首次为 1.0，累加至上限 1.5。"""
    if not isinstance(count, int) or count <= 0:
        return 1.0
    return min(HISTORY_MAX, round(1.0 + HISTORY_STEP * count, 2))


def _level_from_score(score: float) -> str:
    for th, name in LEVEL_THRESHOLDS:
        if score >= th:
            return name
    return "提示"


def _sev_rank(name: str) -> int:
    return {"重大": 3, "重要": 2, "一般": 1}.get(name, 0)


def decide(*, violations: Sequence[Violation] = (),
           subjective_fault: str = "一般过错",
           history_count: int = 0,
           impact_scope: str = "中等",
           rectified: Optional[bool] = None,
           base_score: float = 1.0,
           entity_name: str = "", entity_id: str = "",
           case_id: str = "", related_defect_ids: Optional[Sequence[str]] = None,
           description: str = "") -> Dict[str, Any]:
    """计算定级与处置建议。

    Args:
        violations: 违规/缺陷事项；多项并存时按最严重定级，其余列为从重情节
        subjective_fault: 主观过错类型，见 SUBJECTIVE_FAULT
        history_count: 往期同类问题未整改次数
        impact_scope: 影响范围，见 IMPACT_SCOPE
        rectified: True=已整改并复查通过（减轻）；None=未知；False=未整改
        base_score: 事项本身的基准严重度分值（默认 1.0）
    """
    subj = float(SUBJECTIVE_FAULT.get(subjective_fault, 1.0))
    hist = history_coefficient(history_count)
    impact = float(IMPACT_SCOPE.get(impact_scope, 1.0))
    relief = RECTIFICATION_RELIEF if rectified is True else None

    combined = base_score * subj * hist * impact
    if relief is not None:
        combined *= relief

    vs = list(violations)
    # 多违规并存：按最严重定级（EC-37），其余为从重情节
    hint_rank = max((_sev_rank(v.severity_hint) for v in vs), default=0)
    hint_level = {3: "重大", 2: "重要", 1: "一般"}.get(hint_rank, "")

    computed = _level_from_score(combined)
    # 取两者中更严重者，避免系数计算把明显重大的事项压低
    level = computed
    if hint_level and _sev_rank(hint_level) > _sev_rank(computed):
        level = hint_level

    aggravating: List[str] = []
    mitigating: List[str] = []
    for v in vs:
        if hint_level and v.severity_hint != hint_level:
            aggravating.append(f"并存事项：{v.name}（{v.severity_hint or '未定级'}）")
    if history_count > 0:
        aggravating.append(f"往期同类问题 {history_count} 次未整改，历史系数 {hist}")
    if subjective_fault in ("故意", "重大过失"):
        aggravating.append(f"主观过错为{subjective_fault}，系数 {subj}")
    if impact_scope in ("广泛", "系统性"):
        aggravating.append(f"影响范围{impact_scope}，系数 {impact}")
    if subjective_fault == "不可抗力":
        mitigating.append("属不可抗力，主观过错系数 0.5（EC-36）")
    if rectified is True:
        mitigating.append(f"已整改并复查通过，减轻系数 {relief}（EC-38）")
    if history_count == 0:
        mitigating.append("未查到往期同类问题，按首次处理")

    primary = PRIMARY_ACTION.get(level, "待人工判定")
    requires_human = primary in HUMAN_APPROVAL_ACTIONS or level == "待定"

    return {
        "output_type": "disposition",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "status": "partial" if (subjective_fault == "无法判断" or impact_scope == "无法判断"
                                or not vs or not description) else "ok",
        "case_info": {
            "case_id": case_id or None,
            "entity_id": entity_id or None,
            "entity_name": entity_name,
            "description": description or "；".join(v.name for v in vs),
            "related_defect_ids": list(related_defect_ids or []),
        },
        "assessment": {
            "subjective_fault": subjective_fault,
            "subjective_coefficient": subj,
            "history_count": max(0, int(history_count)),
            "history_coefficient": hist,
            "impact_scope": impact_scope,
            "impact_coefficient": impact,
            "rectification_coefficient": relief,
            "combined_score": round(combined, 3),
            "aggravating_factors": aggravating,
            "mitigating_factors": mitigating,
        },
        "disposition": {
            "level": level,
            "level_name": {"重大": "重大缺陷", "重要": "重要缺陷",
                           "一般": "一般缺陷", "提示": "关注事项",
                           "待定": "待定"}.get(level, level),
            "primary_action": primary,
            "additional_actions": [],
            "financial_impact": None,
            "deadline": None,
        },
        "legal_basis": [],
        "escalation": {
            "required": requires_human,
            "target_role": "审计负责人" if requires_human else None,
            "reason": (f"定级为{level}且主处置为「{primary}」，须人工审批"
                       if requires_human else None),
            "path": ESCALATION_PATH.get(level, "无"),
        },
        "requires_human_review": requires_human,
        "human_review_reason": (f"主处置「{primary}」涉及问责或上报，须人工审批"
                                if requires_human else None),
        "caveats": [],
    }
