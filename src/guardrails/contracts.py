"""insufficient / partial 契约构造器与校验（W2）。

来源：版本 C《信息不足处理指南》3.1 / 3.2 通用输出格式，迁移至内控审计域并工程化：
构造器保证"想违规输出也构造不出来"，校验器保证"外部输出必须守约"。

硬约束（由 Schema 与不变量双重保证）：
  1. status=insufficient 必须给出 required_fields 与 ask_user，二者不得为空
  2. status 为 insufficient/partial 时 confidence 上限 0.8（红线 R2）
  3. skipped_checks 的 reason 必须是受控枚举，禁止自由文本掩盖问题
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .redlines import LOW_INFO_CONFIDENCE_CEILING
from .schemas import validate_output

SCHEMA_VERSION = "1.0.0"
CST = timezone(timedelta(hours=8))

# 跳过原因受控枚举（与 insufficient.schema.json 保持一致）
SKIPPED_REASONS = ("数据不可用", "信息不足", "证据未获取", "超出知识库范围", "需人工判断")

# 内控审计域最小信息集：业务环节 → 缺什么就不能出结论
MINIMAL_INFO_SETS: Dict[str, List[str]] = {
    "专项检查": ["被检查单位", "业务领域/流程", "检查期间"],
    "缺陷定性": ["缺陷事实描述", "涉及流程/制度", "支撑证据"],
    "风险评分": ["评估主体", "至少一个维度数据"],
    "处置建议": ["违规/缺陷事实描述", "责任主体"],
    "资产损失认定": ["损失类型", "损失金额或计量口径", "证据材料"],
    "整改跟踪": ["整改措施", "责任部门", "整改期限"],
}

# 标准追问话术（版本 C《统一输出标准》2.2，业务参数替换为内控域）
ASK_TEMPLATES: Dict[str, str] = {
    "被检查单位": "请提供被检查单位的全称（含所属集团/控股关系）。",
    "业务领域/流程": "请说明本次检查覆盖的业务领域或具体流程，例如采购管理、资金管理、销售管理。",
    "检查期间": "请明确检查期间（起止日期）及检查基准日。",
    "缺陷事实描述": "请描述缺陷事实：发生了什么、在哪一环节、涉及哪些单据或系统记录。",
    "涉及流程/制度": "请指明该事项对应的内部制度条款或流程节点。",
    "支撑证据": "请提供支撑证据，例如制度文本、审批记录、台账、访谈记录或抽样底稿。",
    "评估主体": "请提供需要评估的主体名称（企业、业务域或流程）。",
    "至少一个维度数据": "至少一个评分维度的数据不可用，请补充问卷结果、抽样记录或历史缺陷数据。",
    "责任主体": "请提供责任主体的名称或岗位，涉及多部门时请分别列明。",
    "损失类型": "请说明资产损失类型（现金、存货、固定资产、应收款项等）。",
    "损失金额或计量口径": "请提供损失金额及其计量口径（账面价值/评估值/实际损失额）。",
    "证据材料": "建议补充以下证据材料：资产盘点表、报废审批、保险合同、司法文书或专项审计报告。",
    "整改措施": "请明确拟采取的整改措施，避免仅写「加强管理」这类不可验证表述。",
    "责任部门": "请指定整改责任部门与责任人。",
    "整改期限": "请给出整改完成期限（具体日期）。",
}


def _now_iso() -> str:
    return datetime.now(CST).replace(microsecond=0).isoformat()


def _ask_for(field: str) -> str:
    return ASK_TEMPLATES.get(field, f"请补充：{field}")


def missing_fields(provided: Dict[str, Any], task: str = "专项检查") -> List[str]:
    """按最小信息集计算缺失字段。

    Args:
        provided: 已提供的信息字典，键为字段名，值为空/None 视为未提供
        task: 任务类型，对应 MINIMAL_INFO_SETS 的键
    Returns:
        缺失字段清单；未登记的任务类型返回空清单（不阻塞）
    """
    required = MINIMAL_INFO_SETS.get(task)
    if not required:
        return []
    return [f for f in required if not provided.get(f)]


def insufficient(required_fields: Sequence[str],
                 ask_user: Optional[Sequence[str]] = None,
                 *, partial_result: Optional[Dict[str, Any]] = None,
                 confidence: Optional[float] = None,
                 caveats: Optional[Sequence[str]] = None,
                 task: str = "") -> Dict[str, Any]:
    """构造 status=insufficient 的标准输出。

    Args:
        required_fields: 必须补充的字段清单，不得为空
        ask_user: 追问话术；留空时按 ASK_TEMPLATES 自动生成
        partial_result: 已有信息下的部分结果（不含推断性结论）
        confidence: 置信度；超过 0.8 会被强制压到 0.8（红线 R2）
    Raises:
        ValueError: required_fields 为空
    """
    fields = [f for f in required_fields if f]
    if not fields:
        raise ValueError("insufficient 必须给出至少一个 required_fields，否则应走正常输出")
    asks = list(ask_user) if ask_user else [_ask_for(f) for f in fields]
    conf = LOW_INFO_CONFIDENCE_CEILING if confidence is None else min(float(confidence),
                                                                      LOW_INFO_CONFIDENCE_CEILING)
    return {
        "output_type": "insufficient",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "status": "insufficient",
        "confidence": conf,
        "confidence_note": "信息不足，结论仅为基于已有信息的提示，不具结论效力",
        "required_fields": fields,
        "ask_user": asks,
        "partial_result": partial_result,
        "caveats": list(caveats or []),
        "requires_human_review": False,
    }


def partial(completed_checks: Sequence[str],
            skipped_checks: Sequence[Dict[str, Any]],
            result: Optional[Dict[str, Any]] = None,
            *, confidence: Optional[float] = None,
            caveats: Optional[Sequence[str]] = None) -> Dict[str, Any]:
    """构造 status=partial 的标准输出。

    Args:
        completed_checks: 已完成检查项
        skipped_checks: 跳过项，每项形如 {"item": ..., "reason": <受控枚举>}
        result: 部分结果
    Raises:
        ValueError: skipped_checks 的 reason 不在受控枚举内
    """
    normalized: List[Dict[str, Any]] = []
    for s in skipped_checks:
        item = dict(s)
        reason = item.get("reason")
        if reason not in SKIPPED_REASONS:
            raise ValueError(f"跳过原因 {reason!r} 不在受控枚举 {SKIPPED_REASONS} 内；"
                             f"禁止用自由文本掩盖问题")
        normalized.append(item)
    conf = LOW_INFO_CONFIDENCE_CEILING if confidence is None else min(float(confidence),
                                                                      LOW_INFO_CONFIDENCE_CEILING)
    return {
        "output_type": "insufficient",
        "schema_version": SCHEMA_VERSION,
        "generated_at": _now_iso(),
        "status": "partial",
        "confidence": conf,
        "confidence_note": "部分检查未完成，结论仅具参考性，补齐后须重新评估",
        "completed_checks": list(completed_checks),
        "skipped_checks": normalized,
        "partial_result": result,
        "caveats": list(caveats or []) + [f"{len(normalized)} 项检查未完成，结论不完整"],
        "requires_human_review": True,
        "human_review_reason": "存在未完成的检查项，使用前须人工确认覆盖范围",
    }


def validate_contract(payload: Dict[str, Any]) -> Tuple[bool, List[str]]:
    """契约校验 = Schema 校验 + 业务不变量。返回 (是否通过, 错误清单)。"""
    ok, errors = validate_output(payload, "insufficient")
    if not isinstance(payload, dict):
        return ok, errors

    status = payload.get("status")
    conf = payload.get("confidence")

    if status == "insufficient":
        if not payload.get("required_fields"):
            errors.append("status=insufficient 必须给出非空 required_fields")
        if not payload.get("ask_user"):
            errors.append("status=insufficient 必须给出非空 ask_user")
        if payload.get("partial_result") and any(
                m in str(payload.get("partial_result")) for m in ("确认", "必然", "一定")):
            errors.append("insufficient 的 partial_result 出现确定性措辞，违反红线 R3")
    elif status == "partial":
        if not payload.get("completed_checks"):
            errors.append("status=partial 必须给出 completed_checks")
        for i, s in enumerate(payload.get("skipped_checks") or []):
            if s.get("reason") not in SKIPPED_REASONS:
                errors.append(f"skipped_checks[{i}].reason 不在受控枚举内：{s.get('reason')!r}")

    if status in ("insufficient", "partial") and isinstance(conf, (int, float)):
        if conf > LOW_INFO_CONFIDENCE_CEILING:
            errors.append(f"status={status} 时 confidence={conf} 越过 "
                          f"{LOW_INFO_CONFIDENCE_CEILING} 上限，违反红线 R2")

    return (not errors), errors
