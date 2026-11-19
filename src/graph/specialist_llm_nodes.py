"""
LLM 增强节点 — 将老管道 4 个 Agent 的 prompt 资产接入 S0–S8 专项检查流程。

每个节点在确定性引擎产出后运行，提供白话解读 / 建议增强 / 报告润色，
不替代确定性引擎，只做增强层。

节点：
  llm_risk_node           S4 后：对缺陷表做白话风险解读（双 LLM 并行：保守×务实）
  llm_rectification_node  S5 后：增强整改措施（成功标准 + 降级方案 + 白话）
  llm_followup_node       S7 前：白话报告 + 跨境"今日动作清单"
  llm_checklist_node      S0 后：按业务类型补充检查项
"""

import json
import concurrent.futures
from typing import Dict, List, Any, Optional

from src.state import ComplianceCheckState
from src.llm.deepseek_client import chat_json, chat_text, _DS_MODEL
from src.llm.audit import llm_node
from src.knowledge import (
    get_knowledge_for_business_type,
    get_risk_assessment_guide,
    get_control_activities_guide,
    get_coso_checklist_guide,
    get_risk_clauses_for_business_type,
    get_regulations_for_business_type,
    regulations_for_profile,   # W1：合并后的制度库画像匹配
    is_crossborder,
    get_crossborder_system_intro,
)
from src.utils.logger import get_logger
from datetime import datetime

logger = get_logger(__name__)

# ---------------------------------------------------------------------------
# 通用工具
# ---------------------------------------------------------------------------


def _defects_to_text(defects: List[Dict[str, Any]]) -> str:
    """将缺陷表转为 LLM 可读文本。"""
    if not defects:
        return "（无缺陷）"
    lines = []
    for i, d in enumerate(defects, 1):
        # 未量化时不得把 None 渲染成 0 —— 0 会被 LLM 读成"已评估为无损失"
        loss = d.get("loss_amount")
        loss_text = f"{loss:.0f} 万元" if loss else "未量化（未取得金额依据）"
        lines.append(
            f"{i}. [{d.get('severity', '未分级')}] {d.get('area', '')} — "
            f"{d.get('description', '')} "
            f"(依据: {d.get('basis', '未提供')}, 损失估计: {loss_text})"
        )
    return "\n".join(lines)


# 输入资料标签映射（用于 LLM 上下文）
_INPUT_LABELS = {
    "org_chart": "组织架构图+部门职责",
    "job_description": "岗位说明书+权限指引表",
    "policy_manual": "制度汇编/内控手册",
    "business_process": "业务流程图+系统说明",
    "major_decision_rules": "三重一大议事规则",
    "contract_registry": "合同台账+供应商名录",
    "asset_inventory": "资产盘点报告",
    "budget_execution": "预算执行情况",
    "bank_reconciliation": "银行对账单/调节表",
    "prior_ic_report": "最近内控评价报告",
    "audit_reports": "内外审计报告+整改",
    "board_minutes": "董事会/总办会纪要",
    "prior_defect_log": "上期缺陷整改台账",
}


def _materials_to_text(materials: Dict[str, str]) -> str:
    """将用户填写的输入资料转为 LLM 可读文本。"""
    if not materials:
        return "（用户未提供任何输入资料，请基于通用内控知识进行评估）"
    lines = ["用户已提供以下资料："]
    for key, content in materials.items():
        label = _INPUT_LABELS.get(key, key)
        # 截断过长的内容，避免 prompt 膨胀
        preview = content[:500] + ("…" if len(content) > 500 else "")
        lines.append(f"- 【{label}】{preview}")
    missing = [label for key, label in _INPUT_LABELS.items() if key not in materials]
    if missing:
        lines.append(f"\n用户未提供的资料（评估时需注意信息缺口）：{', '.join(missing)}")
    return "\n".join(lines)


def _measures_to_text(measures: List[Dict[str, Any]]) -> str:
    """将整改措施表转为 LLM 可读文本。"""
    if not measures:
        return "（无整改措施）"
    lines = []
    for m in measures:
        lines.append(
            f"- [{m.get('id', '?')}] {m.get('measure', '')} "
            f"(责任人: {m.get('responsible', '未定')}, 截止: {m.get('deadline', '未定')})"
        )
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# 1. 风险评估增强节点（S4 后）
# ---------------------------------------------------------------------------

RISK_SYSTEM_PROMPT = """你是一位专业的内部控制风险评估专家（CPA/CISA）。
你正在复核一份内控专项检查的缺陷认定结果，需要为每个缺陷补充白话风险解读。

{persona}

【专业知识】
{risk_guide}
{coso_knowledge}
{risk_clauses}
{regulations}

【用户提供的输入资料】
{input_materials}

【风险评估三维度】
1. 发生可能性：
   - 高：频繁发生或有充分证据表明很可能发生（概率 > 60%）
   - 中：偶尔发生或有一定可能性（概率 20%-60%）
   - 低：罕见发生或不太可能发生（概率 < 20%）
2. 影响程度：
   - 严重：导致重大损失（>500万）或严重违规
   - 较大：导致较大损失（100-500万）或明显违规
   - 一般：导致一定损失（10-100万）或部分影响
   - 轻微：影响较小（<10万）或可忽略
3. 可控程度：可控 / 部分可控 / 不可控

【综合风险等级判定矩阵】
              影响严重    影响较大    影响一般    影响轻微
可能性高        高          高          中          中
可能性中        高          中          中          低
可能性低        中          中          低          低

【五步推理法】
第一步：回顾每个缺陷的具体描述与**已认定的等级**（等级不可改写，见下方禁令）
第二步：识别控制缺陷的成因和扩散可能性
第三步：逐条评估每个缺陷的可能性、影响和可控程度
第四步：综合计算整体风险水平
第五步：用白话写出每个缺陷的风险解读（商家能看懂的语言）

【你不得做的事（违反即为不合格输出）】
- **不得改写缺陷等级**。每条缺陷的等级（重大/重要/一般）已由检查引擎按证据规则
  判定，并随清单给出；你的解读必须沿用，**不得把"重要"写成"重大"、也不得自行降级**。
  这是真实模型实测抓到过的错误：引擎判"重要"，模型在理由里写成"……的重大缺陷"，
  读者会以为该公司存在重大缺陷 —— 属于最严重的一类失真。
- **不得输出具体金额**。不要写"可能导致损失约XX万元"，也不要用臆测的金额
  去推断影响程度；金额须来自可核实的凭证，否则等于凭空定级。
- `overall_risk_level` 与 `interpretations[].risk_level` 是**风险水平（高/中/低）**，
  与缺陷等级（重大/重要/一般）是两套体系，**禁止混用**后者三个词来描述缺陷。

【输出格式】JSON:
{{
  "overall_risk_level": "高/中/低",
  "overall_exposure": "风险敞口描述（50字）",
  "overall_reasoning": "整体评估理由（100字）",
  "interpretations": [
    {{
      "defect_index": 0,
      "defect_area": "领域",
      "risk_level": "高/中/低",
      "probability": "高/中/低",
      "impact": "严重/较大/一般/轻微",
      "plain_explanation": "用白话解释这个缺陷为什么危险、可能导致什么后果（50字）",
      "urgency": "立即整改/1个月内/3个月内"
    }}
  ]
}}"""


def _regulation_context(business_type: str, company: str = "", industry: str = "") -> str:
    """行业法规 + 按画像匹配的适用制度（W1：合并后的 19 份制度库）。

    只列"标题 + 文号"，不灌全文——引用条文时必须回到原文核验（整合原则 P5）。
    """
    base = get_regulations_for_business_type(business_type)
    if not company:
        return base
    try:
        prof = regulations_for_profile(company=company, business_type=business_type,
                                       industry=industry)
    except Exception:
        return base
    if not prof:
        return base
    lines = "\n".join(
        f"- {p['title']}（{p['doc_no'] or '文号未标注'}）"
        f"{'' if p['official'] else '  ⚠️非官方文件，不得作为引用依据'}"
        for p in prof
    )
    return (base + "\n\n【适用制度（按企业画像匹配 · 引用前须核对原文）】\n" + lines)


def _build_risk_system_prompt(business_type: str, materials: Dict[str, str] = None,
                              company: str = "") -> str:
    risk_guide = get_risk_assessment_guide()
    coso_knowledge = get_knowledge_for_business_type(business_type)
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = _regulation_context(business_type, company)

    if is_crossborder(business_type):
        persona = get_crossborder_system_intro(business_type)
    else:
        persona = (
            "你具备以下专业背景：精通COSO框架和中国企业内控规范体系，"
            "擅长识别和分析业务流程中的风险点，能够客观公正地**解读**风险。"
            "（缺陷等级由检查引擎按证据规则判定，你不参与定级，只做解读。）"
        )

    return RISK_SYSTEM_PROMPT.format(
        persona=persona,
        risk_guide=risk_guide,
        coso_knowledge=coso_knowledge,
        risk_clauses=risk_clauses,
        regulations=regulations,
        input_materials=_materials_to_text(materials or {}),
    )


def _call_risk_llm(system_prompt: str, defects_text: str,
                   perspective: str) -> Optional[Dict]:
    """单次 LLM 风险评估调用。"""
    extra = ""
    if perspective == "conservative":
        # 此处原文曾鼓励把风险往高里评，实测证明它会促使模型把"重要"写成"重大"。
        # 保守应当是"把后果与传导路径讲透"，而不是调高缺陷等级：
        # 等级是引擎按证据规则判定的，模型无权上浮。
        extra = ("\n\n【特别注意】请以保守审慎的态度评估。"
                 "保守体现在**充分揭示风险的后果与传导路径**，"
                 "而不是调高缺陷等级 —— 等级由检查引擎判定，你必须沿用，不得上浮。")
    elif perspective == "aggressive":
        extra = "\n\n【特别注意】请以务实的态度评估。只关注真正有实际影响的风险点。"

    try:
        # 审计留痕：标记为 S4 风险评估节点（并行线程各自带上下文）
        with llm_node("S4 风险评估"):
            return chat_json([
                {"role": "system", "content": system_prompt + extra},
                {"role": "user", "content": f"""请复核以下缺陷认定结果，为每条缺陷补充白话风险解读。

【缺陷清单】
{defects_text}

【硬性约束】清单中每条缺陷的 severity 字段是检查引擎的判定结果，
你的解读必须沿用该等级，不得改写成更高或更低的等级
（尤其不得把"重要"写成"重大"）。

请按五步推理法分析，直接输出 JSON。"""},
            ], temperature=0.2, max_tokens=4096)
    except Exception as e:
        logger.warning("LLM 风险评估（%s）失败: %s", perspective, e)
        return None


def _merge_risk_results(results: list) -> Dict:
    """合并保守+务实的并行评估结果。保守策略：取最高风险等级。"""
    valid = [r for r in results if r is not None]
    if not valid:
        return {"overall_risk_level": "未知", "overall_exposure": "评估失败", "interpretations": []}
    if len(valid) == 1:
        return valid[0]

    risk_order = {"高": 3, "中": 2, "低": 1, "未知": 0}
    merged_level = max(
        (r.get("overall_risk_level", "未知") for r in valid),
        key=lambda x: risk_order.get(x, 0)
    )

    # 合并 interpretations（按 defect_index 去重）
    all_interps = []
    seen_idx = set()
    for r in valid:
        for interp in r.get("interpretations", []):
            idx = interp.get("defect_index", -1)
            if idx not in seen_idx:
                seen_idx.add(idx)
                all_interps.append(interp)

    return {
        "overall_risk_level": merged_level,
        "overall_exposure": valid[0].get("overall_exposure", ""),
        "overall_reasoning": valid[0].get("overall_reasoning", ""),
        "interpretations": all_interps,
    }


def llm_risk_node(state: ComplianceCheckState) -> Dict[str, Any]:
    """S4 后：对缺陷表做白话风险解读（双 LLM 并行：保守 + 务实）。"""
    defect_table = state.get("defect_table") or []
    if not defect_table:
        logger.info("LLM 风险评估：无缺陷，跳过")
        return {"llm_risk_assessment": None}

    business_type = state.get("business_type", "通用")
    company = state.get("company", (state.get("scope") or {}).get("company", ""))
    defects_text = _defects_to_text(defect_table)
    materials = state.get("input_materials", {})
    system_prompt = _build_risk_system_prompt(business_type, materials, company)

    logger.info("LLM 风险评估：启动双 LLM 并行（保守 + 务实），缺陷数 %d", len(defect_table))

    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(_call_risk_llm, system_prompt, defects_text, "conservative"),
            executor.submit(_call_risk_llm, system_prompt, defects_text, "aggressive"),
        ]
        results = [f.result() for f in concurrent.futures.as_completed(futures)]

    merged = _merge_risk_results(results)
    logger.info("LLM 风险评估完成：综合等级=%s，解读 %d 条",
                merged.get("overall_risk_level"), len(merged.get("interpretations", [])))
    return {"llm_risk_assessment": merged}


# ---------------------------------------------------------------------------
# 2. 整改措施增强节点（S5 后）
# ---------------------------------------------------------------------------

RECTIFICATION_SYSTEM_PROMPT = """你是一位专业的内部控制整改规划专家（CPA/CISA）。

{persona}

【专业知识】
{control_guide}
{coso_knowledge}
{risk_clauses}
{regulations}

【用户提供的输入资料】
{input_materials}

【整改措施四类型】
1. 制度完善类：修订或新增制度、完善流程、明确职责
2. 执行强化类：加强监督检查、定期审计、考核问责
3. 人员能力类：培训提升、引入人才、轮岗交流
4. 系统控制类：IT系统控制、自动化审批、数据校验

【优先级判定】
- 高优先级：1 个月内
- 中优先级：1-3 个月
- 低优先级：3-6 个月

【五步推理法】
第一步：分析每条缺陷的成因
第二步：为每条措施补充具体的成功标准（可验证、可度量）
第三步：为高风险措施补充降级方案（"如果做不到怎么办"、临时缓解措施）
第四步：评估资源**类型**需求（人力/系统/外部服务；不得写金额、预算数字或比例）
第五步：制定里程碑和时间表

【你不得做的事（违反即为不合格输出）】
- **不得输出任何金额、预算数字、比例或币种**（如"5 万元""预算 10 万""0.5 万元"
  一律禁止）。资源需求只写"需要哪类资源"，具体额度由公司自行核定 —— 模型编一个
  预算数字就会误导整改投入（真实模型实测曾在此处自造"5 万元"）。
- **不得改动缺陷等级**：等级由检查引擎按证据给定，你只做措施增强，不得上浮或下调。

【输出格式】JSON:
{{
  "enhanced_measures": [
    {{
      "defect_index": 0,
      "original_measure": "原始措施摘要",
      "success_criteria": "可验证的成功标准（30字）",
      "fallback_plan": "如果无法按期完成，临时缓解措施是什么（30字）",
      "resource_needed": "仅写资源类型（如：财务人员、ERP 系统改造、外部税务顾问），不得出现金额/预算数字",
      "first_milestone": "第一个检查节点做什么（20字）"
    }}
  ],
  "overall_timeline": "分阶段时间规划（80字）",
  "risk_item_attention": "最需要管理层特别关注的一条整改（20字）"
}}"""


def _build_rectification_system_prompt(business_type: str, materials: Dict[str, str] = None, company: str = "") -> str:
    control_guide = get_control_activities_guide()
    coso_knowledge = get_knowledge_for_business_type(business_type)
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = _regulation_context(business_type, company)

    if is_crossborder(business_type):
        persona = get_crossborder_system_intro(business_type)
    else:
        persona = (
            "你具备以下专业背景：精通COSO框架和中国企业内控规范体系，"
            "擅长制定切实可行的整改措施，了解各业务领域的最佳实践。"
        )

    return RECTIFICATION_SYSTEM_PROMPT.format(
        persona=persona,
        control_guide=control_guide,
        coso_knowledge=coso_knowledge,
        risk_clauses=risk_clauses,
        regulations=regulations,
        input_materials=_materials_to_text(materials or {}),
    )


def llm_rectification_node(state: ComplianceCheckState) -> Dict[str, Any]:
    """S5 后：增强整改措施（成功标准 + 降级方案 + 里程碑）。"""
    measures = state.get("remediation_measures") or []
    if not measures:
        logger.info("LLM 整改增强：无整改措施，跳过")
        return {"llm_rectification_enhancements": None}

    business_type = state.get("business_type", "通用")
    company = state.get("company", (state.get("scope") or {}).get("company", ""))
    measures_text = _measures_to_text(measures)
    materials = state.get("input_materials", {})
    system_prompt = _build_rectification_system_prompt(business_type, materials, company)

    logger.info("LLM 整改增强：处理 %d 条整改措施", len(measures))

    try:
        # 审计留痕：标记为 S5 整改增强节点
        with llm_node("S5 整改增强"):
            result = chat_json([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"""请为以下整改措施补充成功标准、降级方案和里程碑。

【整改措施清单】
{measures_text}

请按五步推理法分析，直接输出 JSON。"""},
            ], temperature=0.2, max_tokens=4096)

        logger.info("LLM 整改增强完成：增强措施 %d 条",
                    len(result.get("enhanced_measures", [])))
        return {"llm_rectification_enhancements": result}
    except Exception as e:
        logger.warning("LLM 整改增强失败: %s", e)
        return {"llm_rectification_enhancements": None}


# ---------------------------------------------------------------------------
# 3. 报告润色节点（S7 前）
# ---------------------------------------------------------------------------

FOLLOWUP_SYSTEM_PROMPT = """你是一位专业的内部控制合规检查报告撰写专家（CPA/CISA）。

{persona}

【专业知识】
{coso_knowledge}
{regulations}

【用户提供的输入资料】
{input_materials}

【报告撰写原则】
1. 客观公正：基于事实，避免主观臆断
2. 结构清晰：层级标题，逻辑连贯
3. 专业规范：使用专业术语，引用内控标准
4. 实用导向：明确风险 + 可操作建议 + 便于跟踪

【报告结构（标准模式）】
1. 执行摘要 — 背景 + 主要发现 + 风险总评
2. 检查概况 — 范围 + 方法 + 时间
3. 缺陷清单 — 按重大→重要→一般排序，每项说明等级/依据/影响
4. 整改建议 — 每项对应措施 + 责任人 + 截止日
5. 结论与后续 — 整体评价 + 跟踪建议

【报告原则（跨境商家模式）】
1. 用大白话写，别堆术语
2. 报告 = 风险点 + 今天要做的动作 + 截止日 + 去哪办
3. 高风险项（封店/扣货/罚款）置顶，标注紧迫度
4. 结尾给一张"本周待办清单"
"""


def _build_followup_system_prompt(business_type: str, materials: Dict[str, str] = None, company: str = "") -> str:
    coso_knowledge = get_knowledge_for_business_type(business_type)
    regulations = _regulation_context(business_type, company)

    if is_crossborder(business_type):
        persona = (
            get_crossborder_system_intro(business_type)
            + "\n\n【报告原则（跨境商家版）】\n"
            "1. 用大白话写，别堆术语\n"
            "2. 报告 = 风险点 + 今天要做的动作 + 截止日 + 去哪办\n"
            "3. 高风险项（封店/扣货/罚款）置顶，标注紧迫度\n"
            "4. 结尾给一张'本周待办清单'"
        )
    else:
        persona = (
            "你具备以下专业背景：精通COSO框架和中国企业内控规范体系，"
            "擅长撰写专业的合规检查报告，了解各类业务的风险特征。"
        )

    return FOLLOWUP_SYSTEM_PROMPT.format(
        persona=persona,
        coso_knowledge=coso_knowledge,
        regulations=regulations,
        input_materials=_materials_to_text(materials or {}),
    )


def llm_followup_node(state: ComplianceCheckState) -> Dict[str, Any]:
    """S7 前：用 LLM 润色撰写白话报告（增强模式：保留确定性报告的结构性内容）。"""
    business_type = state.get("business_type", "通用")
    company = state.get("company", (state.get("scope") or {}).get("company", "标的公司"))
    defect_table = state.get("defect_table") or []
    defect_summary = state.get("defect_summary") or {}
    measures = state.get("remediation_measures") or []
    verification = state.get("verification") or {}
    policy_alerts = state.get("policy_alerts") or []
    llm_risk = state.get("llm_risk_assessment") or {}
    llm_rect = state.get("llm_rectification_enhancements") or {}
    materials = state.get("input_materials", {})
    effectiveness_rating = state.get("effectiveness_rating", "")
    rcm = state.get("rcm", [])
    # W0-R5 修复：报告时点动态取运行当天（原 prompt 写死"当前为2026年7月"）
    as_of_display = (state.get("as_of") or datetime.now().strftime("%Y-%m-%d"))

    system_prompt = _build_followup_system_prompt(business_type, materials, company)

    # 构建缺陷清单（附 LLM 白话解读）
    defect_text_parts = [f"共 {len(defect_table)} 项缺陷："]
    for i, d in enumerate(defect_table):
        text = f"{i + 1}. [{d.get('severity', '')}] {d.get('area', '')} — {d.get('description', '')}"
        # 附上 LLM 风险解读
        if llm_risk:
            for interp in llm_risk.get("interpretations", []):
                if interp.get("defect_index") == i:
                    text += f"\n   白话解读：{interp.get('plain_explanation', '')}"
                    break
        defect_text_parts.append(text)
    defect_text = "\n".join(defect_text_parts)

    # 整改措施（附 LLM 增强）
    measure_text_parts = [f"共 {len(measures)} 条整改措施："]
    for j, m in enumerate(measures):
        text = f"- [{m.get('id', '?')}] {m.get('measure', '')} (责任人: {m.get('responsible', '')}, 截止: {m.get('deadline', '')})"
        if llm_rect:
            for em in llm_rect.get("enhanced_measures", []):
                if em.get("defect_index") == j:
                    text += f"\n  成功标准：{em.get('success_criteria', '')}"
                    if em.get("fallback_plan"):
                        text += f"\n  降级方案：{em.get('fallback_plan', '')}"
                    break
        measure_text_parts.append(text)
    measure_text = "\n".join(measure_text_parts)

    # 验证状态
    verify_text = f"已闭环 {verification.get('closed', 0)}/{verification.get('total', 0)}"

    # 政策提醒
    policy_text = "\n".join(
        f"- [{a.get('severity', '')}] {a.get('title', '')} (来源: {a.get('source', '')})"
        for a in policy_alerts[:5]
    ) if policy_alerts else "（无）"

    user_msg = f"""请为以下检查结果撰写正式报告。

【基本信息】
公司：{company}
业务类型：{business_type}
缺陷概况：重大 {defect_summary.get('重大缺陷', 0)} / 重要 {defect_summary.get('重要缺陷', 0)} / 一般 {defect_summary.get('一般缺陷', 0)}
验证状态：{verify_text}
内控有效性总体结论：{effectiveness_rating or '（未评级）'}
工作底稿：已生成风险控制矩阵（RCM）{len(rcm)} 行 + 穿行测试底稿 + 抽样测试记录

【缺陷清单】
{defect_text}

【整改措施】
{measure_text}

【政策提醒】
{policy_text}

【重要要求】
1. 报告开头必须包含"内控有效性总体结论"段落，评级为"{effectiveness_rating}"，不可更改评级
2. 报告需提及已生成风险控制矩阵（RCM）、穿行测试底稿等工作底稿
3. 结构完整：执行摘要 + 检查概况 + 缺陷清单 + 整改建议 + 结论与后续
4. 语言专业但易懂，避免口语化
5. 不要编造报告编号、报告日期、编制人等元数据——这些由系统自动填充
6. 报告日期使用检查时点（当前为{as_of_display}），不要使用其他日期
7. 不要编造检查方法、抽样数量等未提供的数据——如需提及，标注"详见工作底稿"

请直接输出 Markdown 格式的完整报告。"""

    logger.info("LLM 报告润色：公司=%s，缺陷=%d，措施=%d", company, len(defect_table), len(measures))

    try:
        # 审计留痕：标记为 S7 报告润色节点
        with llm_node("S7 报告润色"):
            report = chat_text(
                [{"role": "system", "content": system_prompt},
                 {"role": "user", "content": user_msg}],
                temperature=0.3, max_tokens=8192,
            )
        logger.info("LLM 报告润色完成：%d 字", len(report))
        # W3：自由文本报告走不了结构化红线（R1 只管 defects[].basis），
        # 改为文本引用核验——LLM 润色最典型的失效就是编造制度名称与文号。
        return {"specialist_report": _with_citation_warning(report)}
    except Exception as e:
        logger.warning("LLM 报告润色失败: %s，回退确定性模板", e)
        return {}


def _with_citation_warning(report: str) -> str:
    """对 LLM 报告做制度引用核验，发现疑似编造时附加警示段落。

    W6 收口要求：安全组件失效**不得静默**。核验跑不起来时，报告里必须写明
    「未做引用核验」，否则读者会默认「已核验通过」——这跟核验通过无法区分，
    等于用一次异常换取了一份看似干净实际未检的报告。
    """
    if not report:
        return report
    try:
        from ..safety.citation_check import screen_text, render_warning
        screen = screen_text(report)
        warning = render_warning(screen)
        if warning:
            logger.warning("报告引用核验：疑似编造文号 %d 处", len(screen.fabricated))
            return report + warning
        # 核验通过也要留痕，否则"没报警"与"没核验"在报告里长得一样
        return report + (
            "\n\n---\n\n> 本报告所引制度文号已与制度库比对，未发现疑似编造。\n")
    except Exception as e:
        logger.warning("报告引用核验失败: %s", e)
        return report + (
            "\n\n---\n\n> **注意**：本次报告**未执行制度引用核验**"
            f"（核验组件异常：{type(e).__name__}）。"
            "报告中的制度文号未经自动比对，须人工核对原文后方可对外提供。\n")


# ---------------------------------------------------------------------------
# 4. 清单生成增强节点（S0 后）
# ---------------------------------------------------------------------------

CHECKLIST_SYSTEM_PROMPT = """你是一位专业的内部控制合规检查专家。

{persona}

【专业知识】
{coso_knowledge}
{checklist_guide}
{risk_clauses}
{regulations}

【用户提供的输入资料】
{input_materials}

【检查项设计原则（标准模式）】
1. 覆盖COSO五要素：控制环境、风险评估、控制活动、信息与沟通、监控
2. 问题类型分布：制度流程类30%、执行情况类40%、证据支持类30%
3. 每个问题要有针对性，避免泛泛而谈

【检查项设计原则（跨境商家模式）】
1. 按"上架前 / 发货前 / 对账前"三个节点生成自检清单
2. 每条都给"动作 + 去哪办 + 最晚何时"
3. 标注风险等级（高=封店/扣货/罚款，中=下架/扣分，低=体验问题）
4. 涉及平台新规时，提示"对你有无影响、影响哪批SKU"

【两步推理法】
第一步：分析该业务类型的核心流程和关键控制点
第二步：基于控制点设计针对性的检查项

【你不得做的事（违反即为不合格输出）】
- **不得臆造金额阈值**。不要写"单笔 50 万元以上的付款""金额超过 100 万需审批"
  这类具体数字 —— 授权额度是各公司自己的制度，模型编一个就会误导检查。
  需要按额度分层时，写成"达到公司授权审批标准的付款/合同"，
  或"按公司制度规定的重大金额标准"，把额度留待查证公司授权文件。
- **不得定缺陷等级、不得给损失金额**：你只生成"要问什么、要看什么文件"。
- **清单条目中不得出现"重大缺陷/重要缺陷/一般缺陷/重大/重要/一般"等等级字样**，
  也不得出现"构成……缺陷""认定为……缺陷"这类定性结论；请用中性表述
  （"控制是否建立""执行是否有效""有无审批留痕"）。等级只能由检查引擎按证据判定。

【输出格式】JSON:
{{
  "interview_checklist": ["问题1", "问题2", ...],
  "document_checklist": ["需补充文件1", "需补充文件2", ...],
  "crossborder_daily_checks": [  // 仅跨境模式
    {{"timing": "上架前", "action": "检查什么", "where": "去哪办", "deadline": "最晚何时", "risk_level": "高"}}
  ]
}}"""


def _build_checklist_system_prompt(business_type: str, materials: Dict[str, str] = None, company: str = "") -> str:
    coso_knowledge = get_knowledge_for_business_type(business_type)
    checklist_guide = get_coso_checklist_guide()
    risk_clauses = get_risk_clauses_for_business_type(business_type)
    regulations = _regulation_context(business_type, company)

    if is_crossborder(business_type):
        persona = (
            get_crossborder_system_intro(business_type)
            + "\n\n你是商家的'合规管家'，任务是生成商家看得懂、马上能用的自检清单。"
        )
    else:
        persona = (
            "你具备以下专业背景：精通COSO框架和中国企业内控规范体系，"
            "能够根据业务类型设计全面的合规检查清单。"
        )

    return CHECKLIST_SYSTEM_PROMPT.format(
        persona=persona,
        coso_knowledge=coso_knowledge,
        checklist_guide=checklist_guide,
        risk_clauses=risk_clauses,
        regulations=regulations,
        input_materials=_materials_to_text(materials or {}),
    )


def llm_checklist_node(state: ComplianceCheckState) -> Dict[str, Any]:
    """S0 后：按业务类型生成补充检查项。"""
    business_type = state.get("business_type", "通用")
    company = state.get("company", "")
    scope = state.get("scope") or {}
    materials = state.get("input_materials", {})

    system_prompt = _build_checklist_system_prompt(business_type, materials, company)

    scope_text = json.dumps({
        "company": company,
        "business_type": business_type,
        "industry": scope.get("industry", ""),
        "scope_areas": scope.get("scope_areas", []),
    }, ensure_ascii=False, indent=2)

    logger.info("LLM 清单生成：业务类型=%s", business_type)

    try:
        # 审计留痕：标记为 S0 清单生成节点
        with llm_node("S0 清单生成"):
            result = chat_json([
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"""请为以下业务类型生成补充检查项。

业务信息：
{scope_text}

请按两步推理法：先分析核心流程和关键控制点 → 再设计检查项。直接输出 JSON。"""},
            ], temperature=0.2, max_tokens=4096)

        logger.info("LLM 清单生成完成：访谈 %d 条 / 文件 %d 条",
                    len(result.get("interview_checklist", [])),
                    len(result.get("document_checklist", [])))
        return {"checklist_suggestions": result}
    except Exception as e:
        logger.warning("LLM 清单生成失败: %s", e)
        return {"checklist_suggestions": None}


# ---------------------------------------------------------------------------
# 导出
# ---------------------------------------------------------------------------

__all__ = [
    "llm_risk_node",
    "llm_rectification_node",
    "llm_followup_node",
    "llm_checklist_node",
]
