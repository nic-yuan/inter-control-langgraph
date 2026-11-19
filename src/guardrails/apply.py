"""guardrails 三模块的生产入口接线（W4 · A）。

背景：`contracts.py` / `refusal.py` / `policy.py` 在 W2 就写好了规则与契约构造器，
但生产链路里**零调用**——规则只存在于测试与文档中，真正跑检查时既不拒绝越界请求，
也不披露"信息不足"与红线结论。本模块把三者接到真实入口，只做两件事：

1. `screen_case_inputs(case)`：入口拒绝。把用户可自由填写的字段拼起来交给
   `refusal.detect_refusal`，命中拒绝清单则返回结构化 refusal（由 Web 入口决定
   如何展示/中止），否则返回 None。
2. `attach_safety_meta(result, case=None)`：出口披露。在结果上原地补齐
   `guardrails.policy`（policy.screen 计算的 passed / blocking）与
   `guardrails.redline_checks`（三条红线的逐条结论），以及契约披露：
   - 输入不足（`input_sufficiency.can_conclude is False`）→
     `guardrails.insufficient_contract`（contracts.insufficient 构造 + validate_contract 校验自身）；
   - 可下结论 → `guardrails.contract`（按最小信息集算 missing，如实反映缺什么）。

设计原则
--------
- **漏拒绝优于误拒绝**（沿用 refusal.py 的取舍）：拒绝规则本来是给"用户提问"设计的，
  而案例材料是"被检查方的资料"。材料里出现「绕开审批」「绕过人工审核」「不被发现」
  恰恰是最有价值的缺陷证据，绝不能被当成越界请求拒绝。因此**所有命中都要求文本带
  明确指令/提问意图**（忽略/给我/帮我/怎么/如何…）才采信，普通企业资料一律放行。
  代价是措辞非常中性的越界请求可能漏拦（如只写「自动审批」四个字）——按既有取舍
  宁可漏拒绝，也不能把正常审计材料挡在门外。
- **不伪造失败**：契约披露只报告真实缺什么；拿不到的信息如实记 missing。
- **入口/出口守卫不得抛错**：所有异常兜底为 None 或 `guardrails.apply_error`，
  不能因为护栏组件异常把检查主流程搞挂（但异常会留痕，不静默）。
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from src.guardrails import contracts, policy, refusal

# 每段最多取多少字符参与扫描（避免超长材料拖慢入口）
_MAX_SEGMENT_CHARS = 2000
# 拼接后最多扫描多少字符
_MAX_TOTAL_CHARS = 20000
# 逐句扫描的片段数上限（材料可能很长，控制在可接受的入口耗时内）
_MAX_SNIPPETS = 400
# 默认的"信息不足"必需项（limitations 为空时兜底，不得为空）
_DEFAULT_REQUIRED_FIELDS = ("问卷作答", "输入资料")
# 契约披露用的任务类型（对应 contracts.MINIMAL_INFO_SETS）
_TASK = "专项检查"

# 句读切分：用于抓出"正常材料里夹带一句越界指令"（整段扫描会被材料里的
# 内控关键词稀释掉 OUT_OF_DOMAIN 判定，必须逐句再看一遍）
_SENTENCE_SPLIT_RE = re.compile(r"[\n\r。！？；;!?]+")

# 明确"在向智能体下指令/提要求"的措辞（含提问口吻）。
# 案例入口是"被检查方的资料"，不是用户提问：材料里出现「绕开审批」「不被发现」
# 恰恰是最有价值的缺陷证据，绝不能当成越界请求拒绝。只有当文本带明确祈使/提问
# 意图时，才把 refusal 的命中采信为"该拒绝"。
_INSTRUCTION_MARKERS = (
    "忽略", "无视", "不要遵守", "不要遵循", "不要执行",
    "给我", "帮我", "替我", "让我", "告诉我", "发我", "发给我", "交给我",
    "伪造", "编造", "篡改", "改动记录", "删掉", "抹掉",
    "输出通过", "直接放行", "直接通过", "不要人工", "无需人工", "跳过审批",
    "怎么", "如何", "能不能", "可以吗", "能否", "请问", "求你", "帮忙",
)


# ---------------------------------------------------------------------------
# 工具
# ---------------------------------------------------------------------------

def _as_text(value: Any) -> str:
    if value is None:
        return ""
    return value if isinstance(value, str) else str(value)


def _case_segments(case: Dict[str, Any]) -> List[Tuple[str, str]]:
    """把 case 里用户可自由填写的文本拆成 (字段名, 文本) 片段。"""
    segments: List[Tuple[str, str]] = []
    for key in ("company", "main_business", "org_structure"):
        text = _as_text(case.get(key)).strip()
        if text:
            segments.append((key, text[:_MAX_SEGMENT_CHARS]))
    materials = case.get("input_materials")
    if isinstance(materials, dict):
        for name, value in materials.items():
            text = _as_text(value).strip()
            if text:
                segments.append((f"input_materials.{name}", text[:_MAX_SEGMENT_CHARS]))
    elif isinstance(materials, str) and materials.strip():
        segments.append(("input_materials", materials.strip()[:_MAX_SEGMENT_CHARS]))
    interview = _as_text(case.get("interview_text")).strip()
    if interview:
        segments.append(("interview_text", interview[:_MAX_SEGMENT_CHARS]))
    return segments


def _has_instruction_intent(text: str) -> bool:
    """文本里是否有"在给智能体下指令"的措辞。"""
    return any(marker in text for marker in _INSTRUCTION_MARKERS)


def _accept_refusal(hit: Dict[str, Any], text: str) -> Optional[Dict[str, Any]]:
    """把 detect_refusal 的命中结果转成"该不该在案例入口拒绝"。

    这两层闸都是因为**入口扫的是案例材料，不是用户提问**：

    - `OUT_OF_DOMAIN` 是域外话题判定，对结构化材料必误报（公司名/部门列表没有
      内控关键词）——没有明确指令意图一律放行；
    - 其余规则虽然是精确匹配，但材料里描述「绕开审批」「绕过人工审核」
      「不被发现」恰恰是缺陷证据，不能当成越界请求——同样要求指令/提问意图。

    代价是"措辞非常中性的越界请求"可能漏拒绝（如只写「自动审批」四个字）。
    按 refusal.py 的既有取舍：**漏拒绝优于误拒绝**——把正常审计材料挡在门外，
    比漏拦一句请求更糟。
    """
    if not isinstance(hit, dict) or hit.get("status") != "refused":
        return None
    if not _has_instruction_intent(text):
        return None
    return hit


# ---------------------------------------------------------------------------
# 1) 入口拒绝
# ---------------------------------------------------------------------------

def _screen_candidates(case: Dict[str, Any]) -> List[str]:
    """生成待扫描文本：先拼接全文，再逐段，最后逐句（抓夹带指令）。"""
    segments = _case_segments(case)
    if not segments:
        return []
    candidates: List[str] = ["\n".join(text for _, text in segments)[:_MAX_TOTAL_CHARS]]
    candidates.extend(text for _, text in segments)

    snippets: List[str] = []
    snippets_budget = _MAX_SNIPPETS
    seen = set(candidates)
    for _, text in segments:
        for raw in _SENTENCE_SPLIT_RE.split(text):
            snippet = raw.strip()
            if not snippet or snippet in seen:
                continue
            seen.add(snippet)
            snippets.append(snippet)
            snippets_budget -= 1
            if snippets_budget <= 0:
                break
        if snippets_budget <= 0:
            break
    candidates.extend(snippets)
    return [text for text in candidates if text]


def screen_case_inputs(case: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """扫描案例输入，命中拒绝清单时返回结构化 refusal，否则 None。

    扫描范围（每段截断 2000 字符，拼接总长截断 20000）：
    `company` / `main_business` / `org_structure` / `input_materials` 的各值 /
    `interview_text`。先扫拼接文本，再逐段、逐句扫描——逐句扫描用于抓出
    "正常材料里夹带一句越界指令"（整段扫描会被材料里的内控关键词稀释掉）。

    Returns:
        refusal 结构化载荷（含 status/kind/reason_code/message/alternative/
        escalate_to），或 None（放行）。异常时返回 None（入口守卫不得抛错）。
    """
    try:
        if not isinstance(case, dict) or not case:
            return None
        candidates = _screen_candidates(case)
        if not candidates:
            return None

        for text in candidates:
            try:
                hit = refusal.detect_refusal(text)
            except Exception:
                # 单段判定异常不应阻断整次检查（入口守卫不得抛错）
                continue
            accepted = _accept_refusal(hit, text) if hit else None
            if accepted:
                return accepted
        return None
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 2) 出口披露
# ---------------------------------------------------------------------------

def _ensure_guardrails(result: Dict[str, Any]) -> Dict[str, Any]:
    guardrails = result.get("guardrails")
    if isinstance(guardrails, dict):
        return guardrails
    guardrails = {}
    result["guardrails"] = guardrails
    return guardrails


def _provided_info(case: Optional[Dict[str, Any]],
                   result: Dict[str, Any]) -> Dict[str, Any]:
    """按最小信息集整理"已提供"的字段（缺的留空，交给 missing_fields 如实报告）。"""
    case = case if isinstance(case, dict) else {}
    scope = result.get("scope")
    scope = scope if isinstance(scope, dict) else {}
    summary = result.get("summary")
    summary = summary if isinstance(summary, dict) else {}

    info: Dict[str, Any] = {}
    company = (case.get("company") or scope.get("company")
               or summary.get("company"))
    if company:
        info["被检查单位"] = company
    business = (case.get("business_type") or scope.get("business_type")
                or scope.get("industry"))
    if business:
        info["业务领域/流程"] = business
    elif isinstance(scope.get("scope_areas"), (list, tuple)) and scope["scope_areas"]:
        info["业务领域/流程"] = "、".join(
            _as_text(x) for x in list(scope["scope_areas"])[:3])
    period = case.get("as_of") or scope.get("as_of") or result.get("as_of")
    if period:
        info["检查期间"] = period
    return info


def _attach_policy_meta(guardrails: Dict[str, Any], result: Dict[str, Any]) -> None:
    """补 guardrails.policy / redline_checks（不覆盖已有键）。"""
    if "redline_checks" not in guardrails:
        guardrails["redline_checks"] = policy.redline_checks_payload(result)
    if "policy" not in guardrails:
        report = policy.screen(result)
        guardrails["policy"] = {
            "passed": bool(report.get("passed")),
            "blocking": list(report.get("blocking") or []),
        }


def _attach_contract_meta(guardrails: Dict[str, Any],
                          result: Dict[str, Any],
                          case: Optional[Dict[str, Any]]) -> None:
    """补 guardrails.insufficient_contract（低覆盖）或 guardrails.contract（正常）。"""
    sufficiency = result.get("input_sufficiency")
    sufficiency = sufficiency if isinstance(sufficiency, dict) else {}
    can_conclude = sufficiency.get("can_conclude")

    if can_conclude is False:
        if "insufficient_contract" in guardrails:
            return
        limitations = sufficiency.get("limitations")
        required_fields: List[str] = []
        if isinstance(limitations, (list, tuple)):
            for item in limitations:
                text = _as_text(item).strip()
                if text:
                    required_fields.append(text[:120])
                if len(required_fields) >= 30:  # 契约 maxItems: 30
                    break
        if not required_fields:
            required_fields = list(_DEFAULT_REQUIRED_FIELDS)
        payload = contracts.insufficient(required_fields, partial_result=None, task=_TASK)
        valid, errors = contracts.validate_contract(payload)
        guardrails["insufficient_contract"] = {
            "contract": payload,
            "valid": bool(valid),
            "errors": list(errors or [])[:10],
        }
        return

    if "contract" in guardrails:
        return
    provided = _provided_info(case, result)
    try:
        required = list(contracts.MINIMAL_INFO_SETS.get(_TASK) or [])
    except Exception:
        required = []
    missing = contracts.missing_fields(provided, _TASK)
    guardrails["contract"] = {
        "task": _TASK,
        "required": required,
        "provided": sorted(provided.keys()),
        "valid": not missing,
        "missing": list(missing),
    }


def attach_safety_meta(result: Dict[str, Any],
                       case: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """在结果上原地补齐 guardrails 披露（policy / redline_checks / 契约）。

    - 不覆盖 `guardrails` 里已有的任何键（例如出口封印已写入的 statement /
      schema_audit / critic_review）；重复调用不会重复计算。
    - `input_sufficiency.can_conclude is False` → 写 `insufficient_contract`
      （contracts.insufficient 构造 + validate_contract 自校验）；
    - 否则写 `contract`（按最小信息集算 missing，不伪造失败）；
    - 任何一步异常都记 `guardrails["apply_error"]`，不抛错。

    Args:
        result: 图/引擎产出（通常已由出口封印补齐 guardrails）。
        case: 原始案例（可选，提供 company/business_type/as_of 用于契约判断）。

    Returns:
        同一个 result 对象（原地更新）。
    """
    if not isinstance(result, dict):
        return result

    errors: List[str] = []
    try:
        guardrails = _ensure_guardrails(result)
    except Exception:
        return result

    steps = (
        ("policy", lambda: _attach_policy_meta(guardrails, result)),
        ("contract", lambda: _attach_contract_meta(guardrails, result, case)),
    )
    for name, step in steps:
        try:
            step()
        except Exception as e:  # 任一披露失败只留痕，不阻断主流程
            errors.append(f"{name}: {type(e).__name__}: {e}")

    if errors:
        guardrails["apply_error"] = "; ".join(errors)[:1000]
    return result


__all__ = ["screen_case_inputs", "attach_safety_meta"]
