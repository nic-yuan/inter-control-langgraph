"""
专项检查正式产出物模板（渲染为 Markdown）

包含：缺陷认定表、整改建议书、验证报告、专项检查报告、内控制度文件。
所有内容均依据《企业内部控制基本规范》及配套指引口径。
"""

import itertools
from typing import Dict, List, Any


def render_walkthrough_markdown(walkthrough: List[Dict[str, Any]]) -> str:
    """渲染穿行测试底稿 (Walkthrough Worksheet)。"""
    lines = [
        "# 穿行测试底稿 (Walkthrough Worksheet)",
        "",
        "> 依据《企业内部控制评价指引》穿行测试要求编制。",
        "> 目的：追踪单笔交易从发起至完成的全流程，验证控制设计有效性。",
        "",
    ]
    for w in walkthrough:
        lines += [
            f"## {w.get('risk_id','')} — {w.get('risk_area','')}",
            "",
            f"**风险描述**：{w.get('risk_description','')}",
            f"**COSO 要素**：{w.get('coso_element','')}",
            "",
            "### 流程描述",
            "",
            w.get("process_description", "（需人工补充：描述该业务循环的完整流程）"),
            "",
            "### 控制点标注",
            "",
            "| 步骤 | 控制点 | 控制类型 | 执行人 | 频率 |",
            "|------|--------|---------|--------|------|",
        ]
        for cp in w.get("control_points", []):
            lines.append(f"| {cp.get('step','')} | {cp.get('point','')} | {cp.get('type','')} | {cp.get('executor','')} | {cp.get('frequency','')} |")
        lines += [
            "",
            "### 测试步骤",
            "",
            f"1. {w.get('test_step_1','选取一笔代表性交易，获取完整审批/执行记录')}",
            f"2. {w.get('test_step_2','追踪该交易从发起到完成的完整路径')}",
            f"3. {w.get('test_step_3','核实每个控制点是否按设计执行')}",
            f"4. {w.get('test_step_4','记录执行证据（审批单/系统截图/签字记录）')}",
            "",
            "### 单笔交易追踪记录",
            "",
            "| 追踪项 | 预期 | 实际 | 是否一致 |",
            "|--------|------|------|---------|",
            "| 交易编号 | （待填） | | |",
            "| 发起时间 | | | |",
            "| 审批人 | | | |",
            "| 执行时间 | | | |",
            "| 完成时间 | | | |",
            "",
            "### 设计有效性结论",
            "",
            f"**结论**：{w.get('design_conclusion','控制缺失，设计无效')}",
            "",
            "---",
            "",
        ]
    lines.append("> 注：标注「待填」的项需人工补充实际样本数据。")
    return "\n".join(lines)


def render_sampling_markdown(sampling: List[Dict[str, Any]]) -> str:
    """渲染抽样测试记录 (Sampling Test Record)。"""
    lines = [
        "# 抽样测试记录 (Sampling Test Record)",
        "",
        "> 依据《企业内部控制评价指引》属性抽样要求编制。",
        "> 目的：通过统计抽样验证控制运行有效性。",
        "",
    ]
    for s in sampling:
        lines += [
            f"## {s.get('risk_id','')} — {s.get('risk_area','')}",
            "",
            f"**风险描述**：{s.get('risk_description','')}",
            f"**控制描述**：{s.get('control_description','')}",
            "",
            "### 抽样设计",
            "",
            f"- **抽样方法**：{s.get('sampling_method','属性抽样')}",
            f"- **总体/样本框**：{s.get('population','（待填：定义抽样总体，如\"2026年上半年所有采购订单\"）')}",
            f"- **样本量**：{s.get('sample_size','≥25（关键控制）')}",
            f"- **抽样依据**：{s.get('sampling_basis','置信水平95%，可容忍偏差率5%')}",
            f"- **可容忍偏差率**：{s.get('tdr','5%（关键控制）/ 10%（重要控制）')}",
            "",
            "### 样本测试记录",
            "",
            "| 样本编号 | 交易日期 | 交易金额 | 控制点1 | 控制点2 | 控制点3 | 偏差 | 备注 |",
            "|---------|---------|---------|---------|---------|---------|------|------|",
            "| S-001 | （待填） | | | | | | |",
            "| S-002 | （待填） | | | | | | |",
            "| S-003 | （待填） | | | | | | |",
            "| ... | | | | | | | |",
            "",
            "### 运行有效性结论",
            "",
            f"**偏差数量**：{s.get('deviation_count','（待填）')}",
            f"**偏差率**：{s.get('deviation_rate','（待填）')}",
            f"**结论**：{s.get('operating_conclusion','控制缺失，无法进行运行有效性测试')}",
            "",
            "---",
            "",
        ]
    lines.append("> 注：标注「待填」的项需人工补充实际样本数据。本记录为结构化模板，由 Agent 自动生成框架。")
    return "\n".join(lines)


def render_management_response_markdown(defects: List[Dict[str, Any]], measures: List[Dict[str, Any]]) -> str:
    """渲染管理层回复/承诺函 (Management Response Letter)。"""
    lines = [
        "# 管理层回复与整改承诺函",
        "",
        f"**致**：内控专项检查小组",
        f"**日期**：__________（待填）",
        "",
        "本公司管理层已收到《内部控制专项检查报告》及所附缺陷认定表，",
        "经审阅确认，现就各项缺陷回复并承诺整改如下：",
        "",
        "## 一、缺陷确认",
        "",
        "| 序号 | 缺陷等级 | 所属领域 | 缺陷描述 | 管理层确认 |",
        "|------|---------|---------|---------|-----------|",
    ]
    for i, d in enumerate(defects, 1):
        desc = d.get("description", "").replace("|", "／")
        lines.append(f"| {i} | {d.get('severity','')} | {d.get('area','')} | {desc} | □确认 □部分确认 □不确认 |")
    lines += [
        "",
        "## 二、整改承诺",
        "",
        "| 编号 | 整改措施 | 责任部门/人 | 承诺完成日期 | 整改方案 |",
        "|------|---------|------------|------------|---------|",
    ]
    for m in measures:
        measure = m.get("measure", "").replace("|", "／")
        lines.append(f"| {m.get('id','')} | {measure} | {m.get('responsible','')} | {m.get('deadline','')} | □按建议执行 □调整方案（附说明） |")
    lines += [
        "",
        "## 三、签字",
        "",
        "| 角色 | 姓名 | 签字 | 日期 |",
        "|------|------|------|------|",
        "| 法定代表人 | | | |",
        "| 总经理 | | | |",
        "| 财务负责人 | | | |",
        "| 内控负责人 | | | |",
        "",
        "> 本承诺函一式两份，检查小组与被检查单位各执一份。",
    ]
    return "\n".join(lines)


def render_remediation_tracker_markdown(measures: List[Dict[str, Any]], verification: Dict[str, Any]) -> str:
    """渲染整改跟踪台账 (Remediation Tracker)。"""
    lines = [
        "# 整改跟踪台账 (Remediation Tracker)",
        "",
        "> 用于持续跟踪每项整改措施的执行状态，直至闭环。",
        "",
        "| 编号 | 缺陷等级 | 整改措施 | 责任人 | 计划完成日 | 实际完成日 | 验证状态 | 证据 | 备注 |",
        "|------|---------|---------|--------|-----------|-----------|---------|------|------|",
    ]
    v_rows = {r.get("id", ""): r for r in verification.get("rows", [])}
    for m in measures:
        v_row = v_rows.get(m.get("id", ""), {})
        measure = m.get("measure", "").replace("|", "／")
        status = v_row.get("status", "待整改")
        evidence = v_row.get("evidence", "尚未提交")
        actual_date = v_row.get("actual_date", "—")
        lines.append(
            f"| {m.get('id','')} | {m.get('severity','')} | {measure} | {m.get('responsible','')} "
            f"| {m.get('deadline','')} | {actual_date} | {status} | {evidence} | |"
        )
    lines += [
        "",
        "## 汇总",
        "",
        f"- 整改项总数：{verification.get('total', len(measures))}",
        f"- 已闭环：{verification.get('closed', 0)}",
        f"- 待整改/验证：{verification.get('open', 0)}",
        f"- 结论：{verification.get('conclusion', '')}",
        "",
        "> 本台账随整改进展持续更新，每月至少更新一次状态。",
    ]
    return "\n".join(lines)


def render_rcm_markdown(rcm: List[Dict[str, Any]]) -> str:
    """渲染风险控制矩阵 (Risk Control Matrix) 为 Markdown 表格。"""
    lines = [
        "# 风险控制矩阵 (Risk Control Matrix)",
        "",
        "> 本矩阵是内控审计的核心工作底稿，将风险→控制→测试→结论结构化。",
        "> 依据 COSO 2013 框架 + 《企业内部控制评价指引》编制。",
        "",
        "| 风险ID | 风险领域 | 风险描述 | COSO要素 | COSO原则 | 控制目标 | 控制描述 | 类型 | 频率 | 负责部门 | 测试方法 | 样本量 | 测试结论 | 缺陷关联 | 依据 |",
        "|--------|---------|---------|----------|---------|---------|---------|------|------|---------|---------|--------|---------|---------|------|",
    ]
    for r in rcm:
        desc = r.get("risk_description", "").replace("|", "／").replace("\n", " ")
        lines.append(
            f"| {r.get('risk_id','')} | {r.get('risk_area','')} | {desc} "
            f"| {r.get('coso_element','')} | {r.get('coso_principle','')} "
            f"| {r.get('control_objective','')} | {r.get('control_description','')} "
            f"| {r.get('control_type','')} | {r.get('control_frequency','')} "
            f"| {r.get('responsible','')} | {r.get('test_method','')} "
            f"| {r.get('sample_size','')} | {r.get('test_conclusion','')} "
            f"| {r.get('defect_ref','')} | {r.get('basis','')} |"
        )
    lines += ["", "> 注：控制缺失项无需抽样测试，直接认定为设计缺陷。", ""]
    return "\n".join(lines)


def render_scope_markdown(scope: Dict[str, Any]) -> str:
    lines = [
        f"# 内部控制专项检查方案（S0 立项与范围）",
        "",
        f"**被检查单位**：{scope.get('company', '标的公司')}",
        f"**业务类型**：{scope.get('business_type', '通用')}　**行业**：{scope.get('industry', '通用')}",
        "",
        "## 适用标准",
    ]
    for s in scope.get("applicable_standards", []):
        lines.append(f"- {s}")
    lines += ["", "## 检查范围", ""]
    for a in scope.get("scope_areas", []):
        lines.append(f"- {a}")
    lines += ["", "## 检查目标", "", scope.get("check_objective", ""), ""]

    # 行业未覆盖等前提警告必须进交付物：
    # 不写出来的话，使用者会以为"通用框架检查"已覆盖行业专项风险。
    for w in scope.get("warnings") or []:
        lines += ["> ⚠️ **前提提示**：" + str(w), ""]

    # 资料完备性
    provided = scope.get("provided_materials", [])
    missing = scope.get("missing_materials", [])
    if provided or missing:
        lines += [f"## 资料完备性（{scope.get('materials_completeness', '0/0')}）", ""]
        if provided:
            lines.append("**已提供资料：**")
            for m in provided:
                lines.append(f"- ✅ [{m.get('layer','')}] {m.get('name','')}")
            lines.append("")
        if missing:
            lines.append("**缺失资料（将影响检查深度）：**")
            for m in missing:
                lines.append(f"- ❌ [{m.get('layer','')}] {m.get('name','')}")
            lines.append("")

    return "\n".join(lines)


def _basis_cell(d: Dict[str, Any]) -> str:
    """依据单元格：命中制度库则带文号与核验标记，未收录则显式标注。

    不得把未收录文件包装成可回溯引用——读者会误以为已核对原文。
    """
    ref = d.get("basis_ref") or {}
    text = (d.get("basis") or ref.get("text") or "").replace("|", "／")
    if ref.get("verified") and ref.get("doc_id"):
        doc_no = ref.get("doc_no") or "文号未标注"
        return f"{text}（{doc_no}）〔制度库原文可核验〕"
    return f"{text}〔制度库未收录，须核对原文〕"


def render_defect_table_markdown(defects: List[Dict[str, Any]]) -> str:
    lines = [
        "# 内部控制缺陷认定表（S4）",
        "",
        "| 缺陷编号 | 缺陷等级 | 定级口径 | 缺陷类型 | 所属领域 | COSO 要素 | 缺陷描述 | 依据 | 认定理由 |",
        "|------|---------|---------|---------|---------|-----------|---------|------|---------|",
    ]
    for i, d in enumerate(defects, 1):
        desc = d.get("description", "").replace("|", "／")
        reason = d.get("reasoning", "").replace("|", "／")
        # 定级口径：定量须披露金额与阈值来源，定性须声明未套用阈值
        if d.get("loss_quantified"):
            quant = f"定量（{d.get('loss_amount'):.0f} 万元）"
        else:
            quant = "定性（未量化）"
        lines.append(
            f"| {d.get('id') or f'D-{i:02d}'} | {d.get('severity','')} | {quant} | {d.get('defect_type','')} | {d.get('area','')} "
            f"| {d.get('coso_element','')} | {desc} | {_basis_cell(d)} | {reason} |"
        )
    lines.append("")
    lines.append("> 缺陷分级依据《企业内部控制评价指引》；重大缺陷须及时整改并报告。")
    lines.append("> 定级口径说明：**定性**表示未取得量化损失依据，等级由风险特征（关键控制／重大违规／"
                 "管理层凌驾）判定，未套用金额阈值；**定量**表示被检查单位已提供损失金额，"
                 "按阈值 重大≥500 万元、重要≥100 万元 认定。")
    lines.append("> 依据标注〔制度库原文可核验〕的，可在制度库检索原文逐字比对；"
                 "标注〔制度库未收录〕的，引用前须核对原文。")
    return "\n".join(lines)


def render_remediation_markdown(measures: List[Dict[str, Any]]) -> str:
    lines = [
        "# 内部控制整改建议书（S5）",
        "",
        "| 编号 | 对应缺陷 | 等级 | 整改措施 | 责任部门/人 | 完成时限 | 控制目标 | 依据 |",
        "|------|---------|------|---------|------------|---------|---------|------|",
    ]
    for m in measures:
        ref = m.get("defect_ref", "").replace("|", "／")
        if m.get("defect_id"):
            ref = f"{m['defect_id']} {ref}"
        lines.append(
            f"| {m.get('id','')} | {ref} | {m.get('severity','')} | {m.get('measure','')} "
            f"| {m.get('responsible','')} | {m.get('deadline','')} | {m.get('control_objective','')} | {m.get('basis','')} |"
        )
    lines += [
        "",
        "> **整改时限口径**：按缺陷等级封顶（重大 30 天 / 重要 45 天 / 一般 60 天），"
        "与该项控制的客观工期取较小值；同级内不早于更高等级缺陷的时限，"
        "确保整改排序与风险等级一致。时限自报告日起算。",
        "",
    ]
    return "\n".join(lines)


def render_verification_markdown(verification: Dict[str, Any]) -> str:
    v = verification
    lines = [
        "# 整改验证报告（S6）",
        "",
        f"**整改项总数**：{v.get('total',0)}　**已闭环**：{v.get('closed',0)}　**待整改/验证**：{v.get('open',0)}",
        "",
        "| 编号 | 整改措施 | 完成时限 | 状态 | 证据 |",
        "|------|---------|---------|------|------|",
    ]
    for r in v.get("rows", []):
        lines.append(f"| {r.get('id','')} | {r.get('measure','')} | {r.get('deadline','')} | {r.get('status','')} | {r.get('evidence','')} |")
    lines += ["", f"**结论**：{v.get('conclusion','')}", ""]
    return "\n".join(lines)


def render_ic_system_markdown(ic_doc: Dict[str, str]) -> str:
    lines = ["# 公司内部控制系统制度（S8 从零建立）", ""]
    for title, body in ic_doc.items():
        lines.append(f"## {title}")
        lines.append("")
        lines.append(body)
        lines.append("")
    lines.append("> 本制度为依据通用内控框架生成的基线版本，须结合企业实际与法律顾问意见修订后发布。")
    return "\n".join(lines)


_CN = "一二三四五六七八九十"


def _cn(n: int) -> str:
    """数字 → 中文序号（1..10 够用；超出退回阿拉伯数字）。"""
    return _CN[n - 1] if 1 <= n <= len(_CN) else str(n)


def _render_overview(result: Dict[str, Any],
                     sec=None) -> List[str]:
    """报告「一、检查概况」：范围、依据、覆盖面、输入充分性、未查领域。

    一份能单独发出的报告必须自带这些信息，否则读者无法判断结论的可信边界。
    """
    scope = result.get("scope") or {}
    cov = result.get("check_coverage") or {}
    stats = cov.get("plugin_stats") or {}
    standards = cov.get("standards_covered") or []
    suff = result.get("input_sufficiency") or {}
    domains = result.get("check_domains") or []

    heading = (sec("检查概况") if sec else ["## 一、检查概况"])
    lines = heading + [""]
    scoped_names, scoped_rules = _scoped_domain_info(domains, stats)
    if domains:
        lines.append(f"- **检查范围**：专项检查 —— " + "、".join(scoped_names)
                     + f"；范围内共 {scoped_rules} 项检查点（{len(domains)} 个检查域）。")
    else:
        lines.append(f"- **检查范围**：全量检查域 {stats.get('plugin_active', 0)} 个，"
                     f"共 {stats.get('rule_active', 0)} 项检查点。")
    if result.get("scope_note"):
        lines.append(f"- **范围限制**：{result['scope_note']}")
    if standards:
        lines.append("- **检查依据**：" + "、".join(str(s) for s in standards))
    if scope.get("business_mode") or scope.get("period"):
        extra = []
        if scope.get("business_mode"):
            extra.append(f"业务模式 {scope['business_mode']}")
        if scope.get("period"):
            extra.append(f"检查期间 {scope['period']}")
        lines.append("- **检查对象**：" + "；".join(extra))

    # 输入充分性：结论的可信边界
    if suff:
        rate = suff.get("coverage_rate")
        rate_txt = f"{rate:.0%}" if isinstance(rate, (int, float)) else "未知"
        lines.append(
            f"- **输入充分性**：问卷作答 {suff.get('answered_count', 0)}/{suff.get('known_key_count', 0)}"
            f"（覆盖率 {rate_txt}），输入资料 {suff.get('materials_completeness', '未知')}"
            f"，文档佐证 {suff.get('document_evidence', 0)} 份、访谈佐证 {suff.get('interview_evidence', 0)} 条"
            f" —— 评估结论：**{suff.get('verdict', '未知')}**")
        for lim in suff.get("limitations") or []:
            lines.append(f"  - 局限：{lim}")
        if not suff.get("can_conclude", True):
            lines.append("  - **因输入不足，本报告不给出「有效」结论；未发现缺陷不等于无缺陷。**")

    # 生成方式与外部模型披露：交付件必须说明结论由什么产生、材料是否出过域
    try:
        from src.config import APP_VERSION as _VER
    except Exception:
        _VER = "2.1.0"
    lines.append(f"- **生成方式**：内控专项检查引擎 v{_VER}（确定性规则）")
    _llm_used = result.get("use_llm")
    if _llm_used is None:
        _llm_used = (result.get("summary") or {}).get("use_llm")
    if _llm_used:
        _model = ""
        try:
            from src.config import llm_model_name as _mn
            _model = _mn()
        except Exception:
            pass
        lines.append("- **外部模型**：已调用"
                     + (f"（{_model}）" if _model else "")
                     + "，部分材料已发送至外部 API，调用留痕见 `logs/llm_calls.jsonl`；"
                       "与结论相关的定级仍由本地规则引擎给出")
    else:
        lines.append("- **外部模型**：未调用（全部结论由本地规则引擎生成，材料未出本机）")
    lines.append("")
    return lines


def _scoped_domain_info(domains: List[str], stats: Dict[str, Any]) -> tuple:
    """把检查域 id 翻成可读名称，并统计范围内的检查点数。

    直接把插件 id（如 core_controls）写进报告对读者无意义，
    也掩盖了"范围外还有多少域没查"。
    """
    if not domains:
        return [], 0
    meta = {d.get("id"): d for d in (stats.get("domains") or [])}
    names, rules = [], 0
    for d in domains:
        info = meta.get(d) or {}
        names.append(info.get("name") or str(d))
        rules += int(info.get("rules") or 0)
    return names, rules


def _engine_version(fallback: str = "2.5.0") -> str:
    """当前引擎版本（读 src.config.APP_VERSION，失败回退固定值）。"""
    try:
        from src.config import APP_VERSION
        return str(APP_VERSION or fallback)
    except Exception:
        return fallback


def _llm_usage(result: Dict[str, Any]):
    """返回 (是否调用外部模型, 模型名)。

    顶部 use_llm 优先（未封印结果），其次 summary.use_llm（封印后的信封）。
    报告必须能回答"这次结论是不是外部模型参与产生的、材料有没有出过域"。
    """
    used = result.get("use_llm")
    if used is None:
        used = (result.get("summary") or {}).get("use_llm")
    used = bool(used)
    model = ""
    if used:
        try:
            from src.config import llm_model_name
            model = llm_model_name() or ""
        except Exception:
            model = ""
    return used, model


def render_report_metadata(result: Dict[str, Any]) -> List[str]:
    """报告「生成元数据」附录：引擎版本 / 生成时间 / 外部模型与数据出境披露。"""
    from datetime import datetime

    version = _engine_version()
    generated_at = result.get("generated_at") or datetime.now().isoformat(timespec="seconds")
    used, model = _llm_usage(result)
    lines = ["## 生成元数据", ""]
    lines.append(f"- **引擎版本**：v{version}（内控专项检查确定性规则引擎）")
    lines.append(f"- **生成时间**：{generated_at}")
    if used:
        lines.append("- **外部模型**：已调用"
                     + (f"（{model}）" if model else "")
                     + "；部分材料已发送至外部 API（调用留痕见 `logs/llm_calls.jsonl`），"
                       "与结论相关的定级仍由本地规则引擎给出")
        lines.append("- **数据出境披露**：本次检查的部分材料已发送至外部 API；"
                     "对外提供本报告前，请确认已具备相应数据出境授权并完成脱敏审查。")
    else:
        lines.append("- **外部模型**：未调用（全部结论由本地规则引擎生成，材料未出本机）")
        lines.append("- **数据出境披露**：本次未调用外部模型，企业材料未出本机。")
    lines.append("")
    return lines


def render_report_signoff() -> List[str]:
    """报告「签署页」附录：编制 / 复核 / 批准三栏留空，由人工签署后生效。"""
    return [
        "## 签署页",
        "",
        "| 角色 | 姓名 / 签字 | 日期 |",
        "|---|---|---|",
        "| 编制人 |  |  |",
        "| 复核人 |  |  |",
        "| 批准人 |  |  |",
        "",
        "> 本页由人工签署后生效；未经编制、复核、批准签署的报告不得作为正式交付件。",
        "> 本报告由智能体起草，签署人对报告内容与结论负责。",
        "",
    ]


def render_report_markdown(result: Dict[str, Any]) -> str:
    scope = result.get("scope", {})
    defects = result.get("defect_table", [])
    summary = result.get("defect_summary", {})
    rating = result.get("effectiveness_rating", "")
    rating_basis = result.get("effectiveness_basis", "")
    lines = [
        "# 内部控制专项检查报告（S7）",
        "",
        f"**被检查单位**：{scope.get('company','标的公司')}",
        f"**业务类型**：{scope.get('business_type','')}　**行业**：{scope.get('industry','')}",
        "",
    ]
    # 内控有效性总体结论（醒目展示）
    if rating:
        rating_emoji = {"有效": "✅", "一般": "⚠️", "无效": "❌"}.get(rating, "")
        lines += [
            "## 内部控制有效性总体结论",
            "",
            f"### {rating_emoji} 评级：{rating}",
            "",
            f"**评级依据**：{rating_basis}",
            "",
            f"**控制发现**：共识别 {result.get('findings_count',0)} 项，认定缺陷 "
            f"{summary.get('重大缺陷',0)} 项重大、{summary.get('重要缺陷',0)} 项重要、{summary.get('一般缺陷',0)} 项一般。",
            "",
            "> 评级标准：0 项重大且 0 项重要 → 有效 ｜ 0 项重大但有 1+ 项重要 → 一般 ｜ 有 1+ 项重大 → 无效",
            "",
        ]
    # 章节号动态生成：此前每加一节都要手改后续全部序号，
    # 已经改错过两次（"三、整改验证"实际是第四节）。
    _n = itertools.count(1)

    def sec(title: str) -> List[str]:
        return [f"## {_cn(next(_n))}、{title}"]

    # ---- 检查概况：让报告自包含 ----
    # 此前范围/依据/覆盖面只在独立的《检查范围》文档里，
    # 单独把《专项检查报告》发给被检查方时，读者看不到"查了什么、凭什么查、没查什么"。
    lines += _render_overview(result, sec)

    # ---- 量化看板 ----
    if result.get("dashboard"):
        lines += sec("内控量化看板") + [""]
        lines.append(f"- 内控健全度分 **{result['dashboard'].get('health_score') or '—'}**"
                     f"（{result['dashboard'].get('health_level') or '—'}，越高越好）"
                     f"；内控风险指数 **{result['dashboard'].get('risk_score') or '—'}**"
                     f"（{result['dashboard'].get('risk_level') or '—'}，越高越差）。")
        lines.append("- 完整分维度明细、计算口径与重大缺陷处置建议见附件《内控量化看板》。")
        lines.append("")

    lines += sec("缺陷认定摘要")
    for i, d in enumerate(defects, 1):
        did = d.get("id") or f"D-{i:02d}"
        lines.append(f"- 【{did}｜{d.get('severity','')}｜{d.get('defect_type','')}】"
                     f"{d.get('area','')}：{d.get('description','')}")
    lines.append("")
    measures = result.get("remediation_measures", [])
    lines += sec("整改建议") + [""]
    if measures:
        for m in measures:
            did = f"（对应 {m['defect_id']}）" if m.get("defect_id") else ""
            lines.append(f"- {m.get('id','')}（{m.get('severity','')}）{did}：{m.get('measure','')}"
                         f"（责任：{m.get('responsible','')}；时限：{m.get('deadline','')}）")
    else:
        lines.append("- 本次未认定缺陷，无需整改事项。")
    v = result.get("verification", {})
    if v.get("total"):
        verification_line = f"- 进度：已闭环 {v.get('closed',0)} / 共 {v.get('total',0)}；结论：{v.get('conclusion','')}"
    else:
        # 无整改事项时不得留下空的"结论："
        verification_line = "- 本次未认定缺陷，无整改事项，暂无闭环验证数据。"
    lines += sec("整改验证") + ["", verification_line, ""]
    alerts = result.get("policy_alerts", [])
    lines += sec("政策雷达主动提示") + [""]
    if alerts:
        for a in alerts:
            # 核实状态必须进交付物：未独立核实的条目不得与已核实条目混同呈现
            flag = "已核实" if a.get("verified") else "未独立核实，须二次确认"
            lines.append(
                f"- 【{a.get('severity','')}】{a.get('title','')}：{a.get('action','')}"
                f"（截止：{a.get('deadline','')}；依据：{a.get('basis','')}；核实状态：{flag}）"
            )
        lines.append("")
        lines.append("> 标注「未独立核实」的条目尚未逐条核对官方原文，正式对外出具前须二次确认；"
                     "全部条目均以官方最新规则为准，不构成法律或税务意见。")
    else:
        lines.append("- （当前画像暂无匹配政策待办）")
    lines.append("")
    if result.get("ic_system_doc"):
        lines += sec("内控制度建设") + ["", "- 标的公司暂无内控制度，已按业务类型与适用标准生成《内部控制系统制度》（见附件）。", ""]

    # 未识别问卷项必须披露：静默丢弃会让使用者误以为"填了就等于查了"
    cov = result.get("questionnaire_coverage") or {}
    unrec = cov.get("unrecognized_keys") or []
    unclass = cov.get("unclassified_keys") or []
    if unrec or unclass:
        lines += sec("资料覆盖与未识别项") + [""]
        lines += [
            f"- 本引擎检查规则覆盖问卷项 {cov.get('known_key_count', 0)} 类，本次实际命中 {len(cov.get('recognized_keys') or [])} 类。",
        ]
        if unrec:
            lines += [
                f"- **以下 {len(unrec)} 项问卷回答未进入任何检查规则**：{'、'.join(unrec)}",
                "",
                "> 上述回答既未被认定为控制有效，也未被识别为缺陷，**不代表无风险**。"
                "如需覆盖，请补充对应检查规则或改由人工专业判断。",
                "",
            ]
        if unclass:
            lines += [
                f"- **以下 {len(unclass)} 项回答措辞无法自动判定控制是否存在**：{'、'.join(unclass)}",
                "",
                "> 这些回答既未被认定为缺陷，也**不代表控制有效**；系统不猜。"
                "请由检查人员逐项确认后补充明确结论。",
                "",
            ]
    # ---- 报告元数据 + 签署页（W6-A 附录，不占正文章节号）----
    # 交付件必须自描述"谁生成的、什么时候、材料有没有出域"，并留出人工签署位；
    # 用不带序号的附录标题，避免打乱正文章节编号断言与阅读顺序。
    lines += render_report_metadata(result)
    lines += render_report_signoff()
    lines.append("---")
    lines.append(render_guardrails_block(result))
    return "\n".join(lines)


def render_guardrails_block(result: Dict[str, Any]) -> str:
    """AI 护栏声明 + 人工审批清单 + 局限性（ARS Resolver 的落地）。

    无论 result 是否经过 `safety.resolver.seal()` 都会输出声明——
    沿用 D 的设计：Schema 校验失败也绝不产出"裸报告"。
    已封印时额外输出人工审批清单与复核结论。
    """
    try:
        from ..safety.resolver import (
            GUARDRAILS_STATEMENT, collect_human_approval_items, is_sealed,
            DEFAULT_SCOPE_LIMITATIONS, DEFAULT_ACCURACY_LIMITATIONS,
        )
    except Exception:      # 安全层不可用时至少保留固定声明
        return (
            "> 本报告由内控专项检查引擎生成，缺陷分级为企业自评口径；"
            "重大合规事项请以官方规则及专业人士意见为准。"
        )

    lines = ["> 本报告由内控专项检查引擎生成，缺陷分级为企业自评口径；重大合规事项请以官方规则及专业人士意见为准。", ""]
    lines += ["## AI 护栏声明", ""]
    for seg in _split_statement(GUARDRAILS_STATEMENT):
        lines.append(f"- {seg}")

    # 局限性
    lim = result.get("limitations") if isinstance(result.get("limitations"), dict) else {}
    scope_lims = lim.get("scope_limitations") or DEFAULT_SCOPE_LIMITATIONS
    acc_lims = lim.get("accuracy_limitations") or DEFAULT_ACCURACY_LIMITATIONS
    if scope_lims or acc_lims:
        lines += ["", "### 局限性", ""]
        for x in scope_lims:
            lines.append(f"- **范围限制**：{x}")
        for x in acc_lims:
            lines.append(f"- **准确性限制**：{x}")

    # 人工审批清单
    approvals = []
    if is_sealed(result):
        approvals = (result.get("guardrails") or {}).get("human_approval_required_items") or []
    else:
        approvals = collect_human_approval_items(result)
    if approvals:
        lines += ["", "### 须人工确认事项", ""]
        for a in approvals[:20]:
            lines.append(f"- [{a.get('item_type','')}｜{a.get('approval_role','')}] {a.get('description','')}")

    # 复核结论
    crit = (result.get("guardrails") or {}).get("critic_review") if is_sealed(result) else None
    if crit:
        lines += ["", "### 独立复核结论", ""]
        lines.append(f"- 复核状态：{crit.get('review_status','')}（评分 {crit.get('overall_score','')}/10）")
        if crit.get("requires_human_review"):
            lines.append(f"- **须人工复核**：{crit.get('human_review_reason','')}")

    # 红线检查（policy.screen 的落地披露，W4）
    red = (result.get("guardrails") or {}).get("redline_checks") or []
    if red:
        lines += ["", "### 红线检查", ""]
        for r in red[:6]:
            detail = f"（{r.get('detail')}）" if r.get("detail") else ""
            lines.append(f"- {r.get('redline','')}：{r.get('result','')}{detail}")

    # 契约校验摘要（W3 审计 + W4 可见）
    audit = (result.get("guardrails") or {}).get("schema_audit") or {}
    if audit:
        lines += ["", "### 契约校验", ""]
        lines.append(
            f"- 已校验 {audit.get('checked',0)} 份，通过 {audit.get('passed',0)}，"
            f"失败 {audit.get('failed',0)}，跳过 {audit.get('skipped',0)}（skip 不计通过）")

    # 信息不足契约（contracts 的落地披露，W4）
    ic = (result.get("guardrails") or {}).get("insufficient_contract") or {}
    contract = ic.get("contract") or {}
    if contract:
        lines += ["", "### 信息不足契约", ""]
        lines.append(f"- 状态：{contract.get('status','')}（契约校验：{ic.get('valid')}）")
        for f in (contract.get("required_fields") or [])[:10]:
            lines.append(f"- 需补充：{f}")

    return "\n".join(lines)


def _split_statement(statement: str) -> List[str]:
    """把护栏声明按 'N.' 拆成条目，便于 Markdown 渲染。

    声明形如「【AI护栏声明】1. …；2. …；3. …；4. …。」，
    条目间用的是中文分号而非句号，因此按数字序号切分而不是按句号。
    """
    import re as _re
    body = _re.sub(r"^【[^】]*】", "", statement or "").strip()
    parts = _re.split(r"\s*(?=\d+\.\s)", body)
    out = [p.strip().rstrip("；").strip() for p in parts if p.strip()]
    # 拆分失败时整体返回，避免丢内容
    return out or [statement]
